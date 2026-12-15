"""Deterministic screenplay story-lock and editorial quality gate helpers."""
from __future__ import annotations
import json, re
from typing import Any, Callable

def extract_json(text: str) -> dict[str, Any]:
    match = re.search(r"\{.*\}", text, re.S)
    if not match: raise ValueError("Model did not return a JSON object")
    value = json.loads(match.group(0))
    if not isinstance(value, dict): raise ValueError("Expected a JSON object")
    return value

def validate_story_lock(lock: dict[str, Any], expected_scenes: int) -> list[str]:
    flags=[]
    characters=lock.get("characters")
    scenes=lock.get("scene_plan")
    if not isinstance(characters,list) or not characters: return ["Story lock has no character roster."]
    if not isinstance(scenes,list) or len(scenes)!=expected_scenes: return [f"Story lock must contain exactly {expected_scenes} scenes."]
    names=[str(c.get("name","")).strip() for c in characters if isinstance(c,dict)]
    if len(names)!=len(characters) or any(not n for n in names) or len({n.casefold() for n in names})!=len(names):
        flags.append("Story lock contains missing or duplicate canonical character names.")
    known={n.casefold() for n in names}
    for i,scene in enumerate(scenes,1):
        if not isinstance(scene,dict) or int(scene.get("scene",0))!=i: flags.append(f"Scene plan numbering error at scene {i}."); continue
        if any(not str(scene.get(k,"")).strip() for k in ("heading","location","objective","conflict","turn")): flags.append(f"Scene {i} is missing a required scene contract.")
        cast=scene.get("characters",[])
        if not isinstance(cast,list) or any(str(n).casefold() not in known for n in cast): flags.append(f"Scene {i} contains an unregistered character.")
    return flags

def character_cues(script: str) -> list[str]:
    lines=script.splitlines(); found=[]
    ignored={"CUT TO","FADE IN","FADE OUT","CONTINUED","THE END","END OF EPISODE"}
    for i,line in enumerate(lines[:-1]):
        value=line.strip()
        if not lines[i+1].strip() or len(value)>42 or not re.fullmatch(r"[A-Z][A-Z0-9 .()'’-]{1,40}",value): continue
        value=re.sub(r"\s*\([^)]*\)$","",value).strip()
        if len(value.split())<=4 and value not in ignored and not value.startswith(("INT.","EXT.","INT/EXT.","I/E.")): found.append(value)
    return sorted(set(found))

def validate_screenplay(script: str, lock: dict[str,Any], expected_scenes: int, heading_match: Callable[[str],bool]) -> dict[str,Any]:
    flags=[]; headings=[x.strip() for x in script.splitlines() if heading_match(x)]
    if len(headings)!=expected_scenes: flags.append(f"Expected {expected_scenes} scene headings; found {len(headings)}.")
    if len({re.sub(r"\s+"," ",x.casefold()) for x in headings})!=len(headings): flags.append("Repeated scene headings detected.")
    known={str(c.get("name","")).casefold() for c in lock.get("characters",[]) if isinstance(c,dict)}
    for character in lock.get("characters",[]):
        known.update(str(alias).casefold() for alias in character.get("aliases",[]) if isinstance(alias,str))
    cues=character_cues(script); unknown=[cue for cue in cues if cue.casefold() not in known]
    if unknown: flags.append("Unregistered character cues: "+", ".join(unknown))
    if len(script.split())<max(350,expected_scenes*75): flags.append("Screenplay is unusually short for its planned scene count.")
    blocks=[b for b in re.split(r"(?im)(?=^\s*(?:INT\.|EXT\.|INT/EXT\.|I/E\.) )",script) if b.strip()]
    for i,scene in enumerate(lock.get("scene_plan",[])):
        if i<len(blocks) and str(scene.get("location","")).casefold() not in blocks[i].splitlines()[0].casefold():
            flags.append(f"Scene {i+1} heading does not match its locked location.")
    return {"flags":flags,"character_cues":cues,"unregistered_character_cues":unknown,"scene_headings":headings}

def editorial_gate(review: dict[str,Any]) -> tuple[bool,list[str]]:
    flags=[]
    categories=review.get("categories",{}) if isinstance(review.get("categories",{}),dict) else {}
    low=[str(k) for k,v in categories.items() if isinstance(v,(int,float)) and v<3]
    if str(review.get("decision","reject")).lower()!="approve": flags.append("Editorial review did not approve the screenplay.")
    try: score=int(review.get("overall_score",0))
    except (TypeError,ValueError): score=0
    if score<3: flags.append("Editorial overall score is below 3/5.")
    if review.get("critical_issues"): flags.append("Editorial review identified critical issues.")
    if low: flags.append("Editorial categories below 3/5: "+", ".join(low))
    return not flags,flags
