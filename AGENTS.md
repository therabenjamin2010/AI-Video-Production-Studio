# Repository instructions

When a task involves creating, modifying, inspecting, rendering, or exporting a 3D model, use the Sculta skill at `.agents/skills/sculta/SKILL.md`.

Modeling requirements:
- Prefer Sculta-Pipe and the Sculta engine over writing Blender scripts.
- Start dimensioned mechanical designs with `units("mm")`.
- Use named parts for assemblies and `--scene` for multi-part exports.
- Run strict geometry evaluation and deterministic lint.
- Report dimensions, watertightness, non-manifold count, and warnings.
- Never describe a model as manufacturing-ready based only on a successful export. Dimensional tolerances, material suitability, load/strength, and physical fit still need engineering review.
- For repository cloud builds, update `sculta/jobs/request.pipe` and let the **Sculta 3D Model Agent** workflow produce downloadable artifacts.
