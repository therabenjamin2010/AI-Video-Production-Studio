"""Generate schema-validated AI-Video-Production-Studio project files for GLASS CROWN.

Creates:
- project.json (validates against schemas/project.schema.json)
- integrated-project.json (validates against schemas/integrated-project.schema.json)
- characters/*.json (schemas/character.schema.json)
- locations/*.json (schemas/location.schema.json)
- scripts/script-v1.json (schemas/script.schema.json)
- scripts/glass-crown.fountain (full human-readable Fountain screenplay)
- scenes/*.json (schemas/scene.schema.json)
- shots/*.json (schemas/shot.schema.json)
- storyboard_manifest.json (complete shot-to-plate timeline mapping)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(REPO_ROOT))

from screenplay_acts_1_4 import ACTS_1_4
from screenplay_acts_5_7 import ACTS_5_7
from screenplay_extra_scenes import merge_acts
from schema_validation import validate_file

PROJECT_ID = "glass-crown"
SCRIPT_ID = "glass-crown-script-v1"
NOW = "2026-12-28T02:35:00Z"

CHARACTERS = [
    {
        "character_id": "amara-okafor",
        "display_name": "Amara Okafor",
        "role": "protagonist",
        "voice_profile_id": "voice-amara-en-ng",
        "story_description": "32-year-old brilliant founder & CEO of OkaforPay; betrayed by her husband and best friend, she uncovers her late father's Crownhold Meridian bond and reclaims her dynasty.",
        "personality_traits": ["composed", "razor-sharp", "loyal", "relentless"],
        "reference_prompt": "Poised 32-year-old Nigerian woman, sleek shoulder-length braided hair, ivory silk gown or sharp crimson power suit, calm intelligent eyes, prestige Lagos drama.",
        "locked_attributes": ["32yo Nigerian woman", "shoulder-length braids", "gold earrings", "calm regal composure"],
    },
    {
        "character_id": "tunde-balogun",
        "display_name": "Tunde Balogun",
        "role": "antagonist",
        "voice_profile_id": "voice-tunde-en-ng",
        "story_description": "35-year-old charismatic COO and Amara's husband who secretly engineers a forged power-of-attorney coup to seize OkaforPay.",
        "personality_traits": ["charming", "ambitious", "insecure", "reckless"],
        "reference_prompt": "Handsome 35-year-old Nigerian executive, crisp trimmed beard, bespoke midnight-navy tuxedo or charcoal three-piece suit, luxury silver watch.",
        "locked_attributes": ["35yo Nigerian man", "trimmed beard", "tailored dark navy/charcoal suit", "silver wristwatch"],
    },
    {
        "character_id": "zainab-bello",
        "display_name": "Zainab Bello",
        "role": "antagonist",
        "voice_profile_id": "voice-zainab-en-ke",
        "story_description": "31-year-old VP of Strategy and Amara's best friend of ten years who casts the deciding betrayal vote while secretly taking Cayman kickbacks from Victor.",
        "personality_traits": ["polished", "manipulative", "calculating", "pragmatic"],
        "reference_prompt": "Glamorous 31-year-old Nigerian woman, sleek dark hair updo, emerald green satin gown, diamond tennis necklace, subtle unreadable smile.",
        "locked_attributes": ["31yo Nigerian woman", "elegant updo", "emerald satin palette", "diamond necklace/bracelet"],
    },
    {
        "character_id": "emeka-nwosu",
        "display_name": "Barrister Emeka Nwosu",
        "role": "supporting",
        "voice_profile_id": "voice-emeka-en-ke",
        "story_description": "Veteran Senior Advocate of Nigeria and longtime friend of Chief Adewale Okafor who secures the forensic chain of custody and court injunctions.",
        "personality_traits": ["measured", "authoritative", "protective", "strategic"],
        "reference_prompt": "Distinguished 58-year-old Nigerian senior lawyer in tailored dark charcoal suit with crisp white pocket square and silver spectacles.",
        "locked_attributes": ["senior Nigerian counsel", "measured calm tone", "gold-rimmed glasses"],
    },
    {
        "character_id": "david-mensah",
        "display_name": "David Mensah",
        "role": "supporting",
        "voice_profile_id": "voice-david-en-za",
        "story_description": "Enigmatic senior liquidity syndicate financier who holds secondary OkaforPay debt and backs Amara's Crownhold Meridian cross-default trap.",
        "personality_traits": ["stoic", "precise", "discerning", "unsentimental"],
        "reference_prompt": "Composed 44-year-old West African financier in matte black bespoke suit, understated luxury watch, calm watchful expression.",
        "locked_attributes": ["composed financier", "dark bespoke tailoring", "quiet authority"],
    },
    {
        "character_id": "victor-adeyemi",
        "display_name": "Victor Adeyemi",
        "role": "antagonist",
        "voice_profile_id": "voice-victor-en-gb",
        "story_description": "Ruthless private equity acquirer operating between London and Lagos, shorting OkaforPay while buying inside information from Zainab.",
        "personality_traits": ["predatory", "smooth", "opportunistic", "cowardly under exposure"],
        "reference_prompt": "Sharp 42-year-old corporate raider in crisp Savile Row overcoat and dark navy suit, steel eyes.",
        "locked_attributes": ["corporate predator", "London-Lagos accent", "minimalist dark wardrobe"],
    },
]

LOCATIONS = [
    ("vi-skyline", "Victoria Island Skyline & Plaza", "EXT", "Aerial gleaming glass towers beside the dark Lagos lagoon and illuminated cable-stayed bridge."),
    ("ikoyi-penthouse", "Ikoyi Penthouse Suite & Terrace", "INT", "Luxury high-rise Lagos penthouse with floor-to-ceiling glass overlooking the lagoon, champagne tungsten interiors."),
    ("gala-ballroom", "Grand Ballroom & Private Study", "INT", "Gold-accented luxury ballroom with crystal chandeliers and adjacent mahogany executive study."),
    ("okafor-boardroom", "OkaforPay 28th-Floor Boardroom", "INT", "Sleek glass-and-walnut corporate conference room overlooking stormy Victoria Island."),
    ("lekki-studio", "Lekki Phase 1 Studio Apartment", "INT", "Modest dimly lit one-bedroom apartment with rain-streaked window, battery inverter, and glowing laptop."),
    ("ikoyi-lounge", "Ikoyi Private Members Lounge", "INT", "Cedar-paneled quiet library off Bourdillon Road with leather armchairs and warm amber table lamps."),
]

SPEAKER_TO_CHAR = {
    "AMARA": "amara-okafor",
    "TUNDE": "tunde-balogun",
    "ZAINAB": "zainab-bello",
    "EMEKA": "emeka-nwosu",
    "DAVID": "david-mensah",
    "VICTOR": "victor-adeyemi",
}

MOTION_MAP = {
    "zoom_in": "dolly_in",
    "zoom_out": "dolly_out",
    "pan_right": "pan",
    "pan_left": "pan",
    "tilt_up": "tilt",
    "drift": "tracking",
}


def write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    acts = merge_acts(ACTS_1_4, ACTS_5_7)
    all_scene_ids = []
    fountain_lines = [
        "Title: GLASS CROWN",
        "Credit: Created with AI-Video-Production-Studio",
        "Author: Studio Production Team",
        "Draft date: 2026-12-28",
        "Format: 16:9 Feature Microdrama Animatic (~42 min)",
        "",
    ]
    md_lines = ["# GLASS CROWN — Full 7-Act Screenplay", ""]

    shot_manifest = []
    shot_global = 0
    scene_num = 0
    total_est_duration = 0.0

    for act in acts:
        fountain_lines.append(f"# {act['roman']} — {act['title']}")
        fountain_lines.append(f"= {act['subtitle']}")
        fountain_lines.append("")
        md_lines.append(f"## {act['roman']} — {act['title']}")
        md_lines.append(f"*{act['subtitle']}*\n")

        for sc in act["scenes"]:
            scene_num += 1
            sid = sc["scene_id"]
            all_scene_ids.append(sid)
            fountain_lines.append(sc["slugline"])
            fountain_lines.append("")
            md_lines.append(f"### {scene_num}. {sc['slugline']}")
            md_lines.append(f"{sc['summary']}\n")

            scene_shot_ids = []
            scene_char_ids = set()
            dialogue_blocks = []
            scene_dur = 0.0

            for order, (speaker, text, plate, motion, pause) in enumerate(sc["lines"], start=1):
                shot_global += 1
                shot_id = f"shot-{shot_global:03d}"
                scene_shot_ids.append(shot_id)
                est_dur = round(max(3.0, len(text.split()) / 2.25 + pause), 2)
                scene_dur += est_dur
                total_est_duration += est_dur

                if speaker in SPEAKER_TO_CHAR:
                    scene_char_ids.add(SPEAKER_TO_CHAR[speaker])

                char_id = SPEAKER_TO_CHAR.get(speaker, speaker.lower())
                dialogue_blocks.append({
                    "character_id": char_id,
                    "text": text,
                })
                fountain_lines.append(speaker)
                fountain_lines.append(text)
                fountain_lines.append("")
                md_lines.append(f"**{speaker}**: {text}\n")

                shot_size = "close_up" if ("closeup" in plate or "cornered" in plate or "betrayal" in plate or "pen" in plate) else (
                    "wide" if "skyline" in plate else ("insert" if plate.startswith("ui_") else "medium_close_up")
                )
                sound_entries = [
                    {"kind": "music", "description": f"act-{act['act_number']}-{act['mood']} score bed"},
                ]
                if "rain" in plate:
                    sound_entries.append({"kind": "ambience", "description": "rain on glass ambience"})
                if plate.startswith("ui_"):
                    sound_entries.append({"kind": "sound_effect", "description": "dramatic tension sting"})
                if speaker != "NARRATOR":
                    sound_entries.append({"kind": "dialogue", "description": f"{speaker} spoken neural TTS"})

                shot_obj = {
                    "schema_version": "1.0.0",
                    "shot_id": shot_id,
                    "project_id": PROJECT_ID,
                    "scene_id": sid,
                    "order": order,
                    "purpose": f"{act['roman']} — {speaker} beat ({plate})",
                    "duration_seconds": est_dur,
                    "visual_action": f"Display cinematic plate '{plate}' with smooth {motion} camera move; speaker '{speaker}'.",
                    "dialogue": [{"character_id": char_id, "text": text}] if speaker != "NARRATOR" else [],
                    "voiceover_text": text if speaker == "NARRATOR" else "",
                    "voiceover_language": "en",
                    "subtitle_text": f"{speaker}: {text}" if speaker != "NARRATOR" else text,
                    "sound": sound_entries,
                    "mood": act["mood"],
                    "transition_intent": "crossfade" if order > 1 else "fade_in",
                    "camera": {
                        "shot_size": shot_size,
                        "angle": "eye_level",
                        "movement": MOTION_MAP.get(motion, "tracking"),
                    },
                    "continuity": {
                        "character_ids": [SPEAKER_TO_CHAR[speaker]] if speaker in SPEAKER_TO_CHAR else [],
                        "location_id": sc["location_id"],
                        "wardrobe_notes": f"Locked visual plate '{plate}' (16:9).",
                    },
                    "generation": {
                        "image_prompt": f"GLASS CROWN 16:9 prestige Lagos corporate thriller still, plate={plate}, mood={act['mood']}.",
                        "video_prompt": f"Subtle cinematic {motion} camera drift over plate '{plate}', moody lighting, steady 24fps film motion.",
                    },
                    "status": "storyboard_generated",
                }
                write_json(ROOT / "shots" / f"{shot_id}.json", shot_obj)
                shot_manifest.append({
                    "shot_id": shot_id,
                    "act_number": act["act_number"],
                    "act_roman": act["roman"],
                    "act_title": act["title"],
                    "act_subtitle": act["subtitle"],
                    "mood": act["mood"],
                    "scene_id": sid,
                    "slugline": sc["slugline"],
                    "speaker": speaker,
                    "text": text,
                    "plate": plate,
                    "motion": motion,
                    "pause_after": pause,
                    "is_scene_start": order == 1,
                })

            scene_obj = {
                "schema_version": "1.0.0",
                "scene_id": sid,
                "project_id": PROJECT_ID,
                "script_id": SCRIPT_ID,
                "scene_number": scene_num,
                "slugline": sc["slugline"],
                "summary": sc["summary"],
                "location_id": sc["location_id"],
                "time_of_day": sc["time_of_day"],
                "interior_exterior": sc["ie"],
                "character_ids": sorted(scene_char_ids),
                "action": sc["summary"],
                "dialogue_blocks": dialogue_blocks,
                "estimated_duration_seconds": round(scene_dur, 1),
                "continuity_notes": [
                    "Maintain locked character styling across all 16:9 plates.",
                    f"Act mood palette: {act['mood']}.",
                ],
                "shot_ids": scene_shot_ids,
                "status": "storyboarded",
            }
            write_json(ROOT / "scenes" / f"{sid}.json", scene_obj)

    # Characters
    for ch in CHARACTERS:
        obj = {
            "schema_version": "1.0.0",
            "character_id": ch["character_id"],
            "project_id": PROJECT_ID,
            "display_name": ch["display_name"],
            "role": ch["role"],
            "story_description": ch["story_description"],
            "personality_traits": ch["personality_traits"],
            "visual_identity": {
                "reference_prompt": ch["reference_prompt"],
                "locked_attributes": ch["locked_attributes"],
            },
            "voice_profile_id": ch["voice_profile_id"],
            "status": "approved",
        }
        write_json(ROOT / "characters" / f"{ch['character_id']}.json", obj)

    # Locations
    for lid, name, ie, desc in LOCATIONS:
        obj = {
            "schema_version": "1.0.0",
            "location_id": lid,
            "project_id": PROJECT_ID,
            "display_name": name,
            "environment_identity": {
                "reference_prompt": f"Prestige Lagos corporate thriller location: {desc}",
                "locked_attributes": [ie, "Victoria Island / Ikoyi / Lekki Lagos", "16:9 anamorphic lighting"],
                "interior_exterior": ie,
            },
            "status": "approved",
        }
        write_json(ROOT / "locations" / f"{lid}.json", obj)

    # Script record + Fountain file
    fountain_path = ROOT / "scripts" / "glass-crown.fountain"
    fountain_path.write_text("\n".join(fountain_lines), encoding="utf-8")
    script_obj = {
        "schema_version": "1.0.0",
        "script_id": SCRIPT_ID,
        "project_id": PROJECT_ID,
        "title": "GLASS CROWN",
        "version_number": 1,
        "status": "approved",
        "created_at": NOW,
        "author": "AI-Video-Production-Studio",
        "format": "screenplay",
        "scene_ids": all_scene_ids,
        "content_markdown": "\n".join(md_lines),
        "revision_notes": "7-act feature-length microdrama screenplay (~42 min) with Lagos fintech dynasty betrayal & Crownhold Meridian reversal.",
    }
    write_json(ROOT / "scripts" / "script-v1.json", script_obj)

    # Project record
    project_obj = {
        "schema_version": "1.0.0",
        "project_id": PROJECT_ID,
        "title": "GLASS CROWN",
        "logline": "When her husband and best friend forge her signature to steal her half-billion-dollar Lagos fintech empire, Amara Okafor activates a dormant bond hidden by her late father—and burns their glass crown live on television.",
        "format": "feature_film",
        "status": "production",
        "created_at": NOW,
        "language": "en",
        "creative_brief": {
            "genre": ["drama", "thriller", "corporate_revenge"],
            "premise": "A 7-act prestige Lagos betrayal and revenge microdrama movie featuring forged corporate governance, an offshore debt-to-equity trigger, a televised Investor Summit reckoning, and a jaw-dropping cliffhanger.",
            "themes": ["betrayal", "legacy", "resilience", "accountability", "hidden power"],
            "tone": "Prestige, suspenseful, emotionally charged, razor-sharp.",
            "audience": "Adult drama and microdrama fans",
            "target_duration_seconds": int(round(total_est_duration)),
            "content_rating": "PG-13",
        },
        "production": {
            "aspect_ratio": "16:9",
            "frame_rate": 24,
            "resolution": "720p",
            "visual_style": "Photorealistic cinematic 35mm anamorphic Lagos corporate thriller with color-graded narrative plates and sleek evidence overlays.",
            "audio_language": "en",
        },
        "references": [
            "projects/glass-crown/assets/stills/amara_hero.jpg",
            "projects/glass-crown/assets/stills/tunde_hero.jpg",
            "projects/glass-crown/assets/stills/zainab_hero.jpg",
            "projects/glass-crown/assets/stills/lagos_skyline_gala.jpg",
        ],
        "script_ids": [SCRIPT_ID],
        "character_ids": [c["character_id"] for c in CHARACTERS],
        "location_ids": [l[0] for l in LOCATIONS],
        "scene_ids": all_scene_ids,
        "asset_ids": [],
        "tags": ["microdrama", "lagos", "betrayal", "revenge", "16:9", "feature-length"],
    }
    write_json(ROOT / "project.json", project_obj)

    # Integrated project descriptor
    integrated_obj = {
        "project_id": PROJECT_ID,
        "title": "GLASS CROWN",
        "screenplay": "projects/glass-crown/scripts/glass-crown.fountain",
        "script_id": SCRIPT_ID,
        "output_dir": "build/glass-crown",
        "visual_style": "balanced_hybrid",
        "style_strength": 1,
        "backends": {
            "image": "mock",
            "video": "mock",
            "tts": "mock",
        },
        "generate_missing_audio": False,
    }
    write_json(ROOT / "integrated-project.json", integrated_obj)

    # Storyboard timeline manifest for our animatic renderer
    write_json(ROOT / "storyboard_manifest.json", {
        "project_id": PROJECT_ID,
        "title": "GLASS CROWN",
        "subtitle": "A 7-Act Corporate Betrayal & Revenge Drama",
        "acts": [
            {
                "act_number": a["act_number"],
                "roman": a["roman"],
                "title": a["title"],
                "subtitle": a["subtitle"],
                "mood": a["mood"],
            }
            for a in acts
        ],
        "shots": shot_manifest,
    })

    # Validate every generated JSON record against Studio Draft 2020-12 schemas
    checks = [
        (ROOT / "project.json", "project"),
        (ROOT / "integrated-project.json", "integrated-project"),
        (ROOT / "scripts" / "script-v1.json", "script"),
    ]
    for p in sorted((ROOT / "characters").glob("*.json")):
        checks.append((p, "character"))
    for p in sorted((ROOT / "locations").glob("*.json")):
        checks.append((p, "location"))
    for p in sorted((ROOT / "scenes").glob("*.json")):
        checks.append((p, "scene"))
    for p in sorted((ROOT / "shots").glob("*.json")):
        checks.append((p, "shot"))

    failures = []
    for path, sname in checks:
        errs = validate_file(path, sname)
        if errs:
            failures.append((path.name, sname, errs))

    print(f"Generated {len(all_scene_ids)} scenes, {shot_global} shots, {len(CHARACTERS)} characters, {len(LOCATIONS)} locations.")
    print(f"Estimated base spoken+pause duration: {total_est_duration / 60:.2f} min (before title cards & credits).")
    if failures:
        print(f"VALIDATION FAILURES ({len(failures)}):")
        for fn, sn, er in failures[:10]:
            print(f"  {fn} [{sn}]: {er}")
        sys.exit(1)
    print(f"Schema validation PASSED for all {len(checks)} Studio JSON records!")


if __name__ == "__main__":
    main()
