#!/bin/sh
set -eu
PID_FILE="/tmp/ai-video-studio-ui.pid"
LOG_FILE="/tmp/ai-video-studio-ui.log"

if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
  echo "Studio dashboard process is already running (PID $(cat "$PID_FILE"))."
else
  rm -f "$PID_FILE"
  : > "$LOG_FILE"
  nohup python -m studio_ui.server --host 127.0.0.1 --port 8765 >"$LOG_FILE" 2>&1 &
  echo "$!" > "$PID_FILE"
fi

echo "Waiting for the Studio dashboard health check..."
if ! python - <<'PY'
import time
import urllib.error
import urllib.request

url = "http://127.0.0.1:8765/api/health"
for attempt in range(30):
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            if response.status == 200:
                print("Studio dashboard is ready.")
                raise SystemExit(0)
    except (urllib.error.URLError, TimeoutError, OSError):
        time.sleep(1)
print("Dashboard did not become healthy within 30 seconds.")
raise SystemExit(1)
PY
then
  echo "Startup log:"
  tail -n 60 "$LOG_FILE" || true
  rm -f "$PID_FILE"
  exit 1
fi

echo "Open the private forwarded port named: AI Video Production Studio (8765)."
echo "Dashboard is bound to loopback; Codespaces forwards the private port without a bearer token."
