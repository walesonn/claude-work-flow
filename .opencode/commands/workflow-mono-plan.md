---
description: Run the parent recap and plan phases across children, persist one approval-ready monorepo plan, and stop before implementation.
argument-hint: "task description"
agent: build
subtask: false
---

Create a monorepo orchestration run for this task: `$ARGUMENTS`.

1. Require `.agent-workflow/mono.yml` with at least one child; instruct the user to run `/workflow-mono-init` if it is absent or empty.
2. Before creating any parent or child run directory, check `.agent-workflow/current-run`. If it is absent or empty, continue. If it names a run whose `state.json` has `phase: "complete"`, continue and replace the marker later. If it names any non-complete run, stop immediately without creating artifacts; report the active run id, whether it is standalone or monorepo, its phase, status, and next safe command (`/workflow-status <run-id>`, `/workflow-mono-status <run-id>`, `/workflow-resume <run-id>`, `/workflow-mono-resume <run-id>`, `/workflow-execute <run-id>`, or `/workflow-mono-execute <run-id>` as applicable). If the marker is invalid or its state is missing/malformed, stop and tell the user to inspect or repair `.agent-workflow/current-run`; do not create a partial new run.
3. Create a UTC parent run ID using `YYYYMMDDTHHMMSSZ-mono-<short-random-suffix>` and create `.agent-workflow/runs/<parent-run-id>/`.
4. Snapshot the current Git state of the monorepo root, or record `not-a-git-repository` without failing. Write `task.md` containing the exact user task.
5. Write schema-valid parent `state.json` using `.agent-workflow/mono-run-state.schema.json`: `mono: true`, `phase: "recap"`, `status: "running"`, empty `approved_files`, `repository_root: "."`, `active_child: null`, `order: []`, and an empty `children` ledger. Write the parent run ID to `.agent-workflow/current-run`.
6. Use the `task` tool to invoke subagent `workflow-mono-recap`; save its unmodified response to `recap.md`. Verify it contains `## Durable Context Used`; if absent, stop before child planning and report that Mono Recap failed to cite child requirements/architecture/fallback evidence.
7. From the recap, determine the touched children (only those the task actually changes) and topologically sort them using `mono.yml` `depends_on` edges. Reject cycles. Record the linearized names in the parent state `order`.
8. Set parent `phase: "plan"`. For each touched child:
   a. Create a child run ID and `<child-path>/.agent-workflow/runs/<child-run-id>/`.
   b. Write the child `task.md`: the child-scoped slice of the task plus the cross-project map from the recap as context.
   c. Use the `task` tool to invoke subagent `workflow-recap`, then subagent `workflow-plan`, EACH prefixed with: "Operate on the child project rooted at `<child-path>/`. Resolve every `.agent-workflow/...`, `project-profile.json`, requirements, architecture, and source path relative to `<child-path>/`. If child requirements or architecture files are absent, say so in `## Durable Context Used` and cite fallback source/test/profile evidence." Save the responses to the child run's `recap.md` and `plan.md`. Verify both contain `## Durable Context Used`; if either is absent, stop before parent planning and report which child phase failed to cite requirements/architecture/fallback evidence.
   d. Write the child `state.json` (validated against `.agent-workflow/run-state.schema.json`): `phase: "plan"`, `status: "running"`, `repository_root: "<child-path>"`, and `approved_files` extracted from that child plan's Files table **relative to the child root** (no child-path prefix, no leading slash, no `..`). Validate and attach that child plan's `## Verification Contract` with `python3 .claude/hooks/workflow-verification.py attach <child-plan.md> <child-state.json>` before adding it to the parent ledger.
   e. Add the child to the parent `children` ledger: `{name, path, depends_on, child_run_id, state_file: "<child-path>/.agent-workflow/runs/<child-run-id>/state.json", phase: "plan", status: "planning"}`.

   Run step 8 for the children **concurrently** — issue each child's `workflow-recap` through the `task` tool in one message with multiple tool calls, then each child's `workflow-plan` the same way. Both phases are read-only, write no cross-child state, and `workflow-mono-plan` consumes every child plan after the fact, so dependency order buys nothing here. Dependency order is a correctness requirement for execution only, and `order` (step 7) still records it. If a child's recap or plan fails the `## Durable Context Used` check, stop after the in-flight children return rather than starting a new batch. Fall back to running the children one at a time if concurrent invocation is unavailable.
9. Use the `task` tool to invoke subagent `workflow-mono-plan` with the cross-project map and every child plan; save its unmodified response to the parent `plan.md`. Verify it contains `## Durable Context Used`; if absent, stop before approval and report that Mono Plan failed to cite requirements/architecture/fallback evidence.
10. Set parent `phase: "approval"` and `status: "awaiting-human-approval"`. Leave the parent `approved_files` empty (each child's approved scope lives in that child's state and is enforced when the child is active).
11. Show the complete parent plan: cross-project integration, dependency order, and each child's Files table and acceptance criteria. Stop. Do not invoke `workflow-mono-execute`, edit source files, or infer approval.

Tell the user to inspect `.agent-workflow/runs/<parent-run-id>/plan.md`, then invoke `/workflow-mono-execute <parent-run-id>` only if they approve the whole plan.
