#!/usr/bin/env bash
set -euo pipefail
PID_FILE="/tmp/sculta-live-workspace.pid"
LOG_FILE="/tmp/sculta-live-workspace.log"
if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
  echo "Sculta live workspace already running (PID $(cat "$PID_FILE"))."
else
  rm -f "$PID_FILE"
  : > "$LOG_FILE"
  nohup node sculta/live-workspace/server.mjs >"$LOG_FILE" 2>&1 &
  echo "$!" > "$PID_FILE"
fi
echo "Waiting for Sculta live workspace..."
python - <<'PY'
import time, urllib.request
for _ in range(30):
    try:
        with urllib.request.urlopen("http://127.0.0.1:8766/health", timeout=2) as r:
            if r.status == 200:
                print("Sculta live workspace is ready on port 8766.")
                raise SystemExit(0)
    except Exception:
        time.sleep(1)
print("Workspace startup log:")
print(open("/tmp/sculta-live-workspace.log", encoding="utf-8").read()[-6000:])
raise SystemExit(1)
PY
