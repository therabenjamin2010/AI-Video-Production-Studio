# Five-shot SVD XT end-to-end pilot

## Purpose

Extend the successful Run #14 single-clip inference into a small, reviewable multi-shot film test. This is a production-pipeline validation, not a claim that SVD XT alone can generate a complete finished film.

## Important model limitation

`stabilityai/stable-video-diffusion-img2vid-xt-1-1` is image-conditioned. It animates a supplied image; it does not accept a text prompt that reliably directs a specific action or camera move. Each distinct shot therefore needs its own prepared reference still. Do not label a shot "jumping" or "holding an acorn" unless its reference image visibly depicts that setup and the generated result actually supports the description.

## Five-shot sequence

Use one clearly identifiable squirrel and a visually compatible woodland environment throughout. Prepare five reference stills with consistent subject appearance, fur markings, lighting, season and color treatment.

| Order | Shot ID | Framing / purpose | Reference still requirement |
|---|---|---|---|
| 1 | `squirrel-01-establishing` | Wide woodland establishing shot | Existing Run #14 branch-perched squirrel reference; retain its successful 3.57-second clip as the baseline |
| 2 | `squirrel-02-medium` | Medium shot of the same squirrel on the same branch | Same squirrel, branch and background; medium framing |
| 3 | `squirrel-03-climb` | Side view on the tree trunk | Same squirrel visibly positioned on the trunk; do not rely on text alone to create a climb |
| 4 | `squirrel-04-acorn` | Close-up / detail | Same squirrel with an acorn visibly in its paws |
| 5 | `squirrel-05-closing` | Wider closing composition | Same squirrel in the same woodland, with a clean composition suitable for the final shot |

The first shot is already generated. Generate the remaining four only after the dashboard import and technical review path is confirmed. Each SVD XT clip is expected to be about 25 frames at 7 fps (approximately 3.57 seconds), so five clips would provide about 17.86 seconds before editing. Actual durations must be read from the media files.

## Execution gates

1. **Dashboard access:** open the Studio in a private Codespaces forwarded port. Codespaces is only for the dashboard/offline planning; it is not the SVD XT GPU.
2. **Import gate:** upload the complete Run #14 evidence ZIP through the dashboard's SVD XT evidence importer. Use project ID `squirrel-five-shot`, scene ID `woodland-sequence`, and shot ID `squirrel-01-establishing`.
3. **Verify gate:** confirm the MP4 is imported, its manifest is written, and the clip passes FFprobe / full-decode QC. Watch the complete clip and record human visual approval separately.
4. **Reference preparation:** prepare four additional rights-cleared raster reference images that visibly show the intended composition and the same squirrel. Preserve each reference's source and licence information.
5. **GPU gate:** only after the first clip is successfully imported and reviewed, run additional inference. Do not submit duplicate Kaggle runs. The four additional generations may take substantial time and Kaggle GPU availability is not guaranteed.
6. **Assembly gate:** register all five approved clips against the five shot IDs, in order. Confirm no shot is missing and no clip is shorter than its planned timeline duration. Do not stretch the 3.57-second outputs to pretend they contain more motion.
7. **Audio gate:** add narration, licensed music and sound effects as separate approved assets. The SVD XT pilot itself does not generate audio. Confirm character voice assignments remain stable if dialogue is used.
8. **Final render gate:** render a short 16:9 master, then inspect the full video, shot joins, audio sync, loudness, black frames, decode errors and final duration.

## Acceptance checklist

- [ ] Run #14 clip imports through the dashboard without manual file extraction.
- [ ] Imported clip hash and byte count match the inference report.
- [ ] Technical video QC passes and a human reviewer approves the clip.
- [ ] Four additional reference stills are checked for visual identity and usage rights.
- [ ] Four additional SVD XT clips complete and pass technical and human review.
- [ ] All five clips appear in the correct order in the Studio assembly plan.
- [ ] Voice, music and SFX assets are selected and licensed; no silent assumption that SVD XT created audio.
- [ ] Final rendered master plays from beginning to end with no missing media or audio.
- [ ] Final report distinguishes automated checks from human visual approval.

## Current status

- Run #14: one real SVD XT clip generated, downloaded, checksum-verified and decoded successfully.
- Importer and dashboard upload route: implemented; automated CI integration tests passed.
- Live dashboard import: not yet exercised.
- Four additional reference-conditioned clips: not generated.
- Five-shot assembly and final audio mix: not yet tested.

**Next action:** launch the dashboard using the Android-friendly Codespaces link in [Browser Control Panel](BROWSER_CONTROL_PANEL.md#launch-from-github-codespaces-android-friendly). Keep the port private and stop the Codespace when finished.
