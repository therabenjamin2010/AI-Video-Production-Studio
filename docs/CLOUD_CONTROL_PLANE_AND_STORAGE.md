# Hybrid Cloud Control Plane and Persistent Storage

## Status and safety boundary

This is a zero-spend architecture plan. The control panel and configuration are local
Studio features only. No provider API credentials are read, no cloud resources are
created, no GPU worker is started, no model weights are downloaded, and no existing
Kaggle session is changed. Paid compute remains disabled in the saved configuration.

The feature is developed on \`feature/automatic-ai-first-routing\`; it must not be
merged into \`main\` without separate approval.

## Control-plane responsibilities

1. Keep provider selection separate from the engine router.
2. Maintain a persistent job manifest and explicit job state transitions.
3. Enforce a zero-dollar budget lock until an operator separately authorizes paid work.
4. Check storage capacity, GPU VRAM, system RAM and worker health before dispatch.
5. Use one GPU worker by default; no simultaneous heavy model loads on a single GPU.
6. Persist checkpoints and outputs before releasing a worker.
7. Never stop, restart or alter Kaggle sessions.

### Job lifecycle

\`planned -> queued -> waiting_for_budget -> waiting_for_worker -> preflight -> running -> checkpointing -> validating -> completed\`

Failures are recorded as \`failed\` with a resumable checkpoint reference when one exists.
Cancellation is explicit. A retry reuses verified inputs and checkpoints rather than
silently restarting a complete render.

## Provider adapter contract

The RunPod adapter scaffold is now present. It reports local readiness and detects (without exposing) an optional `RUNPOD_API_KEY` environment variable. It deliberately makes no network request, reads no provider account data, and cannot provision or start workers. Provider capacity, pricing and worker inspection remain unimplemented. The future adapter must implement:

- \`inspect_capacity()\`: read-only availability and pricing estimate.
- \`create_worker()\`: provisioning, called only after a separate explicit approval.
- \`inspect_worker()\`: health, GPU, VRAM, RAM and attached volume.
- \`stop_worker()\`: stop compute after the job; never delete storage.
- \`delete_worker()\`: destructive and requires separate approval.
- \`attach_persistent_volume()\`: verify mount identity and capacity before any write.

The control plane must never store provider API keys in project JSON or browser
local storage. Credentials belong in the cloud provider's secret manager/environment.
The dashboard only reports whether `RUNPOD_API_KEY` exists; it never returns its value.

## Persistent storage contract

Set \`STUDIO_STORAGE_ROOT\` on the production worker to the mounted persistent volume.
The Studio falls back to \`studio_storage/\` under its project root for local development.
The fallback is not a substitute for a cloud persistent volume. The dashboard now offers an explicit initializer, but it refuses the local fallback, relative paths, symbolic links and non-mounted directories. It preflights the full directory tree before creating anything, preserves existing files, and writes a `.studio-storage.json` ownership marker. Initialization creates only the six predefined directories; it does not provision or mount a volume.

| Directory | Target allocation | Contents |
|---|---:|---|
| \`models/\` | 650 GB | Shared, versioned model checkpoints |
| \`engines/\` | 100 GB | Engine runtimes and dependencies |
| \`assets/\` | 150 GB | GLB, textures, references, source assets |
| \`projects/\` | 50 GB | Project manifests, scripts, approvals |
| \`outputs/\` | 50 GB | Renders, audio, exports, QC |
| \`staging/\` | 100 GB | Temporary downloads and extraction |
| **Total** | **1,100 GB** | Planning allocation |

The prior 1TB target was insufficient for the previously proposed allocation (350+300+150+100+100 GB totals 1,000 GB). The control plane therefore uses a 1.1TB target with headroom. Capacity must be verified against provider billing and volume increments before purchase.

### Model registry requirements

Each checkpoint entry should record: engine, model ID, exact revision, filename, byte size,
SHA-256, license, source URL, expected VRAM, expected system RAM, precision, quantization,
download status and verification status. A model is reusable only after checksum verification.
Use one canonical copy per model revision; workers mount/read it instead of duplicating it.

### Cache and cleanup rules

- Keep approved checkpoints and project assets on persistent storage.
- Download to \`staging/\`, verify checksum, then atomically promote to \`models/\`.
- Do not delete model weights automatically.
- Clean only temporary files with a matching Studio-generated manifest and a completed job.
- Keep outputs and checkpoints until a retention policy is approved.
- Reserve free space before extraction; account for archive + extracted + temporary copies.
- Do not assume GPU VRAM release changes disk usage.

## Machine profile

Initial target: L40S-class 48GB VRAM, 128GB RAM, 24 CPU cores, 1.1TB persistent volume.
Upgrade profiles: A100 80GB or RTX Pro 6000 96GB. These are targets, not verified
availability guarantees. The scheduler must inspect the actual machine and model
requirements rather than assume that all engines fit.

## Zero-budget behavior

- Monthly compute budget: USD 0.
- Paid compute authorization: false.
- GPU job execution: disabled.
- Provider adapter: disabled.
- No provisioning, downloads or inference.
- Local CPU planning, Sculta lightweight geometry, Three.js browser rendering and
  read-only inventory may continue where the host supports them.

## Operational sequence when funding is approved

1. Confirm provider, region, pricing, storage class and data-transfer charges.
2. Create persistent storage independently of the GPU worker.
3. Attach it and verify mount identity, read/write access and free capacity.
4. Initialize the directory tree and model registry.
5. Install lightweight runtimes.
6. Download one approved model at a time, verify checksums and record exact revisions.
7. Run non-production compatibility tests.
8. Enable a single GPU worker and enforce explicit job approvals.
9. Validate checkpoint recovery, output persistence and worker shutdown.
10. Review measured quality, speed and per-minute cost before scaling.

## Current implementation boundary

The dashboard can save the architecture plan, inspect the current host, check local provider-adapter readiness, and initialize the predefined directory tree on an already-mounted persistent volume after explicit confirmation. It does not contact RunPod, provision machines, mount remote volumes, create cloud workers, dispatch remote GPU jobs, download models or alter Kaggle. Provider account/capacity inspection and remote job execution remain future work and require provider-specific API integration and separate authorization.
