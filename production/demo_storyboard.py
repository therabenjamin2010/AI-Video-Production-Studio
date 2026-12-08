"""Create clearly labelled storyboard cards for the offline demo."""
from __future__ import annotations
import html, json, re
from pathlib import Path
from typing import Any

def build_offline_storyboard(screenplay_text: str, output_dir: Path, project_title: str = "Offline demo") -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    scenes, current = [], None
    for raw in screenplay_text.splitlines():
        line = raw.strip()
        if not line: continue
        if re.match(r"^(INT\\.|EXT\\.|INT/EXT\\.|I/E\\.)", line, re.IGNORECASE):
            if current: scenes.append(current)
            current = {"scene_number": len(scenes)+1, "heading": line, "action": []}
        elif current:
            if not line.startswith("(") and not (line.isupper() and len(line) < 48):
                current["action"].append(line)
    if current: scenes.append(current)
    if not scenes: raise ValueError("No Fountain scene headings were found.")
    cards = []
    for scene in scenes:
        n, action = scene["scene_number"], " ".join(scene["action"]) or "Scene action to be developed."
        filename = f"scene-{n:02d}-placeholder.svg"
        heading, summary = html.escape(scene["heading"]), html.escape(action[:220])
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720" viewBox="0 0 1280 720"><rect width="1280" height="720" fill="#111827"/><text x="70" y="110" fill="#93c5fd" font-size="30">STORYBOARD PREVIEW</text><text x="70" y="210" fill="#fff" font-size="48">SCENE {n:02d}</text><text x="70" y="280" fill="#e5e7eb" font-size="34">{heading}</text><foreignObject x="70" y="330" width="1120" height="120"><div xmlns="http://www.w3.org/1999/xhtml" style="color:#cbd5e1;font:26px Arial">{summary}</div></foreignObject><rect x="70" y="540" width="1140" height="82" rx="12" fill="#7f1d1d"/><text x="640" y="592" text-anchor="middle" fill="#fff" font-size="32">SIMULATED PLACEHOLDER — NOT AI-GENERATED</text></svg>"""
        (output_dir / filename).write_text(svg, encoding="utf-8")
        cards.append({"scene_number": n, "heading": scene["heading"], "action_summary": action,
                      "image_file": filename, "asset_type": "planning_placeholder", "is_ai_generated": False})
    events = []
    for scene in scenes:
        n = scene["scene_number"]
        for kind, cue in [("ambience","Choose location-appropriate ambience."),("sound_effect","Add synchronized sound effects."),("music","Select mood-matched music; preserve dialogue clarity.")]:
            events.append({"event_id": f"scene-{n:02d}-{kind}", "scene_number": n, "kind": kind,
                           "cue": cue, "audio_file": None, "generated": False})
    timeline = {"schema_version":"1.0.0","project_title":project_title,"mode":"offline_cue_plan_only","real_audio_generated":False,"events":events}
    (output_dir / "audio_cue_timeline.json").write_text(json.dumps(timeline,indent=2,ensure_ascii=False)+"\\n",encoding="utf-8")
    body = "\\n".join(f'<article><h2>Scene {c["scene_number"]:02d}: {html.escape(c["heading"])}</h2><img src="{c["image_file"]}" alt="Simulated placeholder"/><p>{html.escape(c["action_summary"])}</p></article>' for c in cards)
    page = f'<!doctype html><html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Storyboard preview</title><style>body{{background:#0b1120;color:#eee;font:16px Arial;max-width:1100px;margin:auto;padding:24px}}img{{width:100%}}article{{background:#1f2937;padding:18px;margin:24px 0}}.note{{background:#7f1d1d;padding:14px}}</style><h1>{html.escape(project_title)} — Storyboard Preview</h1><p class="note">SIMULATION ONLY: planning placeholders, not AI-generated images or video.</p>{body}</html>'
    (output_dir / "storyboard_preview.html").write_text(page,encoding="utf-8")
    return {"scene_count":len(cards),"placeholder_count":len(cards),"audio_cue_count":len(events),"real_images_generated":False,"real_audio_generated":False,"cards":cards,"files":["storyboard_preview.html","audio_cue_timeline.json"]}
