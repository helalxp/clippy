# Network and Library recovery handoff

Updated 2026-12-02. The owner paused further removal of the remaining `cloud/` directory and billing branches. Do not resume that work without a new direction.

## Dead-code and network sweep

Removed the unreachable old gallery and its card, which targeted a deleted hosted gallery endpoint, and the disconnected ChatGPT agent registry pointing to the inherited hosted MCP service. Their tracked files remain in Git history. The deferred standalone MCP source remains excluded from the managed desktop payload and still contains old hosted references; it is not a working integration and must be redesigned before use.

Tracked application and packaging source was scanned for hard-coded HTTP(S) destinations and common network APIs. The following are intentional or currently present:

- User-selected video URLs and `yt-dlp` access video providers; temporary-host links may be resolved through `tmpfiles.org` when that host is supplied. These are fetches, not automatic media uploads by that resolver.
- Gemini and an optionally configured OpenAI-compatible local/model endpoint support user-requested analysis. External Gemini use sends request content to its provider; ElevenLabs may be contacted for requested dubbing.
- Community Highlights uses Twitch and Google/YouTube for user-authorized sign-in, chat and stream capture. Test real provider authentication in a configured installer.
- First-run setup, updates, and build/runtime provisioning can contact GitHub and component vendors including Python, Node, Google and PyTorch. Build dependencies may contact package registries.
- The separately deferred Thumbnail Studio implementation contains an Upload-Post publishing endpoint; it is not registered or imported in managed desktop mode. Hosted cloud and billing source remains in the repository as requested, but hosted startup is disabled and `cloud/` is excluded from the managed payload.
- Desktop backend/renderer traffic uses loopback and the per-launch token. An explicit desktop boundary prevents hosted completion webhooks.

This was a source-level inventory, not an exhaustive dynamic packet capture or proof that every dependency is silent. URLs can be supplied at runtime, loaded through SDKs or dependencies, or generated dynamically. Do not describe the app as fully offline or claim the network audit complete without observing a newly built package through representative workflows.

## Library archive recovery

Protected job workspaces use `.library-archive-pending`. Library listing, detail and sync responses expose `archive_pending`; the Library shows a retry action for failed or pending archives and requested-source failures. A retry reports incomplete recovery if the marker persists or the requested source is still missing. Deleting a project with a pending marker is rejected by the backend, and the UI disables deletion during recovery. Existing unmarked failures from before the protection was introduced are not retroactively protected or automatically discoverable. Interrupted jobs without a completed output may not be recoverable through this action; no automatic discard or deletion of their data was added. Do not delete `library/`, protected workspaces, uploads, source files or user settings as cleanup.

## Evidence and next validation

- Focused archive, local Library and local boundary tests passed (64 tests), plus the added listing/detail pending-state test passed in the focused file run. Dashboard: 24 tests passed, targeted ESLint and production build passed.
- Backend suite passed 1,455 tests with 32 skipped and one warning, excluding MCP stdio. The listing/detail and real-Library restart/retry tests also passed in a focused run. Earlier test counts differ because hosted-only tests were removed.
- `desktop/test-runtime-contract.ps1` passed on Windows for runtime contract, invalid executables, timeout, rollback/recovery, scratch space and cross-process locking.
- A new payload/installer containing these changes has not been built or tested. Rebuild it, verify the produced artifact and checksum, then test installation, real generation, failed archive retry (including restart and retained-source failure), Library deletion guard, and Community Highlights login/chat. The owner may monitor a build and install it. Run packaged runtime/Pester checks against the new artifact rather than reusing evidence for an older payload. The MCP stdio test remains unverified.

A Windows installer build was started from commit `ccb7661` after these checks. Its result was not known when recorded. Live log: `D:\C Drive User Data\.codex\.chatgpt-projects\g-p-6adfbbd979248191a105d59cf9dbce23\omniclips-windows-build.log`; result marker: `omniclips-windows-build-result.txt` in the same directory. Expected installer output: `D:\openshorts\desktop\src-tauri\target\release\bundle\nsis`. Verify success, timestamp, and the packaged tests before claiming acceptance.

## Release candidate PR

Candidate version `0.3.6-rc.1` is synchronized across the six application version files on branch `cleanup/omniclips-0.3.6-rc1`. This is a review candidate, not a published release. The preceding installer build used version `0.3.5` and does not validate this candidate. Rebuild and validate the exact candidate before tagging or publishing. The owner paused further cloud/billing removal; existing source and known limitations remain documented above.
