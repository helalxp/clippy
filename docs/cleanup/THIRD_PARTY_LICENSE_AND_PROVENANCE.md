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

Owner decision required:
1. Obtain the appropriate Ultralytics commercial licence; or
2. Replace the detector and model with a commercially compatible alternative while preserving required person-detection behavior; or
3. Make an explicit project-wide AGPL decision after legal review.

Do not describe the current MIT root license as sufficient clearance for the YOLO component.

### Remotion

Verified:
- remotion/package.json pins Remotion packages to 4.0.447.
- The upstream LICENSE.md at v4.0.447 grants free use to individuals, non-profits and for-profit organizations with up to three employees.
- Other for-profit organizations require a Company License.
- The free licence permits commercial video/image creation and modification for the user's own use case, but disallows copying or modifying Remotion code for the purpose of selling, renting, licensing, relicensing or sublicensing a derivative of Remotion.

Owner decision required:
- Confirm the legal entity and employee-count category for the entity that owns and distributes Clippy.
- If embedding Remotion into a commercial desktop product raises an interpretation question, obtain written confirmation from Remotion before release.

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
- [ ] Owner selects the Ultralytics licensing/replacement route.
- [ ] Owner confirms Remotion eligibility or obtains a Company License/written clarification.
- [ ] Artifact-level SBOM, native component and notice evidence completed before commercial release.

**Status:** Phase 1 remains partially complete. No claim of commercial licence clearance is made.
