#!/bin/sh
set -eu
PID_FILE="/tmp/ai-video-studio-ui.pid"
LOG_FILE="/tmp/ai-video-studio-ui.log"
if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
  echo "Studio dashboard is already running."
  echo "If the browser asks for a token, run: cat $LOG_FILE"
  exit 0
fi
nohup python -m studio_ui.server --host 0.0.0.0 --port 8765 >"$LOG_FILE" 2>&1 &
echo "$!" > "$PID_FILE"
echo "Studio dashboard is starting on forwarded port 8765."
echo "Run 'cat $LOG_FILE' to retrieve the private access token."
