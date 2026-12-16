# SVD XT reference-conditioned pilot — operator notes

The isolated pilot consists of:

- `notebooks/kaggle_svd_xt_reference_pilot.ipynb`
- `.github/workflows/kaggle-svd-xt-reference-pilot.yml`

It does not alter or reuse the Wan notebook or its Kaggle kernel. It checks for an input reference image, CUDA, GPU VRAM, disk space and the immutable Hugging Face model revision before installing inference dependencies or downloading weights. It uses image-to-video conditioning, 25 frames, 20 inference steps, a fixed seed, FP16 and CPU offload. A T4 may still fail from memory, time, or dependency incompatibility.

## Required reference image

1. Upload one image you own or have permission to use as a **private Kaggle Dataset**.
2. Attach that dataset as an input to the Kaggle notebook after it is pushed.
3. Edit `REFERENCE_IMAGE_PATH` near the top of the notebook to the exact path shown under `/kaggle/input/<dataset-slug>/<filename>`.
4. Keep the dataset private. Do not upload confidential or third-party personal images without permission.

The pilot intentionally stops before downloading model weights if the placeholder path has not been replaced or the image is missing.

## Running

After the reference image is attached and the path updated, open GitHub Actions → **Kaggle SVD XT reference-conditioned T4 pilot** → **Run workflow**. This manual trigger is intentional: it prevents a GPU job from starting before the user has attached the reference image. The workflow uses the existing Kaggle credentials stored as GitHub Actions secrets and a dedicated private Kaggle kernel.

The workflow waits for a terminal Kaggle status, recovers the report/log/ZIP, and fails unless the report proves that a non-empty video was actually generated. A failed preflight is still useful evidence and must not be described as an inference success.

## Output and acceptance

Expected outputs include `svd_xt_pilot_report.json`, `svd_xt_pilot.log`, and `svd_xt_reference_pilot_bundle.zip`. The MP4 is a single short reference-conditioned clip. Review every frame and the complete motion. One successful clip does not prove multi-shot identity continuity or production quality.

The model card and current license must be reviewed separately before any commercial use. The notebook records the model card license tag and immutable revision but cannot grant commercial rights.
