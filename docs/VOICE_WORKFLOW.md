# Character voice matching and dialogue audio

## Goal
Every speaking character receives a persistent voice identity. Dialogue generation must resolve the character's approved voice profile before synthesizing any line, then reuse the same voice ID and settings across scenes, episodes, and revisions.

## Workflow stage
This is a required production stage after screenplay parsing and character-bible creation, and before dialogue audio generation and final editing:

1. Extract dialogue blocks and character IDs from the screenplay.
2. Build a character voice brief for each speaking character (language, accent, perceived vocal age quality, pitch range, timbre, cadence, emotional range, and delivery style).
3. Generate or select several synthetic voice auditions using available local/open models.
4. Compare auditions against the character brief and other cast voices; avoid voices that are too similar.
5. Approve one voice profile per character and persist its stable backend voice ID and synthesis settings.
6. Synthesize each dialogue block using the assigned character profile, preserving parentheticals, punctuation, emotion, and scene context.
7. Align generated speech to the scene/shot timeline; retain per-line audio assets and timing metadata.
8. Run quality checks for identity consistency, pronunciation, clipping, noise, pacing, emotion, and dialogue completeness.
9. Re-render only failed or revised lines while keeping the approved character voice unchanged.

## Character-to-voice matching rules
- One approved voice profile per speaking character by default.
- Reuse the same voice ID, model version, and settings across the full project.
- Differentiate cast members by vocal qualities, not merely by changing pitch.
- Support multilingual characters and controlled accent choices.
- Allow director overrides and intentional voice changes only as versioned, approved changes.
- Background extras may use a managed voice pool, with collision checks against principal characters.

## Model adapter contract
A TTS adapter should expose: list available voices; create audition; synthesize text with voice ID and settings; return audio plus duration/metadata; optionally support word/phoneme timestamps; and report model/checkpoint license and compute requirements.

## Consent, rights, and provenance
Default to original synthetic voices for fictional characters. A real person's voice reference or voice clone may be used only when the user has the necessary permission and rights; record authorization status and source provenance. Never silently imitate a real person or treat an uploaded recording as permission to clone it.

## Offline and zero-budget design
Keep the voice pipeline provider-independent. Prefer locally runnable open-source TTS after verifying the exact code and model-weight licenses, language coverage, voice rights, and device/GPU requirements. Provide a mock TTS adapter so scripts, tests, and timeline planning can run without downloading models or paying for inference.

## Status
The voice profile schema, deterministic local-catalog matcher, dialogue request builder and local Piper CLI synthesis adapter are implemented. Casting produces audition recommendations; synthesis requires an explicit approved profile for every speaking character and reuses that character's stable voice ID across scenes. The new CPU Piper CI workflow installed Piper 1.9.1, downloaded the en_US-lessac-medium voice and generated two real mono 22.05 kHz WAV files for the same character. A follow-up workflow revision now verifies the JSON report as well as the audio files. The CI voice has been switched to `en_US-kristin-medium`: its current Piper model card describes a single-speaker US English female voice trained from scratch on LibriVox public-domain recordings. Verify the exact downloaded `MODEL_CARD` and pin its revision before release. The Piper runtime itself is GPL-3.0-or-later; comply with that runtime licence if you distribute/bundle it. Expressive emotion control, shot-level timing alignment, diarization, mixing and audio QC remain separate validation work.
