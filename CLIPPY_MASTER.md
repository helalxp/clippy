# Clippy engineering guide

Clippy is a Windows-first desktop editor that turns long videos into short clips. The default branch contains the native Tauri, FastAPI and Remotion application. Docker and a public hosted service are not part of the current setup.

## Start here

- [Desktop development, installer and runtime](desktop/README.md)
- [Release and version synchronization](RELEASING.md)
- [Cleanup decisions and history](docs/cleanup/CLIPPY_CLEANUP_MASTER.md)
- [Performance audit and optimization plan](docs/architecture/performance-audit-and-optimization-plan.md)
- [License](LICENSE) and [upstream attribution](NOTICE)

Historical migration documents are evidence of earlier designs, not current build instructions. Use checked-out code, tests and workflow configuration to settle discrepancies.

## Architecture

| Layer | Owns |
| --- | --- |
| `desktop/src-tauri/` | Local service supervision, setup and repair, storage paths, updater, and native window |
| `desktop/*.ps1` | Managed runtime provisioning, installer payload and smoke checks |
| `dashboard/` | Local setup and settings, jobs, Library/editor, Community Highlights, templates |
| `app.py` | FastAPI boundaries, input and rights validation, local jobs, editor and temporary media |
| `main.py` and pipeline modules | Source acquisition, transcription, clip selection, framing, captions and output |
| `render-service/` and `remotion/` | Loopback renderer and compositions; browser rendering also has a separate local editor path |
| `template_system/` | Reference analysis, review, revisioned template storage and generation snapshot |
| `local_library.py` | Permanent local projects, retained original media and edit state |
| `community_highlights/` | Local stream/chat capture, provider OAuth and handoff to generation |

The desktop supervisor passes the backend and renderer loopback addresses and a per-session token. Preserve this boundary and the media allowlists. The backend manages a local queue; each job runs the pipeline in a subprocess. Temporary generation workspaces are not the permanent Library. Models, settings, output and user media must survive repair and upgrades.

## Workflows to preserve

- **Generate:** validate source and rights before queueing; reuse the job's chosen template revision; finish and archive clips without silently replacing the source or changing captions/layout.
- **Retry Gemini:** on a temporary Gemini clip-selection failure, reuse the prepared source and valid transcript in the current desktop session. Do not retry permanent failures automatically or overwrite jobs with stale checkpoints.
- **Edit and export:** preserve clip reframe/captions, manual watermarks, storage paths, and downloads. Browser and native rendering are not interchangeable in every workflow.
- **Community Highlights:** preserve Twitch and YouTube provider sign-in, secure local credential storage, rolling capture and approved-source handoff. These provider connections are independent of the retired hosted account/billing system.
- **Providers:** a configured local model can serve transcript selection; Gemini can serve reference analysis, clip selection and vision. Network calls occur for selected providers or first-run/update components.

The standalone local backend has compatibility tooling that is not shipped in managed desktop builds. Deferred features are not evidence of a supported production surface.

## Develop and verify

Use a separate local branch or worktree and preserve unrelated working copies. For Windows tooling and `cargo tauri dev`, follow the desktop guide. A frontend-only check is `npm ci`, `npm test`, and `npm run build` in `dashboard/`; application libraries and the package require their own targeted validation.

- Run focused backend and frontend tests for each change; use an isolated runtime and test media, not the installed app's user library.
- For packaging changes verify assembled payload contents, runtime setup and, at the integration gate, a real Windows installer. Do not call a source or payload test an installed-app result.
- Do not make release, CI, installer, branch or provider changes outside the requested scope. Confirm signed installer and updater artifacts separately from source builds.
- Keep publish, billing, hosted auth and telemetry out of the local product. If ever reintroduced, design and review the boundaries deliberately.
- Preserve notices, runtime identifiers, settings and credentials. Do not commit secrets, user output, generated assets or temporary logs.
