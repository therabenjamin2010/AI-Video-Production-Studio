# Commercialization and license readiness audit

Last reviewed: 2026-12-14

This is an engineering checklist, not legal advice. A green test suite does not establish that the Studio, its dependencies, model weights, voice files, custom nodes, generated assets or deployment stack may be redistributed or used commercially.

## Repository-level finding

- The repository currently has no root `LICENSE`, `COPYING` or `NOTICE` file in its tracked file tree.
- No project-wide open-source license has therefore been declared in the repository. Do not assume that the source code is MIT, Apache-2.0 or otherwise licensed for redistribution.
- Before publishing a commercial release, the owner must choose and add a license for the Studio's own code, and decide whether the repository is intended to be open source, source-available or privately licensed. This decision cannot be inferred from the use of open-source components.

## Detailed component register

The source-derived model/runtime inventory is maintained in [Third-Party Component Register](THIRD_PARTY_COMPONENT_REGISTER.md). It records the exact identifiers and revisions visible in the current scripts/notebooks, separates model-code licensing from checkpoint/voice-file rights, and lists missing hashes, lockfiles and notices. It is not a complete SBOM and does not grant commercial clearance.

Notable source findings as of this review:
- The Wan notebook downloads three files from mutable `resolve/main` URLs in the Comfy-Org repackaging. The upstream Wan project is documented as Apache-2.0, but the exact repackaged file revisions and notices still need to be pinned and preserved.
- MOSS setup clones upstream `main`; the inference notebook identifies checkpoint `OpenMOSS-Team/MOSS-SoundEffect-v2.0` as Apache-2.0, but neither the upstream source commit nor model revision is frozen.
- ACE-Step setup clones the mutable default branch and runs `uv sync`; exact source revision, model/checkpoint terms and dependency lock are not committed.
- Piper's installer does not pin the runtime package version. The Kristin voice downloader has a pinned revision, digest and conditional public-domain check; the separate Lessac smoke-test voice remains explicitly `review_required`.
- The root requirements files cover only validation/technical-repair dependencies. They are not a complete lockfile for the production runtime profiles.

## Component evidence and release gates

| Component | Current evidence | Release gate |
|---|---|---|
| Wan 2.1 video | Real inference has run, but previous samples were not visually acceptable; revised 20-step candidate is pending recovery/submission. | Verify exact checkpoint/model-card license, required notices, use restrictions and commercial permission for the exact weights. Inspect final media before acceptance. |
| Piper TTS runtime | Real WAV synthesis has been verified in an earlier integration artifact. Runtime is GPL-3.0-or-later. | Review GPL obligations for the chosen distribution/deployment architecture; include required license text and notices. |
| Piper voice model | One integration artifact reported the selected voice model card as public domain. | Preserve the exact model card and verify that it applies to the precise downloaded voice file/version. Do not generalize this to every Piper voice. |
| MOSS sound effects | Inference is blocked by measured disk headroom and a Tesla T4 bfloat16 compatibility issue. | No release claim until a supported GPU path, successful inference, exact checkpoint license and output QC are verified. |
| ACE-Step music | API startup/health route was tested; model weights were not initialized and no generated music is verified. | Verify the exact model/checkpoint and service license before enabling or distributing it. |
| Procedural audio | Project-original deterministic synthesis code creates WAV drafts. | Confirm project source-code licensing and review generated assets for quality; do not label procedural output as model-generated AI audio. |
| FFmpeg | Used for assembly/transcoding in smoke tests. | Record the exact FFmpeg build and enabled codec configuration; review LGPL/GPL obligations and notices for the distributed build. |
| ComfyUI and custom nodes | Workflow/dependency integration exists; no single production bundle has been frozen. | Pin exact versions and audit every custom node, Python package, model, LoRA and workflow before a release. |
| Front-end/browser dependencies | Repository includes a browser dashboard and JavaScript. | Inventory and pin exact packages; include third-party notices and check transitive licenses. |

## Product capability claims that must remain precise

- **Character voice matching:** the current casting stage ranks voice-catalog metadata (language, accent and descriptive voice traits) and assigns distinct IDs. It is not acoustic-embedding matching, does not prove voices sound distinct, and requires human audition/approval. Keep that limitation visible in the UI and documentation.
- **Visual style:** style presets and strength are added to prompts and shot metadata. The setting does not guarantee a model will render the chosen style; a compatible backend and visual review are required.
- **Sound effects/music:** procedural audio is a deterministic fallback. It is not equivalent to MOSS/ACE-Step model inference.
- **Video generation:** a successful workflow or valid MP4 is not enough. Require successful inference evidence, decodable media, representative-frame review and acceptable motion/subject quality.
- **Production readiness:** the offline demo is a planning/orchestration simulation, not a real AI video generator.

## Minimum release checklist

1. Choose and add a root license for the Studio's own code; add a third-party notices directory.
2. Generate a pinned dependency inventory (direct and transitive) with package name, version, license expression, source URL and review status.
3. Maintain a separate model/assets manifest with exact repository, revision/hash, model-card URL, license, commercial-use restrictions and attribution requirements.
4. Treat custom nodes, LoRAs, fonts, stock assets, sound libraries and user-supplied reference material as separate rights checks.
5. Keep model weights out of the source repository unless redistribution is explicitly permitted.
6. Add a release gate that fails on unknown/unreviewed licenses for components included in a distributable bundle.
7. Review GPL/LGPL distribution obligations with qualified counsel for the intended packaging and hosted-service model.
8. Publish a truthful feature matrix distinguishing implemented, tested, runtime-verified and visually accepted capabilities.

## Current decision

The project can continue as a development framework and controlled prototype. It is **not yet cleared for commercial redistribution or a public paid launch**. The immediate blockers are the missing project license, incomplete dependency/model inventory, unverified model rights for exact weight revisions, and incomplete visual acceptance of the video-generation path.
