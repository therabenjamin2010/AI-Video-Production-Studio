"""Project-scoped character and story continuity memory for script writing."""
from __future__ import annotations
import json, re
from pathlib import Path
from typing import Any

EMPTY = {"schema_version":1,"project_id":"","series_title":"","premise":"","world_rules":[],"continuity_rules":[],"characters":[],"relationships":[],"episode_history":[],"open_plot_threads":[],"closed_plot_threads":[]}

def _project_id(value:str)->str:
    if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}",value):
        raise ValueError("project_id must contain 1-64 safe letters, numbers, underscores or hyphens")
    return value

def _strings(value:Any,label:str,limit:int=100)->list[str]:
    if value is None: return []
    if not isinstance(value,list) or len(value)>limit or any(not isinstance(x,str) or len(x)>2000 for x in value):
        raise ValueError(f"{label} must be a list of at most {limit} text entries (2,000 characters each)")
    return [x.strip() for x in value if x.strip()]

def normalize_continuity(data:dict[str,Any], project_id:str)->dict[str,Any]:
    if not isinstance(data,dict): raise ValueError("continuity must be a JSON object")
    out={**EMPTY,**data,"schema_version":1,"project_id":_project_id(project_id)}
    for field in ("series_title","premise"):
        if not isinstance(out[field],str) or len(out[field])>5000: raise ValueError(f"{field} must be text up to 5,000 characters")
    for field in ("world_rules","continuity_rules","open_plot_threads","closed_plot_threads"):
        out[field]=_strings(out[field],field)
    for field in ("characters","relationships","episode_history"):
        if not isinstance(out[field],list) or len(out[field])>300 or any(not isinstance(x,dict) for x in out[field]):
            raise ValueError(f"{field} must be a list of at most 300 objects")
    seen=set()
    for c in out["characters"]:
        name=c.get("name")
        if not isinstance(name,str) or not name.strip() or len(name)>120: raise ValueError("Every character needs a name (max 120 characters)")
        key=name.strip().casefold()
        if key in seen: raise ValueError(f"Duplicate character: {name}")
        seen.add(key)
        for field in ("personality","motivation","goal","fear","arc","visual_description","voice","status","known_facts"):
            if field=="known_facts": c[field]=_strings(c.get(field,[]),f"character {name}.{field}",50)
            else:
                val=c.get(field,"")
                if not isinstance(val,str) or len(val)>5000: raise ValueError(f"character {name}.{field} must be text")
                c[field]=val
    for i,r in enumerate(out["relationships"]):
        if not isinstance(r.get("from"),str) or not isinstance(r.get("to"),str) or not isinstance(r.get("dynamic"),str):
            raise ValueError(f"relationship {i+1} requires from, to and dynamic text")
    for i,e in enumerate(out["episode_history"]):
        if not isinstance(e.get("episode"),str) or not isinstance(e.get("summary"),str):
            raise ValueError(f"episode_history item {i+1} requires episode and summary")
        e["open_threads"]=_strings(e.get("open_threads",[]),f"episode {e['episode']} open_threads",50)
        e["closed_threads"]=_strings(e.get("closed_threads",[]),f"episode {e['episode']} closed_threads",50)
    return out

def continuity_path(root,project_id:str)->Path:
    pid=_project_id(project_id)
    base=(Path(root)/"build"/"script-writing").resolve()
    path=(base/pid/"continuity.json").resolve()
    if not path.is_relative_to(base): raise ValueError("Invalid continuity path")
    return path

def load_continuity(root,project_id:str)->dict[str,Any]:
    path=continuity_path(root,project_id)
    if not path.is_file():
        data=normalize_continuity({},project_id)
        return {"continuity":data,"exists":False,"path":str(path.relative_to(Path(root).resolve()))}
    data=normalize_continuity(json.loads(path.read_text(encoding="utf-8")),project_id)
    return {"continuity":data,"exists":True,"path":str(path.relative_to(Path(root).resolve()))}

def save_continuity(root,project_id:str,data:dict[str,Any])->dict[str,Any]:
    normalized=normalize_continuity(data,project_id)
    path=continuity_path(root,project_id); path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(normalized,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    return {"saved":True,"path":str(path.relative_to(Path(root).resolve())),"character_count":len(normalized["characters"]),"episode_count":len(normalized["episode_history"]),"open_thread_count":len(normalized["open_plot_threads"])}

def build_continuity_context(data:dict[str,Any])->str:
    if not isinstance(data,dict): return ""
    return "PROJECT CONTINUITY MEMORY (authoritative; do not contradict without an explicit story event):\n"+json.dumps(data,ensure_ascii=False,indent=2)[:24000]

def validate_script_continuity(script:str,data:dict[str,Any])->dict[str,Any]:
    if not isinstance(script,str) or not script.strip(): raise ValueError("Script text is required")
    known={c["name"].casefold():c["name"] for c in data.get("characters",[]) if isinstance(c,dict) and isinstance(c.get("name"),str)}
    cues=[]
    for raw in re.findall(r"(?m)^\s{0,8}([A-Z][A-Z0-9 .()'’-]{1,35})\s*$",script):
        name=re.sub(r"\s+\([^)]*\)$","",raw).strip()
        if name and not re.match(r"^(?:INT\\.|EXT\\.|INT/EXT\\.|I/E\\.)", name) and name not in {"INT","EXT","CUT TO","FADE IN","FADE OUT","CONTINUED"} and len(name.split())<=4:
            cues.append(name)
    unknown=sorted({x for x in cues if x.casefold() not in known})
    detected={x.casefold() for x in cues}
    missing=sorted(name for key,name in known.items() if key not in detected)
    headings=len(re.findall(r"(?im)^\s*(?:INT\.|EXT\.|INT/EXT\.|I/E\.).+",script))
    flags=[]
    if unknown: flags.append("Unregistered character cues found; verify or add them to the story bible.")
    if not headings: flags.append("No standard Fountain scene headings detected.")
    if len(script.split())<100: flags.append("Script is very short; continuity review may be incomplete.")
    return {"status":"review_required" if flags else "passed","known_character_count":len(known),"character_cues_detected":sorted(set(cues)),"unregistered_character_cues":unknown,"known_characters_not_detected":missing,"scene_heading_count":headings,"word_count":len(script.split()),"flags":flags,"note":"Automated structural checks only; semantic contradictions in dialogue, events, ages, chronology and visual appearance require editorial/model review."}

def record_episode(root,project_id:str,episode:str,summary:str,open_threads:list[str]|None=None,closed_threads:list[str]|None=None)->dict[str,Any]:
    current=load_continuity(root,project_id)["continuity"]
    if not episode.strip() or not summary.strip(): raise ValueError("Episode identifier and summary are required")
    current["episode_history"]=[x for x in current["episode_history"] if x.get("episode")!=episode]
    current["episode_history"].append({"episode":episode,"summary":summary.strip(),"open_threads":_strings(open_threads or [],"open_threads"),"closed_threads":_strings(closed_threads or [],"closed_threads")})
    for item in (open_threads or []):
        if item not in current["open_plot_threads"] and item not in current["closed_plot_threads"]: current["open_plot_threads"].append(item)
    for item in (closed_threads or []):
        current["open_plot_threads"]=[x for x in current["open_plot_threads"] if x!=item]
        if item not in current["closed_plot_threads"]: current["closed_plot_threads"].append(item)
    save_continuity(root,project_id,current)
    return {"recorded":True,"episode_count":len(current["episode_history"]),"open_plot_threads":current["open_plot_threads"]}
