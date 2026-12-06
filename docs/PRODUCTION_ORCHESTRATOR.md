# AI Director / Production Orchestrator

The production orchestrator is the workflow-control layer above the existing screenplay, visual, voice, audio and assembly modules. It reads a project-specific JSON configuration, validates stage dependencies, checks required input/output files, and records resumable state.

## Try the sample workflow

From the repository root:

```bash
python -m production.orchestrator examples/production-workflow.json
python -m production.orchestrator examples/production-workflow.json --run
```

The sample uses **mock** keyframe and video backends. It validates orchestration and writes manifests, but it does not generate real images, video clips, voices, sound effects or music. Mock outputs are not usable for final film assembly.

State is saved at `build/production_state.json`. Re-run the same command to inspect the workflow. Stages whose declared outputs already exist are treated as completed. A stage with missing inputs or incomplete dependencies is blocked.

## Configure a real stage

Each stage supports:
- `id`: stable unique identifier.
- `name`: readable stage label.
- `depends_on`: stage IDs that must complete first.
- `inputs` / `outputs`: project-root-relative file paths.
- `command`: optional argument array passed directly to a subprocess.

Commands are argument arrays, not shell strings. Shell expansion, pipes and redirection are deliberately not supported. Use an explicit Python module command or executable path. Keep secrets out of workflow JSON and repository commits.

## Retry and force

- `--retry-failed`: allow failed stages to be attempted again.
- `--force`: run configured stages even when outputs exist (use carefully; it can overwrite outputs).
- Without either flag, failed stages are not automatically retried and existing outputs are not regenerated.

The orchestrator executes configured commands sequentially. It does not yet infer creative decisions, create prompts autonomously, provision GPUs, download model weights, or guarantee that a command's outputs are semantically correct. Stage output files are checked for existence; their content still needs validation by the relevant production module or human review.

## Current boundary

This is the first workflow-control foundation, not yet a fully autonomous AI director. The next improvements are richer artifact validation, per-shot retries, parallel execution with resource limits, event logs, approvals/checkpoints, and a project dashboard. Real inference remains dependent on a machine or hosted runtime with compatible open-source models installed.
