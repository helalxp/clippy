# Omniclips cleanup: continuation handoff

Updated 2026-12-02. Read this alongside `CLIPPY_CLEANUP_MASTER.md`; this file is the current operational handoff if older audit entries conflict with it.

**Latest owner direction:** Pause further cloud-directory and billing-branch removal. Continue dead-code/network review, Library archive recovery, and Windows validation; see `NETWORK_RECOVERY_HANDOFF.md`.

## Working state and instructions

- Work in the local repository `D:\openshorts` on `cleanup/fresh-start-mainline`. The owner explicitly changed the earlier GitHub-first instruction to local work. Do not push or modify the online repository without a new instruction.
- Cleanup source, tests and documentation were committed locally as `e39b431`. Run `git status --short` before editing; preserve any subsequent changes and untracked user data. Do not reset, clean, reclone, or overwrite them.
- `library/` is untracked and contains generated project data. Treat it as potentially valuable user data; do not delete it as repository clutter. Similarly preserve user settings, models, outputs, uploads, credentials, installer/updater identities, and existing data paths.
- Omniclips is the provisional product name. Remove unintended visible OpenShorts branding, but preserve legally required upstream attribution and compatibility identifiers until an explicit, tested migration exists.
- The product is a Windows-first local desktop prototype. Do not restore inherited hosted SaaS, website, silent uploads, product analytics, or cloud-only infrastructure. Preserve necessary external providers for explicitly requested local workflows.
- Use small, evidence-backed changes and test affected behavior. The owner wants dead/redundant code swept during each work session, but don't delete mixed-use code without tracing its callers. Deferred features should be isolated and documented for later review.
- Do not continuously watch CI or Windows workflows; if a remote run is initiated, provide its link to the owner. Distinguish local source tests from a fresh packaged-app test. Do not claim investor readiness until the relevant end-to-end checks pass.

## What has been done

The working tree removes the inherited marketing site, SEO/tooling, major hosted SaaS/UGC routes and S3 upload helpers, Docker infrastructure, legacy CLI/registry metadata, local telemetry initialization, and several unused hosted UI components. Local Library replaces hosted history. Deferred UI is marked under investigation; future agent integration is described in `FUTURE_AGENT_INTEGRATION.md`. The local core, legal notices, existing storage identifiers, and tracked history remain protected. These are working-tree changes, not necessarily committed or packaged.

The latest sweep also removed the old Star banner, routed directly to the local Library, deleted unused hosted History/Autopilot components and an obsolete restore call, and corrected more visible branding. Desktop bootstrap and runtime scripts now supply local-mode settings for validation after MCP modules were excluded from the payload.

Local jobs now create a `.library-archive-pending` marker before rendering. Temporary cleanup protects marked workspaces and associated source/uploads until the Library archive succeeds, including when a requested source copy fails. Library synchronization can retry; the marker is not copied into archived workspaces. This protects jobs created after the fix, not historical jobs that already failed without a marker. Protected failed or interrupted jobs can accumulate until a recovery/discard workflow exists.

## Remaining work, in priority order

1. **Review and preserve this large diff.** Inspect `git diff`, untracked source files, and current user data. Check changes against the original audit and identify independent milestones; do not blindly stage `library/`. The current diff covers many surfaces and has not had a complete independent acceptance review.
2. **Build and validate the current Windows package.** The existing payload predates later changes, including UGC removal and runtime-validation fixes. Follow `desktop/README.md` and inspect scripts before running them: `desktop/prepare-payload.ps1` runs npm install/prune and fetches a pinned dependency, and replaces its staging directory. Build a fresh payload and installer, verify checksum/content and licenses, then test first install, launch, backend local mode, update/repair/rollback and CPU operation using isolated test data. Exercise `desktop/smoke-test-runtime.ps1` with matching payload and CPU runtime archives; inspect `desktop/tests/PayloadContract.Tests.ps1` with the appropriate Pester version. Validate GPU where supported. Record artifact identity and actual results; prior payload tests do not prove the new installer.
3. **Verify the investor demo end to end.** On the newly built desktop app, import a representative source, generate clips, edit/subtitle/reframe, render/export, restart, and check saved Library content and settings. Verify Arabic/RTL and Community Highlights if within the demo scope. The Library supports preview/download/caption work, but reopening a saved project in the full clip editor was not verified and may be a pre-existing gap; investigate and resolve or explicitly document the demo limitation.
4. **Finish archive-failure recovery.** Design and test a user-visible retry or deliberate discard flow for marked workspaces, including failures/interruption, restart, retained source, and disk accounting. Investigate older failed unmarked jobs cautiously before any cleanup; never auto-delete potentially unique clips. Confirm the UI clearly reports archive/source-retention failures.
5. **Finish local-only and dead-code audit.** Trace remaining hosted billing/auth, social publishing, cloud modules, environment configuration, analytics and Docker references before removing anything. Separate live local dependencies from deferred or historical code. Verify no hidden outbound upload/telemetry paths in the shipped payload; external services intentionally used by the local prototype should be explicit. Classify deferred material for later review.
6. **Finish identity and documentation.** Sweep user-visible strings and packaged assets for unintended old branding and hosted claims. Keep license/NOTICE attribution and compatibility-sensitive paths/keys intact. Update setup, architecture, demo limitations and handoff after each meaningful milestone.
7. **Security, dependency and legal gates.** Investigate the prior renderer production audit (19 advisories, 2 critical as reported at the time; applicability unverified), remediate safely and rerun the relevant audit. Review loopback/token/path boundaries and provider-key storage; design a lossless credential migration rather than deleting existing keys. Complete license/provenance, runtime SBOM, model/font and native dependency review; the Ultralytics/YOLO and Remotion questions in the master plan remain open before commercial distribution. Review external hosted-service retirement separately from deleting repository files.
8. **Final verification and handover.** Re-run targeted tests for each change, then appropriate full local and Windows packaged checks at integration gates. Address or document failures, unsupported features and known limitations. Review actual Git status, exclude user data, record evidence and establish an owner-approved release/commit path. Do not represent unrun or previously built artifact checks as current.

## Most recent evidence

- Backend: `python -m pytest -x -q --ignore=tests/test_mcp_stdio.py -p no:cacheprovider` yielded **1,525 passed, 32 skipped**, one warning on 2026-12-02. The MCP stdio file was excluded after an earlier local run did not finish; it is not a passing test. The interpreter used was `D:\openshorts-backup-20261202\.venv-installer-tests\Scripts\python.exe`; use an equivalent verified environment if unavailable.
- Dashboard: `npm test` yielded **21 passed** and `npm run build` succeeded. The build warned about large chunks and old Browserslist data; those warnings are not fixes or release acceptance.
- Focused Rust bootstrap tests and PowerShell syntax/environment checks passed for the startup change. This was not a complete Pester run or a current installer acceptance test.
- `git diff --check` passed, aside from Git line-ending warnings. Tests can create `library/` data; do not remove it blindly.

Update this handoff and the master plan after future work with changed scope, exact validation, unresolved issues, and any artifact identity. Preserve earlier audit documents as historical evidence, not as a substitute for current status.

## Build handoff (2026-12-02)

The owner requested a local rebuild and will monitor and test the installer. The restarted build started from commit `d14ae37` (the same application source as `e39b431`); its result was not yet known when this note was written. Log: `D:\C Drive User Data\.codex\.chatgpt-projects\g-p-6adfbbd979248191a105d59cf9dbce23\omniclips-windows-build.log`. Result marker: same directory, `omniclips-windows-build-result.txt`. Expected installer directory on success: `D:\openshorts\desktop\src-tauri\target\release\bundle\nsis`. Verify the actual result and installer timestamp; do not treat the build or demo as passed until evidence exists.

The first installer build failed because a prior bgutil temporary checkout contained a locked file. Commit `5b750bd` uses a unique checkout per build and makes post-staging temporary cleanup best-effort; PowerShell syntax was validated. A new build was started from that commit. Check the result marker and current log before declaring success; the prior failed log is preserved as `omniclips-windows-build-failed-20261202.log` beside the current log.

A subsequent build reached packaging but failed to resolve Windows PowerShell's `Get-FileHash`. The local launcher now removes inherited `PSModulePath` before launching Windows PowerShell, matching the existing smoke-test isolation. A child-process probe resolved the command from `Microsoft.PowerShell.Utility` successfully. Build restarted from `a51ac68`; confirm its result before claiming success. Failed log: `omniclips-windows-build-failed-hash-20261202.log` beside the current build log.

## Owner prototype test and Community Highlights (2026-12-02)

The owner reported that the local installer installed and launched and clip generation worked. This is a successful core smoke test, not full end-to-end acceptance; Community Highlights chat authentication and tab state were reported broken.

The inspected local application payload had empty Twitch and Google OAuth configuration because the three build environment variables were absent. GitHub release and validation workflows supply `CLIPPY_TWITCH_CLIENT_ID`, `CLIPPY_GOOGLE_OAUTH_CLIENT_ID`, and `CLIPPY_GOOGLE_OAUTH_CLIENT_SECRET` from Actions variables. Their presence was confirmed via authenticated GitHub CLI without displaying values. A local build can load them into its process environment; never print or commit values. Actual provider authentication and chat still require testing in a configured installer.

Community Highlights was unmounted on tab navigation, losing monitor state. The screen is now retained after first visit and hidden on other tabs; generated-result navigation waits until the screen is visible. The dashboard regression suite and build passed; the installed app must be rebuilt and the owner should verify tab switching and real chat. Package/lockfile names were changed to Omniclips to remove legacy build-log names; preserve legal attribution and compatibility paths.

## Local-only sweep (2026-12-02)

See `LOCAL_ONLY_SWEEP_20261202.md` for the current inventory, confirmed orphan removals, remaining hosted/publishing dependencies, and validation. The sweep is in progress; a new installer must be built after these changes.

## Desktop sweep continuation

The latest local desktop publishing and thumbnail isolation, retained hosted/cloud source, network inventory, and fresh test results are in `LOCAL_ONLY_SWEEP_20261202.md`. Rebuild and validate the installer after these changes; do not claim hosted source removal or an exhaustive network audit.

Hosted startup is now disabled in both backend modes and its startup imports/tasks and managed key resolution were removed. The cloud directory and many unreachable backend and dashboard billing branches remain; see the latest sweep inventory for tests and outstanding work. Do not claim the hosted code cleanup is complete.

## Network and recovery update

See `NETWORK_RECOVERY_HANDOFF.md` for the current static network inventory, Library retry/delete safeguards, validation and limitations. An integrated test recovered a protected clip after simulated restart into a real temporary Library; protected deletion was rejected first. Rebuild and test a new installer before accepting the runtime.
