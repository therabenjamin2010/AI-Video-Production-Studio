# Kaggle automation bridge

This is a controlled bridge from the Studio GitHub repository to a **private Kaggle notebook**. It does not create a permanent Kaggle server and does not connect Kaggle directly to the ChatGPT GitHub connector.

## What is automated

The manually triggered GitHub Actions workflow `.github/workflows/kaggle-image-pilot.yml`:

1. Checks out the current Studio repository.
2. Installs the official Kaggle CLI.
3. reads Kaggle API credentials only from GitHub Actions secrets.
4. Packages the versioned image-pilot notebook with private-kernel metadata.
5. Pushes the notebook to Kaggle with GPU and Internet enabled.
6. Queries the submitted kernel status.

The notebook is `notebooks/kaggle_image_generation_pilot.ipynb`. It performs one conservative Stable Diffusion 1.5 FP16 image test on GPU 0. It does not expose a server, create a tunnel, publish content, or spend money beyond any platform quota already available to the account.

## One-time account setup

1. In Kaggle, open Account settings and create an API token. Download the credentials file. Never paste the token into ChatGPT, a notebook cell, a public issue, or a committed file.
2. In GitHub, open this repository's **Settings → Secrets and variables → Actions**.
3. Add two repository secrets:
   - `KAGGLE_USERNAME`: the Kaggle username.
   - `KAGGLE_KEY`: the API key value from the downloaded Kaggle credentials file.
4. Keep the Kaggle notebook private. Do not change the workflow metadata to public.

Only add secrets if you are comfortable authorizing this repository's GitHub Actions workflow to submit notebooks to your Kaggle account. Anyone able to change and run trusted workflow code on the repository may potentially use those credentials; protect repository write access and review workflow changes.

## How to start it

1. Open the repository on GitHub.
2. Open **Actions**.
3. Select **Kaggle image pilot**.
4. Tap **Run workflow** and confirm.
5. Open the Kaggle notebook named **AI Video Studio Image Pilot** to inspect the run and outputs.

The workflow is manually triggered; it does not run on every commit. It uses a stable private Kaggle kernel ID, so later runs update that same private notebook.

## Download an existing result without rerunning the model

If the Kaggle notebook has already completed and its Output/Files panel contains generated media, use this workflow option to retrieve those files without submitting or executing the notebook again:

1. Open **Actions → Kaggle image pilot → Run workflow**.
2. Set **Export existing Kaggle output without rerunning** to true.
3. Leave **Check status** and **Run image generation** false.
4. Start the workflow. It checks that the existing notebook is COMPLETE, downloads its current output with the Kaggle CLI, and uploads a GitHub artifact named `kaggle-existing-image-output`.
5. Download the artifact from the completed GitHub Actions run.

This export-only job does not push notebook code, start a Kaggle kernel, download model weights, or use a GPU. GitHub artifacts are retained for 7 days.

## Current limitations

- ChatGPT cannot directly operate the Kaggle browser session through the GitHub connector.
- This bridge lets GitHub Actions submit a notebook to Kaggle; it is not a live bidirectional ChatGPT↔Kaggle connection.
- The workflow reports submission/status. It does not yet automatically download and import generated media into the Studio.
- Kaggle GPU availability, account quotas, internet availability, session duration and model downloads remain controlled by Kaggle.
- The image-pilot notebook downloads model weights at runtime. It can fail because of model access, upstream dependency changes, disk, GPU memory or Kaggle session limits.
- Do not use Kaggle as a public dashboard, ComfyUI server, tunnel host or persistent video-rendering server.

## Manual fallback

The notebook can still be downloaded from GitHub and imported into a private Kaggle notebook manually. The manual route does not require GitHub Actions secrets.
