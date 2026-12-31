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

## Hybrid execution scheduling

The resource plan now includes a deterministic `execution_schedule` made of dependency-ready batches. A batch can contain independent work from different resource groups; downstream work is held until its declared dependencies complete. CPU encoding can overlap accelerator work when dependencies permit.

By default, Blender rendering and Wan/ComfyUI inference share a single exclusive accelerator lock. This is intentionally conservative because the current worker does not prove that Blender and ComfyUI have isolated devices or enough VRAM to run together. A project may set `parallel_device_isolation: true` only after separate render and inference devices have been measured and confirmed. In that mode, independent Blender and Wan tasks may appear in the same dispatch batch. The setting changes the schedule only; it does not bypass ComfyUI's own queue or start jobs.

For a scene with Blender / Wan / Blender / Wan shots, the planner creates per-shot dependencies and batches rather than treating the scene as one monolithic engine job. The final film assembler continues to use shot order from the storyboard timeline, not scheduler completion order.

## Current execution boundary

The hybrid schedule is currently a read-only dispatch plan. It does not yet launch Blender and Wan jobs concurrently or merge Blender-rendered final shots into the Wan clip manifest. The existing Blender worker renders reference stills and optional camera-motion preview footage; it is not yet a general-purpose final-shot renderer for arbitrary animated 3D scenes. Actual hybrid film execution therefore still requires a production-grade Blender shot-render adapter, a unified per-shot result manifest, and an execution worker that honors the schedule and existing human approval gates. No rendering or model inference is started by building this plan.

## Native Blender final-shot rendering and hybrid execution

A shot routed to Blender now receives a `blender_final_shot_video` task and does not also receive a Wan video-generation task. Direct-AI shots receive Wan video tasks. The workflow invokes `production.hybrid_executor`, which partitions shots using the resource plan, dispatches the engine jobs in dependency-ready schedule order, and merges both engines' results into the existing video-manifest contract consumed by localization, QC, review and film assembly. Assembly still uses storyboard shot order, never worker completion order.

The Blender worker has a guarded `--final-video` mode that requires explicit shot IDs, an approved project-local GLB scene manifest and the existing workflow approval flags. It produces one H.264 MP4 per selected shot. Static GLB geometry supports a static camera or a normalized dolly camera plan. If a shot requires rigged character motion or physical interaction, an imported GLB armature action must exist for rigged character motion, and an imported animated-object action must exist for physical interaction; active imported actions are retimed to the shot duration. The renderer does not invent character animation, simulate unconfigured physics, or claim to produce complex interactions from a static mesh. Unsupported camera motion or missing animation fails closed.

The hybrid executor follows the resource planner's schedule. With default settings, Blender rendering and Wan inference share one exclusive accelerator lane, so the engines alternate safely. CPU encode tasks remain dependency markers and final clip normalization/concatenation is performed by the existing assembly pipeline. Simultaneous Blender and Wan dispatch is available only when `parallel_device_isolation: true` is explicitly configured after separate devices and memory capacity have been measured. That opt-in is not enabled by default.

Optional pre-rendered Blender MP4 control previews for Wan VACE remain supported for Wan-routed shots and retain their existing fingerprint-bound approval. Native Blender final shots are not sent through Wan a second time. Real hybrid execution requires the workflow's human video-generation approval gate; no render or inference is started while planning or validating the workflow.
