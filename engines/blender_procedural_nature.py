"""Deterministic Blender procedural nature asset builder.

Creates a stylized-but-materialized terrain/vegetation GLB from a parameter JSON.
This is procedural geometry, not neural photorealistic asset synthesis.
"""
from __future__ import annotations
import argparse, json, math, sys
from pathlib import Path

def args_after_dash():
    values=sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    p=argparse.ArgumentParser()
    p.add_argument("--request",required=True)
    return p.parse_args(values)

def main():
    import bpy
    from mathutils import noise
    args=args_after_dash()
    req=json.loads(Path(args.request).read_text(encoding="utf-8"))
    p=req.get("parameters",{})
    kind=req["asset"].get("category","environment")
    seed=int(p.get("seed",17))
    tree_count=max(0,min(250,int(p.get("tree_count",24))))
    terrain_size=max(2.0,min(500.0,float(p.get("terrain_size",40))))
    terrain_resolution=max(8,min(128,int(p.get("terrain_resolution",48))))
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    # Deterministic terrain grid with layered noise.
    verts=[]; faces=[]
    for y in range(terrain_resolution+1):
        for x in range(terrain_resolution+1):
            xx=(x/terrain_resolution-.5)*terrain_size
            yy=(y/terrain_resolution-.5)*terrain_size
            n=noise.fractal((xx*.11+seed,yy*.11,seed*.07),1.0,2.0,3)
            z=float(n)*float(p.get("terrain_relief",2.0))
            verts.append((xx,yy,z))
    row=terrain_resolution+1
    for y in range(terrain_resolution):
        for x in range(terrain_resolution):
            a=y*row+x; faces.append((a,a+1,a+row+1,a+row))
    mesh=bpy.data.meshes.new("ProceduralTerrainMesh")
    mesh.from_pydata(verts,[],faces); mesh.update()
    terrain=bpy.data.objects.new("Terrain",mesh); bpy.context.collection.objects.link(terrain)
    def material(name,color,rough=.9):
        m=bpy.data.materials.new(name); m.diffuse_color=(*color,1); m.roughness=rough
        return m
    ground=material("Earth",(0.19,.25,.12))
    bark=material("Bark",(.16,.075,.035))
    leaves=material("Foliage",(.055,.22,.075))
    stone=material("Stone",(.27,.28,.25))
    terrain.data.materials.append(ground)
    # Tree scatter is deterministic and constrained to terrain bounds.
    for i in range(tree_count if kind in {"tree","vegetation","environment"} else 0):
        x=((i*37+seed*13)%997)/997*terrain_size-terrain_size/2
        y=((i*71+seed*29)%991)/991*terrain_size-terrain_size/2
        z=noise.fractal((x*.11+seed,y*.11,seed*.07),1.0,2.0,3)*float(p.get("terrain_relief",2.0))
        h=float(p.get("tree_height",4.0))*(.75+((i*17)%31)/60)
        bpy.ops.mesh.primitive_cone_add(vertices=8,radius1=.16,radius2=.10,depth=h*.65,location=(x,y,z+h*.325))
        trunk=bpy.context.object; trunk.name=f"TreeTrunk_{i:03d}"; trunk.data.materials.append(bark)
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2,radius=h*.28,location=(x,y,z+h*.78))
        crown=bpy.context.object; crown.name=f"TreeCanopy_{i:03d}"; crown.scale=(.85, .85, 1.35); crown.data.materials.append(leaves)
    rock_count=max(0,min(300,int(p.get("rock_count",12))))
    for i in range(rock_count if kind in {"rock","terrain","environment"} else 0):
        x=((i*53+seed*7)%983)/983*terrain_size-terrain_size/2
        y=((i*89+seed*11)%977)/977*terrain_size-terrain_size/2
        z=noise.fractal((x*.11+seed,y*.11,seed*.07),1.0,2.0,3)*float(p.get("terrain_relief",2.0))
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1,radius=.35+((i*7)%10)/20,location=(x,y,z+.2))
        obj=bpy.context.object; obj.name=f"Rock_{i:03d}"; obj.scale=(1.3,.9,.7); obj.data.materials.append(stone)
    # Select all scene meshes for a single GLB export.
    bpy.ops.object.select_all(action="SELECT")
    out=Path(req["output"]).resolve(); out.parent.mkdir(parents=True,exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(out),export_format="GLB",use_selection=False)
    if not out.is_file() or out.stat().st_size < 20:
        raise RuntimeError("Blender failed to export procedural GLB")
    print(str(out))

if __name__=="__main__":
    main()
