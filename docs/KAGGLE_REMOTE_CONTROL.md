# Kaggle Remote Control

This repository can submit a private Kaggle notebook from GitHub Actions, check its run status, and retrieve output files. It uses Kaggle's official CLI; it does not require copying code into Kaggle cells.

## One-time credentials

In Kaggle, open **Settings → API** and generate an API token. In GitHub, open this repository's **Settings → Secrets and variables → Actions** and add:

- `KAGGLE_USERNAME`: your Kaggle account username (not your display name).
- `KAGGLE_API_TOKEN`: the API token generated in Kaggle.

For an existing legacy Kaggle credential, the workflow also supports `KAGGLE_USERNAME` plus `KAGGLE_KEY`. Prefer the current `KAGGLE_API_TOKEN` method for new setups. Never commit credentials to this repository or paste them into chat.

## Test the connection without starting a GPU job

1. Open the repository's **Actions** tab.
2. Select **Kaggle image pilot**.
3. Select **Run workflow**.
4. Set **Check the existing Kaggle notebook status** to true.
5. Set **Submit and run the Stable Diffusion image test on Kaggle** to false.
6. Run the workflow.

The connection check installs the Kaggle CLI on a GitHub-hosted runner, authenticates, lists your notebooks, and checks the private notebook `<KAGGLE_USERNAME>/ai-video-studio-image-pilot` if the username secret is configured. It does not request a Kaggle GPU and does not download model weights.

## Submit a notebook

The existing image-pilot workflow can submit `notebooks/kaggle_image_generation_pilot.ipynb` to Kaggle. This starts a Kaggle run and consumes Kaggle GPU quota; do not select it just to test credentials.

## Outputs and limitations

- GitHub Actions stores downloaded notebook output as an artifact named `kaggle-image-pilot-output` for seven days.
- Kaggle's notebook runtime is temporary. Keep source code and setup scripts in GitHub; treat model caches and virtual environments as disposable.
- GitHub Actions can submit a notebook, poll its status, collect logs/output, and run scripted setup. It does not attach to or control an already-open interactive Kaggle browser session.
- Do not put large model weights in GitHub. Download them on Kaggle only when there is enough disk space and network allowance.

Official references:
- Kaggle CLI kernel commands: https://github.com/Kaggle/kaggle-cli/blob/main/docs/kernels.md
- Kaggle CLI authentication: https://github.com/Kaggle/kaggle-cli/blob/main/docs/README.md#authentication
