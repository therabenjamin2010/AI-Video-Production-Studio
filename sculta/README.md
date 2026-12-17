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

ChatGPT can write the script from a plain-language request and commit it to the repository using the connected GitHub integration. The workflow then starts automatically.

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

The standalone Sculta browser Studio can also be used independently. See the official [Sculta agent setup](https://sculta.net/agents) and [Sculta documentation](https://sculta3d.com/documentation/).
