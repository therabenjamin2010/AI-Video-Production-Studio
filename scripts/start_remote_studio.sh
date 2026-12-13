#!/usr/bin/env bash
# Start the authenticated Studio dashboard behind a temporary Cloudflare Quick Tunnel.
# This launcher is intended for a short smoke-test session, not persistent hosting.
# ComfyUI, FFmpeg, model weights and this repository must already be on this machine.
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${STUDIO_PORT:-8765}"
COMFY_URL="${COMFY_URL:-http://127.0.0.1:8188}"
STATE_DIR="${ROOT}/build/remote-access"
mkdir -p "$STATE_DIR"
chmod 700 "$STATE_DIR"
TOKEN_FILE="$STATE_DIR/access-token"
SERVER_LOG="$STATE_DIR/studio.log"
TUNNEL_LOG="$STATE_DIR/cloudflared.log"
PID_FILE="$STATE_DIR/studio.pid"

command -v python3 >/dev/null || { echo "Python 3 is required." >&2; exit 1; }
command -v curl >/dev/null || { echo "curl is required." >&2; exit 1; }
if ! curl --fail --silent --show-error "$COMFY_URL/system_stats" >/dev/null; then
  echo "ComfyUI is not responding at $COMFY_URL/system_stats." >&2
  echo "Start ComfyUI on this machine, bound to 127.0.0.1:8188, then retry." >&2
  exit 1
fi

if ! command -v cloudflared >/dev/null; then
  case "$(uname -m)" in
    x86_64|amd64) asset="cloudflared-linux-amd64" ;;
    aarch64|arm64) asset="cloudflared-linux-arm64" ;;
    *) echo "Unsupported CPU architecture for automatic cloudflared install: $(uname -m)" >&2; exit 1 ;;
  esac
  install_dir="${HOME}/.local/bin"
  mkdir -p "$install_dir"
  curl --fail --location --silent --show-error \
    "https://github.com/cloudflare/cloudflared/releases/latest/download/$asset" \
    -o "$install_dir/cloudflared"
  chmod 700 "$install_dir/cloudflared"
  export PATH="$install_dir:$PATH"
fi

TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
umask 077
printf '%s' "$TOKEN" > "$TOKEN_FILE"
rm -f "$PID_FILE"

python3 -m studio_ui.server --root "$ROOT" --host 127.0.0.1 --port "$PORT" --token "$TOKEN" >"$SERVER_LOG" 2>&1 &
SERVER_PID=$!
echo "$SERVER_PID" > "$PID_FILE"

TUNNEL_PID=""
cleanup() {
  if [ -n "$TUNNEL_PID" ]; then kill "$TUNNEL_PID" 2>/dev/null || true; fi
  if [ -n "${SERVER_PID:-}" ]; then kill "$SERVER_PID" 2>/dev/null || true; fi
  rm -f "$PID_FILE"
}
trap cleanup EXIT INT TERM

ready=false
for _ in $(seq 1 45); do
  if ! kill -0 "$SERVER_PID" 2>/dev/null; then
    echo "Studio dashboard exited. Last log lines:" >&2
    tail -80 "$SERVER_LOG" >&2 || true
    exit 1
  fi
  if curl --fail --silent --show-error -H "Authorization: Bearer $TOKEN" \
      "http://127.0.0.1:$PORT/api/health" >/dev/null 2>&1; then
    ready=true
    break
  fi
  sleep 1
done
if [ "$ready" != true ]; then
  echo "Studio dashboard did not become ready. Last log lines:" >&2
  tail -80 "$SERVER_LOG" >&2 || true
  exit 1
fi

cloudflared tunnel --no-autoupdate --url "http://127.0.0.1:$PORT" \
  --loglevel info --logfile "$TUNNEL_LOG" >/dev/null 2>&1 &
TUNNEL_PID=$!
URL=""
for _ in $(seq 1 90); do
  if ! kill -0 "$TUNNEL_PID" 2>/dev/null; then
    echo "Cloudflare tunnel exited. Last log lines:" >&2
    tail -80 "$TUNNEL_LOG" >&2 || true
    exit 1
  fi
  URL="$(grep -Eo 'https://[a-zA-Z0-9-]+\.trycloudflare\.com' "$TUNNEL_LOG" | head -1 || true)"
  if [ -n "$URL" ]; then break; fi
  sleep 1
done
if [ -z "$URL" ]; then
  echo "No temporary HTTPS URL appeared. Last tunnel log lines:" >&2
  tail -80 "$TUNNEL_LOG" >&2 || true
  exit 1
fi

echo
echo "STUDIO_URL=$URL"
echo "STUDIO_ACCESS_TOKEN=$TOKEN"
echo "Open the URL on Android and enter the token in the Connection section."
echo "Keep this terminal private. The token grants access to project and generation APIs."
echo "ComfyUI remains bound to loopback; only the authenticated Studio dashboard is tunnelled."
echo "Press Ctrl+C to close the tunnel and stop the dashboard."
wait "$TUNNEL_PID"
