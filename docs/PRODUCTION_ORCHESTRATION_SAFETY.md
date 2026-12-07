# Production orchestration safety

The dependency-aware orchestrator applies two safeguards before configured stages can run.

## Project paths

For workflow JSON loaded from disk, every declared stage input, output and approval path must be relative to the workflow file's directory and resolve inside that project root. Absolute paths and parent-directory traversal are rejected during configuration loading.

Programmatically built workflows may use an explicitly selected absolute output directory; runtime assessment supports those paths for internally constructed workflows. The browser project-creation flow is stricter and requires its output directory to remain inside the studio folder.

## Approval gates

A stage with `approval_file` remains `awaiting_approval` unless that path contains valid JSON whose top-level `approved` field is exactly boolean `true`. File existence alone, malformed JSON, a string such as `"true"`, or an approval record with a different status does not unlock the stage.

The orchestrator does not infer approval from a filename or create approval records itself. The relevant human-review workflow must write the approval record. The deprecated `--force` flag never bypasses approval gates or missing dependencies.

## Test coverage

The unit suite checks path traversal rejection, invalid and missing approval records, valid approval records, dependency ordering, retry behavior, and an end-to-end mock workflow. Mock execution validates integration only; it does not perform model inference or create generated media.
