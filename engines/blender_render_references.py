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
    parser.add_argument("--shot-ids")
    parser.add_argument("--final-video", action="store_true")
    parser.add_argument("--motion-previews", action="store_true")
    parser.add_argument("--camera-animation", action="store_true")
    parser.add_argument("--character-animation", action="store_true")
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


def render_camera_animation_preview(camera, target, motion_plan, scene, output_dir, root, shot):
    """Render a short MP4 camera-move preview; character animation is not inferred."""
    plan = motion_plan if isinstance(motion_plan, dict) else {}
    keyframes = plan.get("keyframes", [])
    if plan.get("type") != "dolly" or len(keyframes) < 2 or len(keyframes) > 12:
        return {"status": "not_supported", "reason": "only normalized dolly camera plans are supported", "output": None}
    duration = shot.get("duration_seconds", 5)
    fps = shot.get("fps", 24)
    if (not isinstance(duration, (int, float)) or isinstance(duration, bool)
            or not math.isfinite(float(duration)) or not 0.5 <= float(duration) <= 60):
        raise RuntimeError("camera animation duration must be between 0.5 and 60 seconds")
    if not isinstance(fps, int) or isinstance(fps, bool) or not 12 <= fps <= 60:
        raise RuntimeError("camera animation fps must be an integer from 12 to 60")
    frame_count = int(round(float(duration) * fps))
    if frame_count < 2 or frame_count > 3600:
        raise RuntimeError("camera animation frame count is outside the safe limit")
    base_offset = camera.location - target
    if base_offset.length <= 0:
        return {"status": "not_supported", "reason": "camera has no valid distance from its target", "output": None}
    previous_progress = -1.0
    validated = []
    for keyframe in keyframes:
        scale, progress = keyframe.get("distance_scale"), keyframe.get("progress")
        if (not isinstance(scale, (int, float)) or isinstance(scale, bool)
                or not math.isfinite(float(scale)) or scale <= 0):
            raise RuntimeError("camera motion keyframe distance_scale must be finite and positive")
        if (not isinstance(progress, (int, float)) or isinstance(progress, bool)
                or not math.isfinite(float(progress)) or not 0 <= progress <= 1
                or progress <= previous_progress):
            raise RuntimeError("camera motion keyframe progress must increase within 0..1")
        previous_progress = float(progress)
        validated.append((float(progress), float(scale)))
    if validated[0][0] != 0.0 or validated[-1][0] != 1.0:
        raise RuntimeError("camera animation keyframes must start at 0 and end at 1")
    animation_dir = output_dir / "camera-animation-previews" / shot["scene_id"]
    animation_dir.mkdir(parents=True, exist_ok=True)
    output = animation_dir / (shot["shot_id"] + ".mp4")
    scene.frame_start, scene.frame_end, scene.render.fps = 1, frame_count, fps
    for progress, scale in validated:
        frame = 1 + int(round(progress * (frame_count - 1)))
        camera.location = target + base_offset * scale
        camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
        camera.keyframe_insert(data_path="location", frame=frame)
        camera.keyframe_insert(data_path="rotation_euler", frame=frame)
    if camera.animation_data and camera.animation_data.action:
        for curve in camera.animation_data.action.fcurves:
            for point in curve.keyframe_points:
                point.interpolation = "BEZIER"
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "MEDIUM"
    scene.render.filepath = str(output)
    bpy.ops.render.render(animation=True)
    camera.animation_data_clear()
    return {"status": "rendered", "type": "camera_only_dolly_preview",
            "output": str(output.relative_to(root)), "duration_seconds": float(duration),
            "fps": fps, "frame_count": frame_count,
            "character_animation": "not_inferred_or_modified"}


def render_character_animation_preview(imported, scene, output_dir, root, shot):
    """Render only animation actions already attached to imported GLB armatures."""
    armatures, ranges = [], []
    for obj in imported:
        if getattr(obj, "type", None) != "ARMATURE":
            continue
        animation_data = getattr(obj, "animation_data", None)
        if animation_data is None:
            continue
        action = getattr(animation_data, "action", None)
        if action is not None:
            start, end = action.frame_range
            armatures.append({"object": obj.name, "action": action.name})
            ranges.append((float(start), float(end)))
        for track in getattr(animation_data, "nla_tracks", []):
            for strip in track.strips:
                if getattr(strip, "action", None) is not None:
                    armatures.append({"object": obj.name, "action": strip.action.name, "track": track.name})
                    ranges.append((float(strip.frame_start), float(strip.frame_end)))
    if not ranges:
        return {"status": "not_available", "reason": "no imported armature has an assigned action or NLA action", "output": None, "animated_armatures": []}
    start, end = min(x[0] for x in ranges), max(x[1] for x in ranges)
    if not math.isfinite(start) or not math.isfinite(end) or end <= start:
        return {"status": "not_available", "reason": "imported GLB animation has an invalid frame range", "output": None, "animated_armatures": armatures}
    frame_count = int(math.ceil(end - start)) + 1
    if frame_count < 2 or frame_count > 3600:
        raise RuntimeError("imported GLB character animation must contain 2..3600 frames")
    fps = shot.get("fps", 24)
    if not isinstance(fps, int) or isinstance(fps, bool) or not 12 <= fps <= 60:
        raise RuntimeError("character animation preview fps must be an integer from 12 to 60")
    scene.frame_start, scene.frame_end, scene.render.fps = int(math.floor(start)), int(math.ceil(end)), fps
    scene.frame_set(scene.frame_start)
    folder = output_dir / "character-animation-previews" / shot["scene_id"]
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / (shot["shot_id"] + ".mp4")
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format, scene.render.ffmpeg.codec = "MPEG4", "H264"
    scene.render.ffmpeg.constant_rate_factor = "MEDIUM"
    scene.render.filepath = str(output)
    bpy.ops.render.render(animation=True)
    return {"status": "rendered", "type": "existing_glb_armature_actions", "output": str(output.relative_to(root)), "fps": fps, "frame_start": scene.frame_start, "frame_end": scene.frame_end, "frame_count": frame_count, "animated_armatures": armatures, "motion_source": "imported_glb_actions_only"}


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


def _retime_imported_actions(imported, frame_count):
    """Retiming imported GLB object/armature actions to the requested shot duration."""
    actions, records = {}, []
    for obj in imported:
        animation_data = getattr(obj, "animation_data", None)
        action = getattr(animation_data, "action", None) if animation_data else None
        if action is None:
            continue
        start, end = map(float, action.frame_range)
        if not math.isfinite(start) or not math.isfinite(end) or end <= start:
            raise RuntimeError("imported GLB animation action has an invalid frame range")
        if action.name not in actions:
            actions[action.name] = (action, start, end)
        records.append({"object": obj.name, "object_type": obj.type, "action": action.name})
    for action, start, end in actions.values():
        scale = (frame_count - 1) / (end - start)
        for curve in action.fcurves:
            for point in curve.keyframe_points:
                point.co.x = 1 + (point.co.x - start) * scale
                point.handle_left.x = 1 + (point.handle_left.x - start) * scale
                point.handle_right.x = 1 + (point.handle_right.x - start) * scale
            curve.update()
    return records




def render_final_shot_video(imported, camera, target, scene, output_dir, root, shot):
    """Render one selected GLB shot to an H.264 MP4 final-shot asset."""
    duration = shot.get("duration_seconds", 5)
    fps = shot.get("fps", 24)
    width, height = shot.get("width", 1280), shot.get("height", 720)
    if (not isinstance(duration, (int, float)) or isinstance(duration, bool)
            or not math.isfinite(float(duration)) or not 0.1 <= float(duration) <= 60):
        raise RuntimeError("final Blender shot duration must be between 0.1 and 60 seconds")
    if not isinstance(fps, int) or isinstance(fps, bool) or not 12 <= fps <= 60:
        raise RuntimeError("final Blender shot fps must be an integer from 12 to 60")
    if any(not isinstance(value, int) or isinstance(value, bool) or not 64 <= value <= 4096
           for value in (width, height)):
        raise RuntimeError("final Blender shot dimensions must be integers from 64 to 4096")
    frame_count = max(2, int(round(float(duration) * fps)))
    if frame_count > 3600:
        raise RuntimeError("final Blender shot exceeds the 3600-frame safety limit")
    requirements = shot.get("production_requirements", {})
    if not isinstance(requirements, dict):
        raise RuntimeError("production_requirements must be an object")
    animated_actions = _retime_imported_actions(imported, frame_count)
    has_armature_action = any(item["object_type"] == "ARMATURE" for item in animated_actions)
    if requirements.get("requires_rigged_character_motion") and not has_armature_action:
        raise RuntimeError("shot requires rigged character motion but no imported GLB armature action is available")
    if requirements.get("requires_physical_interaction") and not animated_actions:
        raise RuntimeError("shot requires physical interaction but no imported GLB object animation action is available; static GLB geometry is insufficient")
    motion = (shot.get("camera") or {}).get("motion_plan", {})
    if motion and motion.get("type") not in {"static", "dolly"}:
        raise RuntimeError("final Blender shot currently supports static or dolly camera motion only")
    scene.frame_start, scene.frame_end, scene.render.fps = 1, frame_count, fps
    scene.render.resolution_x, scene.render.resolution_y = width, height
    scene.render.resolution_percentage = 100
    if motion.get("type") == "dolly":
        keyframes = motion.get("keyframes", [])
        if not isinstance(keyframes, list) or len(keyframes) < 2 or len(keyframes) > 12:
            raise RuntimeError("dolly motion requires 2..12 keyframes")
        base_offset = camera.location - target
        previous = -1.0
        for item in keyframes:
            progress, scale = item.get("progress"), item.get("distance_scale")
            if (not isinstance(progress, (int, float)) or isinstance(progress, bool)
                    or not math.isfinite(float(progress)) or not 0 <= progress <= 1 or progress <= previous):
                raise RuntimeError("dolly progress values must increase within 0..1")
            if (not isinstance(scale, (int, float)) or isinstance(scale, bool)
                    or not math.isfinite(float(scale)) or scale <= 0):
                raise RuntimeError("dolly distance scales must be finite and positive")
            previous = float(progress)
            frame = 1 + int(round(float(progress) * (frame_count - 1)))
            camera.location = target + base_offset * float(scale)
            camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
            camera.keyframe_insert(data_path="location", frame=frame)
            camera.keyframe_insert(data_path="rotation_euler", frame=frame)
        if camera.animation_data and camera.animation_data.action:
            for curve in camera.animation_data.action.fcurves:
                for point in curve.keyframe_points:
                    point.interpolation = "BEZIER"
    folder = output_dir / "final-shots" / shot["scene_id"]
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / (shot["shot_id"] + ".mp4")
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format, scene.render.ffmpeg.codec = "MPEG4", "H264"
    scene.render.ffmpeg.constant_rate_factor = "MEDIUM"
    scene.render.filepath = str(output)
    scene.frame_set(1)
    bpy.ops.render.render(animation=True)
    if not output.is_file() or output.stat().st_size <= 12:
        raise RuntimeError("Blender completed without creating a non-empty final MP4")
    with output.open("rb") as stream:
        signature = stream.read(12)
    if signature[4:8] != b"ftyp":
        raise RuntimeError("Blender final-shot output does not have a valid MP4 signature")
    return {
        "status": "rendered", "output": str(output.relative_to(root)),
        "duration_seconds": float(duration), "fps": fps, "frame_count": frame_count,
        "width": width, "height": height, "animated_objects": animated_actions,
        "camera_motion": motion.get("type", "static"),
        "motion_validation": "required_imported_actions_present" if requirements.get("requires_rigged_character_motion") or requirements.get("requires_physical_interaction") else "static_or_camera_motion",
    }


def render_shot(root, output_dir, shot, assets, motion_previews=False, camera_animation=False, character_animation=False, final_video=False):
    clear_scene()
    reference_ids = set(shot.get("reference_asset_ids", [])) | set(shot.get("reusable_3d_asset_ids", []))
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
    initial_camera_location = camera.location.copy()
    initial_camera_rotation = camera.rotation_euler.copy()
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
    if not final_video:
        scene.render.filepath = str(output)
        bpy.ops.render.render(write_still=True)
    result = {"output": str(output.relative_to(root)) if not final_video else None, "camera_motion_previews": {
        "status": "not_requested", "frames": []
    }}
    if motion_previews:
        camera.location = initial_camera_location
        result["camera_motion_previews"] = render_camera_motion_preview_frames(
            camera, target, (shot.get("camera") or {}).get("motion_plan", {}),
            scene, output_dir, root, shot
        )
    result["camera_animation_preview"] = {"status": "not_requested", "output": None}
    if camera_animation:
        camera.location = initial_camera_location
        camera.rotation_euler = initial_camera_rotation
        result["camera_animation_preview"] = render_camera_animation_preview(
            camera, target, (shot.get("camera") or {}).get("motion_plan", {}),
            scene, output_dir, root, shot
        )
    result["character_animation_preview"] = {"status": "not_requested", "output": None}
    if character_animation:
        camera.location = initial_camera_location
        camera.rotation_euler = initial_camera_rotation
        result["character_animation_preview"] = render_character_animation_preview(imported, scene, output_dir, root, shot)
    if final_video:
        camera.location = initial_camera_location
        camera.rotation_euler = initial_camera_rotation
        result["final_video"] = render_final_shot_video(imported, camera, target, scene, output_dir, root, shot)
    return result


def main():
    args = parse_args()
    root = Path(args.root).resolve()
    manifest_path = Path(args.manifest).resolve()
    output_dir = Path(args.output_dir).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    selected_scenes = {s["scene_id"] for s in manifest["scenes"]
                       if not args.scene_id or s["scene_id"] == args.scene_id}
    requested_shots = set(args.shot_ids.split(",")) if args.shot_ids else None
    shots = [s for s in manifest["shots"] if s["scene_id"] in selected_scenes
             and (requested_shots is None or s["shot_id"] in requested_shots)]
    if requested_shots is not None and {s["shot_id"] for s in shots} != requested_shots:
        raise RuntimeError("one or more requested shot IDs are missing from the selected 3D manifest")
    if args.final_video and not requested_shots:
        raise RuntimeError("final-video mode requires explicit --shot-ids")
    results = []
    for shot in shots:
        results.append({"shot_id": shot["shot_id"], "scene_id": shot["scene_id"],
                        **render_shot(root, output_dir, shot, manifest.get("assets", []), args.motion_previews, args.camera_animation, args.character_animation, args.final_video),
                        "camera_motion_plan": (shot.get("camera") or {}).get("motion_plan", {
                            "type": (shot.get("camera") or {}).get("movement", "static"),
                            "execution": "deferred_to_animation_renderer"
                        })})
    report = {"schema_version": "1.0.0", "project_id": manifest["project_id"],
              "render_type": "final_shot_videos" if args.final_video else "3d_reference_stills", "results": results,
              "final_video_created": bool(args.final_video), "human_review_required": True,
              "camera_motion_previews_enabled": args.motion_previews,
              "camera_animation_enabled": args.camera_animation,
              "character_animation_enabled": args.character_animation,
              "final_video_created": bool(args.final_video)}
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "render_manifest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
