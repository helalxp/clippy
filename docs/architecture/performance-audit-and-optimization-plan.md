# Clippy performance audit and optimization plan

**Status:** Audit documented; Decision 1 implemented; remaining optimization decisions pending user approval  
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

### 3.2 Existing FFmpeg thread-cap work may not cover packaged Windows

The repository already contains a `bin/ffmpeg` shell wrapper and architecture documentation describing `FFMPEG_THREADS`, `-filter_threads`, and `-filter_complex_threads` caps. The documented wrapper is a POSIX shell script.

The packaged Windows supervisor constructs a deliberately restricted child `PATH` containing managed Python/CUDA DLL locations, managed Node, the managed FFmpeg directory, and Windows/NVIDIA system paths. It does not add the application `bin` directory. Therefore, the image/container wrapper should **not** be assumed to intercept FFmpeg calls in the packaged Windows app.

This is a source-level finding, not proof of what is present in a particular installed build. Before implementing a Windows equivalent, verify the actual executable path and arguments used by the packaged runtime.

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
| 2 | Add a Windows-safe FFmpeg thread cap after verifying the packaged executable path | Reduce thread oversubscription when several FFmpeg jobs run at once | Too-low thread counts can make one render slower; a container-only wrapper is not sufficient for Windows | Low if only thread scheduling is capped; must verify decoded output/audio parity |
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

A whole-file hash can change because of container metadata even when decoded media is identical. For media parity, compare decoded video frames and audio content, not only the final MP4 file hash.

For performance, record the same measurements before and after:

- Time from launching Clippy to UI-ready.
- Total generation wall time and `JOB_CPU` wall/CPU/child CPU seconds.
- Windows CPU utilization over time, especially whether it remains pinned during rendering.
- Per-process CPU and memory for backend, FFmpeg, Node/renderer, and model processes.
- GPU utilization by engine (CUDA/3D, Video Decode, Video Encode), dedicated GPU memory, and system disk activity.

A candidate change is accepted only if output parity holds and it improves the agreed user-visible metric without introducing failures. If it makes a full job slower in exchange for lower PC load, present that measured trade-off and ask before keeping it.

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
- [Windows child-process priority mapping](../../platform_compat.py#L28-L36)
- [Packaged Windows managed PATH](../../desktop/src-tauri/src/supervisor.rs#L430-L481)
- [Three supervised service launches and log redirection](../../desktop/src-tauri/src/supervisor.rs#L547-L725)
- [Windows GUI-subsystem release entry point](../../desktop/src-tauri/src/main.rs#L1-L4)
- [Runtime component validation](../../desktop/src-tauri/src/bootstrap.rs#L268-L355)
- [Desktop startup sequence](../../dashboard/src/components/DesktopRuntimeGate.jsx#L95-L105)
- [Remotion renderer startup bundle](../../render-service/src/server.ts#L193-L199) and [bundle initialization](../../render-service/src/bundle.ts#L12-L29)
- [Payload installation/check path](../../desktop/src-tauri/src/lib.rs#L673-L735)

---

**Current implementation status:** Decision 1 is implemented on this branch and documented above. No processing defaults, thread counts, concurrency limits, GPU settings, startup checks, or rendering code have been changed. The only runtime code change hides the three supervised Windows service consoles. Windows build/CI and packaged-app launch validation remain pending.
