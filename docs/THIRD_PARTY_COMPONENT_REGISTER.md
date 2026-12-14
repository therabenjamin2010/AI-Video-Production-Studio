# Third-party component and model register

Last engineering inventory: 2026-12-14

This is a source-derived inventory, not a legal opinion or a complete software bill of materials (SBOM). It records exact identifiers visible in the current repository and deliberately leaves unknown versions, hashes and rights unresolved. No model weights were downloaded for this inventory.

## Video generation

| Component | Exact repository reference currently used | Version / revision evidence | License evidence | Commercial release status |
|---|---|---|---|---|
| Wan 2.1 T2V 1.3B | [Wan-AI/Wan2.1-T2V-1.3B](https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B), upstream [Wan-Video/Wan2.1](https://github.com/Wan-Video/Wan2.1) | Notebook uses the Comfy-Org repackaged FP16 diffusion checkpoint, FP8 UMT5 encoder and Wan VAE. The exact Hugging Face commit/hash is not pinned in the notebook. | The upstream Wan model card/repository are identified in project docs as Apache-2.0. The separate Comfy-Org repackaged files and their exact revision still need their own provenance/notice verification. | **Review required**: pin exact files/revision and verify all component notices before bundling or redistributing. |
| Comfy-Org Wan repackaging | [Comfy-Org/Wan_2.1_ComfyUI_repackaged](https://huggingface.co/Comfy-Org/Wan_2.1_ComfyUI_repackaged) | Notebook constructs `resolve/main` URLs for `wan2.1_t2v_1.3B_fp16.safetensors`, `umt5_xxl_fp8_e4m3fn_scaled.safetensors`, and `wan_2.1_vae.safetensors`; mutable `main` is not a reproducible pin. | Exact per-file/model-card rights and notices not yet captured in repository. | **Review required**. |
| ComfyUI | [comfyanonymous/ComfyUI](https://github.com/comfyanonymous/ComfyUI) | Shot-002 notebook pins source commit `35415aed11de69d5aee991790e29648e3dabfacd`; other runtime installs may use a different revision. | Must preserve the exact pinned revision's license and notices and audit any custom nodes separately. | **Review required**; pin one release profile for distribution. |

## Audio generation

| Component | Exact repository / model | Version evidence | License evidence | Commercial release status |
|---|---|---|---|---|
| MOSS-SoundEffect v2 | [OpenMOSS/MOSS-TTS](https://github.com/OpenMOSS/MOSS-TTS), checkpoint `OpenMOSS-Team/MOSS-SoundEffect-v2.0` | Setup script pins torch/torchaudio `2.9.0+cu128`; inference notebook uses the checkpoint above. Upstream source clone currently uses shallow `main`, not a fixed commit. | Inference notebook labels the checkpoint Apache-2.0. Preserve and verify the exact model card and upstream source license at a pinned revision. | **Review required**; inference is not yet verified and model/source provenance is not frozen. |
| ACE-Step 1.5 | [ACE-Music/ACE-Step-1.5](https://github.com/ACE-Music/ACE-Step-1.5) | Installer clones mutable default branch and runs `uv sync`; no lockfile is committed at the Studio root. | Exact code, model and checkpoint license/usage terms are not yet captured in this repository. | **Blocked** until exact deployed revision, weights and transitive dependencies are inventoried. |
| Procedural sound design | Studio code in `audio/sound_design.py` and `scripts/generate_sound_assets.sh` | Project source; no third-party sound library identified in the inspected generator path. | Treat code under the eventual Studio license; retain generated asset provenance. | Review project license and output quality. |

## Speech synthesis

| Component | Exact package / model | Version evidence | License evidence | Commercial release status |
|---|---|---|---|---|
| Piper runtime | Python package `piper-tts` | Installer currently installs latest compatible package; no exact version pin in `scripts/setup_piper.sh`. | Project documentation records GPL-3.0-or-later. | **Legal architecture review required** before bundling/distribution; hosted use and redistribution have different considerations. |
| Piper voice `en_US-kristin-medium` | [rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices), pinned revision `b145f2ac26522d6a2ccde0164b7b0e48b1e3199c` | Download script pins revision and checks MD5 `5fed42d2296baca042e2bf74785db725`; exact model-card bytes are also SHA-256 recorded at download. | Script marks public domain only when exact card contains the expected public-domain/trained-from-scratch wording and model MD5 matches. | **Conditionally documented**, but preserve the downloaded card and hashes with each distributed voice file. |
| Piper voice `en_US-lessac-medium` | Used by the Kaggle smoke notebook | The smoke notebook selects this ID; it does not pin an immutable voice revision in the notebook. | Smoke report explicitly says `review_required`. Do not infer rights from the Kristin voice. | **Blocked pending exact model-card review**. |

## Shared runtime and packaging dependencies

| Component | Repository evidence | Known issue / next action |
|---|---|---|
| PyTorch / TorchAudio | MOSS setup pins `2.9.0+cu128`; Wan notebook expects a separate Kaggle preinstalled stack. | Runtime versions differ by workflow. Record exact Python, CUDA, torch and torchaudio versions for each supported deployment profile. |
| Python packages | Root manifests currently contain only `jsonschema>=4.22,<5` and `Pillow>=10.0.0`; MOSS and Wan install many additional pinned/unpinned packages inside notebooks/scripts. | No complete root dependency lock or transitive SBOM exists. Generate one per runtime profile, with hashes and license expressions. |
| FFmpeg / FFprobe | Used by media assembly/export workflows. | Exact binary build, configuration and linked codec libraries are not frozen in the repository. Capture `ffmpeg -version`, build configuration and distribution notices. |
| ACE-Step dependencies | `uv sync` against mutable upstream checkout. | Capture lockfile and package license report from the exact checkout before deployment. |
| ComfyUI custom nodes, LoRAs, checkpoints, fonts and user assets | Runtime-dependent; no complete frozen bundle is committed. | Inventory each item separately by source URL, revision/hash, license, attribution and restrictions. Never assume the base model's license covers add-ons. |

## Missing evidence / release gates

- [ ] Choose the Studio's own license; do not infer one from upstream dependencies.
- [ ] Pin all mutable Git branches and model URLs to immutable commits/revisions.
- [ ] Capture exact model cards, license files, notices and SHA-256 hashes for every weight/config/voice file.
- [ ] Produce separate SBOMs for the CPU validation, Wan GPU, MOSS GPU, ACE-Step and production deployment profiles.
- [ ] Resolve all direct and transitive package licenses, including bundled binaries and codecs.
- [ ] Review GPL/LGPL implications for the actual distribution/deployment architecture with qualified counsel.
- [ ] Add a release gate that rejects unknown or unreviewed components in a distributable bundle.
- [ ] Re-run the audit whenever model revisions, custom nodes, packages or runtime images change.

## What this inventory does not claim

It does not establish that the full repository is open-source, that every listed model can be commercially redistributed, that model weights are cleared for paid use, or that generated media is automatically free of third-party rights. It is a prioritized evidence register to make those decisions auditable.
