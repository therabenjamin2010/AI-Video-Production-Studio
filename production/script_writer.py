"""Model-independent AI script writing engine.

Uses a local Ollama-compatible chat endpoint by default. No paid API keys or
remote provider are required. The engine never labels offline templates as AI output.
"""
from __future__ import annotations

import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from typing import Any

TASKS = {
    "idea": ("Idea Generator", "Create original, filmable story concepts."),
    "develop": ("Story Developer", "Develop a selected concept into a coherent story bible and beat outline."),
    "screenplay": ("Screenplay Writer", "Write a complete screenplay in Fountain format."),
    "episode": ("Episode Generator", "Write the next episode while preserving series continuity."),
    "edit": ("Script Editor", "Diagnose and rewrite a supplied script while preserving the author's intent."),
}


def _validate_local_endpoint(endpoint: str) -> str:
    value = endpoint.strip().rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Model endpoint must be a valid HTTP(S) URL.")
    host = parsed.hostname.lower()
    if host not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("For safety, the first version only connects to a model running on this computer (localhost).")
    return value


def build_instruction(task: str, brief: str, genre: str = "Drama",
                      format_name: str = "Feature film", length: str = "Short",
                      audience: str = "General", context: str = "",
                      production_profile: dict[str, Any] | None = None) -> str:
    if task not in TASKS:
        raise ValueError("Choose one of the supported writing tasks.")
    if not isinstance(brief, str) or not brief.strip():
        raise ValueError("Enter a story idea, brief, or script text first.")
    if len(brief) > 30000 or len(context) > 30000:
        raise ValueError("Brief and continuity context must each be 30,000 characters or fewer.")
    title, purpose = TASKS[task]
    common = (
        f"You are an experienced professional screenwriter and story editor.\n"
        f"Task: {title}. {purpose}\nGenre: {genre}. Format: {format_name}. "
        f"Target length: {length}. Audience: {audience}.\n"
        "Write original material. Avoid clichés where possible. Keep character motivations, "
        "cause-and-effect, geography, chronology and continuity consistent. Do not claim "
        "that research or factual verification was performed. Mark assumptions clearly.\n"
    )
    instructions = {
        "idea": "Return 5 distinct concepts. For each provide title, logline, premise, protagonist, goal, antagonist/obstacle, stakes, hook, and why it can sustain the selected format. End by recommending the strongest concept with reasons.",
        "develop": "Return a story bible with title, logline, theme, world, character profiles and arcs, central conflict, stakes, act structure, 10-15 ordered beats, ending, and continuity risks. Make every major turn causally motivated.",
        "screenplay": "Write the screenplay, not a summary. Use standard Fountain scene headings (INT./EXT.), visual action, character cues and dialogue. Include a clear beginning, escalating middle, climax and satisfying ending. Avoid unfilmable internal thoughts; express them through visible action or dialogue. If the brief is too broad, make sensible assumptions and list them after the screenplay.",
        "episode": "Write one complete episode in Fountain format. Start with a concise recap of relevant prior continuity, then a compelling opening, escalating A/B storylines where appropriate, a meaningful climax and a forward hook. Do not contradict the supplied series bible or previous episode summaries. End with a short continuity update and next-episode threads.",
        "edit": "First provide a concise diagnosis covering premise, structure, pacing, character motivation, dialogue, stakes and continuity. Then provide a revised version of the supplied script or requested portion. Preserve the author's core intent and identify substantial changes."
    }
    profile_instruction = ""
    if production_profile is not None:
        if not isinstance(production_profile, dict):
            raise ValueError("Production profile must be a validated object.")
        scene_seconds = int(production_profile.get("default_scene_seconds", 0))
        fps = int(production_profile.get("fps", 0))
        ratio = str(production_profile.get("aspect_ratio", ""))
        style = str(production_profile.get("custom_style_description", ""))
        profile_id = str(production_profile.get("script_id", ""))
        if scene_seconds <= 0 or fps <= 0 or ratio not in {"9:16", "16:9", "1:1"}:
            raise ValueError("Production profile has invalid timing, frame rate or aspect ratio.")
        if profile_id == "cooking-shorts-v1":
            if scene_seconds != 6 or fps != 30 or ratio != "9:16":
                raise ValueError("Cooking Shorts profile settings do not match the reviewed preset.")
            profile_instruction = (
                "\n\nSELECTED PRODUCTION PROFILE — COOKING SHORTS (MANDATORY):\n"
                "Create exactly 10 numbered scenes, each exactly 6 seconds, for a total runtime of 60 seconds. "
                "Aspect ratio 9:16; 30 fps.\n"
                "For EVERY scene provide: (1) concise scene action and ingredients/food continuity, "
                "(2) a standalone image-generation prompt, (3) a video/animation prompt, "
                "(4) natural female voiceover text, (5) specific sound effects, "
                "(6) smartphone camera movement/framing, and (7) transition to the next scene. "
                "Use authentic UGC smartphone footage in a real home kitchen, natural light, "
                "realistic food textures and consistent kitchen/props. Keep voiceover separate "
                "from visual prompts. Do not add an extra intro or outro scene.\n"
                f"Visual style: {style}\n")
        elif profile_id == "stickman-explainer-v1":
            if scene_seconds != 10 or fps != 24 or ratio != "16:9":
                raise ValueError("Stickman Explainer profile settings do not match the reviewed preset.")
            profile_instruction = (
                "\n\nSELECTED PRODUCTION PROFILE — STICKMAN EXPLAINER (MANDATORY):\n"
                "Create exactly 70 numbered scenes, each exactly 10 seconds, for a total runtime of 700 seconds "
                "(11 minutes 40 seconds). Aspect ratio 16:9; 24 fps.\n"
                "For EVERY scene provide a narration passage of 22–25 spoken words, "
                "a separate visual/animation prompt, clear visual metaphor or diagram, "
                "camera/motion direction, and transition. Use hand-inked 2D stick figures "
                "with consistent character proportions and clean light backgrounds; no photorealism "
                "or 3D. Keep narration separate from visual prompts. Number scenes consecutively "
                "from 1 to 70 and do not combine or omit scenes.\n"
                f"Visual style: {style}\n")
        else:
            raise ValueError("Unsupported production profile identifier.")
    return common + "\n" + instructions[task] + profile_instruction + "\n\nUSER BRIEF / SOURCE MATERIAL:\n" + brief.strip() + (
        "\n\nSERIES BIBLE / PRIOR EPISODE CONTINUITY:\n" + context.strip() if context.strip() else ""
    )


def validate_production_profile_output(content: str, production_profile: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return deterministic structural warnings for profile-constrained drafts."""
    if production_profile is None:
        return None
    profile_id = production_profile.get("script_id")
    expected = {"cooking-shorts-v1": 10, "stickman-explainer-v1": 70}.get(profile_id)
    if expected is None:
        raise ValueError("Unsupported production profile identifier.")
    headings = re.findall(r"(?im)^\\s*(?:#{1,6}\\s*)?scene\\s*#?\\s*(\\d{1,3})\\b[^\\n]*$", content)
    if not headings:
        headings = re.findall(r"(?im)^\\s*(\\d{1,3})[.):\\-–]\\s+[^\\n]+$", content)
    numbers = [int(value) for value in headings]
    warnings = []
    if len(numbers) != expected:
        warnings.append(f"Expected {expected} numbered scenes; detected {len(numbers)}.")
    elif numbers != list(range(1, expected + 1)):
        warnings.append("Scene numbers must run consecutively from 1 to the required final scene.")
    if profile_id == "cooking-shorts-v1":
        requirements = {
            "image prompts": r"(?i)image\\s*(?:generation\\s*)?prompt",
            "video prompts": r"(?i)video\\s*(?:/\\s*animation\\s*)?prompt",
            "voiceover": r"(?i)(?:female\\s*)?voice\\s*over|voiceover",
            "sound effects": r"(?i)(?:sound\\s*effects|\\bSFX\\b)",
            "camera direction": r"(?i)camera\\s*(?:movement|direction|framing)",
            "transitions": r"(?i)transition",
        }
        missing = [label for label, pattern in requirements.items()
                   if len(re.findall(pattern, content)) < expected]
        if missing:
            warnings.append("Not all scenes have clearly labeled: " + ", ".join(missing) + ".")
    else:
        narration_lines = re.findall(r"(?im)^\\s*(?:narration|voiceover)\\s*:\\s*(.+)$", content)
        if len(narration_lines) != expected:
            warnings.append(f"Expected {expected} labeled narration passages; detected {len(narration_lines)}.")
        else:
            invalid = [index + 1 for index, line in enumerate(narration_lines)
                       if not 22 <= len(re.findall(r"\\b[\\w’'-]+\\b", line)) <= 25]
            if invalid:
                warnings.append("Narration must contain 22–25 words in every scene; review scenes " +
                                ", ".join(map(str, invalid[:12])) + ".")
    return {"profile_id": profile_id, "expected_scene_count": expected,
            "detected_scene_count": len(numbers), "scene_numbering_valid": numbers == list(range(1, expected + 1)),
            "passed": not warnings, "warnings": warnings,
            "human_review_required": True}


def generate_script(task: str, brief: str, *, model: str = "qwen2.5:7b",
                    endpoint: str = "http://127.0.0.1:11434",
                    genre: str = "Drama", format_name: str = "Feature film",
                    length: str = "Short", audience: str = "General",
                    context: str = "", timeout: int = 900,
                    production_profile: dict[str, Any] | None = None) -> dict[str, Any]:
    """Generate text through a local Ollama-compatible /api/chat endpoint."""
    endpoint = _validate_local_endpoint(endpoint)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", model.strip()):
        raise ValueError("Model name contains unsupported characters.")
    prompt = build_instruction(task, brief, genre, format_name, length, audience, context, production_profile)
    payload = {"model": model.strip(), "stream": False,
               "messages": [{"role": "user", "content": prompt}],
               "options": {"temperature": 0.75}}
    request = Request(endpoint + "/api/chat", data=json.dumps(payload).encode("utf-8"),
                      headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(request, timeout=max(30, min(int(timeout), 1800))) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read(2000).decode("utf-8", "replace")
        raise RuntimeError(f"Local model server returned HTTP {exc.code}: {detail}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise RuntimeError("Could not reach the local model server. Start Ollama and pull the selected model first. Details: " + str(exc)) from exc
    content = result.get("message", {}).get("content", "")
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("The model returned an empty response.")
    profile_validation = validate_production_profile_output(content.strip(), production_profile)
    return {"status": "generated", "engine": "ollama_local", "model": model.strip(),
            "task": task, "task_name": TASKS[task][0], "content": content.strip(),
            "production_profile": production_profile.get("script_id") if production_profile else None,
            "profile_validation": profile_validation,
            "model_inference_performed": True,
            "usage": {key: result.get(key) for key in ("prompt_eval_count", "eval_count", "total_duration") if key in result}}


def save_script_output(root, project_id: str, task: str, result: dict[str, Any]) -> dict[str, str]:
    """Save generated text and metadata beneath the project build directory."""
    from pathlib import Path
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", project_id):
        raise ValueError("project_id must contain only safe letters, numbers, underscores or hyphens.")
    if task not in TASKS or not result.get("content"):
        raise ValueError("A valid generated result is required.")
    directory = (Path(root) / "build" / "script-writing" / project_id).resolve()
    base = (Path(root) / "build" / "script-writing").resolve()
    if not directory.is_relative_to(base):
        raise ValueError("Invalid project output path.")
    directory.mkdir(parents=True, exist_ok=True)
    stem = {"idea": "ideas", "develop": "story-bible", "screenplay": "screenplay",
            "episode": "episode", "edit": "script-edit"}[task]
    output = directory / (stem + ".md")
    metadata = directory / (stem + ".json")
    output.write_text(result["content"].rstrip() + "\n", encoding="utf-8")
    metadata.write_text(json.dumps({k: v for k, v in result.items() if k != "content"} |
                                   {"output_file": str(output.relative_to(Path(root).resolve()))},
                                   indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"output_file": str(output.relative_to(Path(root).resolve())),
            "metadata_file": str(metadata.relative_to(Path(root).resolve()))}
