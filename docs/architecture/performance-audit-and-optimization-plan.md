# Clippy performance audit and optimization plan

**Status:** Decisions 1 and 2 implemented on the working branch; runtime validation pending; later optimization decisions remain approval-gated  
**Audit date:** 2026-11-29  
**Audit base:** `main` at `608344a0178ec6f0c104f920e2fb07c506dedc65`  
**Working branch:** `performance/stability-baseline`  
**Scope:** Windows desktop startup, raw-video intake, automatic clip generation, rendering, and resource usage

## 1. Objective and non-negotiable constraints

The goal is to make Clippy feel responsive while it works: reduce sustained CPU saturation, avoid avoidable startup spikes, and improve throughput where it can be done safely.

The priority is **behavior preservation, not a rewrite**. Unless the user explicitly approves a different trade-off:

- Do not change clip selection, transcript content, timestamps, language detection, subtitle text or timing, crop/reframe decisions, hook placement, watermark behavior, output dimensions, or output quality settings.
- Do not silently replace or downgrade models, quantization, codecs, presets, or fallback paths.
- Do not force Whisper, TransNetV2, FFmpeg, or other workloads onto the GPU as a blanket optimization.
- Do not remove analysis steps or reduce the number of generated clips to make a benchmark look faster.
- Do not change concurrency, thread counts, queue admission, or startup validation without first explaining the exact change and getting approval.
- Make one isolated change at a time. Benchmark it, verify output parity, and keep or revert it before moving to the next change.

A brief CPU spike is not automatically a defect. The target is to avoid **sustained saturation that makes Windows, the editor, or other applications lag**, without unnecessarily sacrificing clip-generation speed.

## 2. Pipeline: where work actually runs

| Stage | Current execution path | Performance implications |
|---|---|---|
| Raw file intake | Upload/download plus local disk writes | Mostly network, disk, and CPU orchestration; no general GPU acceleration |
| URL acquisition | yt-dlp and related subprocesses | Network-bound with CPU work; YouTube PO-token provider is a separate Node service |
| Probing and metadata | ffprobe/OpenCV | CPU and disk |
| Audio extraction | FFmpeg | CPU by default |
| Transcription | Default backend is Whisper; faster-whisper defaults to `device=cpu`, `compute_type=int8` unless overridden | CPU-heavy by default. An explicitly selected GPU configuration is a separate path |
| Optional Parakeet transcription | ONNX Runtime CUDA provider with fallback behavior; VAD remains CPU-side | Can use GPU, but shares limited VRAM with other work. Parakeet support is language-limited and unsupported languages fall back to Whisper |
| Scene detection | TransNetV2 with `TRANSNETV2_DEVICE=auto`; PySceneDetect is the fallback | May use CUDA depending on device selection; fallback is CPU. The selected device is not consistently surfaced in the logs |
| Face/person analysis | MediaPipe CPU path; YOLO fallback uses library device selection | Some work is CPU-only; actual YOLO device selection should be logged before assuming GPU usage |
| Layout/clip understanding | Gemini/API analysis where configured | Remote compute, not local GPU compute |
| Clip selection | Transcript/timestamp processing and decision orchestration | Primarily CPU; must remain unchanged for output parity |
| Cutting/reframing | FFmpeg decode, filters, crop/reframe graph, and encode | CPU filtering and software encoding remain substantial. NVDEC is conditional; NVENC is opt-in |
| Subtitle, hook, and watermark burn | FFmpeg filter graphs and image/text preparation | CPU filters and CPU encoding by default; GPU decode does not make the whole operation GPU-based |
| Remotion rendering | Separate Node/Remotion service | Separate renderer path, especially relevant to editor-driven Remotion renders and startup bundling |
| Final mux/persistence | FFmpeg and filesystem | CPU and disk |

### Confirmed defaults and GPU boundaries

- `subtitles.get_whisper_config()` defaults to CPU and int8 unless environment/configuration overrides it. `TRANSCRIBE_BACKEND` defaults to Whisper. The user-selected model and runtime configuration still need to be checked on the actual PC before claiming which backend a particular run used.
- TransNetV2 is configured with device `auto`; the actual selected device is not currently made sufficiently explicit in the diagnostic output. It can fall back to PySceneDetect if the neural path fails.
- `gpu_decode.py` enables its NVDEC path by default, but only for eligible 8-bit 4:2:0 H.264/HEVC input without rotation and when enough free VRAM is available. The default free-memory threshold is 2500 MB.
- NVDEC output is downloaded back into system memory and repacked before the CPU-side filters continue. This can reduce decode CPU work, but it is **not** a full GPU filter/render pipeline.
- `FFMPEG_ENCODER` defaults to `x264`. That means the default video encoder is CPU-based libx264. `nvenc` and `auto` are opt-in paths, with fallback behavior; enabling them can change compression characteristics and is not assumed to be output-identical.
- Do not treat GPU support as proof that a workload is actually running on the GPU. Device-selection logging and a real Windows capture are required.

## 3. Likely causes of processing lag and sustained CPU pressure

### 3.1 Per-clip parallelism

- `main.py` defaults `CLIP_WORKERS` to 6.
- The executor uses `min(CLIP_WORKERS, number_of_clips)`, so a job can run several independent clip pipelines at once.
- Each clip pipeline can launch FFmpeg decode/filter/encode subprocesses. Several FFmpeg instances can each create their own decoder and filter thread pools.
- This can oversubscribe CPU cores even when each individual FFmpeg invocation looks reasonable. It is a strong candidate for the user's processing stutter, but it must be confirmed with a Windows process/CPU capture.
- The existing `JOB_NICE=10` path lowers the priority of job subprocesses on Windows to below normal. That helps foreground responsiveness, but it does not cap CPU thread count, memory usage, disk activity, or GPU activity.

### 3.2 Shared FFmpeg thread policy: implemented on this branch

The POSIX `bin/ffmpeg` wrapper remains the existing container/image mechanism. It is not used by the packaged Windows runtime because the supervisor builds a restricted `PATH` without the app's POSIX `bin` directory.

**Implemented:** `ffmpeg_threads.py` now provides one shared argv normalizer and `run_ffmpeg` / `popen_ffmpeg` launch helpers. The automatic desktop policy is active only when `CLIPPY_DESKTOP_MODE=1`:

```text
threads = max(1, min(2, floor(logical_cpu_count / (2 * max(CLIP_WORKERS, 1)))))
```

With the current default `CLIP_WORKERS=6`, the automatic value is normally 1 on machines with up to 23 logical processors and 2 on machines with 24 or more. This is a **per-pool limit**, not a hard system-wide CPU quota: multiple FFmpeg processes and several pools can still overlap.

The existing `FFMPEG_THREADS` variable remains the explicit override. A positive value overrides the calculated count; `FFMPEG_THREADS=0` disables this policy. Outside packaged desktop mode, no automatic limit is applied. A pre-existing positive `FFMPEG_THREADS` still controls decoder/filter pools as it did for the POSIX wrapper, but the new x264 encoder limit is desktop-only.

For each FFmpeg CLI invocation covered by the Python application:
- Add video decoder `-threads:v N` immediately before each input unless the caller already supplied `-threads` or `-threads:v` for that input.
- Add `-filter_threads N` and `-filter_complex_threads N` only when the caller has not supplied those options.
- Add video encoder `-threads:v N` to the existing libx264 encoder argument builder and the two manual libx264 call sites in `main.py`. NVENC is not given a CPU encoder-thread limit.
- Stream-copy/mux operations do not get an encoder option because they do not encode video. FFprobe is not modified. The existing POSIX `bin/ffmpeg` wrapper now recognizes the scoped `-threads:v` input option as an existing decoder cap, avoiding duplicate generic `-threads` arguments when the shared helper and wrapper are both active.

Coverage includes the main generator, GPU and CPU retry paths, scene/reframe analysis, frame sampling, active-speaker analysis, subtitles and hooks (through `gpu_decode.run`), editor rendering/recuts, transcription audio extraction, reference-template analysis, SaaSShorts, and Community Highlights capture/assembly. Existing codec, preset, CRF, pixel format, filtergraph, stream mapping, timestamps, model, clip worker count, and GPU selection settings remain unchanged.

**Known boundary:** Remotion's Node service manages its own render/FFmpeg subprocesses internally. Those renderer-managed processes do not pass through the Python FFmpeg helper and are not changed by this implementation. Remotion editor rendering is a separate path from the normal automatic clip-generation pipeline and should be profiled independently before any change there.

The implementation is deliberately conservative, but it is not a guarantee that CPU usage can never reach 100%. It reduces thread fan-out per FFmpeg pool; Python model work, other processes, and multiple concurrent FFmpeg stages can still saturate a machine.

### 3.3 GPU admission on a 4 GB card

- The API defaults `MAX_CONCURRENT_JOBS` to 5.
- The GPU admission threshold `GPU_MIN_FREE_MB` defaults to 4500 MB. The code lets an idle GPU start the first job, but subsequent jobs normally need the configured free-memory threshold.
- On the previously reported 4 GB GTX 1650, 4500 MB of free VRAM is physically unattainable. With an active job, this is likely to serialize additional queued jobs, except where free-memory detection is unavailable or the bounded wait expires.
- This queue-level guard is distinct from `CLIP_WORKERS`, which can still run multiple clips concurrently inside one job.
- The threshold exists to avoid CUDA/NVENC/TransNet OOM failures. Lowering it blindly could increase concurrency but also cause GPU failures and unstable jobs. Leave it unchanged until real VRAM traces justify a hardware-aware adjustment.

## 4. Likely causes of startup stutter

The desktop runtime gate currently performs these operations before the UI is fully ready:

1. Calls `install_app_payload`. The payload code validates the bundled payload and current installation and can return without re-extracting when the installed payload already matches. Re-extraction on every normal launch is therefore not the leading hypothesis.
2. Calls `check_runtime`. This validates managed Python, Node, FFmpeg, and ffprobe. It also runs a Python dependency check that imports the backend, Torch, faster-whisper, and CTranslate2, checks provider/plugin behavior, and launches the headless browser for a smoke test. These cold native imports and executable launches can consume CPU and disk I/O on each startup.
3. Starts three supervised services:
   - Node.js YouTube PO-token provider (`bgutil-provider`)
   - Python/Uvicorn backend
   - Node.js Remotion renderer
4. The renderer calls `initBundle()` before listening. `initBundle()` invokes the Remotion bundler at process startup and stores the bundle location only in process memory. This means a new renderer process bundles again on a later app launch.

These are plausible sources of startup spikes. Without a startup timeline and process-level measurements, their individual contribution is not known.

Potential future startup improvements, each requiring separate approval:

- Persistently cache the Remotion bundle using a source/build fingerprint and safe invalidation. Main risk: stale or incompatible bundle after an app/runtime update.
- Split cheap per-launch health checks from expensive deep dependency validation, while retaining integrity checks and a reliable repair path. Main risk: skipping a check that would otherwise detect a damaged runtime.
- Start the optional PO-token provider only when a YouTube URL workflow needs it, if measurements show that its startup and health wait matter. Main risk: breaking or delaying URL downloads, provider recovery, or token initialization.

No startup validation should be removed or bypassed merely to make the launch benchmark shorter.

## 5. Three console windows on every launch

The release desktop shell is built as a Windows GUI-subsystem application. The supervisor starts exactly three console child applications for the managed services: Node PO-token provider, Python/Uvicorn backend, and Node Remotion renderer.

Their stdout/stderr are redirected to Clippy log files. Before this branch's first approved change, the three service `Command::spawn()` calls did not request hidden-console creation on Windows. Redirection alone does not prevent a console from being allocated.

**Implemented on `performance/stability-baseline`:** a shared `configure_hidden_console()` helper now applies Windows `CREATE_NO_WINDOW` (`0x08000000`) to the bgutil provider, Python/Uvicorn backend, and Node/Remotion renderer commands before spawning them. The helper is a no-op on non-Windows platforms.

The existing stdout/stderr redirection, process Job Object assignment, service health checks, optional-provider fallback, error handling, and shutdown behavior are preserved. The existing runtime setup PowerShell commands already used the same Windows creation flag.

Expected result: the three unwanted terminal windows no longer appear in packaged Windows release launches. This is a user-experience fix, not a meaningful CPU-performance optimization. Direct-console visibility is reduced for debugging; the existing Clippy log files remain the diagnostic channel. **Windows build and launch validation are still pending and must be completed before treating the behavior as runtime-verified.**

## 6. Existing telemetry and measurement gaps

### Already present

- `JOB_CPU` at the end of a generation job reports wall time, Python CPU seconds, child-process CPU seconds, and GPU decode counters.
- The API forwards this as a `[job-cpu]` log entry.
- The GPU decode module tracks GPU decode, fallback, and skipped counts.
- FFmpeg logs the selected encoder.
- The reframe path reports its own duration in its logs.

### Missing or insufficient for a confident tuning decision

- A per-stage wall-time breakdown for download, probe, audio extraction, transcription, scene analysis, clip selection, cut, reframe, subtitles, hooks, watermark, and final mux.
- Actual Whisper/Parakeet and TransNetV2 device selection in one easy-to-read job summary.
- Peak process/system RAM and peak VRAM attributable to each job.
- Per-process CPU utilization and runnable-thread counts during multi-clip rendering.
- A startup timeline from app launch to UI-ready, including payload check, runtime validation, service startup, and Remotion bundle.
- A clear record of which FFmpeg binary was executed, the full effective thread settings, and whether the Windows runtime uses the repository wrapper.

The existing `JOB_CPU` marker is useful for comparing versions, but CPU-seconds are not a substitute for Task Manager utilization, peak memory, or startup timing.

## 7. Proposed work order and approval gates

Items not explicitly marked complete below remain **pending user approval**. No implementation is authorized merely by being listed here.

| Order | Proposal | Expected benefit | Trade-offs and risks | Output/behavior risk |
|---|---|---|---|---|
| 0 | Capture a baseline before editing | Establish which phase actually saturates the PC and avoid tuning the wrong subsystem | Requires one repeatable startup and one repeatable generation run with measurements | None; no code change |
| 1 | **COMPLETE on this branch:** hide the three service consoles with `CREATE_NO_WINDOW` | Removes the three unwanted terminal windows | Direct console debugging is no longer available; logs remain intact | Very low; Windows validation pending |
| 2 | **IMPLEMENTED on this branch:** shared desktop FFmpeg thread policy | Reduce thread oversubscription across simultaneous FFmpeg work | Too-low limits can lengthen a single render; libx264 threading can change the encoded bitstream | Medium until Windows measurements and media-quality comparison are complete |
| 3 | Tune `CLIP_WORKERS` using measured CPU capacity and render results | Reduce the number of simultaneously active clip pipelines and improve desktop responsiveness | Lower parallelism can increase total job wall time; a fixed value may be poor across different CPUs | Clip content should remain the same; scheduling/order/failure behavior still needs testing |
| 4 | Optimize Remotion bundle startup with a fingerprinted persistent cache | Avoid repeating expensive bundling when the source/runtime has not changed | Cache invalidation, update compatibility, and cleanup become more complex | No automatic-generation output change expected; editor render parity and cold-start/update tests required |
| 5 | Reduce unnecessary deep runtime validation on unchanged installs, only if measurements justify it | Lower repeated startup CPU/disk work | Validation is a reliability/security boundary; weakened checks could hide a broken or tampered runtime | No intended content change, but startup/repair reliability risk is material |
| 6 | Consider lazy startup for the optional PO-token provider, only if measured | Faster startup for users who only process local files | YouTube URL workflows need correct on-demand startup, health checks, retry, and shutdown behavior | Could affect URL downloads; test YouTube and non-YouTube paths separately |
| Separate decision | Revisit the 4500 MB GPU admission threshold on 4 GB hardware | Could improve queue progress if the current policy is too restrictive | Could admit jobs without enough VRAM and cause OOM, broken encodes, or failed scene analysis | High; do not change without VRAM measurements |
| Not recommended as a default | Force GPU Whisper/NVENC or change models/quality settings | May improve some workloads on some machines | 4 GB VRAM is constrained; model/encoder settings can affect compatibility, quality, or output characteristics | High; not part of the behavior-preserving first pass |

### Completed decision 1: Hide the three service consoles

- **User decision:** Approved.
- **Code:** `desktop/src-tauri/src/supervisor.rs`.
- **Implementation:** Added `configure_hidden_console()` and applied it to the bgutil Node process, backend Python/Uvicorn process, and renderer Node process before each spawn.
- **Windows flag:** `CREATE_NO_WINDOW = 0x08000000`.
- **Non-Windows behavior:** The helper is a no-op.
- **Preserved:** Existing stdout/stderr log redirection, child-process arguments and environment, Job Object assignment, health checks, provider fallback, error handling, and shutdown logic.
- **Expected impact:** Removes the three console windows. No video pipeline, model, media output, concurrency, or performance setting was changed.
- **Validation status:** Source diff reviewed. Automated Windows build/CI and a packaged-app launch check have not yet been run; verify that the windows are gone and all three log files continue receiving service output.
- **Rollback:** Revert the single code commit for this change. The audit document should then be updated to mark this decision reverted.

### Completed decision 2: Shared FFmpeg thread policy

- **User decision:** Approved.
- **Code:** Added `ffmpeg_threads.py`; updated `ffmpeg_utils.py`, `gpu_decode.py`, `main.py`, `reframe_v2.py`, `frame_sampler.py`, `active_speaker.py`, `layout_picker.py`, `editor.py`, `transcribe_backends.py`, `reference_templates.py`, `saasshorts.py`, `recut.py`, `community_highlights/extraction.py`, and `community_highlights/rolling_capture.py`. Added focused tests in `tests/test_ffmpeg_threads.py`.
- **Central mechanism:** `prepare_ffmpeg_command()` applies input decoder and filter limits. `run_ffmpeg()` and `popen_ffmpeg()` normalize direct launches. `gpu_decode.run()` normalizes both the GPU attempt and the CPU retry, so fallback does not bypass the policy.
- **Encoder coverage:** `video_encode_args()` adds a video-only encoder thread limit for software libx264 in desktop mode. The manual libx264 paths in source trimming and custom watermarking use the same option. NVENC is not limited as a CPU encoder.
- **Automatic default:** `max(1, min(2, floor(logical_cpu_count / (2 * max(CLIP_WORKERS, 1)))))`, where `CLIP_WORKERS` remains 6 by default. The policy does not change `CLIP_WORKERS`.
- **Override:** Positive `FFMPEG_THREADS` sets the thread count; `FFMPEG_THREADS=0` disables the cap. Automatic defaults apply only to packaged desktop mode. Non-desktop encoder scheduling remains unchanged.
- **Diagnostics:** The helper emits low-noise `[ffmpeg-threads]` records to the Python process stdout, which is already captured in Clippy's backend/job logs:
  - `policy`: mode, source (`auto`, `override`, or disabled reason), effective per-pool thread count, logical CPU count, and clip-worker count. Written once per Python process when the first FFmpeg command/encoder policy is evaluated.
  - `encoder`: confirms the effective video thread count requested for software `libx264`. Written on first use and every 50th request.
  - `command`: confirms the FFmpeg argv normalizer saw the command and shows the number of inputs, decoder limits added/preserved, and whether each filter limit was added. Written for the first three commands and every 50th command.
  - `summary`: per-process totals for commands seen/limited, decoder limits added/preserved, filter limits added, and x264 encoder-limit requests. Written at Python process exit.
  - Logs intentionally exclude executable paths, media filenames, full arguments, filter text, and user content. The records demonstrate the policy/arguments applied; ordinary FFmpeg exit/errors and job success logs remain the evidence of execution success.
- **Preserved:** Codec selection, x264/NVENC selection, preset, CRF, pixel format, audio options, FFmpeg filtergraphs, stream mapping, source timestamps, clip order, models, GPU admission, and worker concurrency.
- **Important output caveat:** A different libx264 thread count can change MP4 bytes and may produce small decoded-pixel differences because encoder scheduling/rate-control decisions can differ. The implementation does not claim byte-identical or pixel-identical output. Transcript/clip decisions/subtitle timing/layout should remain unchanged; encode quality must be compared perceptually and against the existing quality expectations before keeping the setting.
- **Coverage boundary:** Remotion's Node-managed renderer FFmpeg subprocess is separate and is not controlled by this Python launch policy. It is not the normal automatic clip-generation path.
- **Validation status:** Focused unit tests now cover policy selection, command normalization, overrides, Windows byte argv, and sanitized diagnostic output, but have not been run here. CI, packaged Windows build, Windows validation, and real before/after CPU/render measurements have intentionally been left for the user to monitor. No claim is made that the PC has been benchmarked.
- **Rollback:** Revert the implementation commits for `ffmpeg_threads.py` and the call-site integrations. Keep the audit record and change this decision's status to reverted if rolling back.

### Decision protocol

Before each implementation, present one proposal with:

1. Exact files/functions/configuration to change.
2. What will change and what will explicitly remain unchanged.
3. Expected benefit and why the current code supports that expectation.
4. Pros, cons, compatibility risks, and the simplest rollback.
5. The focused tests and output-parity checks to run.

Then ask the user to approve or reject that one proposal. Do not bundle several optimizations under one approval. If rejected, document the decision and move to the next item only when appropriate.

## 8. Validation contract: prove the clips did not change

Use the same input video and the same recorded AI/LLM clip decisions for before/after comparisons wherever possible. This isolates performance changes from model/API variability.

For any change that touches processing or scheduling, compare:

- Transcript text, detected language, segment boundaries, word text, and word timestamps.
- Selected clip count, clip start/end timestamps, and ordering.
- Subtitle text, word timing, line breaks/positioning, and generated ASS/subtitle content.
- Reframe/crop trajectory, scene boundaries, hook placement, watermark presence, and output dimensions.
- Decoded video-frame hashes (or the existing decoded-frame MD5 comparison method) and audio-stream hashes.
- Whether all expected output files are created and playable, with no missing/partial artifacts.

A whole-file hash can change because of container metadata even when decoded media is identical. For stream-copy and decoder/filter-only checks, compare decoded video frames and audio content, not only the final MP4 file hash. Because Decision 2 also limits libx264 encoder threading, do not require exact decoded-frame hashes for newly encoded outputs. Compare the same scenes with PSNR/SSIM or VMAF where available and visually review any material outliers; keep the existing codec, preset, CRF, and pixel format fixed.

For performance, record the same measurements before and after:

- Time from launching Clippy to UI-ready.
- Total generation wall time and `JOB_CPU` wall/CPU/child CPU seconds.
- Windows CPU utilization over time, especially whether it remains pinned during rendering.
- Per-process CPU and memory for backend, FFmpeg, Node/renderer, and model processes.
- GPU utilization by engine (CUDA/3D, Video Decode, Video Encode), dedicated GPU memory, and system disk activity.

A candidate change is accepted only if output parity holds and it improves the agreed user-visible metric without introducing failures. If it makes a full job slower in exchange for lower PC load, present that measured trade-off and ask before keeping it.



### Runtime log verification for decision 2

During a packaged desktop generation run, inspect `%LOCALAPPDATA%\\Clippy\\logs\\backend.log`. Search for `[ffmpeg-threads]`.

Expected examples (actual counts and thread value depend on the PC):

```text
[ffmpeg-threads] policy mode=desktop source=auto threads=1 logical_cpus=16 clip_workers=6 scope=video-decoder+filters+desktop-libx264-encoder
[ffmpeg-threads] encoder kind=libx264 scope=video threads=1
[ffmpeg-threads] command number=1 inputs=1 limit=1 decoder_added=1 decoder_preserved=0 filter_added=1 complex_filter_added=1
[ffmpeg-threads] summary commands_seen=12 commands_limited=12 decoder_limits_added=12 decoder_limits_preserved=0 filter_limits_added=12 complex_filter_limits_added=9 encoder_limits_requested=7
```

Interpretation:
- `source=auto` means the desktop CPU/worker formula selected the value. `source=override` means `FFMPEG_THREADS` supplied it. A disabled source with `threads=0` means no cap is applied.
- On each limited command, `decoder_added` should normally match the number of video inputs without an existing caller-specified decoder thread option. `filter_added=1` and `complex_filter_added=1` mean the policy inserted those global options; zero means the caller had already specified them or the policy was disabled.
- A non-zero summary with `commands_limited` confirms FFmpeg command lines passed through the normalizer. `encoder_limits_requested` confirms the x264 encoder helper was called, not that NVENC was modified.
- No `[ffmpeg-threads]` line means either the Python FFmpeg path has not been invoked in that process, or that process is not using this branch/build. The backend log may also show the job's captured output prefixed with `[Job Output]`.

The summary is per Python process. A short-lived `main.py` job prints its summary when it exits. The long-lived backend process prints its summary only when it exits, but emits the policy and sampled command records while running.

## 9. Baseline collection locations

Packaged Windows logs are expected under:

- `%LOCALAPPDATA%\\Clippy\\logs\\backend.log`
- `%LOCALAPPDATA%\\Clippy\\logs\\renderer.log`
- `%LOCALAPPDATA%\\Clippy\\logs\\bgutil-provider.log`
- `%LOCALAPPDATA%\\Clippy\\logs\\runtime-setup.log`

Capture one normal cold/warm startup and one representative raw-video generation run. For the generation run, a Task Manager or equivalent performance capture should include CPU, memory, disk, GPU engines, and dedicated GPU memory.

## 10. Source references

- [Existing job concurrency, CPU priority, FFmpeg thread-cap design, and parity notes](jobs-and-deploys.md)
- [API concurrency and GPU admission](../../app.py#L121-L125) and [GPU-memory threshold/admission logic](../../app.py#L1355-L1404)
- [Per-clip worker pool and default worker count](../../main.py#L2686-L2701) and [existing JOB_CPU summary](../../main.py#L2346-L2353)
- [Whisper device/compute defaults](../../subtitles.py#L45-L49) and [transcription backend default/fallback contract](../../transcribe_backends.py#L21-L25)
- [TransNetV2 device selection and fallback](../../scene_detection.py#L10-L39) and [GPU decode constraints](../../gpu_decode.py#L14-L34)
- [FFmpeg encoder defaults and opt-in NVENC behavior](../../ffmpeg_utils.py#L1-L9) and [encoder selection](../../ffmpeg_utils.py#L192-L213)
- [Existing POSIX FFmpeg thread-cap wrapper](../../bin/ffmpeg)
- [Shared desktop FFmpeg policy and launch wrappers](../../ffmpeg_threads.py)
- [Focused thread-policy and diagnostic tests](../../tests/test_ffmpeg_threads.py)
- [Windows child-process priority mapping](../../platform_compat.py#L28-L36)
- [Packaged Windows managed PATH](../../desktop/src-tauri/src/supervisor.rs#L430-L481)
- [Three supervised service launches and log redirection](../../desktop/src-tauri/src/supervisor.rs#L547-L725)
- [Windows GUI-subsystem release entry point](../../desktop/src-tauri/src/main.rs#L1-L4)
- [Runtime component validation](../../desktop/src-tauri/src/bootstrap.rs#L268-L355)
- [Desktop startup sequence](../../dashboard/src/components/DesktopRuntimeGate.jsx#L95-L105)
- [Remotion renderer startup bundle](../../render-service/src/server.ts#L193-L199) and [bundle initialization](../../render-service/src/bundle.ts#L12-L29)
- [Payload installation/check path](../../desktop/src-tauri/src/lib.rs#L673-L735)

---

**Current implementation status:** Decisions 1 and 2 are implemented on this branch and documented above. Decision 1 hides the three supervised Windows service consoles. Decision 2 applies configurable decoder/filter limits to the Python FFmpeg CLI paths and desktop-only video encoder limits to libx264. No clip-worker count, job concurrency, GPU admission, model, codec, preset, CRF, filtergraph, or clip-selection setting has been changed. CI, packaged Windows build/validation, and real performance/media-quality measurements remain pending.

## 2026-12-08: local performance branch

- Removed verified unused imports and the checked-in local Tauri build log. No runtime packages, user files, or intentionally deferred features were removed.
- **Retry Gemini** is available for temporary clip-selection failures in the current desktop session. It reuses the same job, source, transcript, layout decisions, and template snapshot. It never re-downloads or re-transcribes a valid prepared source. If that source changed or is missing, the job cannot retry.
- Permanent provider errors and valid responses with no usable clips do not offer Retry Gemini. Community Highlights keeps its separate generation flow. The retry is not a promise of persistence across app restarts, and no API key is stored in its checkpoint.
- No startup speedup is claimed. Startup profiling and any changes to queue or worker limits are separate.

### 2026-12-09: preserve a pending desktop update across tabs

On installed v0.3.6, leaving Settings during download or after signature verification reset the updater and required a new download. Settings now keeps the updater mounted once visited; other Settings controls still unmount when hidden. This preserves Tauri's existing update handle for the current app session without changing signature verification, cancellation, or installation.

A completed or reopened project can retain a media preview without active processing. The updater no longer treats that preview as work; live generation, editor work, and native/backend readiness gates still block installation.
