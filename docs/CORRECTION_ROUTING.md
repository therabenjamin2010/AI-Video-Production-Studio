# Evidence-based correction routing

Each shot correction brief now receives one conservative advisory route:

- **Image keyframe regeneration candidate** — static composition, subject or appearance findings such as confirmed face, wardrobe, hairstyle or prop mismatches.
- **Video regeneration candidate** — generated motion or camera-movement findings. The approved keyframes must be checked first.
- **Editing/timeline correction** — abrupt changes, clip timing/order, transitions, pacing, stream/export and synchronization issues. Prefer editing or technical repair over regenerating creative content.
- **Audio correction** — dialogue, voice assignment/synthesis, sound effects, ambience, music and mix findings.
- **Technical file repair** — image decoding, dimensions and export/file integrity before creative regeneration.
- **Manual review** — missing frames, unmapped detections, low-confidence evidence, broad semantic similarity or unknown findings.

The router is deliberately conservative: uncertain findings override a regeneration recommendation and send the item to manual review. When multiple supported issue families are present, audio, editing and technical workflow corrections take precedence over image/video regeneration. This avoids replacing creative assets when a timeline, encoding or sound fix may be sufficient.

Every route lists its issue codes, evidence sources and required inputs. It does not execute a correction, alter prompts, modify the edit, or bypass existing approval gates. Image/video routes are candidates only and still require human confirmation and the existing explicit approval process. The router currently provides planning metadata. Audio and timeline corrections use the separate human-approved media-correction workflow; image and video correction candidates now have dedicated preparation handoffs. Preparation writes a one-use approval record only—it does not run inference or render media.

## Routed image and video preparation

The review queue exposes a preparation action only when the route matches the asset's correction lane:

- **Image keyframe:** `POST /api/image-correction/prepare` checks the route, the no-automatic-generation/no-automatic-prompt-rewrite flags, the original request, and the persisted human-approved revised prompt. It then uses the existing retry-limited approval flow. Execution remains a separate action through the ComfyUI image regeneration executor.
- **Video clip:** `POST /api/video-correction/prepare` checks the video route and the persisted human approval, then creates a one-use video approval record with the approved keyframe and workflow template. Execution remains separate through the ComfyUI video regeneration executor.

Both handoffs preserve original generation settings and reject wrong-lane or stale approvals. A prepared request is not evidence that a model ran; the generated asset must still be localized, technically checked and reviewed.
