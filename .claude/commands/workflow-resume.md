---
description: Inspect a workflow run and resume only its safe next action.
argument-hint: "run-id"
disable-model-invocation: true
---

Inspect `.agent-workflow/runs/$ARGUMENTS/state.json`, reports, and current Git state. Do not edit source code merely to resume.

- Before resuming any phase, run `python3 .claude/hooks/workflow-runlock.py check .` and stop if it fails: an enclosing monorepo run may have taken over this project since the run was interrupted.
- If status is `awaiting-human-approval`, display the plan and tell the user to invoke `/workflow-execute $ARGUMENTS` after approval.
- If phase is `repair`, create a new repair plan through `/workflow-plan`, citing the previous run's failures. Do not reuse an old approval for changed scope.
- If status is `blocked`, identify the exact missing prerequisite and ask for the minimum user action.
- If the process was interrupted in `recap`, `plan`, `retest`, `review`, or `changelog`, continue only that phase after confirming no source changes occurred since the stored snapshot. Otherwise, return to planning.
- If status is `passed`, summarize the evidence and make no changes.
