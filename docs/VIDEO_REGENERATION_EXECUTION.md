# Approved video clip regeneration

The video correction lane is a separate operation from still-image/keyframe regeneration.
It requires an explicit approval JSON record with `approved: true`, a reviewer, an
`execution_status` of `approved_not_executed`, and an original request containing:

- Original job/project/scene/shot IDs, prompt, negative prompt, duration, width, height, FPS and seed.
- A ComfyUI API workflow template path with explicit bindings.
- The approved keyframe file inside the studio directory and the ComfyUI input filename.
- Optional approved keyframe SHA-256, model name, reference asset IDs and consistency profile.

Example invocation:

```bash
python -m quality.video_regeneration_executor approvals/video-shot-01.json \
  --root . --server http://127.0.0.1:8188
```

The executor verifies the approved keyframe fingerprint, uploads that unchanged still to the configured ComfyUI input folder under its approved filename, and preserves the original workflow template. It consumes
the approval before inference, allows a revised prompt only when it is stored in that
approved record, localizes the returned clip, and records ffprobe technical QC. The
result is queued as pending human review and is never automatically promoted into the
film timeline. A failed generation or localization consumes the one-use approval.

A local ComfyUI server, compatible workflow JSON, installed video model/custom nodes,
and sufficient compute are required. Tests use fake adapters/localizers and do not run
video inference or render a real clip. ffprobe checks stream/container integrity only;
it does not assess motion quality, identity, lip sync or visual continuity.

## Browser workspace

The Visual Production Workspace includes an **Approved video clip regeneration** panel.
Paste the original shot request, approved keyframe path, workflow-template path and
ComfyUI input filename; save a reviewer approval; then execute it separately. The
approved keyframe is fingerprinted when approval is saved and rechecked before use.
Generated clips appear in the asset gallery as video retries marked pending human
review. The browser does not automatically replace the timeline clip or approved still.


## Routed correction handoff

When a video QC finding is routed to `video_regeneration_candidate`, the review queue
shows a **Prepare approved video retry** action. First approve the revised prompt through
the existing **Approve revised prompt** control. Then supply the approved keyframe path,
ComfyUI workflow-template path, and ComfyUI input filename. The bridge verifies the
current correction plan and original review request, requires the persisted human prompt
approval, and creates the one-use video approval record. It does not execute generation;
the separate **Execute approved video retry** control remains the final action gate.
