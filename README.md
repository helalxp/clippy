# Omniclips desktop prototype

Omniclips is the provisional name of a Windows desktop app for turning long videos into editable short clips. The final product name is undecided.

## Build and run

See [desktop/README.md](desktop/README.md) for Windows prerequisites, the local installer build and runtime setup. From the repository root, `./desktop/build.ps1` produces an NSIS installer under `desktop/src-tauri/target/release/bundle/nsis`. A successful build alone does not establish that the installer or demo has passed acceptance testing.

The managed desktop uses a local backend and renderer. Internet access is required for first-run runtime downloads and any online providers used by a selected feature, including Community Highlights. Provider configuration for local builds is described in the desktop guide. User projects, media, settings and model data are stored separately from the replaceable application payload.

## Repository

- `app.py` and related Python modules: local backend and video processing.
- `dashboard/`: desktop interface.
- `desktop/`: Windows shell, installer and runtime setup.
- `render-service/` and `remotion/`: video rendering.
- `community_highlights/`: streaming and chat integrations.
- `tests/` and `docs/cleanup/`: regression tests, cleanup status and continuation handoff.

Some inherited hosted code remains under review and is not a supported desktop workflow. The active cleanup state and known limitations are documented in [the handoff](docs/cleanup/CLAUDE_CODE_HANDOFF.md) and [local-only sweep](docs/cleanup/LOCAL_ONLY_SWEEP_20261202.md).

## License and attribution

See [LICENSE](LICENSE) and [NOTICE](NOTICE) for upstream attribution and applicable notices. Licensing and third-party provenance review remain open before commercial distribution.
