# Clippy Cleanup Master Plan

**Repository:** https://github.com/helalxp/clippy  
**Active working copy:** `D:\openshorts` (local work; remote is historical baseline)
**Baseline branch:** main  
**Baseline commit:** 86e674e969d24f78be8a0e72ab40ecca703e471d  
**Application version:** 0.3.5  
**Working branch:** cleanup/fresh-start-mainline  
**Plan status:** Multiple phases are in progress in the local working tree. See `CLAUDE_CODE_HANDOFF.md` for current priorities, evidence, and safeguards; legal/provenance and packaged Windows acceptance remain open.

## Purpose

Retire inherited OpenShorts hosted-product code and unwanted infrastructure while preserving Clippy as a standalone, Windows-first desktop application. The cleanup is staged so local behavior, user data, security boundaries, rendering, and runtime provisioning remain intact.

This ledger governs sequencing and evidence. It is not blanket permission to delete code, external services, provider accounts, or data.

## Product decisions

The provisional product name is **Omniclips**; the final name remains undecided. Preserve existing storage, credential, installer, and updater identifiers until an explicit migration is designed and tested. Retain legally required upstream notices and attribution.

| Area | Decision | Cleanup treatment |
|---|---|---|
| Core clipping, analysis, editing and rendering | Keep | Preserve and regression-test |
| Tauri desktop shell and managed Windows runtime | Keep | Preserve startup, update, repair and rollback contracts |
| Local Library, projects and user settings | Keep | Preserve data and migration safety |
| Reference templates | Keep | Preserve |
| Social publishing and scheduling | Later | Defer and isolate; do not present as a completed v1 workflow |
| Thumbnail Studio | Defer | Retain only if isolated; label Under investigation |
| AI UGC / SaaS Shorts | Defer | Retain only if isolated; label Under investigation |
| MCP / AI agents | Future | Do not treat as a current core workflow; document restart path |
| Product analytics / telemetry | None | Remove from the distributed product in its designated phase |
| Docker | Remove | Remove Docker infrastructure after native workflow dependencies are verified |
| Clippy website | Separate | Build and maintain separately from the desktop repository |

## Non-negotiable preservation rules

- Preserve the local generation, editing, subtitle, hook, reframing, rendering and export workflows.
- Preserve Tauri supervision, loopback-only backend/renderer binding, per-launch API-token enforcement and process lifecycle behavior.
- Preserve the private Python/Node runtimes, CPU operation, supported NVIDIA/CUDA path, FFmpeg and browser integrity checks.
- Preserve local Library projects, generated assets, user settings, reference templates, model data and logs across updates.
- Preserve safe upload/path validation, media-serving controls, cancellation and useful error handling.
- Do not migrate hosted OpenShorts accounts, subscriptions, OAuth grants or hosted projects into Clippy.
- Do not infer that deleting repository code shuts down a production service or satisfies external retention obligations.
- Any future Clippy cloud service must be independently designed. Do not copy, modify or derive it from the separately licensed inherited cloud source.
- Do not remove mixed-use modules until their local callers and deferred-feature dependencies have been mapped.

## Execution phases

| Phase | Scope | Status | Exit condition |
|---|---|---|---|
| 0 | Baseline and repository map | COMPLETE | Baseline and boundaries recorded |
| 1 | Architecture, licensing and retirement preflight | IN PROGRESS | Contracts recorded; legal and external-service questions remain open |
| 2 | Local backend boundary and tests | IN PROGRESS | Source checks passed; packaged local behavior still needs acceptance |
| 3 | Hosted SaaS and cloud-only removal | IN PROGRESS | Major routes removed; remaining callers and shipped payload require audit |
| 4 | Docker and development paths | IN PROGRESS | Main infrastructure removed; verify native workflow and remaining references |
| 5 | Dead code, analytics, dependencies and environment | IN PROGRESS | Major telemetry removed; finish reference, dependency and outbound-path audit |
| 6 | Deferred-feature isolation and handoff | IN PROGRESS | Notices and agent guidance added; finish isolation and classification |
| 7 | Identity, repository and documentation | IN PROGRESS | Omniclips is provisional; complete branding sweep and handover |
| 8 | Prototype UI and workflows | IN PROGRESS | Validate actual demo journeys and document limitations |
| 9 | Regression, security and Windows validation | IN PROGRESS | Source suites passed; fresh package and end-to-end checks remain |
| 10 | Release readiness and handover | IN PROGRESS | Complete evidence, legal gates, installer acceptance and owner review |

## Validation-efficiency policy

- Prefer focused tests and static checks for the changed behavior.
- Do not run CI for documentation-only changes.
- Run the full CI suite only at meaningful integration or phase gates, or when the change spans enough surfaces that focused checks are insufficient.
- Run Windows desktop validation only when changes affect Tauri/Rust, PowerShell, runtime provisioning, installer/updater behavior, Windows process/path behavior, or a gate that explicitly requires packaged-desktop evidence.
- Do not repeat an unchanged workflow.
- When a workflow is needed, provide its GitHub Actions link and let the product owner monitor it. Do not continuously poll or wait for completion.
- A running workflow is not a passing workflow. Record its final result only when supplied.
- Never skip focused checks for changed security, data-safety or release contracts to save CI time.

## Branch and review policy

- Use one long-lived branch for the complete cleanup effort: `cleanup/fresh-start-mainline`.
- Keep one consolidated cleanup pull request for the full effort; do not create a branch or PR for each phase.
- Commit completed phases and meaningful milestones separately on that branch so the history remains reviewable.
- Never commit directly to `main` or merge the consolidated cleanup PR without the owner's approval.
- The owner directed continuation in the local working copy. Preserve its uncommitted changes and do not push without a new instruction.
- Inspect older branches and PRs for unique commits before retiring them. Preserve useful work until it has been reviewed and either ported or explicitly abandoned.
- The provisional `cleanup/phase-1-cloud-saas-extraction` branch is confirmed identical to `main` and contains no unique commits. It is safe to retire when branch housekeeping is performed.
- The older `chore/master-cleanup-phase-0` line contains 27 commits not in current `main`, including runtime/supervisor/backend changes. Do not delete or close its associated work until the unique commits are classified and the useful Phase 2 material is ported or explicitly ruled out.
- PR #27 is stale relative to current `main`. Do not merge or cherry-pick it blindly; audit its unique commits against the current source before deciding its disposition.

## Historical Phase 1 findings (some have since been addressed)

1. The Tauri supervisor already sets CLIPPY_DESKTOP_MODE=1, generates a per-launch token and starts the backend on loopback.
2. The supervisor does not currently force BILLING_ENABLED=0 or strip all inherited hosted-service variables. app.py loads dotenv before reading BILLING_ENABLED, so a stale local .env value can still activate the hosted branch.
3. app.py contains numerous billing/cloud branches and direct cloud imports. Three cloud.config imports are reached from ordinary local helper paths; the cloud package cannot be deleted safely until these constants and call paths are extracted.
4. The frontend still contains hosted authentication, pricing, quota and account flows. The AuthContext and billing UI must be disconnected before those components are removed.
5. The durable Local Library is separate from the temporary generation output directory and must remain independent of hosted History/R2.
6. Community Highlights provider credentials already use an explicit Windows Credential Manager backend. This is distinct from the older core provider-key storage in browser localStorage.
7. Core Gemini, Upload-Post, ElevenLabs and fal.ai keys are still stored in browser localStorage; some are plaintext and others use reversible XOR/Base64 obfuscation. A secure native-store migration needs a separate lossless contract.
8. The root MIT license and NOTICE still identify OpenShorts, while cloud/ has a separate commercial license. Do not alter or remove required notices incidentally.

## Phase 1 deliverables

- PHASE_1_ARCHITECTURE_AND_EXTRACTION_MAP.md
- THIRD_PARTY_LICENSE_AND_PROVENANCE.md
- HOSTED_SERVICE_RETIREMENT_PREFLIGHT.md

Phase 1 can close with documented, owner-accepted open risks, provided no unresolved issue is misrepresented as cleared. Do not start destructive Phase 3 removal until Phase 2 proves the local boundary.

## Owner decisions and licensing status

1. **Ultralytics / YOLO: DEFERRED.** Keep the AGPL-3.0 finding, pinned version and commercial-distribution risk in the docs as an open question. Do not replace YOLO, purchase an Enterprise licence or change the dependency in this cleanup phase. Revisit before commercial distribution or any material change to how the detector/model is integrated or shipped.
2. **Remotion: PROVISIONALLY RETAIN FOR LOCAL RENDERING.** The owner reports an organization size of up to three people and intends local/customer-local rendering. The pinned package is Remotion 4.0.447. Confirm that the relevant legal entity fits the exact v4 free-license definition and obtain written clarification from Remotion that bundling the renderer in Clippy and customer-local renders are covered. Do not assume current v5 pricing or terms automatically apply retroactively to v4.0.447.
3. **Organization size:** up-to-three people is the current owner-provided assumption for this review; re-evaluate if the team or legal structure changes.
4. **Hosted OpenShorts service:** repository retirement is approved, but the actual state of external hosts, customer records, subscriptions, OAuth grants, databases, backups and object storage must be verified separately before any infrastructure shutdown.

## Historical working state at the initial Phase 1 audit

- Source baseline inspected from GitHub main at 86e674e969d24f78be8a0e72ab40ecca703e471d.
- Long-lived cleanup branch: cleanup/fresh-start-mainline. All phases will be committed to this branch and reviewed through one consolidated PR.
- Phase 1 remains documentation-only. No application source, tests, runtime, installer or workflow files are changed.
- No CI or Windows validation is required for this documentation-only phase.


## Fresh-start audit update (2026-12-02)

### Baseline and branch decision

- Fresh cleanup branch `cleanup/fresh-start-mainline` was created directly from current `main` at `86e674e969d24f78be8a0e72ab40ecca703e471d`.
- Current `main` is version `0.3.5`; the performance baseline is already merged.
- PR #27 is an old draft based on `61edcd5027e3f4e05c8019896e25af0e1cfa19f3`, with head `3c1c49f7cfff3cf3ae533ccb5f72f9561dedd062`. It has 27 commits, 14 changed files, 2,211 additions and 191 deletions, is 282 commits behind current main, and GitHub reports it as unmergeable/dirty. It is not the cleanup baseline.
- Do not merge or cherry-pick PR #27. Reimplement any still-needed behavior from current main with fresh tests. Preserve its branch as historical reference until separately retired.
- The old `cleanup/phase-1-cloud-saas-extraction` branch is identical to current main. The old `chore/master-cleanup-phase-0` branch is the PR #27 head and is 27 commits ahead / 282 behind current main.
- The consolidated draft cleanup PR is #48. Local work continues on the same cleanup branch.

### Newly confirmed source findings

1. **Silent S3 upload in local mode:** `app.py` imports `upload_job_artifacts` and invokes it whenever `BILLING_ENABLED` is false. That is the ordinary local/self-host path. Generated job artifacts can therefore be uploaded to AWS S3 when AWS credentials/bucket configuration are present. Remove this behavior early in Phase 2 and add a regression test proving local generation never uploads user media or outputs.
2. **Deferred UGC public storage:** `app.py` still uses S3 helpers for SaaS Shorts actor images and video galleries. The actor-options route uploads generated actor images to the public bucket before the separate video-gallery opt-in. The public actor gallery lists those images and descriptions. This feature is deferred; isolate/remove these routes and storage paths from the v1 desktop execution path rather than keeping AWS as a hidden local dependency.
3. **Desktop hosted-mode boundary:** Tauri sets `CLIPPY_DESKTOP_MODE=1`, but the supervisor does not force `BILLING_ENABLED=0` or remove the complete inherited hosted environment. `app.py` calls `load_dotenv()` before reading the billing flag. Desktop mode therefore is not yet an enforceable local-only boundary.
4. **Cloud package coupling:** `app.py` still has billing branches, cloud startup hooks and direct cloud calls. It also imports `cloud.config` inside ordinary helper functions, so setting billing off is not enough to delete `cloud/`.
5. **Analytics is still present:** OpenPanel support remains in the dashboard shell, SEO rendering, free tools, consent/attribution modules and cloud analytics. It is inert by default when build variables are unset, but can be enabled through build configuration. The owner decision is no product analytics, so remove the code and build-time configuration rather than relying on it staying unset.
6. **Docker remains in the repository:** root/backend, dashboard and renderer Dockerfiles; multiple compose files; `.dockerignore`; Docker-specific environment examples; and Docker-centric website/SEO copy remain.
7. **Website contamination:** `dashboard/index.html`, the SEO build plugin, landing fallback, static SEO pages and free-tool pages still contain OpenShorts website/marketing identity. The website is a separate project; the desktop dashboard should not carry the inherited marketing site.
8. **Deferred feature surfaces remain:** Thumbnail Studio, SaaS Shorts/UGC, Autopilot/social publishing and MCP surfaces are still represented in source/UI. Keep the owner's defer/future decisions and isolate their routes, dependencies and UI. Every visible deferred feature must say **Under investigation** and must not imply it is usable in v1.
9. **Core credentials remain in browser storage:** Gemini is plaintext; Upload-Post, ElevenLabs and fal.ai use reversible client-side obfuscation. Community Highlights already uses Windows Credential Manager and should be preserved. Design a lossless migration for the other provider keys before removing the old storage.
10. **Preserve the local core:** Tauri runtime/update/rollback, private Python and Node runtimes, FFmpeg/browser integrity checks, local Library, reference templates, Community Highlights, clipping/editing/rendering and Arabic/RTL behavior remain protected.

### Readiness statement

The source-level audit is sufficiently complete to begin Phase 2 on this fresh branch. This is readiness to start repository cleanup, not commercial-release clearance. The GPL/AGPL and Remotion questions, complete runtime SBOM, native DLL/CUDA inventory, model/font provenance and external hosted-service state remain explicit gates before distribution or any external infrastructure shutdown.


### Phase 2 implementation log (2026-12-02)

**Completed on `cleanup/fresh-start-mainline`:**

- Removed the implicit `upload_job_artifacts` background task from successful local/self-host generation. The helper uploaded generated MP4 clips and JSON metadata to AWS S3 without a user-facing opt-in.
- Removed the now-unreferenced `upload_job_artifacts` and `upload_file_to_s3` implementation from `s3_uploader.py`.
- Removed the legacy S3 clips gallery reader (`list_all_clips`, its presigned-URL helper and cache) and the commented-out `/api/gallery/clips` route. Repository-wide references showed no active callers; the only route reference was commented code.
- Preserved the S3 helpers still called by the deferred SaaS Shorts/UGC routes. They are not considered dead until those routes and frontend callers are isolated in the deferred-feature phase.
- Made desktop billing mode explicitly local in both the Tauri supervisor environment and Python startup, before imported modules can load a stale `.env` value.
- Removed AWS/S3/R2, database, Stripe, managed-key and legacy cloud-OAuth variables from every supervisor-launched desktop child process. The denylist intentionally leaves local BYOK variables (such as `GEMINI_API_KEY`) available to preserved desktop workflows; a Rust regression test enforces both boundaries.
- Made the shared S3 client factory return no client in managed desktop mode, even if ambient AWS credentials are present. This protects remaining deferred UGC paths from reaching S3 in the desktop runtime.
- Removed the S3 module's duplicate `.env` loading side effect; the application owns environment loading, and the desktop billing override is established before application imports.
- Added focused AST and behavior-contract tests for removal of the implicit archive, the now-dead helper chain, desktop billing precedence and the desktop S3 guard.
- Desktop entry points now skip dotenv loading in managed mode; backend startup is tested in a separate process against a stale dotenv file, with standalone loading and the local Gemini key retained.
- The supervisor also removes the known hosted Telegram and OpenPanel secrets from its children. This finite denylist is not proof that every possible inherited credential is covered.
- Local job recovery and process-output handling no longer import the hosted proxy ledger; hosted mode retains the budget and route behavior, while local proxy-byte reporting remains intact.

**Local validation:** The Python boundary, proxy, and job-recovery checks passed (73 passed, 5 skipped). The Rust unit suite passed 29 tests with the previously built payload and without default features. The reused payload does not validate a newly assembled installer; full local workflow and packaged-desktop validation remain necessary.

### Local cleanup update

- Removed the public website tool backend, generated marketing site, SEO generator, website tool bundles, and disconnected hosted landing, pricing, account and OAuth views. The desktop rights attestation remains; inherited hosted-service policy links were removed rather than presented as this prototype's terms.
- Removed desktop product telemetry and attribution initialization, event calls, and their now-unused frontend modules. Other hosted backend analytics remain subject to cloud removal.
- Removed Dockerfiles, Compose files, `.dockerignore` and the Docker-only FFmpeg wrapper and its wrapper-specific tests. Native FFmpeg helpers remain.
- The backend suite passed 1,527 tests with 32 skipped on Windows, excluding the MCP stdio test file, which did not finish in the local run. The dashboard passed 16 tests and built successfully. These are local source checks, not fresh installer acceptance.
- Removed hosted R2 project restore and the deferred MCP restore fallback. Local media keeps its path guard and range support; Library and editing regression tests remain in place.
- Deferred agent routes are absent in managed desktop mode; AI Shorts, UGC Gallery and Thumbnail Studio show an Under investigation notice. Future agent guidance is in `FUTURE_AGENT_INTEGRATION.md`.
- A fresh application payload was assembled and inspected: it contains the root LICENSE and NOTICE and excludes the deferred MCP modules. An extracted-backend startup smoke passed with billing off, MCP absent and local Library routes present. The 29 Rust unit tests passed against this payload; a complete installer acceptance remains outstanding.
- After hosted restore removal, the local backend suite passed 1,522 tests with 32 skipped, excluding the MCP stdio file. The renderer production dependency audit reported 19 advisories (including 2 critical); applicability and remediation remain unverified.

### Subsequent local cleanup

- Removed the retired SaaS Shorts/UGC routes, public video pages, `saasshorts.py`, and `s3_uploader.py` after their frontend surfaces were isolated. Their tracked source remains recoverable from Git; existing user media was not deleted.
- Clipping no longer requires an Upload-Post key. Publishing remains separate and is still pending isolation.
- Removed unused hosted migration scaffolding and stale operations documentation. The external-service retirement preflight remains applicable.
- The latest backend suite passed 1,518 tests with 32 skipped, excluding the MCP stdio test file. The dashboard passed 21 tests and built. The previously assembled payload predates this UGC removal and must be rebuilt before package acceptance.


## Current handoff update (2026-12-02)

The active state and prioritized remaining work are recorded in `CLAUDE_CODE_HANDOFF.md`. The repository contains substantial uncommitted source, test and documentation changes on `cleanup/fresh-start-mainline` (HEAD `2527784` when documented); preserve them and untracked user data. Earlier entries in this document are a chronological record and are not the present status.

Latest source validation: backend 1,525 passed / 32 skipped, excluding the unfinished MCP stdio test; dashboard 21 passed and production build succeeded. Desktop bootstrap focused checks passed. The prior payload predates recent changes; rebuild and validate the current package before claiming installer acceptance.

The latest sweep removed unused hosted History/Autopilot UI and the upstream promotional banner, updated visible branding, fixed local-mode environment for runtime checks, and protected unarchived job output against temporary cleanup. Protected failed/interrupted jobs need a recovery/discard flow; older unmarked failures are not retroactively protected. See the handoff for details and remaining gates.

## 2026-12-08: local performance audit and retirement

Baseline: `4d4894c` on the local performance branch. Inventory: 563 tracked files; parsed 282 Python files and reviewed symbol references, frontend reachability, shipped payload, and Windows setup paths. Deep reviews targeted generation/retry, clips/layout, dashboard, renderer and hosted remnants. This is not a claim that each line has been manually inspected.

- **Retired hosted code:** follow the actual entry points instead of inferring from imports. Hosted billing was already hard-disabled in the desktop backend. The separate local MCP transport still consulted the inherited flag; remove the retired authentication and publish routes without removing its local generation/edit tools.
- **Complexity:** the biggest functions mix source admission, rendering, or archive recovery. Remove confirmed dormant branches and the unused render-owner bookkeeping first; avoid splitting a live pipeline solely because it is large. The standalone thumbnail non-publishing tools remain outside the desktop payload.
- **Correctness:** retry must reject a missing, malformed or changed transcript without repeating work, and asynchronous job responses must not overwrite a newer job. A later webcam verification failure must not erase earlier confirmed scenes.
- **Kept deliberately:** native and browser renderers, local Library and legacy project reads, Community Highlights OAuth, per-session API protection, path and secret guards, video rights checks and user data. Repository cleanup does not decommission external services or delete credentials or databases.
- **Follow-up:** profile startup and record measurements before tuning. The Remotion service now caps terminal statuses at 256 and expires them after 30 minutes without deleting outputs or expiring active jobs. Revisit relative caption anchoring only with explicit output expectations.

### Final local follow-up
- Removed the defunct Publish control from the standalone MCP clip preview; playback and resource compatibility are unchanged.
- Removed confirmed unused imports. Kept the template interpretation class that is still re-exported publicly.
- New local jobs omit empty retired billing fields; the older job format can still be read. No hosted billing package, external account backend, or stale hosted MCP URL is used. Defensive filtering of inherited credentials remains intentional.

### Template regression and final hosted leftovers

- Restored the shared UTC import used by saved-reference edits and the analysis worker failure handler. Regression tests cover both persisted timestamps.
- Removed the unused hosted Nginx config, orphan-refund bookkeeping, dead metering locals and confirmed unused imports. No supported desktop build referenced the Nginx config.
- Older manifests still resume with their saved cuts and source limits, and retired credential filtering stays in place. Kept the legacy zero-valued EDL field for client compatibility.
