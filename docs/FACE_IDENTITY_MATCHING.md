# Local Face Detection and Character Identity Matching

This stage adds a local face-detection adapter and a model-neutral face-embedding contract.

## Components
- `OpenCVYuNetDetector` uses OpenCV's YuNet ONNX face detector from an explicit local model file. YuNet returns face boxes and detector confidence; it does **not** identify a character.
- `FaceEmbedder` is a strict adapter contract. Supply a Python module exposing `create_embedder()`; its object must implement `embed_face(image_path, bbox)` and a `name`. It must return a non-empty numeric embedding.
- `match_character_faces` compares detected faces with approved character portrait references. It requires both a minimum similarity threshold and a margin over the second-best character. Ambiguous and unrecognized faces are not assigned an identity.

## Input
JSON contains `references` (approved `character_id` and image `path`) and `frames` (timestamp and sampled frame image path). Use multiple approved references per character to cover varied pose/lighting.

## Run
```bash
python -m quality.face_identity face_identity_input.json \
  --yunet-model models/face_detection_yunet.onnx \
  --embedder-module my_local_face_embedder \
  --threshold 0.55 --ambiguity-margin 0.05 \
  --output build/face_identity_report.json
```

Install `opencv-contrib-python` locally. The YuNet ONNX file and the face-embedding implementation/checkpoint are intentionally not bundled or downloaded. The module name is supplied by the operator; its `create_embedder()` function must return an implementation of the contract. Choose model weights with a license appropriate to your use, and calibrate thresholds on representative approved faces.

## Safety and limitations
Face similarity is probabilistic and can fail with pose, occlusion, lighting, makeup, age changes, low resolution and similar-looking cast members. A false match is possible. Do not treat this as sole evidence for identity, and require human review before changing an approved character identity. No real face model is included and no actual model inference has been run in CI; tests use deterministic fake adapters.
