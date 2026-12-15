# External Script and Storyboard Engine Evaluation

Date: 2026-12-15
Status: Evaluation complete; first HTTP adapter and mock-server tests committed; live ChangJi connection not yet configured.

## Decision

Use **ChangJi as the first engine to integrate and evaluate**, behind an adapter boundary. Do not copy its entire application into this repository and do not replace the existing production dashboard. Keep the Studio as the product shell and retain its own media pipeline, approvals, audio tools, visual-style controls, aspect-ratio controls, and final delivery checks.

ChangJi is the strongest match found for the requested already-built automatic story-to-screenplay-to-shot-plan workflow. Its documented stages include story outline, chapter writing, character/location understanding, screenplay writing, and storyboard shot planning. Its shot table carries shot size, camera move, duration, dialogue line, and character/location references. It also has a documented HTTP API and long-running job stream.

Repository: https://github.com/changji-ai/ChangJi
License: Apache-2.0 for ChangJi software. Model weights and third-party components retain their own separate terms; each selected model must be checked before commercial use.

## Candidate comparison

| Candidate | What it provides | License / runtime | Decision |
|---|---|---|---|
| ChangJi | Full story outline, chapters, screenplay, storyboard/shot table, character and location bible, speech, image/video generation and assembly | Apache-2.0 software; C++17/CMake; model weights separate; local GPU or remote OpenAI-compatible LLM | Primary integration candidate |
| StoryBored | Visual storyboard board, scene/shot cards, take gallery, approvals, ComfyUI image/video rendering, animatic export; optional script breakdown | MIT; Python 3.11+, Node 20+, ComfyUI; optional OpenAI-compatible LLM | Possible later UI/board reference, not first integration |
| Coverage | Screenwriting workspace and outlining | License and deployability need a separate source audit | Do not integrate yet |
| Existing Studio pipeline | Fountain/plain-text screenplay parsing, character/environment bibles, deterministic scene/shot scaffolding, voice briefs and continuity records | Already in this repository; parser/planner are not generative AI | Keep as fallback/import path, not the primary automatic writer |

## Why ChangJi first

1. It already performs the requested sequence instead of requiring us to build a new screenplay writer.
2. It has a structured shot table rather than handing unstructured prose between stages.
3. It documents continuity support through a character/location asset library and code-assembled appearance descriptions.
4. It exposes an HTTP API and job stream, making a separate adapter possible without merging two codebases.
5. Its Apache-2.0 software licence permits modification and commercial redistribution subject to preserving notices and licence terms.

## Important constraints and risks

- ChangJi is a young project. Its public repository page showed a small community footprint at evaluation time. Treat it as a candidate requiring integration tests, not as a proven production dependency.
- It is a C++17/CMake application with GPU inference components. A Kaggle T4 or other remote GPU may be suitable for some models, but no compatibility claim is made until the exact model catalogue, VRAM requirements, and a real run are checked.
- Its own README says language, image, video and speech model weights are separate downloads and have their own terms. Apache-2.0 does not automatically license model weights or generated assets.
- ChangJi supports a remote OpenAI-compatible language model, which may allow story/script/shot planning on a machine without a local GPU. That still requires a reachable endpoint; no paid API is assumed.
- StoryBored requires Python 3.11+, Node 20+, and ComfyUI. It is useful as a visual storyboard product, but it would add another application and does not remove the need for a compatible LLM or GPU for automatic generation.
- This Studio currently has no root project-wide licence. Do not redistribute the combined Studio commercially until its own licence and all dependency/model terms are audited.

## Integration design

Create a narrow adapter in this repository rather than importing the entire ChangJi source tree:

1. Studio creates a project request using its existing project settings (genre, target duration, aspect ratio, visual style, and continuity brief).
2. Adapter connects to a configured ChangJi HTTP endpoint and creates/continues a ChangJi project.
3. Adapter invokes the story outline, chapter/script, and storyboard planning operations through the documented API once their exact request/response contracts have been verified from ChangJi source.
4. Adapter reads the structured shot table and converts it into the Studio's existing project, scene, shot, character, location, voice, and continuity schemas.
5. Studio presents the resulting screenplay and storyboard for human review and approval.
6. Only approved shots enter the existing generation, audio, assembly, and final review pipeline.
7. If ChangJi is unavailable, the Studio's existing screenplay import and deterministic storyboard planner remain available as a fallback.

## Compatibility mapping to preserve

- Project format and aspect ratio remain controlled by the Studio.
- Visual style remains a Studio-level production setting and is passed into shot prompts as a style brief; it must not be silently overwritten by the external engine.
- Character identity, approved voice profiles, locations, and continuity IDs must map into the Studio's schemas.
- Dialogue and speaker identity must map to existing voice assignment records.
- Sound effects and background music remain handled by the Studio audio pipeline unless an explicit, reviewed ChangJi audio export is added later.
- Every imported record must retain source-engine provenance and the original external ID for traceability.

## Required acceptance tests before enabling it

- API health and authentication/error handling.
- Create project, outline, script and storyboard with a fake ChangJi HTTP server.
- Import a multi-scene shot table and preserve order, duration, dialogue, characters, locations, camera movement and shot size.
- Reject malformed or incomplete external records without losing the existing project.
- Idempotent re-import: retrying the same external job must not duplicate scenes or shots.
- Cancellation and timeout handling for long-running jobs.
- Verify no model inference is claimed unless actual generated media artifacts are present.
- Run one real, small story/script/shot-plan job before enabling the integration by default.

## Current implementation status

- Candidate repositories and software licences reviewed.
- ChangJi selected as primary integration candidate.
- Integration branch created.
- No ChangJi source code copied into this repository.
- No remote engine has been configured or contacted.
- No AI story, screenplay, image, or video has been generated by this integration yet.


## Adapter implementation added (2026-12-15)

- Added `production/changji_bridge.py`, an optional standard-library HTTP client controlled by `CHANGJI_BASE_URL`.
- Added `tests/test_changji_bridge.py`, which exercises the adapter against a local mock HTTP server (no network service, API key, or model inference required).
- The adapter currently wraps the verified ChangJi routes: `GET /api/health`, `POST /api/new`, `POST /api/project/premise`, `POST /api/story/understand`, `POST /api/script/all`, `POST /api/plan/all`, and `GET /api/script/series`.
- This is an API client foundation, not yet an end-to-end storyboard import. The next step is to verify the exact ChangJi project/shot response schemas and map them into Studio project/scene/shot records. Do not enable it in the production UI until that mapping and round-trip tests pass.
- The repository's Python test workflow currently runs on pull requests targeting `main`; this branch must be opened as a pull request to run the complete CI suite. The mock-server tests have been added but are not yet confirmed passing in GitHub Actions.

## Studio import integration (2026-12-15)

- Added `production/changji_import.py` to map ChangJi's actual read-only `/api/project`, `/api/story`, `/api/script`, and `/api/shots` records into the Studio's `scene.schema.json` and `shot.schema.json` shapes.
- The mapper handles the actual `/api/shots` response envelope (`{shots: [...], shots_stale, duration_s}`), the `char_ids` array, nullable speaker IDs, and asset IDs/names returned by `/api/project`.
- Added `production/changji_import_service.py` to fetch each existing episode's script and shot list and save a review-only package under `build/scene-to-shot/<project_id>/`.
- Added `POST /api/changji/import` and dashboard controls in the scene-to-shot workspace. The Studio server must be able to reach ChangJi using `CHANGJI_BASE_URL`; the ChangJi project folder path is local to the machine running ChangJi.
- The importer refuses to overwrite an existing package unless `overwrite=true` is explicitly provided.
- The package contains the scene/shot files, timeline, image/video job specifications, and audio/voice follow-up requirements. Jobs are marked `planned_not_submitted`; no inference or approval is started.
- ChangJi's `/api/shots` read-only response does not export its internal SFX/BGM cues, so the import warns that sound design must be completed in the Studio. Speaking characters receive unassigned voice placeholders, not invented approved voices.
- Added mock tests for the bridge, the real ChangJi response shape, mapping, and package import. The dashboard/API integration CI run is being checked on the latest branch commit.

## Kaggle deployment assessment

- ChangJi publishes a Linux x64 CPU archive (~36 MB) and a CUDA archive (~488 MB) on its fixed `release` tag. The CPU binary can still perform story/script/shot planning using a remote OpenAI-compatible LLM endpoint; GPU video/image rendering is not required for this first storyboard-only trial.
- ChangJi documents `CHANGJI_LLM_BASE_URL`, `CHANGJI_LLM_MODEL`, and `CHANGJI_LLM_API_KEY` as the remote LLM configuration variables. Its software binary is Apache-2.0; the selected Qwen/Ollama model weights have separate terms.
- A possible no-paid-API experiment is to run the ChangJi CPU binary and a local open-weight Qwen 7B endpoint in one Kaggle GPU session, then export the project to the Studio. This is a deployment proposal only: no Kaggle ChangJi session has been started, no model downloaded for this trial, and no live inference has been verified.
- Prefer this single-session export approach for the first real test over exposing a long-lived public API tunnel. It reduces connectivity and credential exposure and fits Kaggle's temporary session lifecycle.