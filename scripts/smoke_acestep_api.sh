#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ACE_DIR="${ACE_STEP_REPO_DIR:-$ROOT/.external/ACE-Step-1.5}"
PORT="${ACE_STEP_API_PORT:-8001}"
LOG_FILE="${ACE_STEP_API_LOG:-$ROOT/acestep-api-smoke.log}"
REPORT_FILE="${ACE_STEP_API_REPORT:-$ROOT/acestep-api-smoke-report.txt}"
UV_BIN="${UV_BIN:-uv}"
SERVER_PID=""

cleanup() {
  if [[ -n "$SERVER_PID" ]]; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT

[[ -d "$ACE_DIR" ]] || { echo "ACE-Step source not found: $ACE_DIR" >&2; exit 2; }
command -v "$UV_BIN" >/dev/null 2>&1 || { echo "uv not found." >&2; exit 2; }
command -v curl >/dev/null 2>&1 || { echo "curl not found." >&2; exit 2; }

cd "$ACE_DIR"
export ACESTEP_NO_INIT=true
export ACESTEP_INIT_LLM=false
export ACESTEP_DEVICE=cpu
export ACESTEP_LM_BACKEND=pt
export PORT="$PORT"
export SERVER_NAME=127.0.0.1

"$UV_BIN" run acestep-api >"$LOG_FILE" 2>&1 &
SERVER_PID=$!

BASE_URL="http://127.0.0.1:$PORT"
READY=false
for attempt in $(seq 1 60); do
  if ! kill -0 "$SERVER_PID" 2>/dev/null; then
    cat "$LOG_FILE"
    echo "ACE-Step API process exited before becoming healthy." >&2
    exit 1
  fi
  if curl --fail --silent --show-error "$BASE_URL/health" -o "$ROOT/acestep-health-response.json" 2>/dev/null; then
    READY=true
    break
  fi
  sleep 5
done

if [[ "$READY" != true ]]; then
  cat "$LOG_FILE"
  echo "ACE-Step API did not become healthy within 5 minutes." >&2
  exit 1
fi

curl --fail --silent "$BASE_URL/openapi.json" -o "$ROOT/acestep-openapi.json"
python - "$ROOT/acestep-openapi.json" "$REPORT_FILE" "$PORT" <<'PY'
import json, sys
from pathlib import Path
spec = json.loads(Path(sys.argv[1]).read_text())
paths = set(spec.get("paths", {}))
required = {"/health", "/release_task", "/query_result", "/v1/models"}
missing = sorted(required - paths)
if missing:
    raise SystemExit(f"Missing expected API routes: {missing}")
report = [
    "ACE-Step API smoke: SUCCESS",
    f"Port: {sys.argv[3]}",
    "Health endpoint: HTTP 200",
    "OpenAPI schema: valid JSON",
    "Required routes: " + ", ".join(sorted(required)),
    "Model initialization: disabled for this smoke test",
    "Model weights downloaded: NO",
    "Music generated: NO",
]
Path(sys.argv[2]).write_text("\n".join(report) + "\n")
print("\n".join(report))
PY
