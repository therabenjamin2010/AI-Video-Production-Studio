# Browser Control Panel

The repository includes a lightweight, mobile-friendly browser dashboard for creating a project, building its integrated workflow, checking stage readiness, recording human approvals and running ready stages.

## Start the dashboard

From the repository root with Python 3.11+:

```bash
python -m studio_ui.server
```

Open `http://127.0.0.1:8765` in a browser. The dashboard uses only the Python standard library; the existing production engines and their optional local dependencies are installed separately.

## Launch from GitHub Codespaces

The repository includes a private-port Codespaces configuration for browser use from another device:

1. Open the repository on GitHub and create a Codespace from the `main` branch.
2. Wait for the development container to finish building. The dashboard starts automatically and forwards port `8765` privately.
3. In the Codespaces terminal, run:

   ```bash
   cat /tmp/ai-video-studio-ui.log
   ```

4. Copy the generated access token from the terminal log.
5. Open the forwarded **AI Video Production Studio** port from the Ports panel and paste the token into the dashboard's Connection section.

The Codespaces port is configured as private. Do not change it to public or share the token. Codespaces compute and usage are subject to GitHub account limits and billing settings.

## Create a project

1. Enter a project ID and film title.
2. Choose the production aspect ratio (16:9, 9:16, 1:1, 4:5, 3:2, 21:9 or custom dimensions) and visual style. Balanced hybrid is the default. The selected canvas is carried into storyboard composition prompts, image/video generation dimensions and the final film master.
3. Choose image, video and voice backends. Mock is useful for testing workflow wiring; it does not generate real media.
4. Paste a Fountain or plain-text screenplay.
5. Save the project. The dashboard writes the screenplay under `projects/<project-id>/`, saves `studio-project.json` and builds `build/studio-workflow.json`.
6. Use Advanced configuration to add local model paths, ComfyUI settings, custom video workflow templates, voice catalogs, approved casts and audio-generation options supported by the workflow builder.

## Run and review

- **Refresh project status** shows each stage's current readiness, missing inputs and dependencies.
- **Run ready stages** invokes the existing dependency-aware orchestrator. It runs only configured commands whose dependencies and inputs are ready.
- **Approve** appears only for a configured human approval gate that has reached the awaiting-approval state. The action writes the approval record configured for that stage. Review the actual assets before approving.
- Workflow state is saved to `build/studio-state.json`.

The dashboard does not skip missing files, failed dependencies or approval gates. It does not accept arbitrary shell commands from the browser.

## Android / remote browser access

The default server binds to `127.0.0.1`, which is safest for local use. To use a forwarded development port (for example, from a cloud development environment), start it with:

```bash
python -m studio_ui.server --host 0.0.0.0 --port 8765
```

When binding to a non-loopback address, the server automatically generates and prints a bearer token. Enter that token in the dashboard's Connection section. Keep the forwarded port private and do not share the token. Stop the server when finished. Do not expose this development server directly to the public internet.

## Security and limitations

- The HTTP server is a development control panel, not a hardened multi-user production service.
- Remote access is protected by a generated bearer token; use a private port forward and trusted network.
- Project screenplay and approval paths must remain inside the selected studio root.
- The UI can initiate configured local inference commands, which may consume substantial CPU, GPU, RAM and disk.
- Dashboard readiness is based on workflow files and stage state. It does not prove that an AI model produced high-quality media.
- Real image/video/audio inference still requires compatible model weights, custom nodes/workflows and local compute. Mock backends only exercise orchestration.


## Routed correction review

The review queue displays correction lanes from the current shot correction plan. In addition to image/video regeneration and audio/timeline corrections, it exposes:

- **Technical image repair:** asks for the original image path and a new output path, prepares a fingerprinted one-use approval, then asks separately before executing. The original is never overwritten. Install the optional dependency with `python -m pip install -r requirements-technical-repair.txt`.
- **Manual review:** records a reviewer, decision (`accept_for_manual_work`, `dismiss`, or `needs_more_evidence`) and notes. It does not authorize generation or editing.

These controls appear only when the current correction plan routes an asset to `technical_file_repair` or `manual_review`. Build or refresh correction briefs after running diagnostics to populate the queue. See [Technical Repair and Manual Review](TECHNICAL_REPAIR_AND_MANUAL_REVIEW.md).
