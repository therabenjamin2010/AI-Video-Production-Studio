# Integrated Production Studio

The integrated workflow builder connects the existing engines into one dependency-aware project run. It generates a workflow definition from a small project configuration; the orchestrator then executes ready stages, records state, preserves failure details, and blocks downstream work when inputs or approvals are missing.

## Build and inspect a project workflow

\`\`\`bash
python -m production.workflow examples/integrated-project.template.json \\
  --output build/integrated_workflow.json

python -m production.orchestrator build/integrated_workflow.json \\
  --state build/production_state.json
\`\`\`

Execute ready stages:

\`\`\`bash
python -m production.orchestrator build/integrated_workflow.json \\
  --state build/production_state.json --run
\`\`\`

Run again after supplying missing files or approvals. Failed stages are not silently repeated; use \`--retry-failed\` after correcting the cause. The state file records attempts, timestamps, exit codes, stdout and error details.

## Stage connections

1. **Screenplay and creative plan** creates scenes, shots, character/environment bibles, voice briefs, visual references, style configuration and continuity report.
2. **Creative approval** blocks generation until the operator supplies the configured approval JSON file.
3. **Visual references** generates character/environment/prop reference candidates. The asset bridge downloads successful ComfyUI results and uploads them into the ComfyUI input folder, creating a subject-to-filename map.
4. **Shot keyframes** receives the reference map. Successful keyframes are transferred back into ComfyUI input and mapped by shot ID.
5. **Visual-reference approval** is required for real ComfyUI reference images before keyframes are produced.
6. **Video generation** receives the shot-specific reference map. The custom ComfyUI video workflow must expose a compatible reference-image binding.
7. **Video QC and review** inspect technical media and create a human review queue. A separate approval file gates assembly. The final audio master also has a listening-approval gate after technical QC.
8. **Voice casting** can optionally rank the local TTS catalog against each character brief. The human audition decision file is applied by \`voice.approve_cast\`; only approved profiles can proceed to synthesis.
9. **Sound design** matches scene music, ambience and SFX against the local licensed catalog. Optional MOSS and ACE-Step adapters can generate unmatched assets.
10. **Audio timeline and mix** join dialogue, music, ambience and effects, create subtitles, duck music under dialogue and render a master audio file.
11. **Audio QC and listening approval**, film assembly, exports and delivery inspect audio, assemble real video clips with the audio master and subtitles, create landscape/vertical/square exports and produce a hash/provenance manifest.

## Human approval files

The configured creative approval file should be a JSON record such as:

\`\`\`json
{
  "approved": true,
  "reviewer": "project owner",
  "approved_at": "2026-12-06T12:00:00Z",
  "notes": "Character and environment reference baselines reviewed."
}
\`\`\`

For the video approval gate, use the same structure but identify the approved video review package and any rejected shot IDs in the notes. The orchestrator currently gates on file presence; it does not parse the truth of an approval claim. Keep these records under operator control.

### Voice casting approval

If \`voice_catalog\` is set in the project config, the workflow creates voice recommendations, then waits for the configured \`voice_approval_file\`. Example:

\`\`\`json
{
  "approvals": [
    {"character_id": "character-001", "voice_id": "local-voice-01", "approved": true, "note": "Audition approved."},
    {"character_id": "character-002", "voice_id": "local-voice-02", "approved": true, "note": "Audition approved."}
  ]
}
\`\`\`

The voice IDs must match the ranked candidates. Rejected, missing or mismatched decisions cannot silently be used for synthesis. Alternatively, provide \`approved_voice_cast\` pointing to an already approved cast JSON.

## Local model configuration

Set \`backends.image\` to \`comfyui\` and provide \`image_checkpoint\` to generate reference images and shot keyframes locally. Set \`backends.video\` to \`comfyui-workflow\` and provide \`video_workflow_template\`; it must be a valid custom API workflow with prompt, seed, frame-count and reference-image bindings expected by the adapter. Set \`backends.tts\` to \`piper\` and supply an approved voice cast whose \`model_name\` values point to local Piper voice models.

To generate unmatched audio, set \`generate_missing_audio\` true and configure the MOSS device and ACE-Step local server. This can be resource intensive. Model weights are not bundled; verify model, checkpoint, custom-node and audio asset licenses.

## Important behavior and limitations

- Mock backends test command wiring only. They produce simulated manifests and do not create renderable image/video/audio media.
- The workflow builder never fabricates a real-model command when required model configuration is absent; the stage remains \`needs_configuration\`.
- ComfyUI image references are transferred into the configured ComfyUI server. Video workflow templates must accept the resulting shot reference filename through a declared binding.
- Face recognition, semantic matching, temporal diagnostics and human review remain separate quality-control layers.
- The approval gate checks for the configured file's existence. It is not a cryptographic signature or a review-UI decision record.
- Final assembly is only configured for the real ComfyUI video backend. Simulated clips are never promoted to a finished film.
- Real inference and final rendering require compatible local compute, software, model files and human review. GitHub CI only tests the Python orchestration and adapters with deterministic fixtures.

## Configuration reference

See \`examples/integrated-project.template.json\`. Key optional fields include \`voice_catalog\`, \`voice_approval_file\`, \`approved_voice_cast\`, \`audio_asset_catalog\`, \`image_checkpoint\`, \`video_workflow_template\`, \`generate_missing_audio\`, \`sfx_device\`, \`music_backend\`, and \`delivery_manifest_input\`.
