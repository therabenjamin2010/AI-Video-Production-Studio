"""Hunyuan3D 2.1 shape-only inference entrypoint; run in its pinned Python 3.10 env."""
from __future__ import annotations
import argparse
from pathlib import Path
import sys

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--image",required=True)
    parser.add_argument("--output",required=True)
    args=parser.parse_args()
    image=Path(args.image).resolve()
    output=Path(args.output).resolve()
    if not image.is_file():
        raise FileNotFoundError(image)
    output.parent.mkdir(parents=True,exist_ok=True)
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from torchvision_fix import apply_fix
    apply_fix()
    from hy3dshape.pipelines import Hunyuan3DDiTFlowMatchingPipeline
    pipeline=Hunyuan3DDiTFlowMatchingPipeline.from_pretrained("tencent/Hunyuan3D-2.1")
    mesh=pipeline(image=str(image))[0]
    mesh.export(str(output))
    if not output.is_file() or output.stat().st_size < 20:
        raise RuntimeError("Hunyuan3D did not produce a valid output file")
    print(str(output))

if __name__=="__main__":
    main()
