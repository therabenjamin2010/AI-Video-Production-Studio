# Persistent ComfyUI connection — deployment design

Status: design and repository safeguards only; no tunnel, public endpoint, or GPU service has been started.

## Runtime topology

The supported topology is a private, outbound-only connection from the GPU worker to a private overlay network. ComfyUI remains bound to loopback on the GPU host:

```text
Studio dashboard (authenticated)
        |
        | authenticated Studio API
        v
Studio host / private overlay-network client
        |
        | private tailnet address; port 8188
        v
GPU worker / private overlay-network client
        |
        | loopback only
        v
ComfyUI 127.0.0.1:8188
```

Do not expose ComfyUI's port 8188 directly to the public internet. Do not use a public unauthenticated tunnel, a URL query-string token, or a token embedded in browser JavaScript.

## Why the current Kaggle smoke is not a service

`notebooks/kaggle_comfyui_gpu_install_smoke.ipynb` is intentionally a finite validation job. It installs the pinned ComfyUI revision, starts the API on loopback, checks readiness and CUDA initialization, writes a report, and terminates the server. Kaggle notebook execution is not a durable service contract. A successful smoke report therefore does not mean that a persistent ComfyUI endpoint exists.

## Recommended private transport

Use Tailscale (WireGuard-based private networking) rather than a public reverse proxy:

- Enroll the Studio host and GPU worker in the same private tailnet.
- Use separate, short-lived/ephemeral, narrowly tagged auth keys for the two hosts; never reuse a personal reusable key.
- Apply tailnet ACL/grants so only the Studio host can reach the GPU worker's TCP port 8188.
- Keep ComfyUI listening on 127.0.0.1. If the overlay client needs to publish the service, use a host-local authenticated proxy bound only to the overlay interface; do not bind ComfyUI itself to 0.0.0.0.
- Store credentials only in the host's secret store (Kaggle Secrets for the worker; Codespaces secrets or an equivalent secret store for the Studio host). Never commit them, print them, or put them in notebook output.
- Require the Studio bearer token for all Studio API routes. Do not pass Tailscale credentials to the browser.

This approach needs a Tailscale account/tailnet and authorization keys supplied through the platform secret stores. Repository automation cannot create a user's tailnet or silently authorize new devices.

## Operational lifecycle

A Kaggle worker is still a finite session. The private endpoint exists only while the worker session is alive. The Studio must detect disconnects and show an explicit unavailable state; it must not silently submit a generation job when the GPU worker is offline. Reconnection must not duplicate an in-flight prompt.

A future service controller must:
1. Verify GPU availability and disk headroom before installation.
2. Start ComfyUI on loopback and verify its API.
3. Establish the private overlay link and verify reachability from the Studio host.
4. Authenticate every request at the Studio boundary; apply an allowlist of ComfyUI paths and methods.
5. Run read-only VACE/DA3 preflight before offering a generation approval.
6. Record a heartbeat, worker identity, ComfyUI revision, and disconnect time.
7. Stop cleanly on session shutdown and never restart a GPU job automatically after a disconnect.

## Current security controls

- Studio remote API requires a bearer token when bound to a non-loopback address.
- The VACE runtime-preflight endpoint accepts only local ComfyUI at 127.0.0.1/localhost/::1 on port 8188 and performs GET-only inspection.
- The ComfyUI smoke notebook binds only to 127.0.0.1 and terminates the process.
- The current smoke workflow reuses the existing Kaggle kernel rather than submitting duplicate GPU jobs.

## Not yet deployed / verified

- No Tailscale credentials or tailnet ACLs are present in the repository.
- No persistent Kaggle worker is running.
- No private route from the Studio host to ComfyUI has been verified.
- No VACE/DA3 custom nodes or model weights have been installed.
- No MP4 upload, prompt submission, model load, inference, or generation has been performed.

## Acceptance criteria before enabling VACE generation

- Studio host can reach the worker only over the private overlay network.
- A non-member host cannot reach port 8188.
- Studio API bearer authentication is enforced.
- Worker identity and health heartbeat are visible in the dashboard.
- VACE and DA3 node schemas match the selected API workflow template.
- Required model files are present and their loadability is separately approved/tested.
- MP4 upload is tested only after explicit approval; no prompt is queued during preflight.
- A disconnect during an approved job produces a recoverable, non-duplicating state.
