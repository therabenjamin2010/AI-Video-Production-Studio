# Sculta 3D Modeling Agent

This folder connects the Sculta 3D engine to this repository through GitHub Actions. It is designed to work from a mobile browser: ChatGPT can prepare a Sculta-Pipe request and commit it, while GitHub performs the modeling in the cloud.

## Current implementation

- Sculta CLI: **0.4.7** (npm/WebAssembly)
- Runtime: GitHub-hosted Ubuntu runner + Node.js 20
- GPU / Blender / API key: not required for the core modeling workflow
- Modeling skill: `.agents/skills/sculta/SKILL.md` (official upstream skill)

## How to create a model

1. Put a Sculta-Pipe script in `sculta/jobs/request.pipe`.
2. Commit the change to `main` (or start the workflow manually from GitHub Actions).
3. Open **Actions → Sculta 3D Model Agent**.
4. Wait for the run to complete successfully.
5. Download the `sculta-3d-model` artifact from the run's Artifacts section.

**ChatGPT-to-Sculta operating bridge (configured):** When you ask ChatGPT to create or modify a 3D model, ChatGPT can author the Sculta-Pipe request and commit it to `sculta/jobs/request.pipe` using the connected GitHub integration. That commit triggers this workflow automatically. ChatGPT can then inspect the workflow result and retrieve the uploaded artifact through the connected GitHub integration. You do not need to open Codespaces or the Playground for this GitHub-based route. This is an asynchronous GitHub Actions bridge, not a live remote MCP connection to the Sculta Playground.

## Outputs

The workflow attempts to create and upload:

- `model.glb` — visualization / web 3D
- `model.stl` — mesh for 3D printing
- `model.step` — CAD exchange
- `model.3mf` — 3D printing exchange
- `model.obj` — mesh interchange
- `preview.png` — isometric preview
- `blueprint.svg` — vector engineering drawing
- `lint.json` — deterministic lint report
- `inspection.txt` — strict evaluation report with dimensions and topology
- `sculta-spec.txt` — compiled language specification used by the runner

The workflow uses strict geometry evaluation and checks that every expected output file exists before uploading the artifact. A successful workflow confirms generation and validation, but does not replace engineering review, dimensional checks, material selection, tolerances, or a physical prototype before manufacturing.

## Modeling conventions

- Begin mechanical and 3D-printing scripts with `units("mm")`.
- Give each finished assembly component a meaningful part name.
- Use `--scene` for multi-part exports so all named parts are included.
- Strict evaluation must report `WT=ok` and `NM=0` before treating the mesh as valid.
- Avoid relying on a mesh export alone as proof of fit, strength, or manufacturability.

## Current limitations and direct MCP connection

This workflow is a cloud modeling worker, not a continuously running MCP server. It is triggered by commits to the request file or manual workflow dispatch.

ChatGPT custom remote MCP connections are currently available to eligible Business and Enterprise/Edu workspaces on ChatGPT web, not the user's current Free plan or Android app. A direct MCP connection also needs a reachable HTTPS endpoint or a supported secure tunnel. The GitHub-based route therefore remains the practical no-cost way to have ChatGPT prepare models and run them in the cloud.

## Standalone Codex + Sculta agent in Codespaces

The repository's existing Dev Container has been extended with Node.js 20 and a setup script that installs Codex CLI and registers Sculta MCP:

- Dev Container configuration: `.devcontainer/devcontainer.json`
- Setup script: `.devcontainer/setup-codex-sculta.sh`
- Agent instructions: `AGENTS.md`
- Official Sculta skill: `.agents/skills/sculta/SKILL.md`

To use it from a mobile browser:

1. Open the repository on GitHub and create a Codespace from the `main` branch.
2. Wait for the Dev Container setup to finish.
3. In the Codespaces terminal, run `codex login --device-auth` and complete the browser/device-code sign-in.
4. Run `codex`. It should discover the Sculta MCP server and the installed Sculta skill.
5. Ask Codex to create a model, inspect it, and export the formats you need.

This gives you a separate Codex agent with direct Sculta MCP tools inside the cloud development environment. It is an optional second route; it is not required for the ChatGPT-to-Sculta GitHub bridge described above, and it is not the same as registering Sculta as a custom MCP app inside the ChatGPT Android app.

GitHub Free personal accounts currently include a limited monthly Codespaces allowance (120 compute hours and 15 GB-month storage); Codex on ChatGPT Free also has limited usage. No payment method is required to use the included Codespaces quota, but use stops when the included allowance is exhausted unless billing is enabled. See [GitHub Codespaces included usage](https://docs.github.com/en/billing/concepts/product-billing/github-codespaces) and [Codex plan availability](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan).

The standalone Sculta browser Studio can also be used independently. See the official [Sculta agent setup](https://sculta.net/agents) and [Sculta documentation](https://sculta3d.com/documentation/).

## Sculta live editable workspace (new)

The repository now includes a lightweight Sculta-powered editor at `sculta/live-workspace/`:

- `server.mjs` runs Sculta 0.4.7 for each edit and returns a GLB preview.
- `index.html` provides a mobile-friendly Sculta-Pipe editor and interactive 3D viewport.
- The workspace polls the public repository's `sculta/jobs/request.pipe` every four seconds. When ChatGPT commits a new modeling request through the connected GitHub integration, the open workspace fetches it and rebuilds the preview automatically.
- Codespaces exposes this page on private port **8766**, labelled **Sculta Live 3D Workspace**.

### Activate it in an existing Codespace

Rebuild the Codespace container once so the new port and startup command are applied. When it restarts, open the **Ports** tab and open **Sculta Live 3D Workspace (8766)**. The page will load the latest modeling request and show the generated model. Keep the Codespace running and the workspace page open for automatic synchronization.

This is near-live GitHub-mediated synchronization (polling every four seconds plus GitHub commit propagation), not a direct ChatGPT MCP socket or guaranteed instantaneous bidirectional editing. ChatGPT-originated edits arrive when ChatGPT commits the updated `request.pipe`; manual edits in the browser are local to that page until committed back to the repository. The Sculta model is rebuilt in the same viewport from the latest complete script.
