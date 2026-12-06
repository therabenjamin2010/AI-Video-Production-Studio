# Local AI audio generation

This stage fills unmatched sound-effect and ambience cues using local generative inference. It does not send audio to paid APIs.

## Models

### MOSS-SoundEffect v2.0 — sound effects and ambience

- Model: `OpenMOSS-Team/MOSS-SoundEffect-v2.0`
- Published model/package license: Apache-2.0
- Output: 48 kHz audio, up to 30 seconds per generation
- Best suited to environmental sounds, human actions, creatures and urban ambience
- Not intended as the studio's long-form cinematic music composer

Official model instructions: https://github.com/OpenMOSS/MOSS-TTS/tree/main/moss_soundeffect_v2

The upstream project currently specifies Python 3.12 and a separate environment. Its published install guide pins a CUDA 12.8 PyTorch stack. This model is substantial (about 11 GB of model files); first use downloads weights. A capable GPU is strongly recommended. CPU fallback may be extremely slow and is not promised to be practical.

### Background music — ACE-Step 1.5

ACE-Step 1.5 is the planned local music-generation backend. Its upstream project is MIT-licensed and supports instrumental and vocal music generation. Its model/runtime still needs to be installed and integrated separately; this release does not claim ACE-Step inference is connected. Official project: https://github.com/ACE-Step/ACE-Step-1.5

## Install MOSS in an isolated environment

Follow the official upstream setup exactly. The recommended GPU installation is:

```bash
conda create -n moss-soundeffect-v2 python=3.12 -y
conda activate moss-soundeffect-v2
git clone https://github.com/OpenMOSS/MOSS-TTS.git
cd MOSS-TTS/moss_soundeffect_v2
pip install --extra-index-url https://download.pytorch.org/whl/cu128 -e ".[torch-cu128]"
```

Do not install this large dependency stack into the studio's lightweight base environment. Run the studio's generation command from the environment where the MOSS package is installed, or use a dedicated worker process/container.

## Generate missing effects

After producing `build/sound_design_plan.json`:

```bash
python -m audio.generative build/sound_design_plan.json \
  --backend moss --device cuda \
  --output-dir build/generated_audio \
  --output-plan build/generated_sound_design_plan.json
```

For a dry run with no model and no audio files:

```bash
python -m audio.generative build/sound_design_plan.json --backend mock
```

The generator leaves already matched assets untouched, generates only unmatched sound effects and ambience, caps each generated clip at 30 seconds, and leaves music events unmatched for the dedicated music model. Failures are recorded per event rather than silently dropped.

## Licensing and review

The MOSS-SoundEffect v2.0 model repository and package declare Apache-2.0. This does not automatically settle the rights status of every training datum or every generated output in every jurisdiction. Retain model provenance, review upstream terms and generated audio, and avoid prompts imitating identifiable copyrighted recordings or artists. ACE-Step 1.5 project code/model card declares MIT; verify the exact checkpoint and its current model card before production deployment.

Generated clips are candidates, not approved final sound. Listen for artifacts, unintended speech/music, clipping and poor scene fit before release.
