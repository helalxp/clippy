# Clippy Cleanup Master Plan

**Repository:** https://github.com/helalxp/clippy  
**Source of truth:** GitHub remote repository  
**Baseline branch:** main  
**Baseline commit:** 86e674e969d24f78be8a0e72ab40ecca703e471d  
**Application version:** 0.3.5  
**Working branch:** cleanup/fresh-start-mainline  
**Plan status:** Fresh source audit complete; ready to begin Phase 2. Phase 1 legal/provenance clearance remains partially open.

## Purpose

Retire inherited OpenShorts hosted-product code and unwanted infrastructure while preserving Clippy as a standalone, Windows-first desktop application. The cleanup is staged so local behavior, user data, security boundaries, rendering, and runtime provisioning remain intact.

This ledger governs sequencing and evidence. It is not blanket permission to delete code, external services, provider accounts, or data.

## Product decisions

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
| 0 | Current GitHub baseline and repository map | COMPLETE | Remote baseline, product decisions and protected architecture boundaries recorded |
| 1 | Architecture contracts, licensing, provenance and hosted-service retirement preflight | IN PROGRESS | Current source contracts and compliance evidence documented; owner decisions and unresolved risks explicitly recorded |
| 2 | Local backend extraction and contract tests | IN PROGRESS | Desktop mode cannot enter hosted mode through stale environment; local APIs and security contracts are proven independent |
| 3 | Remove hosted SaaS and cloud-only infrastructure | BLOCKED BY PHASE 2 | Cloud routes, imports, callers and dependencies disconnected; local workflows pass focused regression checks |
| 4 | Remove Docker and Docker-dependent development paths | NOT STARTED | Native Windows build/dev/test path works without Docker references |
| 5 | Engineering untangling, analytics, dependencies and environment cleanup | NOT STARTED | Dead code and dependencies removed only with reference evidence; no analytics/telemetry remains |
| 6 | Deferred-feature isolation and handoff documentation | NOT STARTED | Social, Thumbnail Studio, AI UGC and MCP/AI-agent states are explicit and documented |
| 7 | Product identity, repository, documentation and configuration cleanup | NOT STARTED | No unintended OpenShorts branding or hosted-service assumptions remain |
| 8 | Apply the approved Clippy UI | NOT STARTED | Core screens, navigation, states and terminology meet the Clippy design direction |
| 9 | Regression, security and Windows validation | NOT STARTED | Required local, security, packaging and Windows checks pass |
| 10 | Release readiness and handover | NOT STARTED | Evidence, notices, release artifacts, known limitations and rollback path are complete |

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
- Treat the GitHub repository as the source of truth for this work; local working-copy state is out of scope.
- Inspect older branches and PRs for unique commits before retiring them. Preserve useful work until it has been reviewed and either ported or explicitly abandoned.
- The provisional `cleanup/phase-1-cloud-saas-extraction` branch is confirmed identical to `main` and contains no unique commits. It is safe to retire when branch housekeeping is performed.
- The older `chore/master-cleanup-phase-0` line contains 27 commits not in current `main`, including runtime/supervisor/backend changes. Do not delete or close its associated work until the unique commits are classified and the useful Phase 2 material is ported or explicitly ruled out.
- PR #27 is stale relative to current `main`. Do not merge or cherry-pick it blindly; audit its unique commits against the current source before deciding its disposition.

## Current Phase 1 findings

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

## Current working state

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
- No cleanup PR has been opened. The intention remains one consolidated PR after the cleanup is complete.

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

**Not yet validated:** These changes were committed through the GitHub connector. The focused Python test file and new Rust supervisor test have not been executed in a local runtime in this session. Run them in CI or the normal development environment before treating Phase 2 as complete.

**Retained deliberately:** `s3_uploader.py` remains for now because active SaaS Shorts/UGC routes still call its actor and video gallery functions. Removing that module before isolating the deferred feature would break those routes and obscure the true dependency boundary.
