# Phase 1: Architecture and Extraction Map

**Verified against:** GitHub main, commit 86e674e969d24f78be8a0e72ab40ecca703e471d  
**Application version:** 0.3.5  
**Purpose:** establish what must remain local, what is inherited hosted functionality, and what must be disconnected before source removal.

## 1. Desktop runtime boundary

### Tauri supervisor

The current Tauri supervisor is in desktop/src-tauri/src/supervisor.rs.

Verified behavior:
- Discovers and validates Clippy-managed runtime paths.
- Creates output, uploads, Library, models and logs directories.
- Allocates distinct loopback ports for the backend, renderer and optional bgutil provider.
- Generates a fresh per-launch API token.
- Starts the managed Python backend and Node renderer using Clippy-owned executables.
- Sets CLIPPY_DESKTOP_MODE=1, CLIPPY_DATA_DIR, CLIPPY_LIBRARY_DIR, CLIPPY_MODELS_DIR, CLIPPY_SETTINGS_PATH, OUTPUT_DIR and UPLOAD_DIR.
- Supplies CLIPPY_API_TOKEN to the backend and renderer.
- Removes ambient Python and Node environment settings that could redirect the packaged runtime.

Important gap for Phase 2:
- The supervisor does not currently force BILLING_ENABLED=0.
- It does not remove the complete inherited hosted environment set (for example Stripe, database, AWS/S3/R2 and hosted OAuth credentials).
- app.py calls load_dotenv() before it reads BILLING_ENABLED. A stale .env value can therefore activate the hosted branch unless the desktop process explicitly overrides it.
- The old draft PR #27 proposed a boundary fix, but its branch is 282 commits behind current main. Reimplement only after re-auditing the current supervisor and tests.

### Backend authentication

app.py defines a per-launch CLIPPY_API_TOKEN middleware.

Verified behavior:
- OPTIONS, /health and /health/ready are exempt.
- When a desktop token is configured, ordinary API requests must supply X-Clippy-Token.
- Query-string token access is limited to GET/HEAD requests for media routes that cannot attach custom headers.
- Tokens are compared with hmac.compare_digest.
- When no desktop token is configured, the middleware preserves standalone/self-host development behavior. The installed Tauri supervisor is responsible for always supplying the token.

### Renderer authentication

render-service/src/server.ts reads CLIPPY_API_TOKEN and checks it for renderer API/media requests, with /health exempt. Output media may carry the token as a query parameter because native media elements cannot attach a custom header. Preserve this behavior and its tests.

## 2. Local data and persistence contract

app.py resolves:
- OUTPUT_DIR as the temporary generation workspace.
- CLIPPY_DATA_DIR as the data root, defaulting to the parent of OUTPUT_DIR.
- CLIPPY_LIBRARY_DIR as the durable Library root, defaulting to CLIPPY_DATA_DIR/library.
- CLIPPY_SETTINGS_PATH as the settings-file override, otherwise the per-user Clippy settings path.

local_library.py implements the durable local project Library. It stores projects separately from OUTPUT_DIR, uses atomic JSON writes and staging/backup recovery for interrupted archive operations, and cleans temporary export artifacts independently of permanent projects.

Preserve:
- Library project metadata and media.
- User-renamed clips, captions and edit state.
- Project ZIP export/import behavior.
- User-selected storage location and settings.
- Reference templates and their media.
- Whisper/model downloads and user-selected model paths.
- Logs and recovery metadata required for troubleshooting.

Do not conflate local Library projects with hosted History, Postgres records or R2 archives. The hosted restore route is not a substitute for local Library reopen.

## 3. Local API surface to preserve

The following route families are present in app.py and form part of the local desktop contract:

| Route family | Examples | Treatment |
|---|---|---|
| Health and configuration | /health, /health/ready, /api/config | Preserve; remove hosted-only fields only after frontend callers are disconnected |
| First run and local models | /api/first-run/*, /api/local-models/whisper/* | Preserve |
| Upload and generation | /api/uploads/*, /api/process, /api/status/{job_id}, /api/source/* | Preserve |
| Reference templates | /api/reference-templates/* | Preserve |
| Local Library | /api/library/storage, /api/library/settings, /api/library/projects/* | Preserve |
| Clip editing | /api/edit, /api/clip/* | Preserve |
| Rendering | /api/render/*, /api/effects/generate | Preserve |
| Subtitles and hooks | /api/subtitle*, /api/hook, /api/translate/* | Preserve |
| Community Highlights | /api/community-highlights/* | Preserve; it is a local capture workflow, not hosted billing |
| Desktop maintenance | /api/desktop/update/*, /api/library/storage/prepare-move | Preserve |

The route inventory is based on the current app.py decorators and router registration. Revalidate callers and tests before changing any route.

## 4. Hosted SaaS seams

### Backend

app.py still contains hosted branches for:
- managed provider keys and entitlement checks;
- minute reservation, commit and release;
- quota and partial-job behavior;
- signed source URLs and user ownership checks;
- R2 archive, restore and durable hosted history;
- hosted social profiles and token resolution;
- billing-related email, alerts, lifecycle and autopilot;
- cloud analytics and proxy-ledger accounting;
- cloud startup and router registration.

The conditional startup wiring is:
- BILLING_ENABLED-gated imports near the top of app.py;
- cloud.setup_async() in the FastAPI lifespan;
- cloud.setup_sync() at app construction.

However, cloud is not fully isolated behind that flag. app.py imports cloud.config inside ordinary helper functions at approximately lines 391, 414 and 435, and uses cloud configuration constants in several local endpoint implementations. Those constants must move to a local configuration module or be replaced with explicit local behavior before cloud/ can be deleted.

Other direct references in app.py include cloud.proxy_ledger, cloud.videos, cloud.autopilot, cloud.lifecycle, cloud.account, cloud.database, cloud.models, cloud.emails, cloud.analytics, cloud.storage and cloud.social_profiles. The exact call sites must be reviewed in the source at the time of each extraction.

mcp_server.py still contains cloud-aware quota and authorization paths. MCP/AI agents are a future feature, so do not assume that deleting hosted billing means deleting all agent-related source. Define and test the intended local/future boundary first.

### Frontend

dashboard/src/contexts/AuthContext.jsx still implements hosted magic-link and Google OAuth flows, stores the hosted bearer token under openshorts_auth in localStorage, and exposes plan, entitlement and billing state.

dashboard/src/App.jsx imports and uses hosted billing UI including UsageMeter, TopUpModal, TrialUpgradeModal, LoginModal, TrialGate and pricing/account state. The app also has conditional local-versus-managed behavior in processing, settings, retention and navigation.

Do not remove the AuthContext or billing components until every import, route, state dependency and local-mode caller is accounted for. Remove hosted session tokens rather than migrating them into Clippy credentials.

### Backend and frontend route groups requiring separate treatment

- Hosted auth, account, billing, Stripe, API-key management and MCP OAuth are cloud-owned and candidates for Phase 3 removal.
- /api/projects/{job_id}/restore is a hosted restore path; local Library reopen must continue to work independently.
- /api/social/* combines local BYOK and hosted profile behavior. Social publishing is deferred, so isolate the local and hosted dependencies before deciding what remains.
- /api/thumbnail/* and /api/saasshorts/* are deferred product areas. Do not present them as completed v1 workflows.
- Public website/SEO tools are separate from the desktop core and must be handled in the identity/website phases.
- Analytics/attribution is unwanted in the v1 product and must be removed in its designated phase, including scripts, event calls and configuration.

## 5. Credentials and security

Current core provider-key storage in dashboard/src/App.jsx:
- Gemini: gemini_key in browser localStorage, stored as plaintext.
- Upload-Post: uploadPostKey_v3, reversible XOR/Base64 obfuscation using a static client-side salt.
- ElevenLabs: elevenLabsKey_v1, same reversible obfuscation.
- fal.ai: falKey_v1, same reversible obfuscation.
- Upload-Post user/profile identifier: uploadUserId in localStorage.

This is obfuscation, not secure secret storage. Phase 2/5 must define a lossless, interruption-safe migration to Windows Credential Manager for supported provider keys. Do not silently fall back to plaintext if the native store is unavailable.

Community Highlights credentials are separate: community_highlights/credentials.py explicitly selects the Windows Vault keyring backend and fails closed rather than using a fallback backend. Preserve that implementation.

The per-launch desktop API token is not a provider key. Preserve its generation, injection, loopback-only use, middleware checks and renderer checks.

## 6. Dependencies and configuration

Current base requirements include boto3 and keyring. keyring is used by Community Highlights credential storage and must not be removed as if it were cloud-only. boto3 and any S3 helpers require caller tracing before removal.

requirements-billing.txt contains hosted-only dependencies including SQLAlchemy async support, asyncpg, Alembic, Stripe, Authlib, itsdangerous, PyJWT, email-validator and dnspython. Do not remove it until Phase 3 has no imports or runtime installation path for these packages.

The repository still contains alembic.ini, alembic/, cloud deployment configuration and Docker files. Docker removal is a separate later phase.

## 7. Deferred and preserved product scope

- Preserve core clipping/editing/rendering, local Library, Reference Templates and Community Highlights.
- Social publishing/scheduling: later.
- Thumbnail Studio: deferred.
- AI UGC / SaaS Shorts: deferred.
- MCP / AI agents: future.
- Analytics/telemetry: none.
- Docker: remove.
- Website: separate project.

Deferred UI must be labelled Under investigation and must not imply that the incomplete workflow is currently available. Preserve useful implementation only when it can be isolated safely from the v1 execution path.

## 8. Phase 1 owner decisions and working model

### Licensing direction

- **Ultralytics / YOLO:** keep the current dependency for now. The AGPL-3.0 finding remains documented as an unresolved commercial-distribution risk. Do not replace YOLO or purchase an Enterprise licence in this phase. Revisit before commercial distribution.
- **Remotion:** retain the pinned 4.0.447 renderer for local/customer-local rendering on a provisional basis. The owner reports an organization size of up to three people. Verify the exact v4 eligibility definition for the legal entity that distributes Clippy and obtain written confirmation that bundling the renderer and customer-local renders are covered.
- **Rendering model:** local. This does not authorize introducing hosted rendering or a Clippy-operated rendering service.

### Branch and review model

Use one long-lived cleanup branch (`cleanup/fresh-start-mainline`) and one consolidated PR for the complete cleanup effort. Each completed phase should be a separate, reviewable commit on that branch. Do not create phase-specific branches or PRs. Older branches must be inspected for unique work before retirement.

## 9. Phase 1 result and next gate

Verified current-main facts are recorded here. The source map is not a deletion authorization.

Phase 2 must first:
1. Force desktop mode to disable hosted billing regardless of stale dotenv or inherited environment values.
2. Remove hosted infrastructure secrets/configuration from the desktop child-process environment.
3. Prove the local API, Library, generation, editing, rendering and Community Highlights workflows do not rely on hosted credentials or data.
4. Add focused regression tests for the process boundary and local behavior.
5. Record the results before Phase 3 removes cloud source and dependencies.

No product source changes are part of Phase 1. The next phase must re-audit the current `main` implementation and tests before adopting any older cleanup-branch code.


## 10. Fresh-main source audit additions

### Confirmed local data-flow issue

In current `app.py`, successful generation in non-billing mode schedules `upload_job_artifacts(output_dir, job_id)` in an executor. Non-billing is the ordinary local/self-host path. This is a silent S3 upload path and must be removed before broader cloud cleanup. Add a test that fails if a local completed job attempts any object-storage call.

### SaaS Shorts / UGC storage

The same backend imports and calls `upload_actor_to_s3`, `list_actor_gallery`, `upload_video_to_gallery` and `list_video_gallery` from `s3_uploader.py`. Actor options are uploaded to the public S3 bucket before the separate opt-in for sharing a completed video. Public gallery routes expose actor/video metadata. These paths belong to the deferred AI UGC feature, not the local core. Remove their execution path from v1 or isolate the entire feature behind a clearly deferred boundary before deleting shared helpers.

### Desktop mode environment gap

The Rust supervisor sets `CLIPPY_DESKTOP_MODE=1` and a per-launch API token, but it inherits most parent environment variables. It does not force `BILLING_ENABLED=0`, and it does not strip AWS/S3/R2, Stripe, database, hosted OAuth and other cloud configuration. `app.py` loads dotenv before evaluating `BILLING_ENABLED`. Phase 2 must enforce desktop mode in a way that cannot be overridden by ambient variables or a stale dotenv file, then test that boundary.

### Analytics and website surfaces

Analytics support is spread across:
- `dashboard/src/lib/analytics.js`
- `dashboard/src/lib/attribution.js`
- `dashboard/src/lib/consent.js`
- `dashboard/index.html`
- `dashboard/seo/render.js` and `dashboard/vite-plugin-seo.js`
- `dashboard/tools/common.js`
- `cloud/analytics.py`
- dashboard build arguments and `.env.example`

The desktop dashboard should not retain the OpenShorts marketing/SEO site. The static landing/SEO/free-tool generation should be separated into the website project; replace the desktop shell metadata and branding independently.

### Docker inventory

Current tracked Docker-related paths include:
- `Dockerfile`
- `dashboard/Dockerfile`
- `render-service/Dockerfile`
- `docker-compose.yml`
- `docker-compose.override.yml`
- `docker-compose.cloud.yml`
- `docker-compose.e2e.local.yml`
- `.dockerignore`

Also search CI workflows, scripts, docs and environment examples for Docker assumptions before removal. Do not remove the native Windows packaging/runtime path.

### Deferred features to isolate

- Social publishing/scheduling and related account/profile flows: later.
- Thumbnail Studio: defer.
- AI UGC / SaaS Shorts, public actor gallery and video gallery: defer.
- MCP / AI-agent integration: future.
- Product analytics/telemetry: remove, not defer.
