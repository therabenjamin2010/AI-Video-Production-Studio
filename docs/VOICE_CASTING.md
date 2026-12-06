# Automated character voice matching

The first voice-casting engine ranks local TTS catalog entries against the screenplay pipeline's per-character voice briefs. It considers language compatibility, accent, perceived vocal age quality, pitch, timbre and delivery style. It greedily assigns distinct voice IDs to principal characters so the cast does not accidentally reuse the same voice.

## Catalog format

Create a JSON file containing an array of local voices. Each entry should include a stable `voice_id`, language and descriptive metadata. Provider/model fields are retained in the assigned profile.

```json
[
  {
    "voice_id": "en_US-voice-a",
    "provider": "local-tts",
    "model_name": "voice-a",
    "model_version": "1",
    "language": "en-US",
    "accent": "American",
    "age_quality": "adult",
    "pitch": "medium-low",
    "timbre": "warm clear",
    "delivery_style": "calm measured"
  }
]
```

## Run from the command line

```bash
python -m voice.casting build/storyboard/voice_briefs.json voice_catalog.json --output build/voice_cast.json
```

## Python use

```python
import json
from voice.casting import match_character_voices

briefs = json.load(open("build/storyboard/voice_briefs.json", encoding="utf-8"))
catalog = json.load(open("voice_catalog.json", encoding="utf-8"))
result = match_character_voices(briefs, catalog)
json.dump(result, open("build/voice_cast.json", "w", encoding="utf-8"), indent=2)
```

The result contains recommended per-character profiles with stable voice IDs and a metadata match score. Their status is `auditioning`, not `approved`: a human should listen to auditions and approve the cast before synthesis.

## Limitations

- Ranking uses descriptive metadata, not acoustic embeddings or listening tests.
- Language compatibility is mandatory; accent and vocal descriptors are scored by word overlap.
- Distinct voice IDs are enforced for principal characters. If the catalog is too small, matching fails clearly rather than silently reusing a voice.
- This milestone does not synthesize audio. A local TTS adapter, audition rendering, emotion control, timing alignment and audio QC are the next implementation stages.
- Use catalog entries whose model and voice licenses permit your intended use. Real-person voice references require documented permission.
