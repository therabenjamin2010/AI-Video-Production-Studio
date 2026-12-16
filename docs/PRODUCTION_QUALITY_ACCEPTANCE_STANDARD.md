# Production-quality video acceptance standard

## Objective

This standard deliberately separates a file that renders from footage that is good enough to publish. The target is natural, coherent, cinematic footage with intentional composition, believable movement, consistent subjects and clean finishing. "Best quality" is an acceptance target, not a guarantee from any single model or prompt.

## Current hardware/model ceiling

The free Kaggle pilot currently uses Wan 2.1 T2V 1.3B FP16 on Tesla T4, with 832x480 output, 17 frames (about 1.06 seconds), 20 sampling steps and a low-VRAM ComfyUI path. This is a constrained technical experiment. It is not equivalent to a larger video model, reference-conditioned I2V, longer temporal context or a professional finishing pipeline. Upscaling a weak source does not restore missing detail.

The existing integration smoke is not a quality reference: it loops one short video clip across two scenes. Do not use that as a production sample.

## Changes made to the bounded Wan candidate

The candidate notebook now has:
- More explicit live-action documentary prompts with defined subject geometry, camera placement and movement, lighting, environment, water physics and restrained colour.
- Matching boat appearance and environmental language across both shot descriptions.
- Eight evenly spaced sampled frames per shot in the contact sheet (previously four), making temporal drift and flicker easier to spot.
- Existing independent source hashes and no-loop assembly checks remain mandatory.

These are better-controlled instructions and review evidence; they do not guarantee the model will obey the prompt or preserve identity. The current candidate is still text-to-video. If the two clips do not depict the same boat convincingly, reject the cut. The correct next technical direction is a shared approved reference image and image-conditioned generation, not another round of increasingly long text prompts.

## Shot-level acceptance gate

Every candidate shot must pass all of these checks after watching the complete clip at normal speed and reviewing the contact sheet:

1. **Subject correctness:** requested subject is recognisable, singular where specified, complete and correctly formed. No malformed geometry, duplicates, missing parts or unintended objects.
2. **Identity continuity:** the subject's silhouette, dimensions, colours, materials, wardrobe, props and distinctive features remain stable throughout the shot and across adjoining shots.
3. **Physical plausibility:** movement, weight, contact, water, reflections, shadows, cloth, foliage and camera parallax behave believably.
4. **Temporal stability:** no distracting flicker, morphing, pulsing, texture crawl, frame jumps, melting edges or abrupt changes in scene layout.
5. **Cinematography:** intentional framing, legible subject, stable horizon, controlled camera movement, useful depth and no accidental crop or obstruction.
6. **Image quality:** sufficient native detail, coherent edges, natural texture, usable exposure, restrained colour and no severe blur, banding, compression or AI artefacts.
7. **Motion quality:** visible but controlled motion appropriate to the shot; no frozen video disguised by camera shake or meaningless movement.
8. **Editorial fit:** shot starts and ends on usable frames, action direction and screen geography make sense, and the cut does not create a continuity jump.
9. **Technical integrity:** full decode succeeds; expected dimensions, frame rate and duration are met; source is genuinely generated and is not silently looped or duplicated.
10. **Audio fit:** dialogue is intelligible and correctly assigned; music and effects support rather than mask the scene; no clipping, abrupt cuts, silence gaps or unlicensed assets.
11. **Finish:** colour, sharpness, grain and sound level feel consistent across the assembled sequence.
12. **Human acceptance:** a reviewer explicitly accepts the shot and records notes. Automated metadata checks cannot replace this decision.

Any critical defect in subject correctness, continuity, physical plausibility, temporal stability or technical integrity is a rejection, not a warning. A shot that is merely "recognisable" is not automatically publishable.

## Sequence-level acceptance gate

- Review every shot in order, not just a montage or contact sheet.
- Reject repeated source hashes unless deliberate repetition is explicitly part of the edit.
- No looping a short AI clip to fake duration.
- Use transitions only when they serve the edit; do not hide mismatched subjects with effects.
- Check motion direction, eyelines, screen geography, lighting direction and environment continuity.
- Listen to the entire mix on headphones and a phone speaker.
- Review the final export at its intended aspect ratio and resolution, not only the source clips.
- Keep failed candidates and their reports for comparison; never silently overwrite an accepted shot.

## Quality improvement ladder

1. **Prompt and shot design:** one clear action per short shot, one dominant subject, explicit lens/framing/camera path, restrained movement, no contradictory instructions.
2. **Reference consistency:** create and approve a character/prop/location keyframe or reference sheet before video generation. Reuse the same reference for all shots where supported.
3. **Reference-conditioned video:** prefer image-to-video with a shared approved reference over independent text-to-video when identity continuity matters. Confirm exact model/workflow compatibility and resource requirements first.
4. **Candidate selection:** generate alternatives only when free GPU quota permits; compare complete clips and choose the best, rather than assuming the first output is acceptable.
5. **Finishing:** edit only accepted footage; use restrained stabilization, colour matching, denoising/upscaling only when they demonstrably improve the source, and high-quality audio mixing.
6. **Final QC:** decode the full export, inspect representative frames and every shot, listen to the full mix, then record a human decision.

## Current status

The improved two-shot notebook has not yet been run for a new GPU inference. The previous Wan output was technically valid but visually weak. No claim of production-quality footage, identity continuity or a completed production-quality film is made until new source clips are generated, recovered and reviewed against this standard.

The workflow is designed to stay within free Kaggle experiments where available. Free GPU access is limited and not guaranteed. Do not silently move to paid compute or download large models without explicit approval.
