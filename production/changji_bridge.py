"""Small, optional HTTP bridge to the external ChangJi story/shot planner.

ChangJi remains a separately installed service. This module never installs it,
downloads model weights, or starts GPU rendering. It only calls documented
HTTP endpoints after an operator supplies the service URL.
"""
from __future__ import annotations

import json
import os
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class ChangJiError(RuntimeError):
    """Raised when ChangJi is unavailable or rejects a request."""


class ChangJiClient:
    def __init__(self, base_url: str | None = None, timeout: int = 30):
        self.base_url = (base_url or os.environ.get("CHANGJI_BASE_URL", "")).rstrip("/")
        self.timeout = timeout
        if not self.base_url.startswith(("http://", "https://")):
            raise ChangJiError("Set CHANGJI_BASE_URL to the reachable ChangJi HTTP address.")

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None,
                 query: dict[str, str] | None = None) -> dict[str, Any]:
        url = self.base_url + path
        if query:
            url += "?" + urlencode(query)
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = Request(url, data=data, method=method,
                          headers={"Accept": "application/json",
                                   "Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            detail = getattr(exc, "read", lambda: b"")()
            if isinstance(detail, bytes):
                detail = detail.decode("utf-8", errors="replace")
            raise ChangJiError(f"ChangJi {method} {path} failed: {exc}. {detail}") from exc
        try:
            result = json.loads(raw) if raw else {}
        except json.JSONDecodeError as exc:
            raise ChangJiError(f"ChangJi returned invalid JSON for {path}.") from exc
        if not isinstance(result, dict):
            raise ChangJiError(f"ChangJi returned an unexpected response for {path}.")
        return result

    def create_story_outline(self, project: str, premise: str = "",
                             chapters: int = 1, overwrite: bool = False) -> dict[str, Any]:
        if not project.strip():
            raise ValueError("Project path is required.")
        if not isinstance(chapters, int) or not 1 <= chapters <= 40:
            raise ValueError("ChangJi outline chapters must be an integer from 1 to 40.")
        payload: dict[str, Any] = {"project": project, "chapters": chapters,
                                   "overwrite": overwrite}
        if premise.strip():
            payload["premise"] = premise.strip()
        return self._request("POST", "/api/story/outline", payload)

    def get_project(self, project: str) -> dict[str, Any]:
        if not project.strip():
            raise ValueError("Project path is required.")
        return self._request("GET", "/api/project", query={"path": project})

    def get_story(self, project: str) -> dict[str, Any]:
        if not project.strip():
            raise ValueError("Project path is required.")
        return self._request("GET", "/api/story", query={"path": project})

    def get_script(self, project: str, episode_id: str) -> dict[str, Any]:
        if not project.strip() or not episode_id.strip():
            raise ValueError("Project path and episode ID are required.")
        return self._request("GET", "/api/script",
                             query={"path": project, "episode_id": episode_id})

    def get_shots(self, project: str, episode_id: str) -> dict[str, Any]:
        if not project.strip() or not episode_id.strip():
            raise ValueError("Project path and episode ID are required.")
        return self._request("GET", "/api/shots",
                             query={"path": project, "episode_id": episode_id})

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/api/health")

    def create_project(self, path: str, title: str, style_line: str = "realistic",
                       orientation: str = "landscape", quality: str = "720p") -> dict[str, Any]:
        if not path.strip() or not title.strip():
            raise ValueError("Project path and title are required.")
        if style_line not in {"realistic", "anime"}:
            raise ValueError("ChangJi supports realistic or anime style lines.")
        return self._request("POST", "/api/new", {
            "path": path, "title": title, "style_line": style_line,
            "orientation": orientation, "quality": quality,
        })

    def set_premise(self, project: str, premise: str) -> dict[str, Any]:
        if not project.strip() or not premise.strip():
            raise ValueError("Project path and story premise are required.")
        return self._request("POST", "/api/project/premise",
                             {"project": project, "premise": premise})

    def understand_story(self, project: str, overwrite: bool = False) -> dict[str, Any]:
        return self._request("POST", "/api/story/understand",
                             {"project": project, "overwrite": overwrite})

    def write_missing_scripts(self, project: str, overwrite: bool = False) -> dict[str, Any]:
        return self._request("POST", "/api/script/all",
                             {"project": project, "overwrite": overwrite})

    def plan_missing_shots(self, project: str, overwrite: bool = False) -> dict[str, Any]:
        return self._request("POST", "/api/plan/all",
                             {"project": project, "overwrite": overwrite})

    def writing_status(self, project: str, lane: str = "write") -> dict[str, Any]:
        query = {"path": project}
        if lane:
            query["lane"] = lane
        return self._request("GET", "/api/script/series", query=query)
