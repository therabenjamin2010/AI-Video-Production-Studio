#!/usr/bin/env bash
set -euo pipefail

echo "Installing Codex CLI..."
npm install --global @openai/codex

echo "Registering Sculta MCP server..."
if ! codex mcp list | grep -qE '(^|[[:space:]])sculta([[:space:]]|$)'; then
  codex mcp add sculta -- npx -y -p sculta-3d@0.4.7 sculta-mcp
fi

echo
echo "Setup complete."
echo "Next: run 'codex login --device-auth' and finish sign-in in your browser."
echo "Then run 'codex' and ask it to create a 3D model using the Sculta skill."
