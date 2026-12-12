# ACE-Step API integration

The Studio includes a small standard-library client in `audio/acestep_client.py` for the ACE-Step 1.5 HTTP service.

## Start the service

Install the upstream service with `scripts/setup_acestep.sh`, then start it with `scripts/start_acestep.sh`. The default API address is `http://127.0.0.1:8001`.

## Safe readiness checks

The client can inspect the service without initializing model weights:

```python
from audio.acestep_client import ACEStepClient

client = ACEStepClient("http://127.0.0.1:8001")
print(client.health())
print(client.models())
print(client.model_inventory())
```

The health endpoint returning HTTP 200 only means the API process is alive. Check the response's `models_initialized` field and the model list before treating the service as inference-ready.

## Model initialization is opt-in

Initializing a model may download several gigabytes of weights and consume substantial RAM/VRAM and disk. The client deliberately refuses to initialize a model unless the caller explicitly sets `allow_model_download=True`:

```python
client.initialize_model(
    "acestep-v15-turbo",
    allow_model_download=True,
    init_llm=False,
)
```

Do not call this from dashboard startup, a health check, or an automatic CI job. First confirm available disk, RAM/VRAM, the intended model, network access and license. The initialization request uses the upstream documented `POST /v1/init` payload. The generation/task endpoints are not yet wired into the Studio's production orchestrator; their request/result payloads must be validated against the exact deployed ACE-Step version before connecting them.

## Current validation

The GitHub Actions startup smoke verified HTTP 200 from `/health`, parsed the OpenAPI schema and confirmed the task/model routes. Model initialization was disabled; no model weights or music were generated. The client has unit tests for health/model requests, authorization forwarding and its explicit model-download guard.
