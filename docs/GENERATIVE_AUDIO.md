# Local AI audio generation

This stage fills unmatched sound-effect, ambience and music cues using local generative inference. It does not use paid hosted inference APIs.

## Models

### MOSS-SoundEffect v2.0 — sound effects and ambience

- Model: `OpenMOSS-Team/MOSS-SoundEffect-v2.0`
- Published model/package license: Apache-2.0
- Output: 48 kHz audio, up to 30 seconds per generation
- Best suited to environmental sounds, human actions, creatures and urban ambience
- Model package requires Python 3.12 and a separate environment; the model files are about 11 GB

Official setup: https://github.com/OpenMOSS/MOSS-TTS/tree/main/moss_soundeffect_v2

### ACE-Step 1.5 — background music

- Project/model card license: MIT
- Intended use here: instrumental cinematic background scores, scene themes and music beds
- Output: stereo 48 kHz; its documented REST API accepts 10–600 second requests
- Run the official ACE-Step local API server on a machine you control

Official project and API docs:
- https://github.com/ACE-Music/ACE-Step-1.5
- https://ace-step.github.io/ACE-Step-1.5/en/API

## Install MOSS in an isolated environment

Follow the official upstream setup exactly:

```bash
conda create -n moss-soundeffect-v2 python=3.12 -y
conda activate moss-soundeffect-v2
git clone https://github.com/OpenMOSS/MOSS-TTS.git
cd MOSS-TTS/moss_soundeffect_v2
pip install --extra-index-url https://download.pytorch.org/whl/cu128 -e ".[torch-cu128]"
```

Do not install this dependency stack into the studio's lightweight base environment. A capable CUDA GPU is strongly recommended; CPU inference may be impractically slow. The current upstream MOSS-SoundEffect v2 pipeline uses CUDA bfloat16 autocast during inference. NVIDIA T4 GPUs do not support bfloat16. The Studio's Kaggle installer creates the upstream-required isolated Python 3.12 environment with PyTorch 2.9/CUDA 12.8, then clears disposable uv/pip wheel caches to reclaim disk space. The inference notebook checks that at least 11.5 GiB remains before downloading the approximately 11.2 GB checkpoint. Its T4 smoke test uses an experimental FP16 patch that changes the pipeline's hard-coded autocast dtype to match the requested dtype; this is not an upstream-supported T4 configuration and may still fail on operations that require bfloat16. The current audio kernel remains queued, so do not treat T4 support or audio generation as established. A bfloat16-capable GPU remains the supported path if the FP16 experiment fails.

## Run generation

Start the ACE-Step API server separately if you want generated music. The Studio checks `/health` before submitting a music task. If `models_initialized=false`, it refuses to proceed unless `--allow-acestep-model-download` is explicitly supplied. That flag can cause a multi-gigabyte checkpoint download; check disk/RAM/VRAM and the intended model first. The production workflow also supports the explicit project setting `allow_acestep_model_download: true`. Leave it unset/false for the default no-download behavior; only set it after confirming the target machine has sufficient disk, RAM/VRAM and the correct model/license. The startup smoke intentionally ran with `models_initialized=false` and did not download weights. Then:

```bash
python -m audio.generative build/sound_design_plan.json \
  --backend moss --device cuda \
  --music-backend acestep --acestep-server http://127.0.0.1:8001 \
  --allow-acestep-model-download \
  --output-dir build/generated_audio \
  --output-plan build/generated_sound_design_plan.json
```

If the ACE-Step server requires authentication, pass `--acestep-api-key` or set up your server accordingly. For a no-model dry run:

```bash
python -m audio.generative build/sound_design_plan.json --backend mock --music-backend mock
```

The generator preserves already matched library assets, generates unmatched SFX/ambience with MOSS and unmatched music with ACE-Step, and records per-event output paths, prompts, model IDs, and errors. ACE-Step has a minimum 10-second generation duration; shorter timeline music events are generated at 10 seconds and trimmed by the downstream mixer.

## Hardware and limitations

These are substantial models and are not suitable for running inside GitHub Actions. The repository contains adapters, not bundled model weights or free remote compute. Inference must run on a local or otherwise user-controlled machine with compatible hardware. GitHub CI validates notebook syntax and recovery checks; it does not download model weights or claim real inference has passed. The manually dispatched Kaggle smoke notebook generates one five-second 48 kHz environmental SFX, packages the WAV/report/log/checksums, and is guarded by a bfloat16 hardware preflight.

## Licensing and review

The MOSS-SoundEffect v2.0 model repository and package declare Apache-2.0. ACE-Step 1.5 declares MIT. Confirm the exact checkpoint and current upstream terms before deployment. Model-code licensing does not automatically settle every training-data or generated-output question. Keep provenance, review outputs, and avoid prompts imitating identifiable copyrighted recordings or artists.

Generated clips are candidates, not approved final sound. Listen for artifacts, unintended speech/music, clipping and poor scene fit before release.
