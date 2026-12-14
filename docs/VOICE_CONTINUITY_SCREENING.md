# Voice continuity screening

The studio now includes an optional, lightweight WAV screening pass at
`voice/acoustic_audit.py`. It measures duration, RMS level, silence ratio,
and zero-crossing rate for dialogue clips assigned to one character. Large
differences are flagged for review before final audio assembly.

## Run it

Create a JSON manifest:

```json
[
  {"character_id": "mara", "path": "build/voice/scene-001_mara.wav"},
  {"character_id": "mara", "path": "build/voice/scene-004_mara.wav"}
]
```

Then run:

```bash
python -m voice.acoustic_audit voice_manifest.json --output build/voice_acoustic_audit.json
```

The tool accepts non-empty mono, 16-bit PCM WAV files. It rejects mixed
character IDs so one character's clips cannot accidentally be compared with
another's.

## Important limitation

This is a delivery-consistency screen, **not speaker recognition**. RMS level,
silence ratio, and zero-crossing rate cannot establish that two clips sound
like the same person. The report always sets
`speaker_identity_verified=false` and `human_audition_required=true`.
Director approval after listening remains mandatory. A later speaker-embedding
integration would need a separately licensed model, representative reference
audio, calibration against the studio's actual voices, and human validation.
