# Character Intelligence and Continuity Engine

The continuity engine audits structured screenplay, character bible, environment bible, shot and optional consistency-profile records. It emits a machine-readable `continuity_report.json` with issue severity, stable entity IDs, scene/shot references and corrective actions.

## Checks

- Unknown character/location references and duplicate/missing scene/shot IDs.
- Character visual baseline completeness and approval status.
- Stable character `voice_profile_id` presence and reuse.
- Missing character consistency profiles, identity locks, wardrobe locks and image references.
- Environment baseline approval and locked attributes.
- Per-scene character state, wardrobe baseline, voice ID, reference IDs, location, time of day and scripted continuity notes.
- Per-shot character/location state, consistency-profile references, visual style ID, reference IDs and screen-direction guidance.

## Use

The screenplay pipeline writes `continuity_report.json` alongside the other storyboard artifacts. The Python API is:

```python
from continuity.engine import build_continuity_report
report = build_continuity_report(scenes, shots, characters, environments, consistency_profiles=[])
```

A report with errors is not ready for review. Warnings identify incomplete or unapproved baselines that need a human decision. Never treat a warning as permission to invent character appearance, wardrobe, set design or scripted changes.

## Boundaries

This is a structured metadata audit, not a visual AI model. It does not inspect rendered images, recognize faces, compare frames, detect prop changes, or infer continuity errors from pixels. Only facts explicitly present in screenplay and approved bible/profile records are tracked. Visual similarity QC and automated appearance-change tracking require separate model-backed work and compatible compute.
