"""Blender-side renderer for approved GLB reference stills.

Run by engines.blender_worker through Blender's --background --python interface.
This intentionally renders one still per shot; animation/video rendering is a
separate later stage and is never implied by these reference frames.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def parse_args():
    values = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--scene-id")
    parser.add_argument("--motion-previews", action="store_true")
    return parser.parse_args(values)


def clear_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def frame_camera(objects, camera_spec):
    points = []
    for obj in objects:
        if obj.type == "MESH":
            points.extend(obj.matrix_world @ Vector(corner) for corner in obj.bound_box)
    if points:
        minimum = Vector((min(p.x for p in points), min(p.y for p in points), min(p.z for p in points)))
        maximum = Vector((max(p.x for p in points), max(p.y for p in points), max(p.z for p in points)))
        target = (minimum + maximum) / 2
        radius = max((maximum - minimum).length / 2, 0.5)
    else:
        target, radius = Vector((0, 0, 0)), 2.0
    camera_data = bpy.data.cameras.new("StudioShotCamera")
    camera = bpy.data.objects.new("StudioShotCamera", camera_data)
    bpy.context.collection.objects.link(camera)
    spec = camera_spec if isinstance(camera_spec, dict) else {}
    position = spec.get("position")
    if isinstance(position, list) and len(position) == 3:
        camera.location = Vector(position)
    else:
        shot_size = str(spec.get("shot_size", "medium")).lower().replace("-", "_").replace(" ", "_")
        distance_factor = {
            "extreme_close_up": 1.25, "close_up": 1.6, "medium_close_up": 2.0,
            "medium": 2.8, "wide": 4.4, "extreme_wide": 6.2,
        }.get(shot_size, 2.8)
        angle = str(spec.get("angle", "eye_level")).lower().replace("-", "_").replace(" ", "_")
        elevation = {
            "low": 0.12, "low_angle": 0.12, "eye_level": 0.55,
            "high": 1.35, "high_angle": 1.35, "overhead": 3.5, "birds_eye": 3.5,
        }.get(angle, 0.55)
        direction = Vector((1.0, -1.25, elevation)).normalized()
        camera.location = target + direction * max(radius * distance_factor, 1.0)
    aim = spec.get("target")
    if isinstance(aim, list) and len(aim) == 3:
        target = Vector(aim)
    direction = target - camera.location
    camera.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    camera.data.lens = float(spec.get("lens_mm", 50))
    bpy.context.scene.camera = camera
    return camera, target


def render_camera_motion_preview_frames(camera, target, motion_plan, scene, output_dir, root, shot):
    """Render optional start/mid/end previews for a normalized dolly plan."""
    plan = motion_plan if isinstance(motion_plan, dict) else {}
    keyframes = plan.get("keyframes", [])
    if plan.get("type") != "dolly" or len(keyframes) < 2 or len(keyframes) > 12:
        return {"status": "not_supported", "reason": "tracking requires subject-motion data; no camera coordinates were guessed", "frames": []}
    base_offset = camera.location - target
    if base_offset.length <= 0:
        return {"status": "not_supported", "reason": "camera has no valid distance from its target", "frames": []}
    preview_dir = output_dir / "motion-previews" / shot["scene_id"] / shot["shot_id"]
    preview_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    previous_progress = -1.0
    for index, keyframe in enumerate(keyframes):
        scale = keyframe.get("distance_scale")
        progress = keyframe.get("progress", index / max(len(keyframes) - 1, 1))
        if (not isinstance(scale, (int, float)) or isinstance(scale, bool)
                or not math.isfinite(float(scale)) or scale <= 0):
            raise RuntimeError("camera motion keyframe distance_scale must be finite and positive")
        if (not isinstance(progress, (int, float)) or isinstance(progress, bool)
                or not math.isfinite(float(progress)) or not 0 <= progress <= 1
                or progress <= previous_progress):
            raise RuntimeError("camera motion keyframe progress must increase within 0..1")
        previous_progress = float(progress)
        camera.location = target + base_offset * float(scale)
        camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
        frame_path = preview_dir / f"frame-{index:03d}.png"
        scene.render.filepath = str(frame_path)
        bpy.ops.render.render(write_still=True)
        frames.append({
            "progress": float(progress),
            "output": str(frame_path.relative_to(root)),
            "distance_scale": float(scale),
        })
    return {"status": "rendered", "type": "dolly_keyframe_previews", "frames": frames}


def add_studio_lighting():
    world = bpy.context.scene.world or bpy.data.worlds.new("StudioWorld")
    bpy.context.scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.16, 0.18, 0.22, 1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.45
    for name, location, power, size in (
        ("Key", (4, -4, 7), 1500, 5),
        ("Fill", (-5, -2, 3), 850, 4),
        ("Rim", (1, 5, 6), 1800, 3),
    ):
        data = bpy.data.lights.new(name, "AREA")
        data.energy = power
        data.shape = "DISK"
        if hasattr(data, "use_shadow"):
            data.use_shadow = True
        data.size = size
        light = bpy.data.objects.new(name, data)
        bpy.context.collection.objects.link(light)
        light.location = location
        light.rotation_euler = (0, 0, 0)


def render_shot(root, output_dir, shot, assets, motion_previews=False):
    clear_scene()
    reference_ids = set(shot.get("reference_asset_ids", []))
    selected = [
        asset for asset in assets
        if asset.get("asset_id") in reference_ids
        or (
            asset.get("shot_id") == shot["shot_id"]
            if asset.get("shot_id")
            else (
                asset.get("scene_id") == shot["scene_id"]
                if asset.get("scene_id")
                else True
            )
        )
    ]
    if not selected:
        raise RuntimeError("No GLB asset matches shot " + shot["shot_id"])
    imported = []
    for asset in selected:
        glb = (root / asset["uri"]).resolve()
        if not glb.is_relative_to(root.resolve()) or not glb.is_file():
            raise RuntimeError("GLB asset path is missing or outside project root")
        bpy.ops.import_scene.gltf(filepath=str(glb))
        imported.extend(list(bpy.context.selected_objects))
    camera, target = frame_camera(imported, shot.get("camera"))
    add_studio_lighting()
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items.keys() else "BLENDER_EEVEE"
    scene.render.resolution_x = int(shot.get("width") or 1280)
    scene.render.resolution_y = int(shot.get("height") or 720)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "AgX"
    output = output_dir / shot["scene_id"] / (shot["shot_id"] + ".png")
    output.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(output)
    bpy.ops.render.render(write_still=True)
    result = {"output": str(output.relative_to(root)), "camera_motion_previews": {
        "status": "not_requested", "frames": []
    }}
    if motion_previews:
        result["camera_motion_previews"] = render_camera_motion_preview_frames(
            camera, target, (shot.get("camera") or {}).get("motion_plan", {}),
            scene, output_dir, root, shot
        )
    return result


def main():
    args = parse_args()
    root = Path(args.root).resolve()
    manifest_path = Path(args.manifest).resolve()
    output_dir = Path(args.output_dir).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    selected_scenes = {s["scene_id"] for s in manifest["scenes"]
                       if not args.scene_id or s["scene_id"] == args.scene_id}
    shots = [s for s in manifest["shots"] if s["scene_id"] in selected_scenes]
    results = []
    for shot in shots:
        results.append({"shot_id": shot["shot_id"], "scene_id": shot["scene_id"],
                        **render_shot(root, output_dir, shot, manifest.get("assets", []), args.motion_previews),
                        "camera_motion_plan": (shot.get("camera") or {}).get("motion_plan", {
                            "type": (shot.get("camera") or {}).get("movement", "static"),
                            "execution": "deferred_to_animation_renderer"
                        })})
    report = {"schema_version": "1.0.0", "project_id": manifest["project_id"],
              "render_type": "3d_reference_stills", "results": results,
              "final_video_created": False, "human_review_required": True,
              "camera_motion_previews_enabled": args.motion_previews}
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "render_manifest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
