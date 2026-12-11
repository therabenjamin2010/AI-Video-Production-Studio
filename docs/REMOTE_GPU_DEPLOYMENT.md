# Remote GPU deployment from an Android control device

This guide describes the supported deployment topology for operating the Studio from an Android phone while a separate GPU computer performs open-source model inference.

## Important: where the Studio must run

For the current implementation, run **the Studio dashboard, ComfyUI, FFmpeg/FFprobe and the model files on the same GPU machine**. The Studio's ComfyUI smoke tests intentionally accept only loopback/localhost endpoints. This prevents the server from sending model and output requests to arbitrary network hosts.

That means a GitHub Codespace can be used to inspect the code or operate a separate development dashboard, but it is **not currently the supported bridge to a remote ComfyUI server**. Do not enter a public GPU endpoint into the ComfyUI server field.

The supported topology is:

```text
Android phone (browser)
        |
        | private authenticated connection
        v
GPU computer / hosted GPU instance
  - AI Video Production Studio dashboard :8765
  - ComfyUI API bound to 127.0.0.1:8188
  - compatible open-source model weights
  - FFmpeg / FFprobe
  - project files and generated media
```

The browser is only the control surface. The GPU machine does the inference and rendering.

## Before spending money

- Open-source model weights and software can be free; GPU compute, storage, data transfer and persistent disk may still cost money.
- There is no guaranteed always-free hosted GPU suitable for reliable video generation. Free notebooks and trial credits can expire, disconnect, impose session limits or prohibit persistent services.
- Since this project can be operated without a paid AI API, do not buy an API subscription for this setup.
- Do not rent a GPU until you have chosen a specific model/workflow and checked its VRAM, disk, runtime and license requirements. Start with a short low-resolution smoke test and set a strict spending limit or automatic shutdown.
- If you currently have no budget, stop at the planning/dashboard stage. Do not create a paid GPU instance just to test the interface.

## Deployment on a GPU computer or hosted GPU instance

1. Provision a Windows or Linux machine with a supported NVIDIA GPU, enough system RAM and disk for the exact model. Check the model publisher's hardware guidance; there is no universal VRAM minimum for all video models.
2. Install Python 3.11+, Git, FFmpeg and FFprobe.
3. Clone this repository onto that machine and install only the dependencies required by the selected workflow.
4. Install ComfyUI on the same machine. Keep its API bound to loopback, for example `127.0.0.1:8188`; do not expose port 8188 publicly.
5. Install the selected model weights and required custom nodes. Review the model, LoRA, custom-node and asset licenses before use.
6. Start ComfyUI and confirm it responds locally at `http://127.0.0.1:8188`.
7. From the repository root, start the Studio dashboard:

   ```bash
   python -m studio_ui.server --host 127.0.0.1 --port 8765
   ```

8. Follow the private-access section below to reach the dashboard from Android. Keep the dashboard and ComfyUI private.
9. In the dashboard, scan the model folders, validate the exact workflow, run a small image/video smoke test, and review its output before preparing production jobs.

## Private access from Android

Use a private network or access proxy that authenticates the phone before forwarding traffic to the GPU machine. One option is Tailscale:

1. Install Tailscale on the GPU computer and Android phone, sign both into the same tailnet, and approve the devices.
2. Keep ComfyUI on loopback. Do not publish port 8188.
3. Use a private HTTPS access method for the dashboard, such as Tailscale Serve, configured to proxy to the dashboard's loopback port 8765. Follow the current Tailscale documentation for the host operating system and your account's access controls.
4. Open the private dashboard URL on Android. The Studio also issues its own bearer token; retrieve it from the server log and enter it in the dashboard's Connection section.
5. Keep the tailnet restricted to your own devices. Never share the dashboard token or create a public unauthenticated funnel.

If your hosting provider supplies a private authenticated application proxy instead, use it only for dashboard port 8765 and keep ComfyUI port 8188 inaccessible from the public internet. Verify the provider's authentication, TLS, inbound firewall and port-forwarding behavior before use.

The dashboard is a development control panel, not a hardened multi-user internet service. A bearer token alone is not a substitute for a private authenticated network or access proxy. The browser page itself is served so you can enter the token; API routes require the token in the `Authorization: Bearer` header. Tokens in query strings are not accepted. Keep terminal logs private because the automatically generated token is printed there.


## Temporary authenticated browser access for a smoke test

When a private tailnet is not available, the repository includes a temporary Cloudflare Quick Tunnel launcher for short development sessions. It creates an unpredictable Studio bearer token, binds the dashboard with token authentication, and tunnels only dashboard port 8765. ComfyUI remains on loopback at 127.0.0.1:8188 and is never published.

Requirements: Linux x86-64 or ARM64, Python dependencies already installed for this repository, curl, a running local ComfyUI instance, and outbound internet access. The script downloads the Cloudflare Tunnel client to the user's home directory if it is not already installed.

From the repository root, run:

```bash
bash scripts/start_remote_studio.sh
```

The script checks ComfyUI's local `/system_stats` endpoint, starts the dashboard, checks its authenticated health endpoint, starts a temporary HTTPS tunnel, and prints a URL plus a one-time bearer token. Open the URL on Android and enter the token in the dashboard's Connection section. Keep the terminal and token private. Press Ctrl+C to stop the tunnel and dashboard.

**Security and availability limits:** a Quick Tunnel URL is public and temporary; the bearer token protects the Studio API but this is not a hardened public hosting setup. Use it only for a short, low-risk test, never for confidential projects or multi-user production. Prefer Tailscale/private authenticated access for ongoing use. The URL disappears when the process or GPU session stops. This script does not provision a GPU, install ComfyUI, download models, or make a free GPU session persistent.

## Production stage time limits

Each workflow stage has a default execution limit of 1,800 seconds (30 minutes). To change the limit for a project, add `"stage_timeout_seconds": 1800` to its project configuration. The value must be an integer from 1 to 86,400 seconds. If a stage exceeds its limit, it is marked failed and its downstream stages remain blocked until the failed stage is retried or corrected. Increase the limit only for stages whose model/runtime is expected to need longer; a timeout does not automatically mean the GPU process or remote notebook has been safely stopped.

## First real generation test

After the GPU machine is ready:

1. Open **Local model and hardware resource manager** and scan the actual model directories on the GPU machine.
2. Run the ComfyUI connection inspection and image smoke test.
3. For video, import the model's API-format workflow, validate its nodes and bindings, match the exact model filename, and run the bounded video smoke test.
4. Confirm the smoke-test output is saved on the GPU machine and can be previewed in the dashboard.
5. Prepare one short shot, inspect its prompt and settings, approve it, and execute it.
6. Check the generated file and job report before scaling up.

A successful smoke test confirms only that a small request ran and produced a structurally valid file. It does not establish cinematic quality, identity consistency, lip-sync, or acceptable production speed.

## What this setup does and does not do

**Supported:** Android browser control; local ComfyUI inference on the GPU host; local model inventory; approved generation jobs; local FFmpeg assembly; local project and output storage.

**Not provided automatically:** free GPU compute, model downloads, GPU provisioning, automatic custom-node installation, public multi-user hosting, or a secure bridge from a Codespace to a separately hosted ComfyUI server.

See also [ComfyUI setup](COMFYUI_SETUP.md), [Browser Control Panel](BROWSER_CONTROL_PANEL.md), [Local Model and Hardware Resource Manager](LOCAL_RESOURCE_MANAGER.md), and the [First-Film Acceptance Runbook](FIRST_FILM_ACCEPTANCE_RUNBOOK.md).
