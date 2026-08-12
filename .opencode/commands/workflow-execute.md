---
description: Execute a previously approved workflow plan, verify it, review it, and write its changelog.
argument-hint: "run-id"
agent: build
subtask: false
---

Resume workflow run `$ARGUMENTS`.

1. Read `.agent-workflow/runs/$ARGUMENTS/state.json`; fail safely if missing.
2. Require `phase: "approval"` and `status: "awaiting-human-approval"`. Ask the human to explicitly confirm that they approve the saved plan before changing state. A prior chat message is not approval unless it unambiguously names this run.
2b. Re-check the enclosing repositories with `python3 .claude/hooks/workflow-runlock.py check .`; stop before changing any state if it fails. A monorepo parent run may have started after this plan was approved.
3. On approval, validate the persisted `verification` contract with `python3 .claude/hooks/workflow-verification.py validate-state .agent-workflow/runs/$ARGUMENTS/state.json`. On success, set `phase: "execute"`, `status: "running"`, and `approved_at` in state. Snapshot Git status and diff, then run `python3 .claude/hooks/workflow-changes.py snapshot . .agent-workflow/runs/$ARGUMENTS` to write `baseline.json` before any Execute work.
4. Use the `task` tool to invoke subagent `workflow-execute` with the approved plan. Save its response as `execution.md`. Verify it contains `## Durable Context Used`; if absent, request a corrected report-only response from the same subagent that reads the same artifacts and current diff, makes no further edits, and includes durable-context citations. If the corrected response still lacks the section, set phase to `repair`, write `repair.md`, and stop.
5. Run `python3 .claude/hooks/workflow-changes.py compare . .agent-workflow/runs/$ARGUMENTS .agent-workflow/runs/$ARGUMENTS/state.json` to write `changed-files.json`. If it lists `unexpected_changes`, set phase to `repair`, write `repair.md`, and stop; otherwise set phase to `retest`.
6. Read the approved `verification` contract from state. Run exactly its listed commands and scenarios; do not infer a different verification scope from the final diff. Do not resolve, request, or pass any login credentials: if the browser check needs a login, `workflow-retest` reads `.claude/skills/smoke-login/SKILL.md` and handles it, and reports `blocked` when it cannot.
7. Use the `task` tool to invoke subagent `workflow-retest`. Save exactly its JSON output as `retest.json`.
8. If Retest verdict is `fail`, set phase to `repair`, save the failures in `repair.md`, and stop. Do not write a changelog or claim completion. The user must request a new approval-ready repair plan.
9. If Retest verdict is `blocked`, set `status: "blocked"` and stop. Do not write a changelog or claim completion.
10. If Retest passes, set phase to `review`, use the `task` tool to invoke subagent `workflow-review`, and save its response as `review.md`. Verify it contains `## Durable Context Used`; if absent, stop, keep the phase as `review`, and report that Review failed to cite requirements/architecture/fallback evidence.
11. If Review says `repair-required`, set phase to `repair`, save the findings in `repair.md`, and stop.
12. If Review passes, set phase to `changelog`, compute and store `changelog_file`, then use the `task` tool to invoke subagent `workflow-changelog`.
13. Confirm the changelog exists. Set `phase: "complete"`, `status: "passed"`, and `completed_at`.

Never skip Retest, Review, or Changelog. Never commit, push, deploy, publish, or modify files outside the approved plan without a new plan and approval.
