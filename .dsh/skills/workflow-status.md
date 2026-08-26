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
## Repair History
## Change Attribution
## Verification
## Review
## Changelog
## Next Safe Action

Under `## Repair History`: `repair_attempt` (absent means `0`), the `repair.max_attempts`
cap, the plan named by `active_plan` (`plan.md` when absent), and one line per archived
pass under `attempts/<n>/` naming what failed. `None` if never repaired.

Under `## Next Safe Action`, name the exact command — `/workflow-repair <run-id>` in
`repair` with attempts left, a fresh `/workflow-plan` at the cap, `/workflow-resume <run-id>`
when `blocked` or interrupted, `/workflow-execute <run-id>` when awaiting approval.

Do not modify files.
