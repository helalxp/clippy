# Local-only and dead-code sweep — 2026-12-02

Scope: initial pass on the local `cleanup/fresh-start-mainline` working tree. This is an inventory and targeted cleanup, not proof that every outbound path or unused file has been found. Preserve user data and review callers before further deletion.

## Removed in this pass

- `dashboard/src/components/SocialAnalyticsCard.jsx`: no application imports or callers remained. It displayed social post metrics, not product telemetry.
- `panel_layout.py` and `tests/test_panel_layout.py`: experimental, disabled by default, with no production imports, configuration callers, or calls to its exported detector. Its tests exercised only the orphaned experiment. The source and tests remain recoverable from Git history if multi-person panel layouts are revisited. Existing split and screencast layouts remain.

## Remaining classifications and next steps

1. **Hosted backend and product analytics:** `app.py` still has many conditional billing/cloud branches, and `cloud/analytics.py` and its billing/account callers remain in repository source. Managed desktop forces billing off and `prepare-payload.ps1` stages root Python files and selected directories rather than `cloud/`, but this is not a complete outbound audit. Trace and remove hosted branches in coherent slices, add local-mode regression tests, then verify the actual new payload. Do not mistake social post metrics for product telemetry.
2. **Publishing and social analytics:** Publishing Studio, `ResultCard.jsx`, `ScheduleWeekModal.jsx`, and `/api/social/*` still invoke Upload-Post, including posting/scheduling. Social analytics endpoints and `social_metrics.py` remain; `_social_analytics_auth` also supports scheduled-post routes. The owner deferred publishing, so isolate its UI and routes together, trace shared helpers and tests, and document any intentionally retained integration before removing it. Do not remove shared auth helpers blindly.
3. **Hosted account remnants:** `CancelPlanModal.jsx` and `DeleteAccountCard.jsx` have no dashboard callers, but hosted cloud tests directly inspect their shared reason lists. Remove with the associated hosted workflow and tests rather than breaking the suite piecemeal. Existing `cloud/` carries separate license/provenance considerations; keep required notices.
4. **Old integrations and docs:** `examples/n8n/` and `skills/openshorts/` still describe an inherited hosted API and social analytics. Audit references and retire or isolate these obsolete integration examples, with historical source recoverable from Git. `desktop/README.md` still describes old Docker/release assumptions and needs a current local prototype rewrite.
5. **Docker and bind settings:** Docker infrastructure was removed, but renderer host configuration and a test still support an explicit wildcard bind. Desktop supervisor sets loopback explicitly; trace all non-desktop consumers before removing the configuration or test. Comments referring to Docker are not proof that the code itself is dead.
6. **Network boundary:** Community Highlights intentionally contacts Twitch and Google for user-authorized sign-in, chat and stream capture. Other local generation, model, update and explicit publishing providers require a separate inventory. Verify requests and bundled payload; no blanket claim of offline operation or zero telemetry has been established.
7. **Data and package validation:** Preserve `library/`, settings, credentials, models and outputs. The currently running/last built installer may predate this sweep; build and validate a fresh package after the remaining source changes, and retain the owner's separate Community Highlights retest.

## Validation for this pass

- Dashboard: 22 tests passed and production build succeeded.
- Focused Python split-layout, layout-picker, screencast-layout and local-storage-boundary suite: 83 passed.
- These source checks do not verify an installer rebuilt after this pass or prove every feature works.

## Follow-up sweep

The social analytics UI had no remaining callers, and its three API routes, refresh worker, `social_metrics.py`, and module-only tests were removed. Shared scheduling authorization, rate limit, vendor helper and scheduling routes remain and are covered by tenant-isolation tests. The old hosted `examples/n8n` and `skills/openshorts` integrations were removed; their sources remain in Git history. Root and desktop setup docs now describe the local prototype and provider configuration.

The remaining hosted billing/cloud branches, Cloud analytics source, publishing UI/routes, and orphan hosted account components have not yet been removed or fully audited. Removing them safely still requires tracing shared paths and tests; do not describe the full local-only sweep as complete. A fresh packaged installer must be built and tested after source changes. The first broad Python run stopped at a Community Highlights candidate timing assertion (341 passed, 14 skipped); the failing test passed when rerun in isolation with route tests (19 passed). Record the full-suite rerun result separately.

The full backend rerun passed: 1,488 passed, 32 skipped, with `tests/test_mcp_stdio.py` excluded. Subsequently removed the disconnected hosted cancellation and account-deletion views and their UI-only assertions; server-side erasure and cancellation tests remain. Focused account, cancellation, social isolation and route tests then passed (46 passed, 1 skipped). These checks do not validate a new installer. Hosted cloud branches, publishing and the outbound audit remain open.

## Publishing UI isolation

Publishing Studio now displays the shared Under investigation notice. Removed clip posting, the batch scheduling control and dialog, the social promotion banner, and their orphaned TikTok notice; these sources remain in Git history. Opening the dashboard no longer automatically fetches Upload-Post profiles from a saved key. Existing key storage was not deleted. Manual Upload-Post setup, hosted billing branches and backend social routes still remain and need a separate caller-and-test audit; this change does not claim the entire publishing integration is gone. Dashboard tests: 23 passed; targeted ESLint and production build passed. No new installer or live UI acceptance was run.

## Local desktop sweep continuation

Removed the Upload-Post settings/profile selector and client-side social connection calls without deleting saved credentials. Removed the retired `/api/social/post`, `/api/social/user`, and scheduled-post endpoints and the now-unused profile resolver. The MCP transport is already excluded from the managed desktop payload; its retained standalone source still references the removed social route and must be redesigned before future use. Deferred Thumbnail Studio routes are now registered only outside managed desktop mode; its module is not imported or packaged in desktop mode. Library thumbnail routes remain intact. Desktop subprocess checks cover the route/import boundary; the payload contract was updated, but a newly assembled installer and Pester contract have not been run.

Outbound inventory from this targeted pass: Community Highlights intentionally connects to Google/YouTube and Twitch; local setup retrieves versioned runtime components; user-selected model, download, translation, and update functionality can use networks. Upload-Post remains in the standalone deferred thumbnail implementation. This scan is not a complete network proof. Hosted `cloud/` and conditional billing branches remain in source, including hosted analytics; managed desktop forces billing off and excludes the cloud directory from its payload. These are not classified as removed. A fresh artifact, runtime/security checks, end-to-end demo, and commercial licensing review remain required.

Validation: dashboard 23 passed, targeted ESLint and production build passed; backend 1,478 passed, 32 skipped, one warning, excluding MCP stdio; focused desktop boundary/security/handover tests 44 passed, 2 skipped. PowerShell payload-script syntax passed. No fresh packaged installer or live provider test was performed in this pass.

## Desktop webhook boundary

Managed desktop now rejects completion-webhook URLs at submission and does not deliver webhooks from older resumed jobs. Standalone webhook behavior and safety validation are retained for the deferred integration. Focused webhook, MCP, retry and local-boundary tests: 52 passed. Backend suite: 1,480 passed, 32 skipped, one warning; the MCP stdio file was excluded. This narrows one outbound path; it does not complete the hosted-code removal or exhaustive network audit.

## Desktop authentication cleanup

The dashboard provider now reads only local runtime configuration, fixes billing and managed account flags off, and no longer processes hosted login redirects or calls hosted authentication endpoints. The API client no longer reads or transmits the legacy hosted bearer token; stored values are not deleted. The separate per-launch `X-Clippy-Token` mechanism in `DesktopRuntimeGate` and media token handling remain. The old billing UI components and conditional backend/cloud code still exist and require further removal; this change does not complete hosted cleanup. Dashboard tests (23), targeted ESLint, and production build passed. No installer was rebuilt or live session tested.

## Hosted startup retirement

Hosted billing can no longer be enabled by `BILLING_ENABLED` in desktop or standalone startup. Removed cloud startup imports, cloud lifespan initialization and managed provider-key resolution; local job recovery, Library startup and Gemini header/environment precedence remain tested. Backend suite: 1,481 passed, 32 skipped, one warning; MCP stdio excluded. Focused startup, Library and security checks also passed. The `cloud/` source and many unreachable billing branches and dashboard billing components still remain and must be removed; this is not complete hosted-code removal. No current installer acceptance was performed.

## Hosted quota implementation removal

Removed the retired cloud quota offer, metering, rate limiter and upsell-email implementations, and their cloud-only unit tests. Existing request/edit call contracts currently return the local queue and no reservation; they remain transitional helpers until their callers and other billing branches are removed. Local source-cut and recovery tests were retained. Backend suite: 1,466 passed, 32 skipped, one warning; MCP stdio excluded. Test count decreased because hosted quota-only tests were removed. Cloud source and other hosted branches still remain; installer validation is outstanding.

## Orphaned hosted callbacks

Removed the hosted account-erasure disk callback and the hosted upgrade/unwatermark callback, along with their callback-only tests. These callbacks had no remaining production callers after hosted startup was removed. Local media guards, Library and watermark behavior remain tested. Focused tests: 78 passed, 4 skipped. Backend suite: 1,457 passed, 32 skipped, one warning; MCP stdio excluded. Hosted cloud source and other billing branches remain; this is not a complete removal, and no installer was rebuilt.

## Hosted job callbacks

Removed unreachable hosted R2 archive/edit callbacks, Autopilot completion, managed completion emails and alerts, and hosted reservation settlement from the job lifecycle. Local Library archiving, job retry, standalone webhook handling and proxy accounting remain. Removed or adjusted tests specific to deleted hosted callbacks while retaining local retry and Library coverage. Focused tests: 63 passed. Backend suite: 1,453 passed, 32 skipped, one warning; MCP stdio excluded. The lower count includes removed hosted-only tests. Hosted cloud source and billing branches still remain, and no installer was rebuilt.

## Hosted proxy accounting removal

Removed cloud proxy-ledger calls from job resume and output handling, managed proxy cost alerts and the unused hosted source-URL helper. Local proxy byte diagnostics and configured proxy use remain. Focused proxy/retry/resume checks: 52 passed. Backend suite: 1,451 passed, 32 skipped, one warning; MCP stdio excluded. A prior run stopped on an obsolete hosted-budget assertion; it was updated to check local proxy preservation and the rerun passed. Cloud source, other backend billing branches, dashboard billing remnants, and installer validation remain outstanding.
