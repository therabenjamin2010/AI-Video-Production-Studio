"""Rule-based AI-director planning layer for creative decisions and review cues.

This module is deliberately transparent and deterministic. It turns screenplay
signals into editable director recommendations; it does not call an LLM or
pretend to understand visual footage.
"""
from __future__ import annotations
import argparse, json, re
from pathlib import Path
from typing import Any

MOOD_TERMS = {
    "fear": {"fear", "afraid", "terrified", "panic", "scream", "threat", "danger"},
    "suspense": {"mystery", "strange", "secret", "shadow", "unknown", "whisper", "footstep"},
    "sadness": {"cry", "tears", "grief", "loss", "death", "lonely", "goodbye"},
    "joy": {"laugh", "smile", "celebrate", "happy", "joy", "victory"},
    "romance": {"love", "kiss", "tender", "romantic", "embrace"},
    "anger": {"angry", "rage", "furious", "shout", "slap", "fight"},
}
LIGHTING = {
    "night": "Motivated low-key lighting; preserve readable facial detail and practical-light direction.",
    "dawn": "Soft directional dawn light with restrained cool-to-warm transition.",
    "dusk": "Low-angle warm dusk light with controlled shadow continuity.",
    "day": "Natural motivated daylight; keep exposure and shadow direction consistent.",
}
SOUND_RULES = (
    ({"rain", "storm", "thunder", "rainwater"}, "ambience", "Rain and distant storm ambience"),
    ({"door", "opens", "slams", "knock", "knocking"}, "sound_effect", "Door movement or knock"),
    ({"walk", "walks", "walking", "footstep", "steps", "run", "runs"}, "sound_effect", "Character footsteps"),
    ({"wind", "breeze", "gust"}, "ambience", "Wind ambience"),
    ({"engine", "car", "vehicle", "motorcycle", "drives"}, "sound_effect", "Vehicle engine movement"),
    ({"glass", "shatter", "smash", "breaks"}, "sound_effect", "Glass breaking"),
    ({"water", "splash", "river", "waves"}, "ambience", "Water ambience"),
)
TOKEN = re.compile(r"[a-z0-9]+")

def _words(value: Any) -> set[str]:
    return set(TOKEN.findall(str(value or "").lower()))

def infer_mood(scene: dict[str, Any]) -> tuple[str, float]:
    words = _words(" ".join(str(scene.get(k, "")) for k in ("summary", "action", "slugline", "mood")))
    scores = {mood: len(words & terms) for mood, terms in MOOD_TERMS.items()}
    mood, score = max(scores.items(), key=lambda item: item[1])
    if score == 0:
        return "neutral", 0.0
    return mood, round(score / max(1, len(words)), 3)

def _sound_cues(scene: dict[str, Any], shot: dict[str, Any]) -> list[dict[str, str]]:
    words = _words(" ".join((str(scene.get("summary", "")), str(scene.get("action", "")),
                             str(shot.get("visual_action", "")))))
    cues = []
    for terms, kind, description in SOUND_RULES:
        if words & terms:
            cues.append({"kind": kind, "description": description})
    return cues

def build_director_plan(scenes: list[dict[str, Any]], shots: list[dict[str, Any]]) -> dict[str, Any]:
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("at least one scene is required")
    scene_map = {}
    for scene in scenes:
        sid = scene.get("scene_id")
        if not isinstance(sid, str) or not sid or sid in scene_map:
            raise ValueError("scene IDs must be non-empty and unique")
        scene_map[sid] = scene
    shot_ids, grouped = set(), {}
    for shot in shots:
        shot_id, scene_id = shot.get("shot_id"), shot.get("scene_id")
        if not shot_id or shot_id in shot_ids:
            raise ValueError("shot IDs must be present and unique")
        if scene_id not in scene_map:
            raise ValueError(f"shot {shot_id} references unknown scene {scene_id}")
        shot_ids.add(shot_id)
        grouped.setdefault(scene_id, []).append(shot)
    scene_plans, shot_plans, review_flags = [], [], []
    for scene in scenes:
        sid = scene["scene_id"]
        mood, confidence = infer_mood(scene)
        time = str(scene.get("time_of_day", "unspecified")).lower()
        lighting = LIGHTING.get(time, "Use motivated, scene-consistent lighting; confirm source and direction during art review.")
        dialogue = scene.get("dialogue_blocks", [])
        if not isinstance(dialogue, list):
            raise ValueError(f"scene {sid}: dialogue_blocks must be a list")
        scene_plans.append({
            "scene_id": sid, "dramatic_mood": mood, "mood_signal_confidence": confidence,
            "director_intent": f"Play the scene with a {mood} dramatic tone; prioritize clear geography, readable action and motivated performance.",
            "lighting_direction": lighting,
            "performance_direction": " ".join(sorted({str(d.get("parenthetical", "")).strip() for d in dialogue if d.get("parenthetical")})) or "Naturalistic performance; keep delivery consistent with the approved character voice profile.",
            "music_direction": f"{mood} underscore; keep dialogue intelligible and leave space for important sound effects.",
            "review_required": True,
        })
        ordered = sorted(grouped.get(sid, []), key=lambda x: x.get("order", 0))
        if not ordered:
            review_flags.append({"scene_id": sid, "severity": "warning", "code": "NO_SHOTS", "message": "Scene has no storyboard shots."})
        for index, shot in enumerate(ordered):
            camera = shot.get("camera", {})
            cues = _sound_cues(scene, shot)
            if not camera:
                review_flags.append({"scene_id": sid, "shot_id": shot["shot_id"], "severity": "warning",
                                     "code": "CAMERA_UNSPECIFIED", "message": "Camera plan requires director review."})
            shot_plans.append({
                "shot_id": shot["shot_id"], "scene_id": sid, "order": shot.get("order", index + 1),
                "dramatic_mood": mood, "camera_rationale": shot.get("purpose", "Establish clear visual storytelling."),
                "lighting_direction": lighting,
                "continuity_instruction": "Match approved character identity, wardrobe, props, screen direction and location geography; change only when scripted.",
                "sound_cues": cues,
                "transition_intent": "Maintain spatial and temporal continuity; use a motivated cut unless the director approves another transition.",
                "review_required": True,
            })
    return {"schema_version":"1.0.0", "planning_mode":"transparent_rule_based",
            "model_inference_performed":False, "scenes":scene_plans, "shots":shot_plans,
            "review_flags":review_flags,
            "limitations":["Mood and cue inference use keyword rules, not semantic model reasoning.",
                           "Recommendations require director review and do not analyse generated footage.",
                           "No images, audio or video are generated by this planning module."]}

def main() -> None:
    p=argparse.ArgumentParser(description="Create an editable rule-based director plan.")
    p.add_argument("scenes",type=Path); p.add_argument("shots",type=Path)
    p.add_argument("--output",type=Path,default=Path("build/director_plan.json"))
    a=p.parse_args()
    plan=build_director_plan(json.loads(a.scenes.read_text(encoding="utf-8")),
                             json.loads(a.shots.read_text(encoding="utf-8")))
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(plan,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(f"Created director plan for {len(plan['scenes'])} scenes and {len(plan['shots'])} shots.")

if __name__=="__main__": main()
