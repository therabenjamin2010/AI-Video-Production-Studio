# Human visual review sheet

Run scripts/build_video_review_sheet.py after downloading successful video outputs locally. It extracts one midpoint JPEG per clip and creates a mobile-friendly index.html plus review-report.json.

Example:

    python scripts/build_video_review_sheet.py build/video_manifest_local.json --base-dir . --output-dir build/video-review

Open build/video-review/index.html in a browser to compare representative frames across shots. Failed, missing, empty, and remote-only outputs are listed rather than silently omitted. Remote files must first be downloaded into the project.

This is deliberately a human-review aid, not an AI visual-quality judge. A single midpoint frame cannot assess motion, identity, lip-sync, acting, or continuity across a full clip. Inspect the full videos before accepting shots.
