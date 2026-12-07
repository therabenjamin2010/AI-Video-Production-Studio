# Evidence-based correction routing

Each shot correction brief now receives one conservative advisory route:

- **Image keyframe regeneration candidate** — static composition, subject or appearance findings such as confirmed face, wardrobe, hairstyle or prop mismatches.
- **Video regeneration candidate** — generated motion or camera-movement findings. The approved keyframes must be checked first.
- **Editing/timeline correction** — abrupt changes, clip timing/order, transitions, pacing, stream/export and synchronization issues. Prefer editing or technical repair over regenerating creative content.
- **Audio correction** — dialogue, voice assignment/synthesis, sound effects, ambience, music and mix findings.
- **Technical file repair** — image decoding, dimensions and export/file integrity before creative regeneration.
- **Manual review** — missing frames, unmapped detections, low-confidence evidence, broad semantic similarity or unknown findings.

The router is deliberately conservative: uncertain findings override a regeneration recommendation and send the item to manual review. When multiple supported issue families are present, audio, editing and technical workflow corrections take precedence over image/video regeneration. This avoids replacing creative assets when a timeline, encoding or sound fix may be sufficient.

Every route lists its issue codes, evidence sources and required inputs. It does not execute a correction, alter prompts, modify the edit, or bypass existing approval gates. Image/video routes are candidates only and still require human confirmation and the existing explicit approval process. The router currently provides planning metadata; it does not yet provide one-click audio or timeline repair execution.
