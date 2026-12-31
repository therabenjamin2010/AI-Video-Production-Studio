# Multi-engine 3D asset generation

## Status

A non-executing routing contract is being added for three asset-generation
routes:

1. Hunyuan3D 2.1 shape generation for high-detail image-conditioned object
   geometry. Official documentation lists 10 GB VRAM for shape, 21 GB for
   texture generation and 29 GB for the combined pipeline. On the known
   14.56 GB-per-T4 profile, only shape-only inference is a candidate.
2. Stable Fast 3D for fast image-to-3D objects and previews.
3. Blender procedural generation for parameterized terrain, trees, vegetation,
   rocks, water and environment assets. This is procedural generation, not a
   learned model.

TRELLIS.2 remains an optional future backend. Its official repository specifies
at least 24 GB VRAM on one GPU, so it is not enabled for the known T4 profile.
Two T4 cards do not combine their VRAM into one pool.

## Architecture

The asset router returns a deterministic plan. It does not import model
packages, download weights, start a process, reserve a GPU, or generate an
asset. All providers target GLB. A future provider adapter must validate the
GLB, normalize scale and origin, check mesh/material/UV integrity, optimize
geometry, and render reference views.

Approved GLBs are consumed by Blender and Three.js. Reference images rendered
from approved 3D assets, together with identity notes, are supplied to Wan;
Wan does not ingest GLB geometry directly.

## Safety and compute policy

- Model weights and dependencies are not downloaded automatically.
- No inference or rendering job is started by planning or readiness checks.
- Paid compute is disabled by default.
- GPU jobs and model downloads require explicit operator approval.
- A provider is not considered installed merely because it appears in config.

## Remaining implementation stages

This stage defines routing and the shared output contract only. Concrete
inference adapters, Blender procedural asset builders, dashboard controls,
GLB validators and real GPU acceptance tests remain to be implemented.
No model weights have been downloaded and no generated asset has been verified.

## Official upstream references

- Hunyuan3D 2.1: https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1
- Stable Fast 3D: https://github.com/Stability-AI/stable-fast-3d
- TRELLIS.2: https://github.com/microsoft/TRELLIS.2
- Blender: https://www.blender.org/
