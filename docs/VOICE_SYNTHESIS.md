# Local character dialogue synthesis

The dialogue synthesis stage converts the screenplay parser's scenes.json dialogue blocks into one audio request per line. Each request resolves a character to the same approved voice_id and synthesis settings for every scene. Missing, duplicate, or unapproved character profiles fail closed rather than silently substituting a voice.

## Approval and voice cast

Run the casting step described in Voice Casting, audition the voices when available, and change each selected profile's status to approved only after review. Confirm the chosen model and voice license permits your intended use.

## Local Piper setup

Install Piper and download a compatible local voice model from a source whose model license you have checked. The model file must be available on the machine running the command. Set each approved profile's model_name to its local ONNX model path. The Piper executable and voice model are not bundled in this repository.

```bash
python -m voice.synthesis build/storyboard/scenes.json build/voice_cast.json \
  --backend piper --piper-executable piper \
  --output-dir build/dialogue_audio \
  --manifest build/dialogue_audio_manifest.json
```

For a no-audio pipeline check, use --backend mock. Mock results are explicitly marked simulated and do not create WAV files.

The Piper adapter also validates the generated WAV and records its duration, sample rate and channel count in the manifest. These measurements provide the foundation for later dialogue-to-shot timeline alignment.

## Rate, emotion and timing

The profile's speaking_rate (0.5–2.0) is translated to Piper's length_scale. Parentheticals are retained in the request manifest for later direction and QC; the basic Piper CLI adapter does not guarantee emotional performance from them. Dialogue is generated line by line, but this milestone does not yet align audio to shot timelines, synthesize expressive emotion, normalize/mix tracks, or run pronunciation/acoustic quality checks.

## Hardware and limitations

Piper runs on the machine where the executable and voice models are installed. GitHub stores code and manifests; it does not run TTS inference. A phone-only workflow is not sufficient for most model installations, so run synthesis on a computer or a suitable self-managed machine. No paid API is required.
