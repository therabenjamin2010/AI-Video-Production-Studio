# Automatic AI-First Shot Routing

The production planner chooses a route independently for each storyboard shot. The default is `direct_ai`; ordinary shots do not acquire Blender render, Blender control-video, or depth-estimation tasks.

## Shot metadata

A project may point `production_routing_overrides` at a JSON file. Its optional `scenes` map applies hints to every shot in a scene; its optional `shots` map applies hints to one generated shot. The storyboard planner copies scene hints to each shot, then applies shot-specific overrides. For example:

- `requires_precise_3d_geometry`
- `requires_repeatable_camera`
- `requires_physical_interaction`
- `requires_rigged_character_motion`

Example:

```json
{
  "scenes": {
    "scene-003": {
      "production_requirements": {
        "requires_precise_3d_geometry": true
      }
    }
  },
  "shots": {
    "scene-004-shot-02": {
      "reusable_3d_asset_ids": ["hero-vehicle"]
    }
  }
}
```

The project workflow passes this file to the storyboard stage through `production_routing_overrides`. Unknown scene/shot IDs, unsupported fields, invalid requirement flags, and duplicate asset IDs are rejected.

## Route selection

- No requirement and no reusable 3D asset: `direct_ai`.
- One or more explicit 3D requirements: `blender_assisted`.
- One or more registered reusable 3D assets and no explicit requirement: `reusable_3d`.

An explicit 3D requirement takes precedence over the reusable-asset route. The planner creates Blender reference/control tasks only for shots on a 3D route. If a VACE control profile is selected, its control-video and optional depth tasks are also limited to those shots. Direct-AI shots have no Blender dependency and receive no control-video conditioning.

## Reusable asset validation

Reusable IDs must exist in the project's `build/three-d/<project_id>/assets.json` registry. Each active record must belong to the current project, have `available` or `approved` status, point to a project-relative `.glb` file inside the project root, remain under 512 MiB, and contain a valid GLB 2.0 header. Missing, unavailable, malformed, or cross-project assets fail planning instead of silently falling back.

## Approval and execution boundaries

The resource plan is read-only. It does not start Blender, load model weights, submit a ComfyUI prompt, or execute video generation. Existing video-generation approval remains mandatory. When a Blender preview manifest is configured, the Blender-preview approval is fingerprinted against that manifest, the storyboard, and the resource plan, so changing the route plan invalidates the approval.

At runtime, a shot explicitly routed through 3D must have a validated Blender preview of the selected kind before VACE handoff. If no shots are routed through 3D, the presence of an optional preview manifest does not force direct-AI shots to have Blender control footage.

## Scope and limitations

Routing is automatic once structured shot metadata is present. It deliberately does not guess 3D requirements from free-form screenplay prose; missing metadata defaults to direct AI to avoid unnecessary renders. This repository's storyboard planner is deterministic, so semantic classification of arbitrary prose is a separate future capability. The planner reports intended work only; it does not estimate actual render time or VRAM.
