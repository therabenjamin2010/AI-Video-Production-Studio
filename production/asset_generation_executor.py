"""Approved local execution adapters for the Studio's 3D asset generators.

No dependency installation or weight download is performed here. Each adapter
requires an already-provisioned local runtime and an explicit approval flag.
"""
from __future__ import annotations
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from production.asset_generation_router import plan_asset_generation


def _inside(root: Path, value: str, label: str) -> Path:
    p = Path(value)
    if p.is_absolute() or not value or ".." in p.parts:
        raise ValueError(f"{label} must be a project-relative path")
    resolved = (root / p).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError(f"{label} escapes project root")
    return resolved


def _validate_glb(path: Path) -> None:
    if not path.is_file() or path.suffix.lower() != ".glb" or path.stat().st_size < 20 or path.stat().st_size > 512*1024*1024:
        raise ValueError("generator output must be a non-empty GLB no larger than 512 MiB")
    with path.open("rb") as f:
        h=f.read(12)
    if h[:4] != b"glTF" or int.from_bytes(h[4:8],"little") != 2:
        raise ValueError("generator output is not GLB 2.0")


def _run(cmd: list[str], *, cwd: Path, timeout: int, env: dict[str,str] | None=None) -> dict[str,Any]:
    completed=subprocess.run(cmd,cwd=str(cwd),capture_output=True,text=True,timeout=timeout,
                             check=False,env=env)
    if completed.returncode:
        tail=(completed.stderr or completed.stdout)[-6000:]
        raise RuntimeError(f"3D generator failed ({completed.returncode}): {tail}")
    return {"returncode":completed.returncode,"stdout_tail":completed.stdout[-2000:],
            "stderr_tail":completed.stderr[-2000:]}


def execute_asset_generation(root: Path, request: dict[str,Any], *, approved: bool=False) -> dict[str,Any]:
    root=root.resolve()
    if not approved:
        raise PermissionError("asset generation requires explicit --approved confirmation")
    asset=request.get("asset")
    if not isinstance(asset,dict):
        raise ValueError("request.asset must be an object")
    plan=plan_asset_generation(asset,available_vram_gb=request.get("available_vram_gb"),
                               preferred_quality=request.get("preferred_quality","balanced"))
    if plan["status"] != "planned":
        return {**plan,"execution_started":False}
    image_value=request.get("reference_image")
    image_path=None
    if image_value:
        image_path=_inside(root,image_value,"reference_image")
        if not image_path.is_file() or image_path.stat().st_size > 25*1024*1024:
            raise ValueError("reference image must exist and be no larger than 25 MiB")
    output=_inside(root,request.get("output_uri",f"assets/generated/{asset['asset_id']}.glb"),"output_uri")
    output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists():
        raise FileExistsError("refusing to overwrite an existing asset; choose a new output_uri")

    provider=plan["selected_generator"]
    if provider in {"hunyuan3d_2_1_shape", "stable_fast_3d"} and request.get("available_vram_gb") is None:
        raise ValueError("GPU generation requires an explicit available_vram_gb value; no hardware is probed or assumed")
    timeout=int(request.get("timeout_seconds",1800))
    if not 30 <= timeout <= 7200:
        raise ValueError("timeout_seconds must be between 30 and 7200")

    if provider == "stable_fast_3d":
        if image_path is None:
            raise ValueError("Stable Fast 3D requires reference_image")
        repo_value=os.environ.get("STABLE_FAST_3D_REPO")
        python=os.environ.get("STABLE_FAST_3D_PYTHON",sys.executable)
        if not repo_value:
            raise RuntimeError("STABLE_FAST_3D_REPO is not configured; no installation was attempted")
        repo_path=Path(repo_value).resolve()
        runner=repo_path/"run.py"
        if not runner.is_file():
            raise FileNotFoundError("STABLE_FAST_3D_REPO does not contain run.py")
        temp=output.parent/(output.stem+"_sf3d")
        temp.mkdir(parents=True,exist_ok=False)
        run=_run([python,str(runner),str(image_path),"--output-dir",str(temp)],cwd=repo_path,timeout=timeout)
        candidates=sorted(temp.rglob("*.glb"),key=lambda p:p.stat().st_mtime,reverse=True)
        if not candidates:
            raise RuntimeError("Stable Fast 3D completed without producing a GLB")
        shutil.copy2(candidates[0],output)

    elif provider == "hunyuan3d_2_1_shape":
        if image_path is None:
            raise ValueError("Hunyuan3D shape generation requires reference_image")
        repo_value=os.environ.get("HUNYUAN3D_REPO")
        python=os.environ.get("HUNYUAN3D_PYTHON",sys.executable)
        if not repo_value:
            raise RuntimeError("HUNYUAN3D_REPO is not configured; no installation was attempted")
        repo_path=Path(repo_value).resolve()
        runner=Path(__file__).resolve().parents[1]/"engines"/"hunyuan3d_shape_runner.py"
        if not runner.is_file():
            raise FileNotFoundError("Hunyuan3D shape runner is missing from the Studio checkout")
        # Shape-only inference avoids the separate high-memory PBR paint stage.
        run=_run([python,str(runner),"--image",str(image_path),"--output",str(output)],cwd=repo_path,timeout=timeout)

    elif provider == "blender_procedural_nature":
        blender=os.environ.get("BLENDER_EXECUTABLE") or shutil.which("blender")
        if not blender:
            raise RuntimeError("Blender executable not found; no installation was attempted")
        script=Path(__file__).resolve().parents[1]/"engines"/"blender_procedural_nature.py"
        if not script.is_file():
            raise FileNotFoundError("procedural nature builder is missing")
        params=asset.get("parameters",{})
        if not isinstance(params,dict):
            raise ValueError("asset.parameters must be an object")
        params_file=output.with_suffix(".params.json")
        params_file.write_text(json.dumps({"asset":asset,"parameters":params,"output":str(output)},indent=2),encoding="utf-8")
        run=_run([blender,"--background","--python",str(script),"--","--request",str(params_file)],
                 cwd=root,timeout=timeout)

    else:
        raise ValueError(f"no executable adapter is registered for {provider}")

    _validate_glb(output)
    record={"asset_id":asset["asset_id"],"asset_type":"3d_scene","category":asset["category"],
            "uri":str(output.relative_to(root)),"status":"pending_review",
            "generator":provider,"preferred_engine":"blender","generation_plan":plan}
    return {"status":"candidate_generated","execution_started":True,"asset":record,
            "output_uri":record["uri"],"provider_log":run,
            "next_step":"Run GLB validation and human review before changing status to approved."}


def main() -> int:
    parser=argparse.ArgumentParser()
    parser.add_argument("--root",required=True)
    parser.add_argument("--request",required=True)
    parser.add_argument("--approved",action="store_true")
    args=parser.parse_args()
    result=execute_asset_generation(Path(args.root),json.loads(Path(args.request).read_text(encoding="utf-8")),
                                    approved=args.approved)
    print(json.dumps(result,indent=2))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
