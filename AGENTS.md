# Clippy agent instructions

The canonical project, architecture, branch, development, and safety guide is **[CLIPPY_MASTER.md](./CLIPPY_MASTER.md)**.

## Required startup
1. Read `CLIPPY_MASTER.md` before engineering work.
2. Inspect the actual checked-out branch, Git status, recent commits, and relevant source/tests.
3. Treat source code, tests, configuration, and Git history as the truth. The master guide is orientation and must be corrected when it becomes stale.
4. Preserve existing functionality and user data. Never reset, clean, force-push, overwrite local changes, or delete documentation without explicit approval.
5. Run relevant tests/builds and report exact results. Never claim an unrun test passed.

## Local development

The Windows desktop installer is the supported distribution. Use an isolated worktree
for changes; preserve user data and do not push or start hosted services without approval.
Use the current desktop guide for development and release verification.

Keep this file short. Put durable project-wide guidance in `CLIPPY_MASTER.md`, not in competing agent instruction files.
