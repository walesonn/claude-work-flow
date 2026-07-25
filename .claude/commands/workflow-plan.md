---
description: Run the recap and plan phases, persist an approval-ready plan, and stop before implementation.
argument-hint: "task description"
disable-model-invocation: true
---

Create a workflow run for this task: `$ARGUMENTS`.

1. Require `.agent-workflow/project-profile.json` with a `mode` other than `unset`; instruct the user to run `/workflow-init new` or `/workflow-init existing` if it is absent or uninitialized.
2. Create a UTC run ID using `YYYYMMDDTHHMMSSZ-<short-random-suffix>` and create `.agent-workflow/runs/<run-id>/`.
3. Snapshot the current Git state, or record `not-a-git-repository` without failing.
4. Write `task.md` containing the exact user task.
5. Write schema-valid `state.json` using `.agent-workflow/run-state.schema.json`, with `phase: "recap"`, `status: "running"`, empty `approved_files`, the task path, and the repository root.
6. Write the run ID to `.agent-workflow/current-run`.
7. Invoke `workflow-recap`; save its unmodified response to `recap.md`.
8. Set phase to `plan`, invoke `workflow-plan`, and save its unmodified response to `plan.md`.
9. Extract every path in the plan Files table into `approved_files` in `state.json`. Validate and persist the exact `## Verification Contract` JSON from the plan with `python3 .claude/hooks/workflow-verification.py attach <plan.md> <state.json>`; stop if it fails. Set `phase: "approval"` and `status: "awaiting-human-approval"` only after the contract is attached and state validation succeeds.
10. Show the complete plan and acceptance criteria. Stop. Do not invoke `workflow-execute`, edit source files, or infer approval.

Tell the user to inspect `.agent-workflow/runs/<run-id>/plan.md`, then invoke `/workflow-execute <run-id>` only if they approve it.
