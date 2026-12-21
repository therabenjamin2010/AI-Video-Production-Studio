# Production workstreams and acceptance status — 2026-12-21

This page consolidates the five production improvements requested for the Studio. It is an implementation map and acceptance checklist, not a claim that every model-backed feature has passed a real-media test.

## 1. Automatic editing and film assembly

**Implemented in the repository**
- `production/scene_media_assembler.py` builds an ordered edit plan from completed, localized shot jobs.
- `production/assembly.py` normalizes dimensions, frame rate and pixel format, concatenates shots in storyboard order, and can mux the final audio and selectable subtitles.
- The assembly approval path is one-use and human-gated; a render is not silently started by planning.
- The independent-shot assembly checks reject duplicate source hashes and do not loop short clips to fake duration.
- `quality.assembly_quality` audits the rendered master after assembly.

**Still required for a real film**
- At least two independently generated, accepted source shots must be available locally.
- The complete assembled result must be watched. Current editing is primarily ordered straight cuts; it is not an AI creative editor and does not automatically invent or apply artistic transitions.
- Shot trimming/pacing decisions and any transition choice should be reviewed before the one-use render approval.

## 2. Character and scene continuity

**Implemented in the repository**
- Scene-to-shot planning writes character and environment bibles, visual-reference plans, stable IDs, shot timing and continuity metadata.
- Reference IDs and shot-specific reference images are carried into generation requests.
- `quality.film_continuity` compares expected and observed characters, props, wardrobe, appearance state, location and environment across ordered shots.
- Optional visual/face/temporal diagnostics and the human review queue are separate checks; a continuity mismatch routes to review rather than being silently accepted.

**Important boundary**
- The film continuity graph compares structured observations. It does not itself recognise a face, wardrobe, prop or location from video pixels. A configured vision/detector adapter or human reviewer must supply observations. A metadata pass is not proof of visual identity.

## 3. Dialogue, music, ambience and sound effects

**Implemented in the repository**
- The scene-to-shot package creates scene-level music and shot-level ambience/SFX cues.
- Audio packaging supports licensed local asset matching, dialogue manifests, optional MOSS effects and ACE-Step music adapters, plus procedural fallback generation.
- `audio.timeline` synchronizes dialogue and sound-design events; `audio.mixer` positions events, fades them, ducks music under dialogue, limits peaks and normalizes the mix.
- Audio readiness, generation, mixing, technical QC and a human listening approval gate are part of the production workflow.

**Verified versus pending**
- Real Piper narration and deterministic procedural ambience/music/SFX have been recovered in prior integration evidence.
- Procedural audio is not MOSS or ACE-Step model inference. MOSS and ACE-Step outputs must be generated and independently inspected before they can be described as verified model audio.
- A human must listen to the complete mix on headphones and a phone speaker before release.

## 4. Advanced quality control

**Implemented in the repository**
- Per-shot video QC checks media integrity, streams, dimensions, frame rate, duration and configured thresholds.
- Visual QC checks still-image files, dimensions, blank-like output and byte-identical duplicates.
- Temporal, semantic, face-reference and entity-tracking diagnostics are optional layers and report when evidence is unavailable.
- Film continuity, assembly QC, audio QC, subtitle QC and release QC are distinct reports.
- Delivery manifests bind assets to paths and SHA-256 hashes; release readiness checks that the selected master and reports still match.

**Important boundary**
- Technical QC cannot judge whether the requested subject is correct, the motion looks natural, a character is recognisably the same person, or a scene is aesthetically good. Human review remains a required acceptance gate.

## 5. Android-friendly dashboard and operation

**Implemented in the repository**
- The browser dashboard provides project planning, production profiles, job preparation and individual approvals, resource readiness, audio workflow, assembly planning, review, release and delivery controls.
- The dashboard binds to loopback by default; remote access requires an access token. It does not accept arbitrary shell commands.
- Codespaces attach startup scripts attempt a safe fast-forward of `main` before restarting the dashboard service, without force-resetting local changes.
- Ports 8765 (Studio) and 8766 (Sculta workspace) are declared in the development-container configuration.

**Remaining operational limitation**
- Android is a control surface, not a GPU. Codespaces can host the dashboard but should not be treated as the production video-inference machine. Real generation requires a compatible local or remote GPU runtime and model files.
- The dashboard's automatic SVD XT artifact-import button has returned a `not found` response in the active Codespace. The import issue is intentionally deferred; the verified Run #14 MP4 was recovered separately and is not blocked by that dashboard route.

## Current real-media evidence

- SVD XT Run #14 produced a verified H.264 candidate: 25 frames, 7 FPS, 1024×576, approximately 3.57 seconds. This proves one reference-conditioned clip was generated and decoded; it does not prove a multi-shot film.
- Earlier real-media integration evidence includes Piper narration and procedural audio, but its video source was a single short Wan clip reused for a pipeline smoke test. It is not an independently generated multi-shot film.
- The guarded Wan 2.1 T4 two-shot workflow completed successfully in Actions Run #3. It generated two independent T2V clips and a 34-frame master. Technical inference and decode passed; visual continuity did not. The contact-sheet review found different boat designs, camera angles and environments, so the candidate is not release-approved. A new dashboard importer now verifies both shot hashes and registers the two MP4s as a review-only video manifest; its end-to-end dashboard/API checks are in CI.

## Acceptance sequence for the next real production test

1. Confirm the earlier Kaggle shot-002 kernel is terminal before any guarded Wan submission.
2. Generate two genuinely independent shots from the same approved visual reference and retrieve both source files.
3. Inspect each complete shot and its contact sheet; reject identity, anatomy, motion or environment failures.
4. Build the edit plan from the two accepted local files; verify no duplicate source hashes and no looping.
5. Generate or supply approved dialogue, music, ambience and SFX; build the audio timeline and render the mix.
6. Assemble the master with subtitles where required.
7. Run per-shot QC, continuity review, audio QC, assembly QC and release QC.
8. Watch the complete master and listen to the full mix; record explicit human approval.

## Latest evidence-import update

- `production/wan21_two_shot_import.py` verifies the Wan report, exact two-shot count, distinct SHA-256 values, MP4 signatures, archive paths and byte counts before registering the clips.
- `/api/generation/import-wan21-two-shot-upload` accepts the small GitHub Actions evidence ZIP; the dashboard exposes a matching upload control beside the SVD XT importer.
- Imported clips are placed under `build/scene-to-shot/<project>/wan21/` and registered in `video_manifest_wan21.json`. The importer explicitly preserves the human visual-review gate and does not claim same-object continuity.
- This import path only runs when the user uploads the evidence ZIP from the successful Wan 2.1 Actions run. It does not silently download or publish media.

## What this update does not claim

No new GPU inference, MOSS/ACE-Step model run, visual identity recognition, or production-quality film has been performed by this documentation update. CI tests can validate code paths and deterministic fixtures, but real-media acceptance requires the actual files and review described above.
