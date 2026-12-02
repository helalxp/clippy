# Arabic Subtitle and Rendering Audit

**Date:** 2026-11-28  
**Status:** PR #41 has been updated with current `main` and the three focused libass RTL commits from PR #46. The code-level fix and regression coverage are integrated; managed Windows validation and real-video visual confirmation are still pending. No changes were made directly to `main`.

## Scope and evidence

This audit covers the generated video and job log supplied for job
`1c3f0297-ee07-41fc-8470-4fec9d954d7a`.

- Selected clip: clip 6, source range `910.39s–959.98s`.
- Delivered file: `subtitled_1795808790_hooked_1795808790_..._clip_6.mp4`.
- Output: 1080×1920, 24 fps.
- Relevant code: `subtitles.py`, `transcribe_backends.py`, and
  `main.py`.

The video was reviewed through a contact sheet and selected frames. The log was
reviewed around transcription, FFmpeg subtitle rendering, renderer failures,
and the final clip lifecycle. Findings below distinguish observed defects from
items that still need a controlled test.

## Findings

### 1. Arabic karaoke word order was reversed by ASS inline styling

**Status: Root cause reproduced; whole-event libass bidi fix and regression coverage integrated into PR #41; Windows validation and real-video visual confirmation pending.**

In the delivered video, the first words of Arabic phrases appeared on the
left-hand side rather than the right-hand side. Examples:

- Around clip time 13.5s, the displayed order of `انا بآمنب` is reversed.
  The matching transcript segment is at source time 923.19s.
- Around clip time 42.4s, the displayed order of `فيها دفنس` is reversed.
  The matching transcript segment is at source time 951.42s.

The original code builds ASS dialogue text by concatenating words in transcript
order, but puts inline style overrides around the currently highlighted word
(for example colour, scale, transform, and reset tags). A small FFmpeg/libass
reproduction using the same pattern reproduced the defect: a plain Arabic
line rendered in the correct RTL order, while putting an ASS colour override
before the first Arabic word caused libass to place that word on the wrong side.

Prepending U+200F RIGHT-TO-LEFT MARK to the dialogue text, before any ASS
override tags, restored the correct order in the reproduction. The mixed-script
test also retained the English word as an LTR run within the RTL line.

**Code change:** `generate_ass()` now sets ASS `Encoding=-1` for RTL dialogue
styles, including both `Default` and `Active` when the `highlight` preset creates
a second style. This selects libass whole-event automatic direction handling
across inline karaoke overrides. LTR-only styles remain at `Encoding=1`. The
existing U+200F marker is retained before scene-alignment and per-word style
tags; transcript word order and timestamps are not reversed or rewritten.

**Validation boundary:** The reproduction was run with the local FFmpeg 7.1.5
/libass build. The affected Windows logs report libass 0.17.5, FriBidi 1.0.16,
and HarfBuzz 14.4.0. The packaged Windows validation and a real Windows
generation are still required before calling this fixed in production.

### 2. Arabic transcription contains substantial recognition errors

**Status: Confirmed output-quality issue; cause not yet attributed.**

The transcript includes Arabic phrases that look substantially misrecognized,
as well as some output containing unrelated scripts. Examples from the
selected region include:

- `917.33s`: `اوه انا اشعب فيلك بوتكاس`
- `920.77s`: `لماذا своей؟ لっぱع شوفت أنني`
- `941.46s`: `صراحة ما عنديش اهigenي يقوم بحاجة ا Schn manner`
- `948.84s`: `لا بس Langley`

The overall detected language is `ar`, but the supplied log does not identify
the actual ASR backend, selected model, device, or compute type. It also prints
segment text rather than the word-level timestamp array used by karaoke
captions. The repository defaults to Whisper unless
`TRANSCRIBE_BACKEND=parakeet` is configured; the job log does not establish
which path this run used.

This must be treated separately from rendering. A renderer cannot repair
incorrect words.

**Next investigation:**

1. Record the effective ASR backend, model, device, and compute type for a job.
2. Compare the transcript against the audio in the same source-time ranges.
3. Test an Arabic/dialect sample with the current backend and at least one
   controlled alternative before changing model defaults.
4. Keep any transcript correction grounded in the audio; do not silently
   rewrite the user's spoken words.

### 3. ASS reports a missing PlayResX value

**Status: Warning confirmed; visual impact not demonstrated; deferred.**

The generated ASS header sets `PlayResY: 288` but omits `PlayResX`.
FFmpeg repeatedly logs:

```text
PlayResX undefined, setting to 384
```

This is a real configuration warning. However, a minimal local render test of
the affected short caption produced no visible difference between the implicit
default width and an explicit portrait-ratio width. It is therefore not
currently established as the cause of the observed order or layout defects.

**Next investigation:** Revisit only if line wrapping, caption width, or
placement remains incorrect after the RTL base-direction fix. Compare real
portrait clips and the actual caption presets before changing the coordinate
system or font sizes.

### 4. GPU and encoder memory pressure causes render fallbacks and missing captions

**Status: Confirmed failures; resource-pressure cause is strongly indicated.**

The job log contains GPU frame-sampling failures with
`Cannot allocate memory`, followed by CPU decode fallback. It also contains
multiple libx264 allocation failures during parallel output encoding.

Some auto-caption attempts then fail at FFmpeg encoding. The code deliberately
treats caption failure as non-fatal and delivers the underlying clip without
captions. That protects the clip, but it means a memory-related render failure
can silently result in an uncaptioned deliverable.

The log records 95 GPU decode operations and 21 fallbacks. The current
`main.py` clip-render pool defaults to six concurrent workers.

**Next investigation:**

1. Repeat the same source with `CLIP_WORKERS=2`, then `CLIP_WORKERS=1`,
   comparing GPU fallbacks, encoder failures, completion time, and caption
   success.
2. Do not globally lower concurrency until the result is measured.
3. If lower concurrency materially improves reliability, choose a simple
   hardware-aware limit or a documented safe default for low-VRAM machines.

### 5. Successful clips can be reported as failed during temporary-file cleanup

**Status: Failure sequence confirmed; lock owner unknown.**

For clip 6, the log reports successful reframe, hook rendering, combined
hook-plus-caption rendering, and `Clip 6 ready`. The worker then raises
`PermissionError: [WinError 32]` while deleting its temporary input MP4 in
the `finally` block. The retry encounters the same condition.

In `main.py`, cleanup is performed with an unguarded `os.remove()` in
`finally`. An exception from cleanup can therefore override a successful
render return and cause the worker to be classified as failed even though the
deliverable already exists.

The log does not identify which process or handle still owns the temporary
file. Do not assume the owner without a targeted reproduction.

**Next investigation/fix:**

1. Make cleanup failure non-fatal to an already successful clip, while
   logging the leftover path.
2. Inspect why the file handle remains open and whether the file can be
   removed after a short delay or by the job cleanup task.
3. Ensure a leftover temporary file cannot trigger an expensive full clip
   rerender when the final deliverable is valid.

### 6. YouTube JavaScript challenge failure falls back successfully

**Status: Non-blocking in this run.**

The Node challenge solver failed with
`TypeError: a.addOnDisposeCallback is not a function`. Some YouTube formats
were skipped, but yt-dlp's fallback download succeeded. The source was
downloaded and processed, so this did not cause the subtitle defects.

Investigate only if this recurs as a download failure or materially affects
format quality. The log also notes that `YOUTUBE_COOKIES` was not configured;
there is no evidence in this run that adding cookies would have fixed this
specific JavaScript error.

### 7. Font-directory warnings are non-fatal

**Status: Observed; low priority.**

libass attempts to load `Montserrat-OFL.txt` and
`openshorts-fontmap.conf` from the fonts directory as font files and reports
that it cannot open them. It subsequently selects Segoe UI Bold successfully,
and Arabic text is visibly shaped.

This is noisy directory enumeration, not the cause of the RTL reversal. Keep it
as a cleanup item, not a blocker.

### 8. Other observations

- A Windows asyncio `ConnectionResetError: [WinError 10054]` appears during
  startup. The supplied evidence does not connect it to this generation's
  rendering.
- Total job time was approximately 4,184 seconds; transcription progress
  reached approximately 2,930 seconds. The log does not identify enough ASR
  configuration to attribute that duration to a specific model or device.

### 9. yt-dlp TLS certificate verification is disabled

**Status: Confirmed security configuration issue; separate fix required.**

The verbose yt-dlp log records `nocheckcertificate: True`. The same option is
set unconditionally in `main.py` inside `download_youtube_video()`'s
`_base_opts()`. yt-dlp documents this option as disabling SSL certificate
verification. This makes the downloader accept a connection without proving
that the remote endpoint is the intended YouTube host.

The supplied run reports that `YOUTUBE_COOKIES` was not configured, so this
particular run did not use that cookie source. The code does support a
`cookiefile` when `cookies_path` is present, however. Leaving certificate
verification disabled becomes especially risky when logged-in cookies or
other credentials are supplied: an intercepting network can impersonate the
remote host and capture or alter that traffic.

This did not cause the subtitle issue, and the download fallback succeeded.
It is nevertheless a security defect independent of the rendering work.

**Next investigation/fix:**

1. Remove the unconditional insecure override and restore normal certificate
   verification by default.
2. Test the packaged Windows downloader against YouTube with and without the
   configured cookie file.
3. If a real certificate-trust failure appears, fix the trust store or CA
   configuration rather than disabling verification globally.
4. Keep any exceptional insecure mode explicit, opt-in, and clearly warned;
   do not silently enable it for every download.

References:
- [yt-dlp option definition](https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/YoutubeDL.py)
- [yt-dlp maintainer warning about cookies and MITM risk](https://github.com/yt-dlp/yt-dlp/issues/16372#issuecomment-)

## Prioritized implementation plan

| Priority | Work item | Acceptance criteria |
|---|---|---|
| P0 | libass whole-event bidi handling for RTL karaoke | RTL Default/Active styles use `Encoding=-1`; LTR styles remain `1`; active-word placement is visually correct and English output is unchanged |
| P1 | Restore yt-dlp TLS verification by default | Certificate verification is enabled; normal and cookie-backed Windows downloads pass |
| P2 | Windows validation and real-video check | Packaged Windows smoke passes; generated Arabic, mixed Arabic/English, punctuation, numbers, pop/highlight, and split-scene captions are visually checked |
| P3 | Arabic ASR accuracy investigation | Effective backend/model/device recorded; selected audio ranges compared against transcript; model changes justified by a controlled test |
| P4 | Low-VRAM render stability | Worker-count comparison documents fallback counts, encoder failures, caption success, and total time |
| P5 | Temporary-file cleanup lifecycle | Cleanup errors cannot mark an already-delivered clip as failed; leftovers are logged and cleaned safely |
| P6 | ASS PlayResX investigation | Real portrait line wrapping/placement is measured before changing resolution settings |
| P7 | Non-blocking cleanup | Font-folder enumeration noise and recurring downloader/startup warnings are addressed only if they remain reproducible |

## Current execution status

- [x] Reproduce the Arabic order reversal with a minimal ASS/libass test.
- [x] Verify that a leading U+200F restores RTL order in the reproduction.
- [x] Integrate current `main` into the existing PR #41 branch using a merge commit; preserve its original 32 commits.
- [x] Port the three PR #46 changes into PR #41 without overwriting PR #41's earlier Arabic hook/preview/runtime work.
- [x] Set RTL ASS Default/Active styles to `Encoding=-1`, retain LTR `Encoding=1`, and add regression assertions for both.
- [x] Extend the packaged Windows smoke test to verify both RTL styles and burn an Arabic karaoke sample through managed FFmpeg/libass.
- [x] Refresh PR #41's base to current `main`; its diff contains only the 13 intended files and is 0 commits behind.
- [ ] Run focused Python tests on the final branch head.
- [ ] Pass packaged Windows validation and visually inspect a real generated Arabic video.
- [ ] Address the follow-up findings in Section 10 using the prioritized plan in Section 11.

No changes were made directly to `main`.


## 10. Full subtitle, hook, and text-pipeline audit

**Audit date:** 2026-11-28  
**Audited revision:** PR #41 integration branch after merging current `main` and porting the three PR #46 changes.

### 10.1 The active text paths

The normal clip-generation and editing flow is split across these stages:

1. **Speech recognition:** `transcribe_backends.py` produces segment text, detected language, and word-level timestamps. Whisper and Parakeet normalize their word tokens into the common transcript shape. Continuation tokens are merged before downstream use.
2. **Automatic hook copy:** `main.py` gives the transcript, word timestamps, and detected language to the clip-selection prompt. The prompt instructs Gemini to write the hook in the transcript language. For screen-led layouts, `hook_grounding.py` can rewrite the hook using sampled frames plus the same transcript language.
3. **Automatic subtitle export:** `main.py:auto_caption_clip()` calls `subtitles.py` to create SRT or ASS, then FFmpeg/libass burns it. Karaoke uses ASS; standard captions use SRT.
4. **Manual subtitle editing:** the dashboard loads word-level captions from `GET /api/clip/{job_id}/{clip_index}/transcript`. The editor previews through `dashboard/src/remotion`; applying changes calls `POST /api/subtitle`, which burns through the Python subtitle path. User-edited words are explicitly accepted by `SubtitleRequest.words`.
5. **Manual hook editing:** the dashboard previews through `dashboard/src/remotion/compositions/HookOverlay.tsx`; `POST /api/hook` calls `hooks.add_hook_to_video()`, which creates the text image with Pillow and then overlays it with FFmpeg.
6. **Combined automatic hook + captions:** the automatic path renders the hook first and captions last. This preserves the intended visual stacking order, with captions remaining the topmost text layer.

### 10.2 Positive findings

- **Transcript logical order is preserved by the subtitle generator.** The current Python path builds caption blocks from transcript order. The RTL correction changes the ASS paragraph direction, not the source word sequence or timing.
- **Arabic font and shaping requirements are explicit in the Windows hook path.** `hooks.py` requires Pillow RAQM for RTL text, requests RTL direction and Arabic language shaping, and fails clearly rather than silently exporting unshaped Arabic when RAQM is unavailable.
- **FriBiDi is part of the packaged payload.** `desktop/prepare-payload.ps1` pins the MSYS2 package, verifies its SHA-256, and ships the DLL plus its license. The managed runtime smoke test checks RAQM and exercises an Arabic hook.
- **The subtitle burn path requests complex shaping for RTL SRT and ASS.** `subtitles_filter()` selects Segoe UI for RTL SRT and adds `shaping=complex` when an RTL file is detected.
- **Arabic is not uppercased as a side effect of the karaoke preset.** The existing generator disables the uppercase transformation whenever an RTL word is present, so mixed Latin words are not unexpectedly transformed.
- **The user-edited subtitle route is not silently discarded.** `POST /api/subtitle` accepts `req.words` and builds a synthetic transcript from those edited words before burning.
- **The subtitle editor uses automatic input direction.** Its text editor sets `dir="auto"`, which is appropriate for text that may begin in Arabic or Latin.
- **Hook copy generation receives the detected transcript language.** The initial generation prompt and the screen-grounding prompt both instruct the model to write in that language. The sparse-speech visual fallback also preserves the detected language rather than unconditionally reverting to English.

### 10.3 Findings requiring follow-up

#### A. Edited subtitle text destroys the original word timing — P1

In `dashboard/src/components/SubtitleModal.jsx:199-218`, editing the text splits the entire string into words and redistributes every word evenly across the complete original caption duration. This happens even when only one word or punctuation mark was changed and the word count stayed the same.

The edited words are then sent to the server, and `app.py` correctly uses those submitted timestamps. Consequently, this frontend redistribution becomes the timing used by the final karaoke burn. The text can be correct while the active-word highlight drifts away from the speaker.

**Recommended fix:** align edited words against the original word sequence. Preserve start/end times for unchanged words; only distribute inserted or replacement words inside the smallest affected interval, bounded by neighboring unchanged words. Keep deletions from stretching every remaining word across the full clip.

**Acceptance test:** change one Arabic word in a ten-word caption. The other nine words must retain their original timestamps; the changed word must receive a bounded interval. Repeat for punctuation-only edits and for mixed Arabic/English text.

#### B. Subtitle preview ignores its own grouping settings — P1

`SubtitleModal.jsx` builds `maxChars` from the selected font and size and passes `maxDurationMs` based on 1.4 seconds into its Remotion preview config. However, `dashboard/src/remotion/compositions/Subtitles.tsx` calls `groupCaptionsIntoBlocks(config.captions)` without passing either setting. The grouping helper therefore uses its defaults of 20 characters and 2,000 ms.

The FFmpeg/ASS export receives the selected `max_chars` and `max_duration`. This means the preview can group or wrap words differently from the final burned output, even when the underlying text and timestamps are identical. It is a preview-to-export fidelity defect, not a cause of the original libass bidi reversal.

**Recommended fix:** pass `config.maxChars` and `config.maxDurationMs` into `groupCaptionsIntoBlocks()`, with defaults matching the server path. Add a parity test using a font budget below 20 characters and a block duration below two seconds.

#### C. Manual hook text input lacks automatic RTL direction — P2

`dashboard/src/components/HookModal.jsx`'s hook textarea does not set `dir="auto"`. The subtitle textarea does. The rendering preview and Pillow export have their own RTL handling, so this does not by itself reverse the exported hook, but the editing field can display Arabic punctuation, mixed Latin fragments, and cursor movement inconsistently while the user types.

**Recommended fix:** set `dir="auto"` on the hook textarea and verify cursor movement with Arabic-only and mixed-script copy.

#### D. A second Remotion source tree is behind the dashboard RTL work — P2, conditional path

There are two Remotion implementations:

- The browser preview imported by the dashboard lives under `dashboard/src/remotion` and now has RTL font/direction handling.
- `render-service/src/bundle.ts` calls `resolveRemotionRoot()`; `render-service/src/paths.ts` resolves that to the root `remotion/` directory by default.

The root `remotion/src/compositions/Subtitles.tsx` only flips the flex direction; it does not contain the matching Segoe UI selection, `dir`, or `unicodeBidi: plaintext` handling. Its `HookOverlay.tsx` also lacks the RTL detection and font/direction logic that is present in the dashboard preview.

The backend exposes `POST /api/render` and the render service bundles that root tree. I found no current dashboard call site for `/api/render` in the inspected UI code, so I cannot claim this is the path used by the subtitle and hook buttons described above. It is still a shipped alternate render path and should not be assumed RTL-safe.

**Recommended fix:** establish whether the generic Remotion export endpoint is still supported. If yes, bring the same RTL behavior into root `remotion/` or consolidate the two implementations. If it is no longer used, remove or clearly deprecate that duplicate rather than allowing two renderer implementations to drift.

#### E. Long Arabic hook words can overflow rather than wrap — P2

`hooks.py:_break_long_word()` deliberately returns an RTL word intact instead of splitting it at arbitrary code points. That protects Arabic joining and diacritics, but a single long Arabic word can exceed the measured hook width. The dashboard HookOverlay uses CSS `wordBreak: break-word`, so the preview may wrap a string that the Pillow export keeps on one line.

**Recommended fix:** keep Arabic grapheme clusters and shaping intact while finding safe line-break opportunities. Do not solve this by slicing arbitrary Unicode code points. Add a long-word case to both preview and packaged-image tests.

#### F. RTL detection is broader than the Arabic shaping configuration — P3 / future language support

The RTL regex covers Arabic, Hebrew, Syriac, Thaana, NKo, and presentation forms. The Pillow path then supplies `language="ar"` and searches Arabic-capable fonts. That is appropriate for the current Arabic requirement, but it is not a complete multilingual RTL implementation.

**Recommended fix:** when supporting another RTL language, select the shaping language and font fallback from the detected/selected script. Until then, document that the current RAQM font path is Arabic-focused rather than treating the broad regex as proof of complete Hebrew/Syriac support.

#### G. Hook language is prompt-constrained, not output-validated — P2 / quality guard

The initial clip prompt and `GROUNDED_HOOK_PROMPT` both request the detected transcript language. The response schemas validate that the hook is a string, but the current path does not verify its language/script after generation. A model can therefore return an English hook for an Arabic transcript and still pass schema validation.

**Recommended fix:** add controlled language/script regression samples and a lightweight validation/retry policy for clear mismatches. Do not transliterate or rewrite user speech automatically; hooks are generated editorial copy, while captions must remain grounded in the transcript.

#### H. Automated tests prove configuration and successful rendering, not visual word order — P1 validation gap

The Python tests assert RTL style encoding, the U+200F marker, font choice, shaping options, and preservation of logical word order. The Windows smoke test checks RAQM, produces an Arabic hook image, verifies both ASS styles use `Encoding=-1`, and confirms FFmpeg creates a non-empty rendered frame.

Those checks are valuable, but a non-empty frame does not prove that the first Arabic word is visually on the right or that punctuation and mixed-script runs are laid out correctly. The final visual assertion still requires a rendered sample inspected on the managed Windows runtime.

**Required manual check:** use a real Arabic clip and inspect the exported MP4, not just the editor preview. Confirm word sequence, active-word highlight, punctuation, and alignment on the actual output.

### 10.4 Suggested visual and regression matrix

| Case | What to verify |
|---|---|
| Arabic-only, 2–5 words | First logical word appears at the right; sequence progresses right-to-left |
| Arabic + English brand/name | Arabic paragraph order is RTL while Latin runs remain readable LTR |
| Arabic + digits, parentheses, punctuation | Numbers and punctuation attach to the intended words; no mirrored or displaced punctuation |
| Arabic diacritics and connected letters | No broken joining, dropped marks, or code-point fragments |
| Emoji at beginning, middle, and end | Emoji appears in the intended visual position without changing transcript word order |
| Karaoke effects: none, pop, glow, box, highlight | Active highlight stays on the spoken word; RTL style metadata is applied consistently |
| Split-scene captions | RTL direction remains correct when the inline scene-alignment override is present |
| Multiple caption blocks | No accidental reversal at block boundaries; line wrapping matches the editor preview |
| Edited subtitle text | Unchanged word timestamps remain unchanged after an isolated edit |
| Arabic hook, all styles and sizes | Pillow/RAQM result matches the dashboard preview; long words do not unexpectedly overflow |
| English-only regression | Existing LTR order, casing, line grouping, and active-word timing remain unchanged |

### 10.5 Scope boundary

The supplied job also showed ASR recognition errors, GPU/encoder pressure, and temporary-file cleanup failures. Those remain separate from bidi layout. This audit confirms that the text renderer must not be used to hide an upstream transcription error: correct Arabic recognition, correct word timestamps, correct logical word order, and correct visual RTL layout are separate acceptance criteria.

## 11. Updated implementation priorities

| Priority | Work item | Acceptance criteria |
|---|---|---|
| P0 | libass whole-event bidi handling for RTL karaoke | Integrated in PR #41; RTL styles use `Encoding=-1`, LTR remains `1`; managed Windows and real-video visual checks pass |
| P1 | Preserve word timings during subtitle edits | Editing one word does not redistribute unaffected words; karaoke follows the speech |
| P1 | Preview/export grouping parity | Dashboard preview uses the same max-character and max-duration values as the FFmpeg export |
| P1 | Visual proof on managed Windows | Inspect Arabic-only, mixed-script, punctuation, emoji, highlight, and split-scene output |
| P2 | Hook editor automatic RTL direction | Hook textarea supports Arabic/mixed-script cursor and punctuation behavior |
| P2 | Align or retire duplicate Remotion tree | Every supported Remotion render path gets the same RTL behavior, or the unused path is removed |
| P2 | Arabic long-hook wrapping | Arabic words stay correctly shaped without unexpected overflow; preview and export agree |
| P2 | Hook language-quality guard | Arabic transcript samples do not silently produce hooks in another language |
| P3 | Generalize RTL language/font selection | Non-Arabic RTL support uses the correct language and fonts, or the current Arabic-only boundary is explicit |
| P3 | ASR Arabic accuracy | Record backend/model/device and compare word-level output against audio before changing defaults |
| P4 | Low-VRAM render stability | Worker-count comparison documents fallbacks, encoder failures, caption success, and total time |
| P5 | Temporary-file cleanup lifecycle | Cleanup errors cannot mark an already-delivered clip as failed |



#### I. Windows validation previously skipped the new packaged Arabic smoke test — P1 validation gap (corrected)

The Windows workflow originally rebuilt and downloaded the CPU runtime, then ran
`desktop/smoke-test-runtime.ps1`, only when changes matched Python runtime
inputs such as `requirements/`, `requirements*.txt`,
`desktop/build-python-runtime.ps1`, or `desktop/runtime-contract.json`.

This PR changes `desktop/prepare-payload.ps1` and
`desktop/smoke-test-runtime.ps1`, but not those runtime inputs. Under the
ordinary `pull_request` event, the workflow would therefore have skipped the
managed runtime smoke step even though that step now contains the Arabic
RAQM/FriBiDi and libass checks.

**Correction on this branch:** `.github/workflows/windows-desktop-validation.yml`
now emits a separate `smoke_test_changed` flag for changes to those two
packaging/smoke scripts. That flag builds and downloads the CPU runtime and
runs the packaged smoke test. The CUDA runtime build remains gated only by
actual Python runtime input changes, so this validation-only change does not
trigger the large CUDA runtime rebuild.

**Validation boundary:** The workflow change has been committed, but the new
Windows run must complete successfully before the packaged Arabic smoke test
can be considered exercised on the final PR head.

