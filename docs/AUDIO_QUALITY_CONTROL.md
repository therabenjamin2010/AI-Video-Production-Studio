# Audio Quality Control

`quality.audio_qc` inspects local audio deliverables with FFprobe and FFmpeg. It checks file presence, audio stream, duration, codec, sample rate, channels, and runs FFmpeg `volumedetect` for approximate mean/peak dB. Near-full-scale peaks and silent/very-low mean levels are flagged for listening review.

## Input
```json
{"assets":[{"asset_id":"dialogue-scene-01","path":"build/dialogue_audio/scene-01.wav"},{"asset_id":"final-mix","path":"build/final_audio.wav"}]}
```

## Run
```bash
python -m quality.audio_qc examples/audio-qc-manifest.template.json \
  --base-dir . --output build/audio_qc_report.json
```

This is technical triage, not perceptual QA. FFmpeg volumedetect reports dB peak/mean, not integrated LUFS or true peak; the target LUFS field is advisory. It does not verify words, pronunciation, emotional performance, voice identity, timing, lip-sync, stereo image, music suitability or subjective sound quality. Use loudness-normalized mastering plus human listening checks before delivery.
