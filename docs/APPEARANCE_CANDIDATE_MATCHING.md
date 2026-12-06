# Appearance candidate matching

The studio can optionally rank a detected person or object crop against an
approved reference gallery using a locally supplied embedding adapter.

This is a candidate-suggestion layer, not automatic character recognition.
Even a strong top match remains `human_review_required`; the output never
populates an approved entity ID.

## Adapter contract

Implement an object with a stable `name` and:

```python
def embed(self, image_path: Path, bbox: list[float] | None = None) -> list[float]:
    ...
```

The adapter may crop the supplied bounding box before embedding. The same
preprocessing and model must be used for gallery references and detections.

## Example

```python
from quality.appearance_matching import rank_appearance_candidates

report = rank_appearance_candidates(
    detections=[
        {"detection_id": "det-0001", "image_path": "build/keyframes/shot-01.png",
         "bbox": [10, 20, 180, 300]}
    ],
    reference_gallery=[
        {"entity_id": "character-hero", "image_path": "build/references/hero.png"},
        {"entity_id": "character-villain", "image_path": "build/references/villain.png"}
    ],
    embedder=my_local_embedder,
    base_dir="."
)
```

A top candidate is marked `clear_candidate` only when both the similarity
threshold and top-vs-second margin pass. This is not a calibrated probability.
Pose, lighting, occlusion, costume changes and framing can cause false matches.
A human must confirm the entity and then record that decision through the
existing `apply_human_identity_review` workflow.

No model, checkpoint or embedding implementation is bundled, and no actual
model inference has been run by this repository change. The adapter interface
is ready for a configured local person-ReID or other suitable embedding model.


## Optional OpenCLIP adapter

A local OpenCLIP crop embedder is included for a practical open-source baseline.
Install `torch`, `open_clip_torch` and Pillow in the environment, and provide
an explicitly obtained local OpenCLIP state-dict checkpoint. The adapter accepts
the detector bounding box and embeds the cropped region:

```python
from quality.appearance_matching import OpenCLIPAppearanceEmbedder, rank_appearance_candidates

embedder = OpenCLIPAppearanceEmbedder(
    model_name="ViT-B-32",
    checkpoint="models/openclip-local.pt",
    device="cpu"  # or a supported local accelerator
)
report = rank_appearance_candidates(detections, reference_gallery, embedder, base_dir=".")
```

OpenCLIP is a broad visual feature model, not a specialist person
re-identification model. Similarity can change with pose, lighting, costume and
framing. It must remain a human-review suggestion, not automatic character
identity. No weights are bundled or downloaded by the adapter.
