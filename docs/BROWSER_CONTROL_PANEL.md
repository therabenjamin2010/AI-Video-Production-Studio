# Browser Control Panel

The repository includes a lightweight, mobile-friendly browser dashboard for creating a project, building its integrated workflow, checking stage readiness, recording human approvals and running ready stages.

## Start the dashboard

From the repository root with Python 3.11+:

```bash
python -m studio_ui.server
```

Open `http://127.0.0.1:8765` in a browser. The dashboard uses only the Python standard library; the existing production engines and their optional local dependencies are installed separately.

## Launch from GitHub Codespaces (Android-friendly)

Use this when you want to open the Studio dashboard in your phone browser without installing Python or copying source code onto the phone.

1. Open the [Studio repository](https://github.com/therabenjamin2010/AI-Video-Production-Studio) while signed in to GitHub.
2. Open the green **Code** menu, choose **Codespaces**, then **Create codespace on main**. You can also open the [Codespaces creation page](https://github.com/codespaces/new?repo=1485286265&ref=main).
3. Before starting the dashboard, configure `STUDIO_ACCESS_TOKEN` as a Codespaces secret/environment variable. Use a strong randomly generated value and never commit it, paste it into source files, or include it in screenshots. The startup script now fails closed if this secret is absent. The server reads the environment variable and does not print its value.
4. Wait for the container to build and the authenticated health check to pass. The server binds to loopback (`127.0.0.1`) and requires a Bearer token.
5. Open the **Ports** tab in the Codespaces panel. Find port `8765`, labelled **AI Video Production Studio**, and keep its visibility **Private**.
6. Enter the same secret in the dashboard's **Studio access token** field, then tap **Refresh project status**.

**Native Android limitation:** a private Codespaces forwarded URL is protected by GitHub's browser-oriented sign-in boundary. Do not assume the native Android app can access it using only an HTTP Bearer header. Do not make the port public to work around this. A separate, verified HTTPS/VPN access path is still required before Android live integration testing.

If the dashboard does not appear, run `bash .devcontainer/start-studio.sh` in the terminal, then refresh the forwarded port. To inspect startup errors, run `tail -n 60 /tmp/ai-video-studio-ui.log`.

**Important limits:** check your GitHub Codespaces allowance and billing settings before creating a Codespace; stop or delete it when finished. Codespaces is suitable for the dashboard and offline planning demo, not the Studio's real video inference. The current Wan/ComfyUI generation path needs the dashboard, ComfyUI, model files and FFmpeg on the same GPU machine. A Codespace does not provide that GPU setup automatically.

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

When binding to a non-loopback address, configure `STUDIO_ACCESS_TOKEN` or pass an explicit `--token`. Automatically generated tokens are printed once; configured credentials are redacted from logs. Do not expose this development server directly to the public internet. Keep the forwarded port private and do not share the token. Stop the server when finished. Do not expose this development server directly to the public internet.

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
