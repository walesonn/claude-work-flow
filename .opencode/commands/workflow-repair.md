---
description: Plan a scoped repair for a failed run inside that same run, and stop at a fresh approval gate.
argument-hint: "run-id"
agent: build
subtask: false
---

Plan a scoped repair for failed workflow run `$ARGUMENTS`, inside that same run, and stop at a fresh approval gate. This command plans a repair; it does not perform one. Do not edit source code. See `.agent-workflow/instructions.md` §Approval.

1. Read `.agent-workflow/runs/$ARGUMENTS/state.json`; fail safely if missing or malformed.
2. Require `phase: "repair"`. Otherwise stop and point at `/workflow-status $ARGUMENTS`. A `blocked` run does not belong here — verification could not run, which is not a repair; send it to `/workflow-resume $ARGUMENTS`.
3. Run `python3 .claude/hooks/workflow-runlock.py check .`; stop and report verbatim if it fails. A monorepo parent may have claimed this project while the run sat in `repair`.
4. Read `repair_attempt` from state (absent means `0`) and `repair.max_attempts` from `.agent-workflow/config.yml` (absent means `2`). If the attempt count already equals the cap, stop: report the failures and tell the user a brand-new `/workflow-plan` run is required. Never raise the cap yourself.
5. Let `n` be `repair_attempt + 1`. Copy the failed pass's `execution.md`, `retest.json`, `review.md`, `changed-files.json`, `repair.md`, and the plan named by `active_plan` (`plan.md` if absent) into `.agent-workflow/runs/$ARGUMENTS/attempts/<n>/`. Copy, never move or delete. Leave `baseline.json` untouched: one baseline per run.
6. Use the `task` tool to invoke subagent `workflow-plan` in repair mode, giving it the run id and directory, `task.md`, this run's existing `recap.md`, and the archived failure evidence. State that Recap is **not** re-run: `recap.md` is current and is the durable context to cite. Bound the scope: plan only what fixes the recorded failures, add no feature or cleanup no failure demands, and justify every path in the `## Files` table by the specific failure it answers. Save the unmodified response as `.agent-workflow/runs/$ARGUMENTS/repair-plan-<n>.md`. If it lacks `## Requirement Traceability`, stop before touching state and report that.
7. Extract the repair plan's `## Files` paths into `approved_files`, **replacing** the previous list. A file the earlier pass changed is writable again only if this plan lists it.
8. Run `python3 .claude/hooks/workflow-verification.py attach .agent-workflow/runs/$ARGUMENTS/repair-plan-<n>.md .agent-workflow/runs/$ARGUMENTS/state.json`; stop if it fails. Every `commands[].name` from the contract archived in step 5 must still be present: a repair may add checks, never drop the one it failed.
9. Then set `phase: "approval"`, `status: "awaiting-human-approval"`, `repair_attempt: <n>`, `active_plan: "repair-plan-<n>.md"`, and remove `approved_at`. Create no run directory and do not touch `.agent-workflow/current-run`: same run, so the single-active-run rule is untouched.
10. Show the repair plan, the failures it answers, and its acceptance criteria. Stop. Do not invoke `workflow-execute`, edit source, or infer approval from anything said earlier.

The run's earlier approval does not carry over. Tell the user to read `.agent-workflow/runs/$ARGUMENTS/repair-plan-<n>.md`, then invoke `/workflow-execute $ARGUMENTS` only if they approve it.
