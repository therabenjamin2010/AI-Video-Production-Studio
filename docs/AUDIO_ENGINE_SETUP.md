# Audio engine setup and launch

The dashboard can inspect the audio engines, but model installation and inference must happen on a machine you control. GitHub Actions is for tests; it is not a persistent GPU host. These scripts are optional launch helpers and are never run automatically by the studio.

## 1. Install Piper (lightweight dialogue TTS runtime)

From the repository root:

```bash
bash scripts/setup_piper.sh
```

This creates an isolated `.venvs/piper` environment and installs the Piper CLI. It does **not** download a voice model. Add a compatible, licensed `.onnx` voice and its matching `.onnx.json` file, then reference the model path in the voice catalog. The voice catalog and approved voice cast remain separate: a character's selected voice must be auditioned and approved before synthesis.

Run dialogue synthesis after your project has generated its scene dialogue and approved cast:

```bash
SCENES=build/scenes.json VOICE_CAST=build/approved_voice_cast.json bash scripts/synthesize_dialogue.sh
```

The default output is `build/dialogue_audio/` with a manifest at `build/dialogue_audio_manifest.json`. Review the WAV files; a successful command is not listening approval.

## 2. Install MOSS-SoundEffect in its isolated environment

MOSS needs Python 3.12 and a substantial model download (approximately 11 GB according to the current project notes). Do not put it into the lightweight studio/Piper environment. Follow the upstream installation steps in [GENERATIVE_AUDIO.md](GENERATIVE_AUDIO.md). Set `MOSS_PYTHON` to the Python executable inside that dedicated environment.

Use a compatible CUDA machine. CPU mode may be very slow. For NVIDIA T4 hardware, use FP16 rather than BF16 unless an actual compatibility test proves otherwise:

```bash
MOSS_PYTHON=/path/to/moss-env/bin/python MOSS_DEVICE=cuda MOSS_DTYPE=float16 bash scripts/generate_sound_assets.sh
```

## 3. Start ACE-Step separately

Run the official ACE-Step 1.5 local API server using its upstream installation instructions: https://github.com/ACE-Music/ACE-Step-1.5

The server should listen on the same machine at `http://127.0.0.1:8001` by default. If it listens elsewhere, set `ACE_STEP_SERVER` to that local address. Do not expose an unauthenticated generation API to the public internet. If the server requires an API key, pass it through the `ACE_STEP_API_KEY` environment variable; do not commit keys to GitHub.

The sound launcher calls MOSS for missing effects/ambience and ACE-Step for missing music. Existing matched library assets are preserved.

## 4. Dashboard readiness

In the studio dashboard's Audio engine readiness panel:
- Piper executable: `.venvs/piper/bin/piper`
- Voice catalog: your project-relative catalog JSON path
- MOSS Python: the dedicated environment's Python path
- ACE-Step server: its local API address

A readiness result checks prerequisites only. A real smoke test, audio decoding check and human listening review are still required. No model is installed by the readiness button.

## Free-compute note

Model software may be open source, but model weights still need storage, download bandwidth and suitable compute. Do not expect GitHub Actions to host these large engines. Kaggle's GPU queue has been unreliable in this project, so do not start a long MOSS/ACE-Step job there until a short runtime test and available quota are confirmed.
