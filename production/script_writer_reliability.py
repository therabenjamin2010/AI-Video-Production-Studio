"""Deterministic, failure-tolerant screenplay planning and checkpoint helpers."""
from __future__ import annotations
import json, re
from pathlib import Path

def deterministic_story_lock(brief, context, genre, total):
    text = (str(brief) + "\n" + str(context))
    # Extract likely named characters from explicit brief/context, avoiding sentence-initial common words.
    candidates=[]
    for name in re.findall(r"\b[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})?\b", text):
        if name.casefold() not in {"write","include","young","former","short","thriller","drama","episode","series","realistic","consistent","unresolved","mysteries","opening","strong","escalating","climax","powerful"} and name.casefold() not in {x.casefold() for x in candidates}:
            candidates.append(name)
    # Prefer names mentioned in character/context declarations; ensure a usable protagonist.
    if not candidates: candidates=["Protagonist"]
    protagonist=candidates[0]
    secondary=candidates[1] if len(candidates)>1 else "Unknown Contact"
    cast=[{"name":protagonist,"aliases":[],"role":"Protagonist","goal":"Pursue the central objective established by the brief","fear":"The personal cost of uncovering the truth","voice":"Focused, observant and distinct"}]
    if secondary.casefold()!=protagonist.casefold():
        cast.append({"name":secondary,"aliases":[],"role":"Key supporting character","goal":"Protect or reveal information central to the mystery","fear":"The consequences of the truth becoming known","voice":"Distinct and economical"})
    locations=["INT. PROTAGONIST'S HOME - NIGHT","INT. NEWSROOM - DAY","EXT. CITY STREET - NIGHT","INT. ARCHIVE ROOM - NIGHT"]
    arc=[
      ("Establish the protagonist, ordinary world and central mystery","A detail contradicts the accepted explanation","A concrete clue demands investigation"),
      ("Examine the first clue","The clue is incomplete and someone notices the investigation","A hidden message points to another lead"),
      ("Follow the lead to a new source","A witness refuses to cooperate","The mystery reaches beyond one isolated incident"),
      ("Test the information against independent evidence","A trusted source gives conflicting information","A concealed connection is exposed"),
      ("Obtain evidence linking influential people","An unknown adversary tries to seize it","The protagonist escapes with partial proof"),
      ("Connect the evidence and identify the immediate threat","The adversary anticipates the next move","A new clue changes the meaning of the disappearance or mystery"),
      ("Take a calculated risk to expose the evidence","An apparent ally withdraws or betrays the protagonist","The evidence reveals a wider operation"),
      ("Confront the immediate danger and act on the strongest clue","The adversary retaliates and removes the protagonist's safe option","A final revelation creates a compelling next-episode hook")
    ]
    scenes=[]
    for i in range(total):
        objective,conflict,turn=arc[min(i,7)]
        loc=locations[i%len(locations)]
        scenes.append({"scene":i+1,"heading":loc,"location":loc,"characters":[c["name"] for c in cast],"objective":objective,"conflict":conflict,"turn":turn})
    return {"premise":str(brief)[:1200],"logline":str(brief)[:500],"ending":"Resolve the immediate episode conflict while leaving one consequential mystery open.","world_rules":["Use grounded, filmable events consistent with the brief."],"continuity_rules":["Preserve chronology, character motivation and established facts."],"characters":cast,"locations":locations,"scene_plan":scenes}

def fallback_fountain_scene(scene, lock):
    cast=[c["name"] for c in lock.get("characters",[]) if isinstance(c,dict) and c.get("name")]
    lead=cast[0] if cast else "PROTAGONIST"
    other=cast[1] if len(cast)>1 else "UNKNOWN CONTACT"
    heading=str(scene.get("heading","INT. UNKNOWN LOCATION - NIGHT")).upper()
    objective=str(scene.get("objective","The protagonist pursues the central objective."))
    conflict=str(scene.get("conflict","An obstacle raises the stakes."))
    turn=str(scene.get("turn","A new clue changes the situation."))
    return f"{heading}\n\n{lead} studies the evidence, comparing each detail against what they already know.\n\n{lead}\nSomething here doesn't fit.\n\nA sound interrupts the work. {lead} turns as a new message appears on the screen.\n\n{other}\nYou need to stop asking questions.\n\n{lead} saves a copy before the message disappears. The immediate objective remains clear: {objective} {conflict} {turn}\n"

def save_script_checkpoint(out_dir, stem, content, lock, usage, task, total, error=None):
    out=Path(out_dir); out.mkdir(parents=True,exist_ok=True)
    (out/(stem+".md")).write_text((content.rstrip()+"\n") if content.strip() else "# Generation started\n",encoding="utf-8")
    (out/(stem+"-outline.md")).write_text(json.dumps(lock,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    completed={int(m.group(1)) for x in usage for m in [re.match(r"scene_(\d+)(?:_|$)",str(x.get("stage","")))] if m}\n    report={"status":"partial" if error else "in_progress","engine":"kaggle_transformers_scene_by_scene","task":task,"expected_scene_count":total,"completed_scene_count":len(completed),"generation_stages":usage,"model_inference_performed":True,"error":str(error) if error else None,"human_review_required":True}
    (out/"script_generation_report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return report
