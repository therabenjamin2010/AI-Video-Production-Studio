# Unified character continuity review

This layer creates one shot-by-shot human review package from the existing
appearance candidate ranker, character tracking report and film-level
continuity audit.

## Python API

```python
from quality.character_review import build_character_review_package

package = build_character_review_package(
    expected_shot_plan,
    appearance_report=appearance_candidates,
    tracking_report=character_tracking,
    film_continuity_report=film_continuity,
    detection_to_shot={"det-001": "shot-001"},
    clip_to_shot={"clip-001": "shot-001"}
)
```

Mapping dictionaries are optional when detection IDs or clip asset IDs already
match shot IDs, or when appearance results contain `shot_id`. Unknown mapped
shots and duplicate continuity rows are rejected.

The output includes expected entities, candidate rankings, tracking issues,
film continuity status, reason codes and an empty human-decision record for
each shot. Appearance candidate suggestions never become approved identities
automatically. The module only combines reports and performs no inference.


## Command-line usage

Create an input JSON containing the expected shot plan and whichever reports
are available:

```json
{
  "expected_plan": {"shots": []},
  "appearance_report": {"results": []},
  "tracking_report": {"results": []},
  "film_continuity_report": {"results": []},
  "detection_to_shot": {"det-001": "shot-001"},
  "clip_to_shot": {"clip-001": "shot-001"}
}
```

Then run:

```bash
python -m quality.character_review build/character_review_input.json \
  --output build/character_review_package.json
```

The browser workspace reads this optional package and displays its per-shot
decision, candidate suggestions, tracking status and reason codes. The UI is
read-only for this report; it does not silently approve candidate identities.
