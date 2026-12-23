#!/bin/sh
set -eu
# Keep an attached Codespace aligned with the latest committed main branch.
# Fast-forward only: never reset, overwrite, or discard local user changes.
REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
cd "$REPO_ROOT"
if git -C "$REPO_ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "Checking for committed Studio updates on origin/main..."
  if git -C "$REPO_ROOT" fetch --quiet origin main; then
    LOCAL_HEAD="$(git -C "$REPO_ROOT" rev-parse HEAD)"
    REMOTE_HEAD="$(git -C "$REPO_ROOT" rev-parse origin/main)"
    if [ "$LOCAL_HEAD" != "$REMOTE_HEAD" ]; then
      if git -C "$REPO_ROOT" merge-base --is-ancestor HEAD origin/main; then
        if git -C "$REPO_ROOT" merge --ff-only origin/main; then
          echo "Codespace safely fast-forwarded to the latest main commit."
        else
          echo "WARNING: automatic update skipped; local changes prevent a safe fast-forward."
        fi
      else
        echo "WARNING: local branch has diverged from origin/main; no files were overwritten."
      fi
    else
      echo "Codespace is already up to date."
    fi
  else
    echo "WARNING: could not contact origin/main; continuing with the existing checkout."
  fi
fi

PID_FILE="/tmp/ai-video-studio-ui.pid"
LOG_FILE="/tmp/ai-video-studio-ui.log"

# Stop any older Studio server still bound to the dashboard port, including
# instances launched before the PID-file launcher was introduced.
if command -v pkill >/dev/null 2>&1; then
  pkill -f '[s]tudio_ui.server' 2>/dev/null || true
  sleep 1
fi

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

# Codespaces must provide this as a Codespaces secret/environment variable.
# Check only after stopping any legacy process, so an old unauthenticated
# server cannot remain running when the new startup fails closed.
if [ -z "${STUDIO_ACCESS_TOKEN:-}" ]; then
  echo "ERROR: STUDIO_ACCESS_TOKEN is not configured. Add it as a Codespaces secret, then rebuild/restart the Codespace."
  exit 1
fi

: > "$LOG_FILE"
nohup python -m studio_ui.server --host 127.0.0.1 --port 8765 >"$LOG_FILE" 2>&1 &
echo "$!" > "$PID_FILE"

echo "Waiting for the Studio dashboard health check..."
if ! python - <<'PY'
import os
import time
import urllib.error
import urllib.request

url = "http://127.0.0.1:8765/api/health"
request = urllib.request.Request(
    url, headers={"Authorization": "Bearer " + os.environ["STUDIO_ACCESS_TOKEN"]}
)
for attempt in range(30):
    try:
        with urllib.request.urlopen(request, timeout=2) as response:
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
echo "Dashboard is bound to loopback and requires Bearer authentication."
echo "Keep port 8765 private. Its Codespaces URL remains browser-authenticated and is not a native Android endpoint."
