---
description: Run the recap and plan phases, persist an approval-ready plan, and stop before implementation.
argument-hint: "task description"
agent: build
subtask: false
---

Create a workflow run for this task: `$ARGUMENTS`.

1. Require `.agent-workflow/project-profile.json` with a `mode` other than `unset`; instruct the user to run `/workflow-init new` or `/workflow-init existing` if it is absent or uninitialized.
2. Before creating any run directory or artifact, check `.agent-workflow/current-run`. If it is absent or empty, continue. If it names a run whose `state.json` has `phase: "complete"`, continue and replace the marker later. If it names any non-complete run, stop immediately without creating artifacts; report the active run id, phase, status, and next safe command (`/workflow-status <run-id>`, `/workflow-resume <run-id>`, or `/workflow-execute <run-id>` if it is awaiting approval). If the marker is invalid or its state is missing/malformed, stop and tell the user to inspect or repair `.agent-workflow/current-run`; do not create a partial new run.
2b. Also confirm no enclosing repository is mid-run: `python3 .claude/hooks/workflow-runlock.py check .`. If it fails, stop without creating artifacts and report its message verbatim. Step 2 only sees this project's own marker, so in a monorepo it cannot tell that the parent root is already executing this project as a child.
3. Create a UTC run ID using `YYYYMMDDTHHMMSSZ-<short-random-suffix>` and create `.agent-workflow/runs/<run-id>/`.
4. Snapshot the current Git state, or record `not-a-git-repository` without failing.
5. Write `task.md` containing the exact user task.
6. Write schema-valid `state.json` using `.agent-workflow/run-state.schema.json`, with `phase: "recap"`, `status: "running"`, empty `approved_files`, the task path, and the repository root.
7. Write the run ID to `.agent-workflow/current-run`.
8. Use the `task` tool to invoke subagent `workflow-recap`; save its unmodified response to `recap.md`. Verify it contains `## Durable Context Used`; if absent, stop before planning and report that Recap failed to cite requirements/architecture/fallback evidence.
9. Set phase to `plan`, use the `task` tool to invoke subagent `workflow-plan`, and save its unmodified response to `plan.md`. Verify it contains `## Durable Context Used`; if absent, stop before approval and report that Plan failed to cite requirements/architecture/fallback evidence.
10. Extract every path in the plan Files table into `approved_files` in `state.json`. Validate and persist the exact `## Verification Contract` JSON from the plan with `python3 .claude/hooks/workflow-verification.py attach <plan.md> <state.json>`; stop if it fails. Set `phase: "approval"` and `status: "awaiting-human-approval"` only after the contract is attached and state validation succeeds.
11. Show the complete plan and acceptance criteria. Stop. Do not invoke `workflow-execute`, edit source files, or infer approval.

Tell the user to inspect `.agent-workflow/runs/<run-id>/plan.md`, then invoke `/workflow-execute <run-id>` only if they approve it.
