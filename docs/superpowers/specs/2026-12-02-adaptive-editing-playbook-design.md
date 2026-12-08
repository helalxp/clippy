# Adaptive editing playbook MVP

## Intent

Turn an example short-form video into a reusable editing playbook that makes a chosen Clippy clip feel more like the reference. The playbook transfers editing choices, not the reference's words or subject matter. The first version is for the local Windows desktop app and operates on one existing chosen clip. It does not change how Clippy chooses moments from a long video.

## Approaches considered

1. **Visual preset:** transfer colors, captions, and framing. This is the smallest option but does not capture the editing rhythm the user wants.
2. **Adaptive editing playbook (selected):** analyze visual style and pacing, then adapt supported choices to each clip's footage and transcript. This is the MVP direction.
3. **Full reference reconstruction:** attempt to reproduce every detail. This is more expensive and cannot reliably transfer literal compositions to different source footage.

## User workflow

1. Add a reference video the user is authorized to analyze. Local processing is the default; external analysis of sampled reference material requires explicit consent.
2. Analyze visual layout, caption styling and timing, cut rhythm, framing, background, and a limited set of supported visual effects. Treat observations as estimates, show their evidence and uncertainty, and allow corrections.
3. Save an editable local playbook with its analysis and review history. Make unsupported or uncertain findings clear instead of claiming they will be reproduced.
4. Select one existing Clippy clip and a playbook. Start from that clip's clean source segment and its transcript/edit metadata by default, so new captions and framing are not layered on top of already-burned edits. Clippy adapts the playbook automatically without a layout-confirmation prompt.
5. Preview the adapted result, adjust it if needed, and export. Keep the original clip and its edits intact; applying the playbook produces a separate reversible result.

## Adaptation and editing

- A playbook describes intentions and rules rather than exact source-specific words or timestamps. New caption text comes from the chosen clip's transcript; any new hook text must be grounded in that clip rather than copied from the reference.
- If the clean source segment is unavailable, explain that the playbook cannot be applied from the clean source and offer a way to restore or reimport it. Do not silently treat the already-rendered clip as clean or promise to remove its burned-in captions and graphics.
- Detect relevant visual regions in the source. For example, when a gaming source contains both webcam and gameplay, adapt a stacked playbook toward webcam above gameplay. For gameplay alone, use an appropriate gameplay layout and retain the other applicable choices. The same principle applies to other kinds of footage, without treating gaming as the only category.
- Detection may be uncertain; choose a conservative layout automatically, preserve important content where possible, and make the resulting layout visible in the preview. Do not require an extra confirmation dialog for the MVP.
- The playbook may shorten the chosen clip or remove pauses to approximate pacing. Preserve spoken words and meaning, avoid cutting mid-word or leaving an incomplete sentence, and preserve the original as a separate result. Timing must be derived from the chosen clip rather than copied from reference timestamps.
- Captions use the new clip's word timings. Copy visual properties only when supported and sufficiently evidenced; font identification is an estimate, and missing fonts must have a visible fallback.
- The MVP concerns visuals and captions. Do not copy reference music or sound effects, and do not claim to analyze audio treatment. Existing source audio should remain synchronized with any recut.
- The system must expose what was applied, adapted, omitted, or estimated. Unsupported features cannot be silently discarded or reported as exact.

## Implementation boundaries

- Reuse the existing local analysis job store, evidence and review contracts, template storage, compatibility checks, caption machinery, recut logic, and renderer adapters where they satisfy these requirements. Inspect actual contracts before integration; replace individual components when their behavior cannot meet them.
- Separate reference observations, user-approved playbook rules, source-specific adaptation, and the final edit plan. Keep the original model output/evidence distinct from user corrections.
- A playbook must be versioned and editable after saving, including its supported rules and associated findings. Writes must detect revision conflicts, preserve assets, and survive restart. Existing local data must not be silently deleted or overwritten.
- Avoid a single oversized AI response. Use bounded, purpose-specific analysis informed by reference-frame and temporal evidence, then validate results locally. Unknown information remains unknown. Never silently switch models.
- Preview and export must consume the same resolved edit plan. Unsupported capabilities or mismatches must be surfaced before export. The first working slice can implement a small explicit set of effects, but must accurately state what is available.
- How detection, sampling, visual-effect selection, editor layout, and safe recut heuristics are implemented is left to the builder, subject to the constraints and acceptance checks here. Avoid claiming pixel-perfect font recovery or reliably detecting events not covered by evidence.

## MVP acceptance checks

- From at least one representative reference, a user can review, correct, save, restart, reopen, and edit a playbook; changes are revision-safe.
- Applying it to one chosen clip yields a separate preview/export without changing the original or invoking long-video moment selection.
- Verify the chosen clean segment is used by default. If it is missing, show a clear recovery path without modifying or misrepresenting the existing rendered clip.
- Test a webcam-plus-gameplay source and gameplay-only source against a stacked reference. Verify that each uses an appropriate layout and that the preview and export agree; include a talking-head or educational source to ensure the design is not gaming-specific.
- Exercise pause shortening with word-level boundaries and verify output audio/video synchronization and preservation of complete speech in manually reviewed samples.
- Verify caption text is from the new clip, style reflects accepted playbook rules, and unsupported or uncertain choices are disclosed.
- Check reference evidence links and report validation, failures and cancellations, storage/restart, revision conflicts, and Windows packaged-app behavior. Compare a small manually labeled corpus to outputs; passing unit tests alone is not proof of visual or editorial accuracy.

## Deferred

Automatic moment selection influenced by the playbook; batch application; template selection integrated into initial generation; reference music, sound-effect copying, and audio-treatment analysis; cloud storage; exact recovery of original fonts or hidden editing metadata; and full reproduction of every effect. These are future work, not MVP claims.
