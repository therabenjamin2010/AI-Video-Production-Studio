# Automatic scene-to-shot production planner

The Studio now has a single planning entry point that connects the existing screenplay parser, storyboard planner, character/environment bibles, visual-reference planner, AI Director cues, visual-style system, aspect-ratio resolver, and character voice workflow.

## Dashboard

Open the Studio dashboard and use **Automatic scene-to-shot production planner**. Enter a safe project ID, title, screenplay, aspect ratio, visual style and frame rate, then build the package. The latest package can be loaded again by project ID.

## Output

Each project is written to `build/scene-to-shot/<project_id>/` and includes:

- `production_package.json` — consolidated project, scene, shot, style, canvas, continuity and production plan.
- `scenes.json` / `shots.json` — ordered breakdown and draft shot specifications.
- `characters.json` / `environments.json` / `visual_references.json` — identity and location bibles plus reusable reference-sheet prompts.
- `voice_assignments.json` / `dialogue_requests.json` — one stable voice identity per character and one request per dialogue block when a cast is supplied.
- `shot_timeline.json` — cumulative scene/shot timing.
- `generation_jobs.json` — paired image-keyframe and video-clip job specifications for every shot.
- `audio_plan.json` — scene music slots and shot sound-effect/ambience cues.
- `continuity_report.json` — current deterministic continuity checks.

## API

```http
POST /api/scene-to-shot/plan
Content-Type: application/json
```

Required fields: `project_id`, `title`, and `screenplay_text`. Optional fields include `visual_style`, `aspect_ratio`, `fps`, `shots_per_scene`, and custom canvas dimensions. A `voice_cast` object can be supplied with the same `assignments` structure used by `voice.casting`; each assignment needs a character ID and voice profile with a stable `voice_id`. Profiles not yet approved are marked for audition/review, not synthesized.

```http
GET /api/scene-to-shot/latest?project_id=my-film
```

## Safety and current limits

- This is a planning/asset-manifest pass. It does not call image, video, TTS, sound-effect or music inference.
- Image and video job specs remain `planned_not_submitted`. They must be reviewed and individually prepared/approved through the unified generation launcher; no bulk inference starts automatically.
- Voice IDs are looked up once per character and reused across dialogue lines. Missing assignments are explicitly reported. Piper synthesis still requires an approved cast and installed local model.
- Music and sound cues are planning slots only. Existing local audio may be matched later through the licensed asset catalog; unmatched cues need a supplied, properly licensed asset.
- Character/environment visual consistency is represented through reference IDs, prompt conditioning and continuity metadata. It is not a guarantee of identical generated faces or sets; local visual QC and human review remain necessary.
- The screenplay parser is convention-based and deterministic. Review scene boundaries, character cues, dialogue and shot prompts before generation.
- Aspect-ratio selection sets a consistent canvas and model-friendly image/video dimensions. A particular model workflow may impose its own supported sizes; validate the workflow and run its smoke test before video generation.
