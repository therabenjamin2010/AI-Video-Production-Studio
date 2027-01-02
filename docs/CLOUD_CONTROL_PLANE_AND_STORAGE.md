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

A read-only RunPod REST API v2 adapter is now implemented. It reads `RUNPOD_API_KEY` only from the Studio server environment and uses the documented v2 API with bearer authentication. It can inspect account identity, billing balance, existing Pods, network volumes, and the GPU catalog. All requests are GET-only; responses are projected to safe dashboard fields, and API keys are never returned. The adapter does not create, update, stop, restart, terminate, attach or detach resources. It uses the v2 API rather than legacy GraphQL or REST v1.

- \`inspect_capacity()\`: read-only availability and pricing estimate.
- \`create_worker()\`: provisioning, called only after a separate explicit approval.
- \`inspect_worker()\`: health, GPU, VRAM, RAM and attached volume.
- \`stop_worker()\`: stop compute after the job; never delete storage.
- \`delete_worker()\`: destructive and requires separate approval.
- \`attach_persistent_volume()\`: verify mount identity and capacity before any write.

The control plane must never store provider API keys in project JSON or browser
local storage. Credentials belong in the cloud provider's secret manager/environment.
The dashboard only reports whether `RUNPOD_API_KEY` exists until the user selects read-only inventory. The API key remains server-side and is sent only in the Authorization header to `https://api.runpod.io/v2`.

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


## RunPod v2 read-only integration

The adapter uses the current RunPod REST API v2 endpoints:
- `GET /v2/account` and `GET /v2/billing/balance` for account and prepaid-balance visibility.
- `GET /v2/pods` for existing worker inventory and reported GPU/runtime details.
- `GET /v2/network-volumes` for existing volume inventory.
- `GET /v2/catalog/gpus` for GPU memory, availability and published hourly prices.

Configure a key with read scopes for account, billing, Pods, volumes and catalog in the Codespace/server environment as `RUNPOD_API_KEY`. Never place the key in browser storage, project JSON, GitHub source, chat, or dashboard form fields. A missing key simply leaves the live inventory disconnected. The API adapter never uses POST, PATCH, PUT or DELETE.

Official API references: [RunPod API v2 overview](https://docs.runpod.io/api-reference-v2/overview), [list Pods](https://docs.runpod.io/api-reference-v2/pods/list-pods), [list network volumes](https://docs.runpod.io/api-reference-v2/network-volumes/list-network-volumes), [GPU catalog](https://docs.runpod.io/api-reference-v2/catalog/list-gpu-types), and [account balance](https://docs.runpod.io/api-reference-v2/billing/get-the-account-balance).

## Worker, volume and dispatch boundaries

- Worker management currently means inventory and status inspection only. Start, stop, restart and terminate controls are intentionally absent.
- Volume support currently means account inventory, explicit volume-ID existence checks, and local mount verification via `STUDIO_STORAGE_ROOT`. A remote volume cannot be attached by this zero-budget integration.
- Pod inventory may show a persistent mount path and capacity without identifying the backing volume ID. The adapter therefore does not claim a volume is attached based only on matching size or path.
- Remote dispatch requests are recorded locally with a unique ID, manifest, timestamp and `waiting_for_budget` state. No request is submitted to a provider endpoint.
- `dispatch_remote_job()` is a hard-locked execution boundary. It raises a blocked error until a future, separately approved paid-execution implementation replaces it.
- The zero-dollar policy is enforced independently in the configuration, dashboard, queue planner and adapter. A configured API key does not authorize paid work.

## Current implementation boundary

The dashboard can save the architecture plan, inspect the current host, query RunPod account/billing/Pods/network volumes/GPU catalog using read-only API v2 calls, verify that a named volume exists, and initialize the predefined directory tree on an already-mounted volume after explicit confirmation. Volume identity is not inferred from a Pod's mount path or size; the adapter reports attachment as unknown unless the API provides an unambiguous identity. The dashboard also records remote dispatch requests as local manifests in `build/cloud-jobs/`, in `waiting_for_budget` state. It never submits them to RunPod. Worker lifecycle mutations, volume creation/attachment, paid job submission, model downloads, and Kaggle changes remain disabled.


## Multi-provider storage orchestrator (planning-only)

`production/storage_orchestrator.py` adds a provider-neutral placement planner and local object catalogue. It is deliberately not an upload/download client. It makes no provider network calls and cannot spend money.

### Provider roles and boundaries

| Provider | Intended role | Current policy |
|---|---|---|
| Hugging Face public Hub | Public model checkpoints and datasets whose licenses permit redistribution | Candidate only; public upload requires explicit license approval |
| Hugging Face private Hub | Private project assets | Candidate only; private quota is not assumed |
| Cloudflare R2 | Manifests, metadata and small active assets | S3-compatible candidate; 10 GB-month free Standard allowance only; no overage fallback |
| Backblaze B2 | Private backups and archived outputs | S3-compatible candidate; first 10 GB free; no overage fallback |
| TeraBox | Optional manual bulk archive | Manual-only; advertised 1 TB is not treated as guaranteed capacity; file-count and per-file limits apply |
| DeepStorage | Optional manual archive | Manual-only until free API access, quota and retention are independently verified |

Provider records are disabled by default. Credential detection is informational only; it does not enable an adapter. The status response never returns credential values. R2 and B2 credentials must be configured only in the server secret environment in a future approved integration, never in browser storage or project JSON.

### Dashboard catalogue viewer

The authenticated dashboard exposes `GET /api/cloud/storage/catalogue` and a read-only table of locally registered assets. It returns filenames, roles, privacy labels, byte sizes, SHA-256 digests, registration timestamps and the proposed provider/status. It deliberately omits absolute local paths. Missing catalogues return an empty result. Invalid schema or symlinked catalogue paths are rejected. The endpoint performs no filesystem mutation, provider request, upload, download or paid fallback.

### Placement rules

- Private production footage, project files, client assets and outputs must never be routed to a public Hugging Face repository.
- Public models/datasets require both an explicit public-privacy choice and a recorded license identifier; license permission is a user-supplied assertion, not an automated legal review.
- Manifests and small metadata prefer R2; private project assets may prefer Hugging Face private; backups/outputs may prefer B2.
- TeraBox and DeepStorage are never selected for automated transfers.
- Provider quotas are not assumed available. Every plan requires a live quota check and explicit provider enablement before a future transfer implementation.
- There is no paid fallback, automatic cross-provider replication, or arbitrary splitting of model files across unrelated providers.
- Each catalogue record stores one whole-object location plan, byte size and SHA-256. Future multipart upload must remain provider-native and preserve one logical object identity.

### Local catalogue

`register_object()` hashes an existing regular local file and records its metadata in `build/storage/catalogue.json`. It does not copy, move, upload, download or delete the source file. Public objects require a license identifier. Catalogue entries currently represent local registration plus a proposed destination, not proof of remote replication.

### Zero-spend guarantee

Monthly spend remains USD 0; all providers remain operationally disabled; uploads, downloads, account changes, paid fallback and GPU jobs remain disabled. The planner and catalogue are safe to test offline. No storage account, bucket, repository, volume or cloud machine was created by this implementation.

### Current implementation boundary

This is a policy/orchestration foundation, not yet a live multi-cloud filesystem. The next integration phase would require separately approved provider credentials, provider-specific quota and billing verification, authenticated upload/download adapters, resumable transfer handling, remote checksum verification, and UI controls. None of those actions are enabled by this change.


## Storage integrity and recovery layer

The storage control panel exposes two read-only endpoints:

- `GET /api/cloud/storage/integrity` hashes each registered local asset and compares it with its catalogue SHA-256 and byte count. File paths must resolve inside the Studio root; symlinked and escaped paths are not opened.
- `GET /api/cloud/storage/recovery-plan` turns integrity findings into advisory next steps. A missing or changed file is never overwritten, quarantined, re-downloaded or deleted.

The dashboard offers **Verify local file integrity** and **Build recovery plan**. A clean local hash confirms only the local copy; it does not prove a remote backup exists. Since provider adapters are still disabled and no remote replicas are verified, automated recovery remains disabled. No network calls, file mutations, uploads, downloads, or paid fallback are performed by this layer.


## Provider adapters, synchronization and replica recovery

The replica-aware synchronization layer is implemented in `production/storage_replication.py`.

### Provider adapters

- **Hugging Face Hub:** private/public dataset repository adapter using `huggingface_hub`; public/private privacy is checked before upload. Uploads are read back and SHA-256/size verified.
- **Cloudflare R2 and Backblaze B2:** S3-compatible adapters using `boto3`. Objects carry Studio SHA-256 metadata, are checked with `head_object`, then read back and hashed before a replica is marked verified.
- **TeraBox and DeepStorage:** remain manual-only; no automated adapter is provided.

SDKs are imported lazily only when a transfer is attempted. Planning and dashboard inventory do not require provider SDKs. The S3 adapter expects server-side credentials and endpoint/bucket configuration; Hugging Face expects a server-side token and an explicit repository ID.

### Replica registry and sync planning

- `build/storage/replicas.json` records object ID, provider, remote key/repository, privacy, SHA-256, byte size, version/ETag and verification time.
- `GET /api/cloud/storage/sync-plan` plans which registered assets need replicas without network access.
- `GET /api/cloud/storage/replicas` returns safe replica inventory.
- `GET /api/cloud/storage/replication/readiness` reports credential presence and transfer safety without revealing secrets.
- `POST /api/cloud/storage/replicate` is the future transfer entry point. It re-hashes the local source before upload and only records a replica after remote read-back checksum verification.
- `POST /api/cloud/storage/restore` requires a replica already recorded as verified, downloads to a temporary path, verifies the checksum and refuses to overwrite an existing destination.

### Recovery

The recovery planner now distinguishes local integrity from verified remote replicas. A missing or changed local file can identify an eligible verified replica as a recovery source. Actual restoration still goes through the transfer authorization gate; it never overwrites an existing file.

### Zero-spend and quota gate

The shipped `ZERO_SPEND_LOCK` remains hard-coded on. Therefore every upload and download is blocked, even if credentials, opt-in and a quota attestation are present. The adapter code additionally requires an explicit free-only quota attestation with provider, remaining bytes, `billing_disabled=true`, and an unexpired timestamp, plus a separate opt-in. This attestation is an operator-supplied declaration, not an independent provider-side quota guarantee. The provider APIs do not give this Studio a reliable universal way to prove that all future usage remains free, so the hard lock is not relaxed by this implementation.

No provider SDK was invoked, no account/bucket/repository was created, no transfer occurred, no billing setting was changed, and no paid fallback exists. The integration is implemented but intentionally dormant until a separately reviewed free-tier verification mechanism is available.
