---
description: Execute a previously approved workflow plan, verify it, review it, and write its changelog.
argument-hint: "run-id"
disable-model-invocation: true
---

Resume workflow run `$ARGUMENTS`.

1. Read `.agent-workflow/runs/$ARGUMENTS/state.json`; fail safely if missing.
2. Require `phase: "approval"` and `status: "awaiting-human-approval"`. Ask the human to explicitly confirm that they approve the saved plan before changing state. A prior chat message is not approval unless it unambiguously names this run.
3. On approval, validate the persisted `verification` contract with `python3 .claude/hooks/workflow-verification.py validate-state .agent-workflow/runs/$ARGUMENTS/state.json`. On success, set `phase: "execute"`, `status: "running"`, and `approved_at` in state. Snapshot Git status and diff, then run `python3 .claude/hooks/workflow-changes.py snapshot . .agent-workflow/runs/$ARGUMENTS` to write `baseline.json` before any Execute work.
4. Invoke `workflow-execute` with the approved plan. Save its response as `execution.md`.
5. Run `python3 .claude/hooks/workflow-changes.py compare . .agent-workflow/runs/$ARGUMENTS .agent-workflow/runs/$ARGUMENTS/state.json` to write `changed-files.json`. If it lists `unexpected_changes`, set phase to `repair`, write `repair.md`, and stop; otherwise set phase to `retest`.
6. Read the approved `verification` contract from state. Run exactly its listed commands and scenarios; do not infer a different verification scope from the final diff. If `verification.browser_check` is `required` and `verification.smoke_auth.required` is `true`, ensure test-login credentials are available before retest. Check whether the configured `username_env` and `password_env` are set in the environment; if both are present, proceed without printing them. If either is missing, ask the human which test account to use and to provide the values (or set the env vars) — the same interactive gate style as step 2. Pass credentials to the `workflow-retest` invocation as ephemeral input for this run only. Never write them to `state.json`, `plan.md`, `execution.md`, `retest.json`, or any repo/run file, and never pass them on a Bash command line (the audit hook logs Bash input verbatim). If the human declines to provide them, proceed and expect a `blocked` verdict. These must be test-only, non-production credentials.
7. Invoke `workflow-retest`. Save exactly its JSON output as `retest.json`.
8. If Retest verdict is `fail`, set phase to `repair`, save the failures in `repair.md`, and stop. Do not write a changelog or claim completion. The user must request a new approval-ready repair plan.
9. If Retest verdict is `blocked`, set `status: "blocked"` and stop. Do not write a changelog or claim completion.
10. If Retest passes, set phase to `review`, invoke `workflow-review`, and save its response as `review.md`.
11. If Review says `repair-required`, set phase to `repair`, save the findings in `repair.md`, and stop.
12. If Review passes, set phase to `changelog`, compute and store `changelog_file`, then invoke `workflow-changelog`.
13. Confirm the changelog exists. Set `phase: "complete"`, `status: "passed"`, and `completed_at`.

Never skip Retest, Review, or Changelog. Never commit, push, deploy, publish, or modify files outside the approved plan without a new plan and approval.
