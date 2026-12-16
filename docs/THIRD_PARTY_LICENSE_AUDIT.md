# Third-party model and asset licensing audit

**Status:** preliminary technical inventory, not legal advice. Updated 2026-12-16.

This document records the licenses identified for components used or proposed in the Studio's validation pilots. A license shown on a model card does not automatically clear every upstream dependency, repackaged checkpoint, training dataset, voice, LoRA, music track, or sound file. Before commercial distribution, retain the exact model revision, license text, attribution notices, and any voice/asset-specific terms alongside each production.

## Components with a license identified

| Component | Identified license | Current assessment | Required action |
|---|---|---|---|
| OpenVideoStudio upstream creative engine, pinned commit `175da9960411fbe740932b0a08d57e32a4a36a18` | Apache-2.0 (upstream project) | Suitable for integration subject to Apache notice/attribution requirements. | Preserve upstream LICENSE and NOTICE files with the vendored/source distribution; verify the exact pinned revision before release. |
| Qwen3-8B used by the script/storyboard pilot | Apache-2.0 | Permissive model license identified. | Keep the model card/license URL and model revision in the run manifest. |
| Wan2.1 T2V 1.3B | Apache-2.0 | Permissive model license identified by the official Wan model card. | Keep Apache-2.0 text and attribution. The Kaggle ComfyUI repackaged checkpoint must be traced to its exact source/revision and checked for additional files/terms. |
| MOSS-SoundEffect v2.0 | Apache-2.0 | Permissive model license identified by the official model repository. | Keep Apache-2.0 text and exact model revision. Runtime inference is still unverified; this is not a statement that audio was generated. |
| Stable Diffusion 1.5 image pilot | CreativeML OpenRAIL-M | Commercial use is permitted under the license subject to its use restrictions and downstream obligations; it is not an unrestricted permissive license. | Include the full license and applicable use restrictions for users if redistributing the model or offering it as a service. Audit the exact checkpoint repository and its component weights before release. |
| Piper TTS code (original rhasspy/piper project) | MIT for the archived code repository | Code license identified; does not establish rights to each voice model. | Each selected voice must be reviewed independently using its own model card/VOICE metadata and license. Do not ship a voice model without a verified license. |

## Not yet cleared

- **Piper voice models:** voice-specific licenses and any restrictions on commercial use, redistribution, or attribution have not been inventoried for the actual voice files. Voice export/preparation is not permission to synthesize or distribute a voice.
- **ComfyUI and custom nodes:** the exact ComfyUI commit and every custom node must be inventoried separately. A model license does not cover the runtime code or extensions.
- **Wan repackaged weights and text encoder/VAE:** the tested notebook downloads files from a Comfy-Org repackaged model repository. Trace each file to the upstream Wan/UMT5/VAE source and retain the applicable notices. Do not assume the top-level Wan model card alone clears all repackaged components.
- **Stable Diffusion dependencies:** verify the exact model repo/revision and the CLIP/text encoder and VAE weights included in the downloaded pipeline.
- **Music and sound effects:** the local audio catalog is currently an empty safe starter catalog. Do not populate it with scraped, unlicensed, or unclear-rights music/SFX. MOSS generated audio remains unverified.
- **Stock footage, images, fonts, datasets, LoRAs, embeddings and user uploads:** require per-asset provenance and rights metadata.
- **FFmpeg and Python packages:** record versions and license notices for the actual distribution/runtime bundle; this preliminary pass did not enumerate every transitive dependency.

## Release gate

Do not advertise the Studio as commercially cleared or bundle model weights/voice assets until:
1. A machine-readable third-party inventory records component name, exact version/revision, source URL, license identifier, license text location, attribution, redistribution conditions, and approval status.
2. All model checkpoints, encoders, VAEs, custom nodes, voices, music, SFX, fonts, and other assets have been traced to their original publishers.
3. Required license and NOTICE files are included in source and binary distributions.
4. Product terms and user-facing safeguards reflect any model-specific restrictions.
5. A final human/legal review is completed for the intended commercial jurisdictions and use cases.

## Primary license references

- OpenVideoStudio: https://github.com/mne03005-png/OpenVideoStudio
- Qwen3-8B: https://huggingface.co/Qwen/Qwen3-8B
- Wan2.1 T2V 1.3B: https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B
- MOSS-SoundEffect v2.0: https://huggingface.co/OpenMOSS-Team/MOSS-SoundEffect-v2.0
- Stable Diffusion 1.5 model card: https://huggingface.co/runwayml/stable-diffusion-v1-5
- CreativeML OpenRAIL-M license: https://huggingface.co/spaces/CompVis/stable-diffusion-license
- Original Piper code repository: https://github.com/rhasspy/piper

## Evidence boundary

This inventory is a first-pass review of identified model/code licenses. It is not a complete software bill of materials, not a legal opinion, and not a guarantee that generated outputs are free of third-party rights. A permissive model license does not establish that every training-data-derived output, likeness, trademark, or uploaded asset is cleared for a particular commercial use.
