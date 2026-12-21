#!/bin/sh
set -eu
PID_FILE="/tmp/ai-video-studio-ui.pid"
LOG_FILE="/tmp/ai-video-studio-ui.log"

# Always restart the dashboard on Codespaces attach so newly committed API
# routes and UI code are loaded together. Only stop the process recorded by
# this Studio launcher, and verify its command before signalling it.
if [ -f "$PID_FILE" ]; then
  OLD_PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [ -n "$OLD_PID" ] && kill -0 "$OLD_PID" 2>/dev/null; then
    if tr '\000' ' ' <"/proc/$OLD_PID/cmdline" 2>/dev/null | grep -q 'studio_ui.server'; then
      kill "$OLD_PID" 2>/dev/null || true
      for attempt in $(seq 1 10); do
        kill -0 "$OLD_PID" 2>/dev/null || break
        sleep 1
      done
      if kill -0 "$OLD_PID" 2>/dev/null; then
        kill -9 "$OLD_PID" 2>/dev/null || true
      fi
    fi
  fi
  rm -f "$PID_FILE"
fi

: > "$LOG_FILE"
nohup python -m studio_ui.server --host 127.0.0.1 --port 8765 >"$LOG_FILE" 2>&1 &
echo "$!" > "$PID_FILE"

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
