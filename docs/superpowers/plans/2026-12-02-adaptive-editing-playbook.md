# Adaptive Editing Playbook Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a Windows user turn a reference video into an editable local playbook and apply it to one selected clean-source clip, with matching preview and export.

**Architecture:** Separate evidence-backed reference observations from a versioned playbook and a source-specific resolved edit plan. Reuse the existing job/review store, local template storage, clip metadata, recut pipeline, caption code and compatible renderer adapters; never silently represent an unsupported feature as applied.

**Tech Stack:** Python/FastAPI/Pydantic, FFmpeg/FFprobe, React/Vite, Tauri on Windows, pytest and Node tests.

**Spec:** `docs/superpowers/specs/2026-12-02-adaptive-editing-playbook-design.md`

## Global Constraints

- Work only in the feature worktree; do not modify `main` or overwrite existing user changes.
- Keep existing analysis jobs, local templates, generated clips and settings readable; do not silently discard data.
- Use clean source and transcript by default. If clean source is unavailable, explain recovery; do not use a burned-in clip as though clean.
- No change to long-form moment selection, batch generation, reference music or sound-effect copying, or cloud storage.
- External reference analysis requires explicit consent. No silent model switching. Unknown observations remain unknown.
- Apply a playbook as a separate reversible output; preview and export consume one resolved edit plan.
- Do not claim a renderer feature or visual observation is exact until validated.

## Review Focus

1. Missing clean source or a source retained outside the job workspace: reject safely and explain recovery (Task 4).
2. Concurrent edits and stale revisions to a playbook or source clip: detect conflicts and leave original data intact (Tasks 2 and 6).
3. A reference with webcam/gameplay but a target with gameplay only, and one with ambiguous detection: adapt conservatively without a prompt (Task 5).
4. Missing/inaccurate word timing, pauses next to speech, and Unicode captions: preserve speech and audio sync; fail closed on unsafe timing (Tasks 4 and 5).
5. Unsupported or approximate features, missing fonts, or different preview/export renderers: show the actual result and limitations (Tasks 5–7).

## Task 1: Reliable, bounded reference analysis

**Files:** Modify `template_system/analysis.py`, `template_system/providers/reference_video.py`, `template_system/reference_report.py`, `template_system/jobs.py`; test `tests/test_template_system_analysis.py`, `tests/test_template_reference_report.py`, `tests/test_template_reference_retry.py`.

**Interfaces:** `analyze_reference_video(...) -> ReferenceAnalysisResult` retains source fingerprint, timestamped bounded samples, coverage and limitations; `GeminiReferenceAnalyzer.analyze(...) -> ReferenceStyleReport` validates schema and evidence. Preserve current persisted job/report compatibility.

- [ ] Add tests for opening/cut-adjacent sampling, short references and repeated cut candidates; assert samples are bounded, deterministic, unique, and evidence-linked.
- [ ] Replace the single oversized interpretation request with bounded, purpose-specific response contracts that assemble into `ReferenceStyleReport`; verify empty sections, transient 503, cancellation and structurally invalid/unsupported evidence fail safely. Do not broaden consent or retry permanent errors.
- [ ] Preserve and present cut timestamps and sampled visual evidence; never describe sampled observations as complete video coverage. Test a brief caption between ordinary samples as an explicitly stated limitation when not observed.
- [ ] Run `python -m pytest tests/test_template_system_analysis.py tests/test_template_reference_report.py tests/test_template_reference_retry.py tests/test_template_analysis_jobs.py -q` and inspect a labeled reference report. Passing mocked tests alone is not acceptance.

## Task 2: Editable, revision-safe playbooks

**Files:** Modify `template_system/models.py`, `template_system/reference_drafts.py`, `template_system/storage.py`, `app.py`, `dashboard/src/components/ReferenceTemplateLibrary.jsx`, `dashboard/src/components/TemplateFindingCorrectionEditor.jsx`; test `tests/test_template_reference_drafts.py`, `tests/test_template_system_storage.py`, `tests/test_template_analysis_jobs_api.py`.

**Interfaces:** Extend versioned `TemplateDocument`/`TemplateRecipe` without discarding existing v2 documents. `LocalTemplateStorage.update(document, expected_revision=...)` remains the manifest concurrency boundary; expose local-only read/update routes for the saved playbook and its archived review.

- [ ] Test save → restart → reopen → correct a caption finding and supported recipe field → save; the original evidence remains intact and a stale revision is rejected without overwriting the newer version.
- [ ] Implement a revision-safe saved-playbook detail/update path, including an atomic strategy for a changed archived report and its asset checksum. Do not mutate the immutable provider report.
- [ ] Add an editor entry to saved drafts and display the retained findings, supported rules, uncertainty and conversion limitations. Existing saved drafts remain readable.
- [ ] Run `python -m pytest tests/test_template_reference_drafts.py tests/test_template_system_storage.py tests/test_template_analysis_jobs_api.py -q`, `npm test`, and `npm run build` in `dashboard`.

## Task 3: Playbook layout and rhythm contracts

**Files:** Modify `template_system/models.py`, `template_system/reference_report.py`, `template_system/reference_drafts.py`, `template_system/capabilities.py`; test `tests/test_template_system_contracts.py`, `tests/test_template_reference_drafts.py`.

**Interfaces:** Define validated normalized source regions, semantic roles, destination regions and fit behavior within a versioned playbook contract; retain `RhythmRecipe` as editing intent rather than literal reference timestamps. Explicitly model unknown and unsupported layouts.

- [ ] Test stacked webcam/gameplay, gameplay-only, unknown region, out-of-frame geometry, unavailable input regions, and old stored templates. No unsupported layout may report exact compatibility.
- [ ] Implement conversion only for evidence-supported accepted findings. Preserve all other observations and expose why they were not turned into renderable rules.
- [ ] Run `python -m pytest tests/test_template_system_contracts.py tests/test_template_reference_drafts.py -q`.

## Task 4: Resolve one clean source and its transcript

**Files:** Create `template_system/clip_source.py`; modify `local_library.py`, `app.py` only where required; test `tests/test_template_clip_source.py` and relevant existing library/API tests.

**Interfaces:** `resolve_clean_clip(source_kind: Literal["job", "library"], parent_id: str, clip_id: str) -> CleanClipSource` returns a validated clean source path, clip-relative bounds, word-timed transcript and immutable source identity; missing, unsafe or changed sources return actionable typed errors. Adapt the identifiers at the API boundary to the existing job and library formats.

- [ ] Test retained original source, permitted existing clean segment, missing original, path traversal/symlink, source outside clip bounds, absent word timings, and concurrent source change. Do not use a rendered clip with burned-in text as a clean source.
- [ ] Reuse existing ownership/path and library source-retention rules. Missing sources must leave the original clip untouched and produce a recovery message.
- [ ] Run `python -m pytest tests/test_template_clip_source.py tests/test_local_library.py -q`.

## Task 5: Adaptation and safe timing

**Files:** Create `template_system/adaptation.py`, `template_system/edit_plan.py`; modify `recut.py` and `template_system/capabilities.py` only as needed; test `tests/test_template_adaptation.py`, `tests/test_template_edit_plan.py`.

**Interfaces:** `adapt_playbook(playbook, clean_source, observations) -> ResolvedEditPlan` resolves source-relative cuts, caption content/style, layout, supported effects, and explicit applied/adapted/omitted/estimated reasons. Use `recut.normalize_segments`, `snap_segments`, and `virtual_transcript` where their invariants fit.

- [ ] Test webcam/gameplay → stacked layout, gameplay-only → conservative single view, talking head, ambiguous detection and missing assets; all plans must describe fallback decisions.
- [ ] Test silence shortening with ordered word intervals, punctuation boundaries, overlapping words, no transcript, and audio/video duration consistency. If safe boundaries cannot be established, preserve timing instead of guessing.
- [ ] Verify reference text is never inserted as new captions; words come from the selected clip's transcript. Unsupported effects and missing fonts appear in the plan's limitations.
- [ ] Run `python -m pytest tests/test_template_adaptation.py tests/test_template_edit_plan.py tests/test_recut.py -q`.

## Task 6: Preview and export one clip

**Files:** Modify `app.py`, `template_system/adapters/python_ffmpeg.py`, `template_system/capabilities.py`, `dashboard/src/components/ClipEditor.jsx`, `dashboard/src/components/RemotionPreview.jsx`; create `tests/test_template_apply_api.py` and focused dashboard tests.

**Interfaces:** Add a local-only endpoint that resolves an existing clip and expected playbook revision, builds and persists one `ResolvedEditPlan`, and produces a separate result; preview and export both use that exact plan. Reuse `PythonFFmpegAdapter.render(...)` only for capabilities that pass preflight.

- [ ] Test a successful isolated render, stale revision, concurrent edits, cancellation, failed FFmpeg, missing font, inaccessible source, and unsupported effects. Assert original source, existing output, transcript and clip metadata remain unchanged on every failure.
- [ ] Add the playbook selection, preview, visible adaptation/limitations, and export flow for a single existing clip. The result must not invoke long-form clip selection.
- [ ] Verify the same plan ID and source identity drive preview and exported media; compare a frame and timings in an FFmpeg-produced fixture. Run API tests, dashboard tests/build and renderer-specific tests.

## Task 7: Packaged acceptance and integration audit

**Files:** Modify focused tests in `desktop/tests/PayloadContract.Tests.ps1`, `desktop/smoke-test-runtime.ps1`, and documentation only when required by actual changes. Use a small manually labeled reference/target corpus stored outside version control when private.

- [ ] Run the existing backend and dashboard suites; classify failures against the original feature and main baselines instead of calling a partial suite green. Resolve regressions introduced by this work.
- [ ] Build version 0.3.5 from the feature worktree, preserving installed integration configuration, and run assembled-payload Pester checks. Do not update the user's installation without following their established installation preference.
- [ ] Verify in the installed Windows app: reference analysis → review/correct → save/restart/reopen → apply to webcam/gameplay, gameplay-only, and talking-head/educational clips → preview/export. Verify the original remains intact and the exported audio and captions remain aligned.
- [ ] Record failures, unsupported features, real-model/provider availability and labeled accuracy findings. Do not declare completion or publish a PR update until the requested acceptance behavior is established.
