# Sculta 3D Modeling Agent

This folder connects the Sculta modeling engine to this repository through a free GitHub Actions workflow.

## How it works

1. Put a Sculta-Pipe model script in `jobs/request.pipe`.
2. Commit or update that file on the `main` branch.
3. The **Sculta 3D Model Agent** workflow runs automatically.
4. It validates the geometry in strict mode and creates:
   - `model.glb`
   - `preview.png`
5. Download both from the workflow run's **Artifacts** section.

The workflow uses Sculta 0.4.6 via npm. It requires no local Blender installation, no GPU, and no API key.

## Request file

The active input is `jobs/request.pipe`. ChatGPT can author or revise this file from a natural-language modeling request, then commit it to GitHub to start the workflow.

Start scripts with `units("mm")` for millimetre-based mechanical or 3D-printing designs. Use named parts for assemblies. The workflow uses `--scene` so all named parts are exported together.

## Validation

Strict mode rejects invalid/non-watertight geometry. A failed run should be treated as a model failure, not as a finished deliverable. Inspect the workflow logs before using any output for manufacturing.

## Important limitations

- This workflow is an automated modeling/export worker, not a continuously running server.
- GitHub Actions runs only when the request file is committed or the workflow is manually started.
- ChatGPT Free cannot register a custom remote MCP app directly. Direct in-chat MCP access requires an eligible ChatGPT Business or Enterprise/Edu workspace and a reachable HTTPS MCP endpoint (or supported secure tunnel).
- The Sculta browser Studio can also be used independently at https://sculta.net/ or the registered Sculta site.

