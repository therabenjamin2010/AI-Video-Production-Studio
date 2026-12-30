# Blender + Three.js integration audit

Audit date: 2026-12-30
Audited branch: `feature/video-quality-modes`
Audit base commit: `73a4ac83e5b2ca811d8f82970c92d392190d85e0`

## Executive finding

The Studio does **not** contain a rebuilt Blender or Three.js engine, and it does **not** currently vendor either complete upstream project. It integrates the existing Blender executable and official Three.js browser modules through project-specific glue code.

## Blender

**Existing upstream software**
- Blender is the mature open-source 3D creation and rendering application: [blender/blender](https://github.com/blender/blender).
- The Studio worker discovers an installed `blender` executable (or accepts an explicit executable path) and invokes it with `--background --python`.
- The rendering script imports Blender's own `bpy` and `mathutils` APIs; it does not implement a renderer, mesh engine, animation system, or physics engine.

**Studio integration code**
- `engines/blender_worker.py`: project safety checks, executable discovery, explicit approval gates, and subprocess orchestration.
- `engines/blender_render_references.py`: Studio-specific GLB import, shot framing, lighting, reference stills, and optional review-only camera/armature animation previews.
- `production/three_d_scene_bridge.py`: derives a renderer-neutral manifest from the existing scene-to-shot production package and validates registered GLB files.
- Dashboard API/UI: prepares manifests, registers project-relative GLBs, and exposes readiness/approval actions.

**Decision**
Keep these pieces as integration glue. Do not copy or rebuild Blender's source tree inside the Studio repository. Install/use a compatible official Blender release on the rendering host, then let the guarded worker call it. Blender's source repository is not a lightweight Python package to vendor into this app.

## Three.js

**Existing upstream software**
- The viewer imports official Three.js 0.170.0 modules from jsDelivr: `three.module.js`, `OrbitControls.js`, and `GLTFLoader.js`.
- The upstream project includes a full browser-based [Three.js Editor](https://github.com/mrdoob/three.js/tree/dev/editor), not just the rendering library.

**Studio integration code**
- `studio_ui/static/three_d_workspace.html` is a compact, project-aware viewer (about 6.6 KB at audit time). It initializes the renderer, lights, grid, axes, orbit controls and GLTF loader.
- The viewer authenticates with the Studio parent window, reads the shared scene manifest, and loads registered GLB paths through the Studio media API.
- It is not the full Three.js Editor: it does not provide full scene authoring, object hierarchy, material/property editing, or project export workflows.

**Decision**
Keep the lightweight viewer for fast mobile-friendly production review because its authentication and manifest integration are Studio-specific. Evaluate the upstream Three.js Editor as an optional authoring workspace instead of rebuilding editor functions in this app. If adopted, pin a specific upstream commit/release, review its license and dependency footprint, and bridge its GLB exports through the existing validated asset-registration API. Do not create a second independent scene/shot registry.

## Shared architecture and duplication check

| Capability | Current owner | Decision |
|---|---|---|
| Script, scene, shot, character and continuity truth | Existing production package | Keep as the only source of truth |
| Renderer-neutral scene/shot manifest | Studio bridge | Keep; this is integration glue |
| GLB validation and project registration | Studio bridge/API | Keep; avoid parallel asset catalogs |
| 3D viewport, orbit and GLB preview | Three.js library + small Studio viewer | Keep for review; don't recreate the graphics engine |
| Full interactive scene authoring | Not currently implemented | Reuse/evaluate upstream Three.js Editor |
| Offline 3D rendering and animation evaluation | Blender application | Use installed upstream Blender |
| Shot-specific framing, lighting and review outputs | Studio Blender script | Keep as Studio automation, not a Blender replacement |

## Gaps and follow-up

1. Blender is an external runtime dependency. The repository does not install it, bundle it, or guarantee that the rendering host has it. The worker reports `blocked_blender_not_installed` when absent.
2. Three.js is loaded from a pinned CDN version, not vendored locally. The browser needs network access to that CDN; this viewer has no offline package fallback.
3. The official Three.js Editor has not been imported or integrated. It should be a separately approved feature because it is an authoring surface, not a drop-in replacement for the authenticated production viewer.
4. Blender camera/character MP4 previews are review assets unless the chosen video model has an explicit video-conditioning contract. The Wan2.1 VACE adapter provides that declared path; ordinary I2V adapters remain image-only.
5. No actual Blender render, GPU generation, software installation, model download, deployment, merge, or main-branch change is part of this audit.

## Upstream project references

- Blender: https://github.com/blender/blender
- Three.js library and official Editor: https://github.com/mrdoob/three.js
- Official Three.js Editor directory: https://github.com/mrdoob/three.js/tree/dev/editor
- ComfyUI Wan2.1 VACE workflow guide: https://github.com/Comfy-Org/docs/blob/main/tutorials/video/wan/vace.mdx
- ComfyUI native video loader: https://docs.comfy.org/built-in-nodes/LoadVideo
