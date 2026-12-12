"""Small, dependency-free client for ACE-Step service readiness and model control.

Model initialization can download large checkpoints, so it is opt-in and requires
an explicit allow_model_download=True argument. This client does not auto-load
models during dashboard startup or health checks.
"""
from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class ACEStepClient:
    def __init__(self, base_url: str = "http://127.0.0.1:8001",
                 authorization: str | None = None, timeout: float = 10.0):
        self.base_url = base_url.rstrip("/")
        if not self.base_url.startswith(("http://", "https://")):
            raise ValueError("ACE-Step base_url must use http:// or https://")
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        self.authorization = authorization
        self.timeout = timeout

    def _request(self, method: str, path: str,
                 payload: dict[str, Any] | None = None) -> Any:
        headers = {"Accept": "application/json"}
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")
        if self.authorization:
            headers["Authorization"] = self.authorization
        request = Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read()
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"ACE-Step API returned HTTP {exc.code}: {detail[:1000]}") from exc
        except (URLError, TimeoutError) as exc:
            raise RuntimeError(f"ACE-Step API is unreachable: {exc}") from exc
        try:
            return json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("ACE-Step API returned invalid JSON") from exc

    def health(self) -> dict[str, Any]:
        result = self._request("GET", "/health")
        if not isinstance(result, dict):
            raise RuntimeError("ACE-Step health response must be a JSON object")
        return result

    def models(self) -> Any:
        return self._request("GET", "/v1/models")

    def model_inventory(self) -> Any:
        return self._request("GET", "/v1/model_inventory")

    def initialize_model(self, model: str, *, allow_model_download: bool = False,
                         init_llm: bool = False, lm_model_path: str | None = None,
                         slot: int = 1) -> Any:
        """Explicitly initialize a model; this may download large model weights."""
        if not allow_model_download:
            raise PermissionError(
                "Model initialization is disabled by default because it may download large weights. "
                "Pass allow_model_download=True only when you are ready."
            )
        if not isinstance(model, str) or not model.strip():
            raise ValueError("model must be a non-empty model identifier")
        if slot not in (1, 2, 3):
            raise ValueError("slot must be 1, 2 or 3")
        payload: dict[str, Any] = {"model": model.strip(), "slot": slot, "init_llm": bool(init_llm)}
        if lm_model_path:
            payload["lm_model_path"] = lm_model_path
        return self._request("POST", "/v1/init", payload)
