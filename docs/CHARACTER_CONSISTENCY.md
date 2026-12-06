# Character and Environment Consistency

This milestone adds reference-image img2img conditioning and optional LoRA loading to the ComfyUI adapter. It is a practical baseline for reusing approved visual assets; it does not guarantee pixel-identical identity.

## Request fields

Each visual-reference asset may define:

- `input_reference_asset_ids`: stable IDs of approved references used by this generation.
- `reference_image_filename`: one image filename already in ComfyUI's `input/` directory.
- `reference_strength`: img2img denoise amount from 0 to 1. Lower values preserve more of the source composition.
- `lora_name`: optional LoRA filename/path relative to ComfyUI's `models/loras/` directory.
- `lora_model_strength` and `lora_clip_strength`: strengths from 0 to 2.
- `consistency_profile_id`: stable ID for the approved character/environment settings profile.

Example:

```json
{
  "asset_id": "shot-mara-closeup-01",
  "subject_type": "character",
  "subject_id": "mara",
  "prompt": "Mara, same approved face, hairstyle and dark green coat; cinematic close-up",
  "negative_prompt": "different face, different hairstyle, wardrobe change",
  "input_reference_asset_ids": ["ref-character-mara"],
  "reference_image_filename": "mara-approved.png",
  "reference_strength": 0.42,
  "lora_name": "characters/mara.safetensors",
  "lora_model_strength": 0.8,
  "lora_clip_strength": 0.8,
  "consistency_profile_id": "character-mara-v1"
}
```

Copy the reference image into ComfyUI's configured `input/` folder and install the LoRA under `models/loras/`. The adapter does not upload files, train LoRAs, or download models.

## Run

```bash
python -m generation.runner build/storyboard/visual_references.json \
  --backend comfyui --checkpoint YOUR_MODEL.safetensors \
  --output build/consistency_manifest.json
```

The runner passes optional fields through to ComfyUI. Reference conditioning uses the standard `LoadImage`, `VAEEncode`, and `KSampler` img2img path. LoRA uses the standard `LoraLoader` node.

## Limits and next steps

- Img2img helps retain composition and visual cues but is not a dedicated identity-locking method.
- Strong identity across new poses and camera angles generally needs a compatible IP-Adapter/FaceID workflow, reference embeddings, or a character LoRA trained on approved images.
- Custom-node workflows differ by installation. IP-Adapter, InstantID, ControlNet and face-analysis nodes are not assumed to exist in a clean installation.
- This adapter accepts one reference image per request. Multi-reference fusion, automated face/wardrobe similarity scoring, reference approval UI, and LoRA training remain future work.
- Reuse the same approved `consistency_profile_id`, reference IDs, LoRA and appearance constraints across shots. Do not silently replace an approved reference.
- Use only images and training material you have rights and permission to use.
