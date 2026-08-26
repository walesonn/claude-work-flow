---
description: Show concise status and evidence for a workflow run.
argument-hint: "run-id"
disable-model-invocation: true
---

Read `.agent-workflow/runs/$ARGUMENTS/state.json` and all present report artifacts. Return:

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

Under `## Next Safe Action`, name the exact command — `/workflow-repair $ARGUMENTS` in
`repair` with attempts left, a fresh `/workflow-plan` at the cap, `/workflow-resume $ARGUMENTS`
when `blocked` or interrupted, `/workflow-execute $ARGUMENTS` when awaiting approval.

Do not modify files.
