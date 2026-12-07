# Film Delivery and Provenance Manifest

The delivery stage inventories the final film, audio masters, subtitle files, artwork and other deliverables. It records relative/absolute source paths, byte sizes, SHA-256 hashes, declared media type, role, model/source and operator-supplied license metadata.

## Input
```json
{
  "project": {"project_id": "film-001", "title": "The Last Light", "version": "1.0",\n              "required_roles": ["film_master", "landscape_export", "vertical_export",\n                                 "square_export", "final_audio_mix", "subtitle_file",\n                                 "provenance_record", "qc_report"]},
  "assets": [
    {"asset_id": "film-master", "role": "film_master", "path": "build/final_film.mp4",
     "media_type": "video/mp4", "license": "operator-confirmed",
     "source": "local production", "model": "local open model"}
  ]
}
```

## Run
```bash
python -m production.delivery examples/delivery-manifest.template.json \
  --base-dir . --output build/delivery_manifest.json
```

All asset paths are resolved against `--base-dir` and must remain inside that project root. Absolute paths are accepted only when they resolve inside the root; parent traversal and symlinks targeting files outside the root are recorded as blocking errors and are never hashed. Missing files block release. Missing license declarations create warnings. A clean manifest only means files are present and metadata fields were supplied; it is not a legal opinion, ownership check, automated copyright clearance or approval to publish. Human release approval and platform-specific exports remain separate.

## Release completeness gates

Set `project.required_roles` to the deliverable roles required by this production. The manifest blocks release if any required role has no existing in-project file. A role is considered present only when its referenced file exists; a missing file cannot satisfy a required role. The summary reports the required-role count and missing roles.

The example shows a comprehensive release profile: master, landscape/vertical/square exports, final audio mix, subtitles, provenance record and QC report. Adjust the list when a production intentionally omits a deliverable (for example, a dialogue-free film may not need subtitles). This is a completeness gate, not a media-content validator: file hashes do not prove that a video has the correct aspect ratio, that audio is actually mixed into the master, or that subtitles are synchronized. Those checks must be supplied by the relevant media QC stages and human review.


### Automatic conventional inventory

To avoid hand-writing the eight standard inventory entries, run:

```bash
python -m production.delivery examples/delivery-manifest.template.json --base-dir . --standard-inventory
```

The standard inventory checks these conventional paths: `build/final_film.mp4`, three files under `build/exports/`, `build/final_audio.wav`, `build/final_film.srt`, `build/provenance.json` and `build/qc_report.json`. Missing files remain in the inventory and block a release when their roles are required. If your workflow uses different output paths, use the JSON inventory instead and set the matching role names.

The audio mixer now also verifies that FFmpeg actually created a non-empty mix and records its byte size. A zero exit code alone is not accepted as proof of a usable audio deliverable.


## Role-aware final media QC

After generating the master and derivatives, create a delivery inventory, run role-aware QC, then rebuild the manifest so it hashes the QC report:

```bash
python -m production.exports build/final_film.mp4 --output-dir build/exports
python -m production.delivery examples/delivery-manifest.template.json --base-dir . --standard-inventory
python -m quality.release_qc build/delivery_manifest.json --base-dir . --output build/qc_report.json
python -m production.delivery examples/delivery-manifest.template.json --base-dir . --standard-inventory
```

The release QC runner routes assets by their delivery role. It verifies exact width, height, frame rate and duration for the three derivative profiles using ffprobe; inspects the film master's video stream; checks the final audio mix for an audio stream and basic level issues; and validates SRT timestamps, cue order and non-empty caption text. It rejects paths outside the project root, missing files, and failed media inspections. The resulting `build/qc_report.json` is the standard QC deliverable in the release inventory.

This remains technical QC, not a substitute for watching the film: it does not establish subtitle-to-speech accuracy, lip-sync, intelligent reframing, creative continuity, integrated LUFS/true peak, or subjective sound quality. Human review and final release approval remain explicit.


### Studio dashboard integration

The browser workspace exposes the same release check at **Final delivery media quality**. The dashboard reads the saved `build/delivery_manifest.json`, runs local FFprobe/FFmpeg inspections on request, writes `build/qc_report.json`, and displays per-role status, dimensions, frame rate, duration, audio-stream presence, subtitle cue counts and issues. Refresh loads the latest saved report without rerunning analysis.

The QC report asset is deliberately excluded from inspecting itself. After the first QC run, rebuild the delivery manifest so it records the QC report's final size and SHA-256 hash. The dashboard does not publish or modify the film media.


## Final release gate and explicit human approval

The final gate is deliberately separate from media generation and technical QC. Once the final delivery manifest has been rebuilt (so it contains current file hashes) and the latest QC report says `passed`, evaluate readiness:

```bash
python -m production.release_gate --base-dir .
```

The gate blocks if the manifest is absent or not clean, required roles or files are missing, any in-project asset has changed since its manifest hash was recorded, a path escapes the project root, or the QC report is absent, invalid, failed or marked for review. A warning-bearing manifest is not considered ready; resolve the warning and rebuild it.

The studio dashboard's **Final release approval gate** exposes the same checks. A named reviewer first prepares a uniquely identified approval, then separately confirms it. The approval is bound to SHA-256 hashes of both the delivery manifest and QC report. Confirmation rechecks readiness and both hashes, requires the same reviewer, and consumes the approval by moving it into `approvals/releases/consumed/` before writing `build/release_record.json`. A consumed approval cannot be replayed. Any manifest/QC change requires a fresh review and approval.

A successful record means only **human_approved_ready**. It is an auditable local decision, not an upload, distribution, platform publish, legal clearance or guarantee of creative quality. The studio does not publish the film through this gate.


## Coordinated production delivery controller

The controller runs the final packaging stages in a single ordered workflow and saves a stage-by-stage report at `build/delivery_controller_report.json`. Start from the example configuration:

```bash
cp examples/delivery-controller.template.json build/delivery-controller.json
```

Edit the copied JSON for the current project:
- Set `project.project_id` and the exact `required_roles` for the deliverables this film must contain.
- Confirm `master_file` points to the reviewed master.
- Choose any combination of landscape, vertical and square export profiles; `pad` preserves the full frame while `crop` requires additional visual review.
- Set `audio.timeline_file` to the final audio timeline JSON to render a synchronized WAV mix. Leave it null only if audio is already embedded in the master and a separate mix is not required.
- Set `subtitles.source_file` to a structurally valid SRT to package it at the requested output path.
- Fill in truthful license/source/model metadata for each creative asset role. Blank license metadata creates a review warning and prevents release readiness. Do not claim a license that has not been verified.
- Use `additional_assets` for posters, project files or other deliverables outside the standard inventory.

Run a no-render plan first, then execute:

```bash
python -m production.delivery_controller --config build/delivery-controller.json --base-dir . --plan-only
python -m production.delivery_controller --config build/delivery-controller.json --base-dir .
```

The controller validates the master, renders selected aspect-ratio derivatives, mixes configured audio with strict missing-asset checks, validates and packages subtitles, writes provenance hashes, builds the delivery manifest, runs role-aware technical QC, refreshes the manifest to hash the final QC report, and evaluates release readiness. It stops on a failed packaging stage and writes the report for diagnosis. The dashboard exposes the same operation under **Complete production delivery controller**; configure the path to the copied JSON file before running.

The controller does not create missing dialogue, music, SFX or subtitles, and does not guess licensing metadata. If a stage is not configured, it is skipped; if its role remains required, the release gate will remain blocked. A successful result is only `ready_for_human_approval`: the reviewer must still watch the film and separately use the one-use release approval gate. No automatic approval, upload or publishing occurs.


### Dashboard delivery configuration manager

The studio now includes **Production delivery configuration manager** above the delivery controller. It loads the starter template or the last saved project configuration and lets the operator set the project ID/title, reviewed master path, export folder and framing, optional audio timeline, subtitle source/output, provenance path, selected landscape/vertical/square exports, and required delivery roles. Asset source/license/model metadata can be supplied in the metadata field as JSON.

Use **Load saved settings** to restore the current configuration and **Validate and save settings** to persist it at `build/delivery-controller.json`. Saving validates supported export profiles, required roles, metadata types and project-relative paths; it does not run FFmpeg or alter media. The complete delivery controller now uses this saved file by default. Saving a configuration does not mean its referenced files exist: the delivery run checks those inputs and the release gate checks the resulting outputs. Optional audio and subtitles can be left blank, but their roles must also be removed from the required deliverables if they are not part of the intended package.
