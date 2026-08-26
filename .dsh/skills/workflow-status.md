---
name: workflow-status
description: Show concise status and evidence for a workflow run.
argument-hint: "run-id"
disable-model-invocation: true
---

**Arguments** — the text following the `/workflow-status` token in the user's message that triggered this skill, called `<run-id>` below. If it is empty, read `.agent-workflow/current-run` and report on that run, naming it explicitly.

Read `.agent-workflow/runs/<run-id>/state.json` and all present report artifacts. Return:

## Run
## Phase And Status
## Approved Scope
## Change Attribution
## Verification
## Review
## Changelog
## Next Safe Action

Do not modify files.
