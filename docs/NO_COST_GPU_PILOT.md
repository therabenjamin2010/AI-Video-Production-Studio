# No-cost GPU pilot: what is realistic

## Decision

Use a free hosted notebook only for a short, interactive feasibility experiment. Do not treat it as a permanent GPU server or as a remote host for the Studio dashboard.

The current best first experiment is a Kaggle Notebook with a GPU accelerator, if the account has GPU quota and hardware is available. Kaggle documents free GPU options including P100 and T4 variants, but availability, account eligibility, quotas and session limits apply. Check the live quota and accelerator shown in the account before starting.

## Why not use free Colab as the Studio server?

Google Colab's free managed runtime is designed for interactive notebook compute. Its current FAQ explicitly restricts file/media serving, remote-control services and bypassing the notebook UI to interact primarily through another web UI. Do not launch the Studio dashboard, ComfyUI web server, SSH service, or a tunnel from a free managed Colab runtime.

Colab can still be useful for ordinary notebook experiments that comply with its policies, but it is not the supported remote Studio host.

## Kaggle pilot boundaries

Use Kaggle as an interactive notebook experiment, not as an exposed application server:

- Do not expose a public dashboard, ComfyUI API, SSH endpoint or tunnel.
- Do not put GitHub, Hugging Face, cloud, or other access tokens directly in notebook cells or committed files. Use the platform's secret facility where applicable.
- Check the account's GPU quota, accelerator availability, internet setting and session limits before installing anything.
- Use only a model whose license permits the intended use; inspect model size, VRAM requirements and dependencies first.
- Stop the session when finished. Save only the outputs needed for evaluation.
- A P100/T4 notebook GPU may be suitable for small experiments, but it is not evidence that a modern video-generation model will fit or run acceptably. Do not assume a video workflow works until its exact model, VRAM, dependencies and test output are verified.

## Hugging Face ZeroGPU is not a full studio host

Hugging Face ZeroGPU provides shared GPU time for supported Spaces. Its published free-account quota is limited (currently 5 GPU minutes per day), so it may be useful to try an existing demo but is not a practical basis for generating a full film or hosting this Studio's ComfyUI pipeline.

## Safe first experiment

1. Sign in to Kaggle and create a private notebook.
2. Open notebook Settings and inspect the available GPU accelerator and quota. If no GPU is available, stop; do not purchase anything.
3. Run only a basic diagnostic cell first:

   ```python
   import platform
   print("Python:", platform.python_version())
   ```

4. Check whether a GPU is attached:

   ```bash
   !nvidia-smi
   ```

5. Record the exact GPU name and VRAM. Do not install a large video model yet.
6. Choose a small, permissively licensed image-generation checkpoint compatible with the available VRAM and framework. Review its model card and license before use.
7. Run one low-resolution image test in the notebook's own interactive workflow. This is only a compute feasibility test, not a Studio integration test.
8. Download the resulting test image and import it into the Studio project for visual review.
9. Only after a successful image test should we assess a video model. If the exact video model cannot fit, or the session is too short, stop rather than repeatedly downloading large weights.

## What this proves

A successful notebook test proves only that the selected notebook runtime can execute that specific small model test. It does not prove that the Studio dashboard can connect to Kaggle, that ComfyUI can be hosted there, that video generation will fit, or that the runtime will remain available.

The Studio's current ComfyUI smoke tests intentionally require a loopback endpoint. This is a security boundary, not a missing setting to bypass. The supported full production topology remains: Studio + ComfyUI + model files + FFmpeg on the same GPU computer, accessed from Android over a private authenticated network.

## Current recommendation

If there is no budget, first use the dashboard and production planner without GPU compute, then try one short Kaggle notebook image experiment if a GPU is available. There is currently no reliable, policy-compliant promise of unlimited free GPU video generation. Keep all spending at zero unless you explicitly decide otherwise.

## Official references

- Kaggle Notebooks: https://www.kaggle.com/docs/notebooks
- Kaggle GPU tips: https://www.kaggle.com/page/GPU-tips-and-tricks
- Google Colab FAQ and restrictions: https://research.google.com/colaboratory/faq.html
- Hugging Face ZeroGPU: https://huggingface.co/docs/hub/main/spaces-zerogpu
- Studio remote GPU deployment guide: REMOTE_GPU_DEPLOYMENT.md
