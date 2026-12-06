# Visual Production Workspace

The browser panel includes a read-only workspace for locally generated media.

## What it displays
- Character, environment and prop reference images from the reference manifest and asset bridge.
- Shot keyframes from the keyframe manifest and shot-reference bridge.
- Video previews from the localized video manifest.
- Generated character dialogue audio from the dialogue audio manifest.
- Voice IDs and approval states from the approved cast or casting recommendation file.
- The current human-gated regeneration queue from the video review package.

## Security
- The media endpoint is protected by the same bearer token as the API.
- Only image, video and audio extensions are served.
- Absolute paths outside the studio root and relative path traversal are rejected.
- The gallery is read-only. It does not execute arbitrary commands or start regeneration.

## Important limitations
- The workspace can only preview real local media files. Mock/simulated outputs are not presented as generated media.
- Voice assignment display is metadata; it does not audition or evaluate voice quality.
- Review queue items are displayed for operator attention. Regeneration still requires a deliberate, separately configured workflow and human approval.
- No automatic face recognition, character identity verification or semantic visual judgment is implied by a gallery preview.
