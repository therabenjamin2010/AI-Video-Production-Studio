# Glass Crown Blender / GLB Readiness

This document describes the read-only readiness process for the Glass Crown project.

## 1. Shot selection

The current Glass Crown package contains a seven-act feature animatic with scene, shot,
character, location, and cinematic-plate records. The existing records do not establish
that a shot needs native 3D. The conservative router therefore continues to use Wan for
ordinary cinematic motion and only routes a shot to Blender when an explicit structured
production requirement says `requires_3d`, `requires_blender`,
`requires_rigged_character_motion`, or `requires_physical_interaction`.

Do not classify dialogue close-ups, ordinary performances, or existing 2D plates as
Blender work merely because they contain a character or location.

## 2. Required GLB inventory

The read-only audit derives a requirements checklist from the project's approved source
records:

- One reusable character GLB per declared character where a shot truly needs a reusable
  3D character. Character identity, wardrobe, proportions, materials, and approved
  animation actions must be locked before registration.
- One reusable environment GLB per declared location where a shot truly needs a 3D
  environment. Environment models should be optimized and use project-consistent scale.
- A separately reviewed prop inventory. The current shot prose is not a sufficiently
  reliable structured source to auto-infer hero props or physical interactions.
- Animated character shots require imported armature actions. Physical interactions
  require imported animated-object actions. The renderer does not invent rigging,
  physics, or animation.

These are pending asset requirements, not registered or approved GLB files. The audit
never creates placeholder files and never marks a planned asset as available.

## 3. Registration and validation

Register only actual project-local GLB 2.0 files through the existing 3D asset bridge.
Every asset must have a unique asset ID, project ownership, a project-relative URI,
an approved/available status, and a valid GLB container. Keep source files under the
project's asset tree. The existing 512 MiB limit applies.

The conventional registry location is:

`projects/glass-crown/assets/3d/asset_registry.json`

Each record should identify its asset type, project ID, asset ID, URI, status, and
applicable scene/shot scope. Do not register the existing JPG plates or stills as GLB
assets; they are image references, not 3D geometry.

## 4. Blender runtime verification

Run the read-only audit on the actual machine that will execute Blender. The report
explicitly records the host scope because a successful GitHub-hosted CI probe does not
prove Blender is installed on a separate Kaggle, Codespaces, or production machine.

The audit checks `blender --version` (or an explicitly supplied executable), project
record consistency, registered GLB headers and lengths, and missing requirements. It
does not install Blender, download models, render, or launch Wan/ComfyUI inference.

## 5. Command and safety

`python -m production.blender_readiness_audit --root . --project-id glass-crown --output build/glass-crown/blender-readiness.json`

A report with blockers is expected until real approved GLB files and the actual Blender
runtime are present. This is a readiness check only; it is not production approval.
The hybrid executor still requires the separate human approval gate before rendering.
