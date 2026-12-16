# AI Script Writing Engine

The browser dashboard now includes a dedicated script-writing workspace with five model-powered workflows:

1. **Idea Generator** — creates multiple original concepts with loglines, protagonists, conflict, stakes and hooks.
2. **Story Developer** — expands a concept into a story bible, character arcs, act structure, ordered beats and continuity risks.
3. **Screenplay Writer** — writes a complete Fountain-format screenplay rather than a synopsis.
4. **Episode Generator** — writes an episode using a supplied series bible and prior-episode continuity.
5. **Script Editor** — diagnoses and revises a supplied script while preserving the author's intent.

## Model backend

The first provider adapter is local Ollama's chat API. It is model-independent at the application layer: the model name is selectable, and future adapters can implement the same request/result contract. A separate private Kaggle GPU workflow uses open-weight Qwen2.5-1.5B-Instruct. No paid API key is required.

On the computer that runs the Studio:

```bash
# Install Ollama from https://ollama.com
ollama pull qwen2.5:7b
ollama serve
```

The dashboard defaults to:
- Endpoint: `http://127.0.0.1:11434`
- Model: `qwen2.5:7b`

A smaller model can be selected if the computer does not have enough RAM. Model weights are not included in this repository. The Ollama server must run on the same computer as the Studio. The initial adapter intentionally rejects non-local hosts; this prevents the dashboard from becoming an unrestricted server-side URL fetcher. A remote authenticated model gateway is a future, separately secured adapter.

## Dashboard workflow

1. Open **AI Script Writing Engine**.
2. Select idea generation, story development, screenplay writing, episode writing or script editing.
3. Enter the brief. For episodic writing, supply the series bible and previous-episode continuity.
4. Generate, review and edit the draft.
5. Save edited text.
6. For a complete screenplay, choose **Send screenplay to storyboard & production**. This invokes the existing scene-to-shot planner and creates the production package.

The handoff is planning-only. It does not submit image/video jobs, synthesize dialogue or generate music/SFX. Existing per-job review and approval gates remain in force.


## Character and story continuity memory

Each project has its own saved continuity file at `build/script-writing/<project_id>/continuity.json`. The dashboard's **Character & story continuity memory** panel can load, edit and save this JSON.

The memory supports:
- Character identity, personality, motivation, goals, fears, character arc, visual description, voice, current status and established facts.
- Character-to-character relationship dynamics.
- World rules and continuity rules.
- Episode history and summaries.
- Open and resolved plot threads.

Before local model generation, the server loads the saved project memory and appends it to the supplied series context. This avoids repeatedly rebuilding the same character bible for each episode. The remote Kaggle workflow remains a separate job; paste relevant continuity into its optional context field when running remotely.

After reviewing an episode, record its identifier, canonical summary, new/open threads and resolved threads in the continuity panel. This updates the project history and thread register for the next episode.

The **Check current draft** action performs deterministic structural checks: Fountain scene headings, uppercase character-cue candidates, unregistered cues, and characters in the bible that were not detected in the draft. It flags items for human review; it does not understand every semantic contradiction or automatically decide that an absent character is an error.

### Continuity API

- `POST /api/script-writing/continuity/load` — load a project's saved continuity memory.
- `POST /api/script-writing/continuity/save` — validate and save a continuity JSON object.
- `POST /api/script-writing/continuity/check` — run structural continuity checks on a script.
- `POST /api/script-writing/continuity/record-episode` — append/update episode history and maintain open/resolved plot threads.

The memory is project-scoped and stored locally in the Studio workspace. Keep a backup of important continuity files alongside the project.

## API

- `POST /api/script-writing/generate` — call local Ollama and save generated text plus metadata.
- `POST /api/script-writing/save` — save human-edited text without running model inference.
- `POST /api/script-writing/handoff` — pass an approved screenplay draft into the scene-to-shot planner.

The generation response records `model_inference_performed: true`; manual saves record it as `false`. Outputs are stored under `build/script-writing/<project_id>/`.

## Important limits

- Local inference speed and quality depend on the selected model and the host computer's memory/CPU/GPU.
- Long screenplays may exceed the selected model's context window or output limits; write in acts or scenes and use the episode/continuity workflow for larger projects.
- The engine does not provide automatic factual verification, rights clearance, plagiarism detection or screenplay page-count guarantees. Continuity checks are structural and cannot guarantee detection of every semantic contradiction.
- AI-generated drafts require human review before production.


## Remote Kaggle GPU writing (Android-friendly, no local PC required)

A separate private GitHub Actions workflow runs script generation on a Kaggle GPU using the open-weight `Qwen2.5-1.5B-Instruct` model. It is a one-request batch job, not a persistent public API. Screenplays and episodes use a scene outline followed by **one-scene-at-a-time generation**. After each scene, the writer records a compact continuity summary before generating the next scene. The generator normalizes common Markdown-wrapped or numbered headings into Fountain format, retries a scene once if its heading is missing, and refuses to silently count an exact repeated scene. Reports compare the expected scene count with recognized Fountain headings and flag unusually short drafts, repeated headings/paragraphs, and missing closing markers. These deterministic checks improve structural reliability but do not prove semantic consistency; human review is still required.

1. In the Studio dashboard's **AI Script Writing Engine**, tap **Open remote Kaggle AI writer** (or open the [Kaggle AI Script Writer workflow](https://github.com/therabenjamin2010/AI-Video-Production-Studio/actions/workflows/kaggle-script-writer.yml)).
2. Choose **Run workflow**.
3. Select the task and enter the brief, genre, format, target length and optional continuity context.
4. Wait for the run to finish, then open its **ai-script-writer-output** artifact and download it. Extract the archive and locate the generated `.md` file.
5. Return to the Studio dashboard, choose that `.md` file under **Import screenplay or script returned by Kaggle**, and tap **Import downloaded Kaggle script**. Review/edit the text, save it, then use **Send screenplay to storyboard & production** to create the planning package.

The workflow requires the existing GitHub Actions Kaggle secrets: `KAGGLE_USERNAME` and either `KAGGLE_API_TOKEN` or `KAGGLE_KEY`. It uses the private Kaggle kernel slug `<your-kaggle-username>/ai-video-studio-script-writer`, enables GPU and internet for model download, and does not expose an inference server or tunnel. Only one script-writing job is allowed at a time.

**Quality checks:** generated reports now include word count, Fountain scene-heading count, generation-stage token usage, elapsed time and warnings for unusually short or under-structured screenplays, repeated headings/paragraphs, and missing closing markers. The console status distinguishes `PASSED` from `REVIEW_REQUIRED`. These are structural checks, not a substitute for editorial judgment or automated fact-checking.\n\n**Limits:** the 1.5B model is a compact free/open-weight starting point and may produce less polished long-form screenplays than a larger model. Multi-pass writing takes longer and Kaggle GPU availability/free quotas are not guaranteed. The remote generation runs as a separate GitHub Actions job; the dashboard opens that workflow and can import the downloaded Markdown file. Import is a user-controlled file step. A screenplay must still be reviewed before the existing storyboard/production handoff is used. Kaggle availability and free GPU quotas are not guaranteed. A previous real inference run was completed on a Tesla T4, but it produced an under-structured draft. The latest structural-repair changes still require a fresh Kaggle inference run before their output quality can be confirmed.


## Story-lock and editorial quality gate

The remote Kaggle writer now creates a structured story lock before scene generation. It records the premise, logline, ending, world and continuity rules, canonical character roster (including approved aliases), approved locations, and an ordered scene contract for every planned scene. The lock is rejected before screenplay generation if the cast is missing/duplicated, the scene count is wrong, scene numbering is invalid, or a scene references an unregistered character.

Each scene is generated against its own locked contract and the established continuity summary. The first-line Fountain heading must match the planned heading exactly. A deterministic validator checks the expected scene count, duplicate headings, character cues against the registered cast, minimum script length and scene locations. A scene introducing an unregistered character cue is rejected rather than silently accepted.

After all scenes are assembled, a separate editorial model pass reviews story fidelity, causal coherence, character consistency, continuity, scene distinction, dialogue, pacing and ending payoff. The review returns structured scores and issue lists. The quality gate rejects approval when the overall score is below 3/5, any core category is below 3/5, a critical issue is reported, or the editorial decision is not approve. The artifact still contains the draft and review report for diagnosis; production_eligible is false whenever structural or editorial flags remain.

These checks improve control and make failure visible; they do not guarantee professional writing. The compact Qwen 1.5B model may still produce weak prose, and an approved machine review is not a substitute for human editorial approval. The next Kaggle inference run is required to measure the actual output quality.


## Production-profile-aware script generation

The dashboard's script writer includes an optional **Production profile** selector. Choosing a reviewed profile loads its configuration through the server's fixed preset allowlist and passes that validated configuration into the prompt builder:

- **Cooking Shorts:** requests exactly 10 scenes × 6 seconds (60 seconds total), vertical 9:16 at 30 fps. Every scene must include a standalone image prompt, video prompt, natural female voiceover, sound effects, smartphone camera direction and transition. Food, kitchen and prop continuity must be maintained; voiceover stays separate from visual prompts.
- **Stickman Explainer:** requests exactly 70 scenes × 10 seconds (700 seconds / 11:40), landscape 16:9 at 24 fps. Every scene must include 22–25 spoken narration words, a separate hand-inked 2D stick-figure visual/animation prompt, visual metaphor or diagram, camera/motion direction and transition.

The profile is optional; general writing keeps the existing behavior. The API accepts only the two known preset identifiers and loads their configuration from the fixed server-side preset paths. The prompt builder also checks the profile's timing, frame rate and aspect ratio against the expected values for each profile. The prompt makes the requested structure explicit, but an LLM can still miss a scene-count or word-count constraint; generated drafts must be reviewed and structurally checked before handoff. Selecting a profile does not itself generate media.


After model generation, the script writer also runs a deterministic profile-output check. It splits the draft into Fountain scene blocks and checks required fields inside every individual scene, not merely their total counts across the whole screenplay. Cooking Shorts checks ACTION, IMAGE PROMPT, VIDEO PROMPT, FEMALE VOICEOVER, SFX, CAMERA MOVEMENT and TRANSITION in each of the 10 scenes. Stickman checks NARRATION (22–25 words), VISUAL/ANIMATION PROMPT, VISUAL METAPHOR, CAMERA/MOTION and TRANSITION in each of the 70 scenes. These checks add warnings to the saved generation metadata and never silently rewrite the draft. A failed check means the script needs revision before storyboard handoff; even a passed structural check still requires human review.


### Remote Kaggle profile support

The remote Kaggle writer now exposes the same optional production-profile selector in its manual GitHub Actions form. Select **Cooking Shorts** or **Stickman Explainer** when launching a screenplay/episode job. The profile overrides the ordinary length-based scene count, applies the corresponding per-scene output contract, and writes `production_profile` plus `profile_validation` into the generation report. The remote validator checks Fountain scene count/order and the profile's required labeled elements or narration word counts. Failed checks add flags and keep `production_eligible` false. The fallback scene generator also uses the selected profile's required fields, so a model failure does not silently replace a profile scene with a generic screenplay paragraph.

The Kaggle workflow remains manual-only and uses the existing private one-request GPU job. The profile selector is a writing instruction and structural QA layer, not a guarantee that the small model will produce polished creative material. Human review remains required; profile validation does not render images, video or audio.
