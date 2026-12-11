# Audio engine setup and activation

## Current setup evidence (2026-12-11)

- Piper's CPU-only Kaggle notebook reached `KernelWorkerStatus.COMPLETE`, but its WAV/report export was blocked by Kaggle HTTP 429 rate limiting. Real speech generation is not yet verified; inspect the recovered WAVs and report before marking it passed.
- The MOSS Kaggle GPU notebook reached `KernelWorkerStatus.COMPLETE`, but report retrieval was blocked by the same Kaggle HTTP 429 rate limit. Package import and CUDA readiness therefore remain unverified from the report; no model weights were intentionally requested.
- ACE-Step 1.5 was installed on a GitHub cloud runner and its API startup smoke passed: `/health` returned HTTP 200, OpenAPI JSON parsed, and `/release_task`, `/query_result`, and `/v1/models` routes were present. Model initialization was disabled; no model weights were downloaded and no music was generated. The earlier dependency dry-run resolved **176 packages**, of which **142 would be downloaded**, including CUDA 12.8 PyTorch 2.10.0, torchvision, torchaudio and Triton.

The ACE-Step preflight is available in [GitHub Actions](../actions/workflows/acestep-dependency-preflight.yml). The API startup smoke evidence is in [run 48892259326](../actions/runs/48892259326). A delayed output-only recovery workflow is available at [kaggle-output-recovery.yml](../actions/workflows/kaggle-output-recovery.yml); it does not rerun the GPU/CPU notebooks or download model folders.

GitHub Actions runs tests only. It is not a persistent GPU host. Run installation and generation scripts inside a Linux machine or notebook session with the repository checked out. Kaggle sessions are temporary; downloaded model files may need to be restored or downloaded again after a session reset.

## Step 1 — Connect the engines to the production workflow

The integrated workflow already contains these connected stages:

1. `voice_cast_recommendations` → `voice_cast_approval` → `voice_synthesis`
2. `sound_design` → optional `sound_generation`
3. `audio_timeline` → `audio_mix` → `audio_qc_manifest` → `audio_qc` → human `audio_approval`
4. The approved audio master is passed to final film assembly.

Enable real dialogue with `backends.tts=piper`, set `voice_catalog` to `audio/piper_voice_catalog.json`, and provide an approved voice-cast decision file. Enable missing SFX/music generation with `generate_missing_audio=true`. The MOSS stage can run from a dedicated Python executable configured as `moss_python`; the default sound-generation precision is FP16 for Tesla T4. The ACE-Step API key, if configured, is read from the `ACE_STEP_API_KEY` environment variable and is never stored in the project config. Mock output is never treated as real media.

## Step 2 — Install Piper and download voice-model files

From the repository root:

```bash
bash scripts/setup_piper.sh
bash scripts/download_piper_voices.sh
```

The downloader defaults to three English voices: `en_US-lessac-medium`, `en_US-amy-medium`, and `en_US-ryan-medium`. Override them with `PIPER_VOICES="voice-id-1 voice-id-2"`. It downloads both each `.onnx` model and its companion `.onnx.json` configuration into `models/piper/`, then writes `audio/piper_voice_catalog.json`. Verify each voice model's license and attribution before commercial use; the generated catalog deliberately marks license status as review-required. Voice selection remains subject to human audition and approval.

Run dialogue synthesis after your project has generated its scene dialogue and approved cast:

```bash
SCENES=build/scenes.json VOICE_CAST=build/approved_voice_cast.json bash scripts/synthesize_dialogue.sh
```

The default output is `build/dialogue_audio/` with a manifest at `build/dialogue_audio_manifest.json`. Review the WAV files; a successful command is not listening approval.

## Step 3 — Verify CUDA and prepare the MOSS environment

Your earlier Kaggle check detected two Tesla T4 GPUs and CUDA access. Recheck in the active session:

```bash
bash scripts/check_cuda.sh
```

Install MOSS in the isolated Python 3.12 environment at `.venvs/moss`:

```bash
bash scripts/setup_moss.sh
```

The script uses `uv` (available in the Kaggle runtime), reuses an existing working environment without reinstalling its packages, and verifies that MOSS can import and access CUDA. It does not download the 10 GB model weights; those are fetched only when inference is explicitly started. On Tesla T4, use FP16 for the MOSS adapter. Do not assume both T4 GPUs combine their VRAM; one model process uses a device unless explicitly configured for distributed inference.

## Step 4 — Install and start ACE-Step 1.5

Install:

```bash
bash scripts/setup_acestep.sh
```

Start the API server in a separate terminal/session:

```bash
bash scripts/start_acestep.sh
```

The default server is local at `http://127.0.0.1:8001`. Keep it running while the studio generates music. The upstream runtime downloads model weights on first initialization. Do not expose an unauthenticated API server publicly.

## Step 5 — Run isolated smoke tests

After the engines are installed, check readiness in the dashboard or use the existing readiness endpoint. Confirm all of the following before full production:
- Piper executable and each ONNX + JSON voice pair exist.
- Every speaking character has a voice selected and explicitly approved.
- MOSS imports in its Python 3.12 environment and sees CUDA.
- ACE-Step responds on localhost and exposes `/release_task` and `/query_result`.

Then synthesize a short approved dialogue sample and generate one short SFX and one music cue. Inspect the resulting WAV files and listen to them. A successful import or HTTP health check alone is not proof that generated audio is usable.

## Step 6 — Run the full audio-to-film pipeline

Set the project configuration to use Piper and enable missing audio generation. The sound-generation stage routes sound effects/ambience to MOSS and music to ACE-Step. The timeline then feeds the FFmpeg mixer, audio QC and human listening approval. Final film assembly depends on approved video and approved audio.

Use the project's own output directory and project ID; do not point production at generic files from a different project. On a T4, keep only one large audio model active at a time if memory pressure appears. If either engine fails, the stage must remain failed/blocked rather than writing a simulated success.

## Runtime and cost notes

The software and model weights are available from open-source projects, but downloading weights consumes bandwidth and disk. A Kaggle GPU session is not permanent and may queue; GitHub Actions cannot host these engines. If the notebook session ends, restart the runtime and re-run readiness before generation.

Upstream references:
- Piper voice downloader and voice files: https://github.com/OHF-Voice/piper1-gpl and https://huggingface.co/rhasspy/piper-voices
- MOSS-SoundEffect v2 setup: https://github.com/OpenMOSS/MOSS-TTS/tree/main/moss_soundeffect_v2
- ACE-Step 1.5 install/API: https://github.com/ACE-Music/ACE-Step-1.5
