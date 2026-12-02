# Third-Party License and Provenance Inventory

**Verified against:** GitHub main, commit 86e674e969d24f78be8a0e72ab40ecca703e471d  
**Application version:** 0.3.5  
**Status:** Preliminary source-level inventory. This is not legal advice, a complete SBOM or commercial distribution clearance.

## 1. Project license boundaries

- Root LICENSE is MIT and still carries the OpenShorts 2024 copyright notice.
- Root NOTICE states that the cloud/ directory is excluded from the root MIT grant.
- cloud/LICENSE is a separate OpenShorts Commercial License. It restricts redistribution and hosted/paid derivative use without a separate written agreement.
- Do not assume that the cloud/ source is covered by the root MIT license.
- Preserve required upstream notices while the source remains in the repository. Updating Clippy branding and copyright notices belongs to the product-identity phase and must not erase upstream attribution.

The owner has decided to retire the inherited hosted implementation from Clippy. Any future Clippy cloud service must be independently designed and implemented without copying, modifying or deriving from cloud/.

## 2. Critical licensing decisions

### Ultralytics / YOLO

Verified:
- requirements.txt pins ultralytics==8.4.46.
- main.py imports YOLO and initializes the model using YOLO_MODEL_PATH when set, otherwise yolov8n.pt.
- The exact Ultralytics v8.4.46 LICENSE file is AGPL-3.0.

This is a critical commercial-distribution gate. A package-level dependency review is not enough; the actual code integration, model weights, distribution and deployment arrangement must be assessed.

**Owner direction: DEFER THIS DECISION.** The owner has asked to leave YOLO in place for now and revisit the licensing decision later. This is not approval to replace the detector, purchase an Enterprise licence, or accept AGPL obligations.

Keep the AGPL-3.0 finding visible as an unresolved commercial-distribution risk. Do not remove or change `ultralytics==8.4.46` as part of Phase 1. Before commercial distribution, revisit the integration, model-weight provenance, distribution/deployment arrangement and legal scope. The root MIT license does not clear this component.

### Remotion

Verified:
- remotion/package.json pins Remotion packages to 4.0.447.
- The upstream LICENSE.md at v4.0.447 grants free use to individuals, non-profits and for-profit organizations with up to three employees.
- Other for-profit organizations require a Company License.
- The free licence permits commercial video/image creation and modification for the user's own use case, but disallows copying or modifying Remotion code for the purpose of selling, renting, licensing, relicensing or sublicensing a derivative of Remotion.

**Owner direction: PROVISIONALLY RETAIN FOR LOCAL RENDERING.** The owner reports an organization size of up to three people and intends local/customer-local rendering.

The pinned version is Remotion 4.0.447. The exact v4 license text describes free eligibility for individuals, non-profits and for-profit organizations with up to three employees. This is promising but is not, by itself, a complete distribution clearance for Clippy.

Before release, confirm which legal person/entity owns and distributes Clippy, that it meets the exact v4 eligibility definition, and obtain written confirmation from Remotion that bundling the renderer inside a commercial Windows desktop editor and customer-local renders are permitted under the v4.0.447 terms. Keep the renderer local; do not introduce hosted rendering as part of this decision. Do not apply current v5 pricing or terms retroactively without checking the v4 agreement. If the product upgrades Remotion, repeat the review against the new pinned version.

### FFmpeg

Verified from desktop/runtime-contract.json:
- Version: 9.1.
- Distribution: Gyan FFmpeg essentials build.
- Archive name: ffmpeg-9.1-essentials_build.zip.
- Expected archive SHA-256: b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd.
- Primary download URL is the Gyan release URL; fallback is the versioned Gyan GitHub release URL.

The pinned expected archive hash provides an integrity check, but the release still needs a recorded source/build configuration, linked-library inventory, applicable GPL/LGPL terms and required corresponding-source/notice material. Do not infer the complete FFmpeg licence obligations from the version string alone.

## 3. Runtime and direct dependency provenance

Current desktop/runtime-contract.json records:
- Python 3.12.10.
- Node.js 22.23.3.
- FFmpeg 9.1 and the archive hash above.
- Chrome Headless Shell 144.0.7559.20.
- Browser archive SHA-256: 1257eb62934ceb95aeef2a32b2f032fbba92447e96cbda54fc6cd9e8bd81b673.
- Browser executable SHA-256: 46f0c31fa1c6d54947977e9508bb42abb94693afb175360857d0a8fd4d4ad8f6.

Current requirements.txt includes, among others:
- torch 2.11.0 and torchvision 0.26.0;
- ultralytics 8.4.46;
- mediapipe 0.10.14;
- faster-whisper 1.2.1 and av 18.1.0;
- transnetv2-pytorch 1.0.5;
- google-genai 1.75.0;
- bgutil-ytdlp-pot-provider 1.3.2;
- yt-dlp, scenedetect, FastAPI, Streamlink, Pillow and supporting packages.

This list is not a complete transitive inventory. Exact resolved wheels, native libraries, package metadata, model weights and third-party components must be captured from the actual release payloads.

## 4. Fonts and visual assets

Fonts and bundled assets require individual licence and attribution checks. The source repository must retain the applicable licence text and copyright notice for every redistributed font or asset. Do not delete an asset merely because its notice is not adjacent to the font file; locate and preserve the correct upstream notice first.

## 5. SBOM and release evidence still required

Before commercial release, produce:
1. Machine-readable SBOMs for Python CPU runtime, Python CUDA runtime, frontend, Remotion renderer, Rust/Tauri, browser and FFmpeg.
2. A human-readable third-party notices bundle shipped with the installed application.
3. Exact model repository/revision/hash/licence records for every downloadable or bundled model.
4. Native DLL and CUDA/cuDNN component inventory with redistribution terms.
5. Exact FFmpeg source/build configuration, linked-library configuration and corresponding-source/notice plan.
6. Release traceability connecting SBOMs, notices and provenance to the Clippy commit, version, runtime contract and published installer/runtime hashes.

The large CPU/CUDA runtime assets were not downloaded or unpacked during this source-only review. Do not claim artifact-level inspection or complete SBOM coverage.

## 6. Phase 1 exit gates

- [x] Current root, cloud and runtime licence boundaries inspected.
- [x] Current direct dependency versions and runtime contract recorded.
- [x] Ultralytics AGPL issue identified from the exact pinned source tag.
- [x] Remotion v4.0.447 eligibility terms identified from the exact pinned source tag.
- [x] Owner defers the Ultralytics licensing/replacement decision. The AGPL risk remains open and must be revisited before commercial distribution; no dependency change is authorized.
- [ ] Confirm Remotion v4.0.447 free-license eligibility for the actual distributing legal entity and obtain written clarification covering bundled desktop redistribution and customer-local rendering.
- [ ] Artifact-level SBOM, native component and notice evidence completed before commercial release.

**Status:** Phase 1 remains partially complete. YOLO is intentionally deferred, not cleared. Remotion is provisionally retained for local rendering pending written confirmation and entity eligibility verification. No claim of complete commercial licence clearance is made.


## 7. Additional licensing findings from the fresh-main audit

### Gyan FFmpeg 9.1 Essentials

The current runtime contract pins the Gyan `ffmpeg-9.1-essentials_build.zip` archive and its SHA-256. Gyan's official build page states that its Windows builds are static and licensed as GPLv3. The pinned archive is the Essentials variant, so treat the bundled FFmpeg executable as GPLv3 unless the exact archived build metadata proves otherwise. Do not describe this as LGPL-only.

Implications to assess before redistribution:
- Include the applicable GPLv3 licence and notices.
- Preserve the exact source/build provenance and provide the corresponding source/build material required for the distributed executable.
- Review installer/EULA terms for restrictions that could conflict with GPLv3 rights.
- Keep FFmpeg as a separate executable/process; do not assume that this alone resolves every distribution question.
- Confirm the exact `-buildconf` output and linked-library inventory from the pinned archive. Gyan's page is strong evidence of the build family/licence, but an artifact-level record is still required.

### bgutil-ytdlp-pot-provider 1.3.2

The base `requirements.txt` pins `bgutil-ytdlp-pot-provider==1.3.2`. PyPI identifies that exact release as GPLv3 and provides provenance metadata for its release artifacts. It is part of the packaged YouTube download/PO-token path, so it is not merely a development dependency.

Before commercial distribution:
- Record the exact installed wheel/source hash and package metadata in the SBOM.
- Determine whether the way the plugin is installed, loaded by yt-dlp and packaged alongside Clippy creates any combined-work or distribution obligations.
- Preserve the GPLv3 text and corresponding source for the exact version.
- Decide whether to retain, isolate, replace or separately distribute this component after legal review.

Do not assume that a separate process or Python plugin automatically makes all licensing questions disappear. Equally, do not assume without analysis that GPLv3 automatically relicenses the whole Clippy application.

### Other direct-package evidence

- `transnetv2-pytorch==1.0.5` identifies MIT as its package licence on PyPI. Verify the packaged model weights and any original TransNetV2 assets separately.
- This source-level pass still does not establish a complete licence picture for the resolved Python CPU/CUDA wheels, npm packages, Rust crates, native DLLs, CUDA/cuDNN, browser, model weights or every font family.

### Root project licence and commercial product model

The root project is currently MIT outside `cloud/`, with OpenShorts attribution in LICENSE/NOTICE. MIT permits commercial use and redistribution; it does not grant Clippy exclusive rights over inherited MIT-covered code. If the intended Clippy distribution is proprietary/closed-source, do not simply replace the root licence or remove upstream notices. First establish copyright/provenance for every inherited contribution and decide which code can be relicensed, must remain MIT, or must be independently rewritten/replaced. The separately licensed `cloud/` source must not be shipped or derived from.

## 8. Evidence links for newly confirmed package terms

- [Gyan FFmpeg Windows builds](https://www.gyan.dev/ffmpeg/builds/) (states builds are static and GPLv3).
- [FFmpeg 9.1 release](https://ffmpeg.org/download.html).
- [bgutil-ytdlp-pot-provider 1.3.2 on PyPI](https://pypi.org/project/bgutil-ytdlp-pot-provider/1.3.2/) (GPLv3 and release provenance).
- [TransNetV2 PyPI package](https://pypi.org/project/transnetv2-pytorch/) (MIT package licence; model provenance remains separate).
