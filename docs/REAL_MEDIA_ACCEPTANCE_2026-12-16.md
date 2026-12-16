# 2026-12-16 real-media acceptance update

This addendum supersedes older statements in the runtime status log that Piper and Wan outputs were not yet recovered. It records only evidence independently recovered and inspected on 2026-12-16.

## Verified

### Piper CPU voice synthesis
- GitHub Actions run: [49736040349](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/49736040349)
- Artifact: `16970736373` (`piper-voice-smoke`).
- Two actual WAV files were recovered; both decode as mono 22.05 kHz audio, approximately 3.00 s and 3.59 s.
- Both used the same `en_US-kristin-medium` voice model. The model file was 63,531,379 bytes and its SHA-256 was recorded by the synthesis code.
- The bundled model card describes the voice as US English female and its training data as LibriVox/public-domain. Piper runtime code is GPL-3.0-or-later. These are separate licensing questions; commercial distribution still requires a complete legal review.

### Real-media integration smoke
- GitHub Actions run: [49736040454](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/49736040454)
- Artifact: `16970595941` (`real-media-integration`).
- The recovered package contains a real Wan 2.1 T2V 1.3B source clip (832-class model family, 480x320 output, 17 frames, approximately 1.0625 s), actual Piper narration, procedural ambience/music/SFX WAVs, and three FFmpeg exports.
- The report classifies this as `real_ai_video_plus_real_tts_plus_procedural_audio`.
- FFprobe verified valid H.264/AAC exports in landscape 1280x720, portrait 720x1280 and square 1080x1080; each is approximately 6.94 s.
- The integration deliberately reuses/loops the one short Wan source clip to cover two narration scenes. This is a pipeline smoke test, **not** an independently generated multi-shot film, and it does not prove character or environment continuity.
- Procedural audio is generated locally by deterministic synthesis; it is not MOSS/ACE-Step model inference.

### Repository tests
- Python test run [49736049772](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/49736049772) completed successfully.
- This is code/CI evidence, not a substitute for runtime media acceptance.

## Still not accepted

1. **Independent multi-shot video:** the previous two-shot Wan output was technically valid but visually weak. A new two-shot candidate workflow is prepared at `.github/workflows/kaggle-wan21-t4-two-shot-film.yml`, but no new candidate inference has been confirmed.
2. **MOSS SoundEffect v2:** the latest inspected recovery log (run [49735383806](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/runs/49735383806), job 153211113889) observed the Kaggle kernel as `RUNNING` at 2026-12-16 06:30:22 UTC. The recovery job correctly did not request outputs. No MOSS WAV is verified.
3. **Production-quality sample film:** the existing integration smoke uses one short source clip, loops it, and relies on procedural audio. It does not satisfy the independent-shot, continuity, duration, or human-quality acceptance gates.
4. **Commercial release:** the project-wide license and exact model, runtime, voice, dependency, and media-asset rights still require review.

## Next acceptance sequence

1. Obtain a terminal MOSS kernel status before requesting outputs; recover once and inspect the report and WAV if available.
2. Run the guarded two-shot Wan candidate only after confirming the previous shot-002 kernel is terminal. Review both source clips and contact sheets before accepting the master.
3. Replace the looping source clip in the integration smoke with independently generated shots; retain the existing no-loop assembler and hash checks.
4. Run a short complete scene-to-shot project with approved character voice mapping, narration, procedural or verified licensed audio, final aspect-ratio export, and post-render QC.
5. Have a human inspect the complete film and its audio before calling the Studio production-ready.

## Scope and cost boundary

No paid compute is required for the above checks, but free Kaggle GPU availability and quotas are not guaranteed. No paid runtime or subscription should be enabled without explicit approval. The Studio dashboard can be operated from Android, but model inference still requires a suitable remote or local GPU runtime.
