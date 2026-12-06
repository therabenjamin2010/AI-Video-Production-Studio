# Face Appearance Consistency

The face-consistency layer compares face-region feature vectors supplied by an explicitly configured local adapter against approved character-reference images.

## Safety and operating rules

- No detector, face model, checkpoint or model weight is bundled.
- No weights are downloaded automatically.
- The core module is provider-agnostic; an application must supply a local `FaceFeatureProvider` implementing `analyze(image_path)`.
- The provider returns a list of face regions, each containing an embedding and optionally a bounding box and confidence.
- References must be approved by the creative operator before comparison.
- A missing face, multiple faces in a single-character shot, or a low similarity score is sent to human review.
- A passing score is not proof of identity. Pose, lighting, expression, occlusion, art style and model choice can change the score.
- This feature is intended as a visual continuity aid for fictional/generated production characters, not to identify real people.

## Python integration

```python
from quality.face_consistency import compare_face_appearance

report = compare_face_appearance(
    {"references": approved_reference_records,
     "candidates": generated_shot_records},
    provider=your_local_face_feature_provider,
    base_dir=".",
    threshold=0.68,
)
```

The provider must be implemented and configured by the deployment. The repository does not prescribe a particular pretrained model because model-code and weight licenses differ, and some popular face-analysis weights have use restrictions. Check the exact model and checkpoint license before deployment.

## Report

The report includes per-shot face counts, per-face similarity, best matching approved reference, pass/review/not-compared state and an explicit statement that real-person identity recognition was not performed. Human review remains mandatory.
