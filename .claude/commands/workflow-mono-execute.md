---
description: Execute an approved monorepo plan by driving each child's execute, retest, review, and changelog in dependency order under one aggregated approval.
argument-hint: "parent-run-id"
disable-model-invocation: true
---

Resume monorepo run `$ARGUMENTS`.

1. Read `.agent-workflow/runs/$ARGUMENTS/state.json`; fail safely if missing or if `mono` is not `true`.
2. Require parent `phase: "approval"` and `status: "awaiting-human-approval"`. Ask the human to explicitly confirm they approve the whole parent plan — all child sub-plans — before changing state. A prior chat message is not approval unless it unambiguously names this parent run. This is the ONE aggregated approval gate.
3. On approval, set parent `phase: "execute"`, `status: "running"`, and `approved_at`. Snapshot Git status and diff for the monorepo root and each touched child into the parent run directory.
4. For each child in the recorded `order`, skipping any already `status: "passed"`:
   a. Set parent `active_child` to this child's name. The guard now enforces this child's own `state.json` (its phase and its child-relative `approved_files`); keep that child state accurate at every step below.
   b. Set the child `state.json` `phase: "execute"`, `status: "running"`. Run `python3 .claude/hooks/workflow-changes.py snapshot <child-path> <child-path>/.agent-workflow/runs/<child-run-id>` before invoking `workflow-execute`, prefixed with: "Operate on the child project rooted at `<child-path>/`; the approved plan is `<child-path>/.agent-workflow/runs/<child-run-id>/plan.md`. Resolve every `.agent-workflow/...` and source path relative to `<child-path>/`." Save its response to the child run's `execution.md`. Then run `python3 .claude/hooks/workflow-changes.py compare <child-path> <child-path>/.agent-workflow/runs/<child-run-id> <child-path>/.agent-workflow/runs/<child-run-id>/state.json`; if `changed-files.json` lists `unexpected_changes`, mark the child failed, set the parent phase to `repair`, write `repair.md`, clear `active_child`, and stop.
   c. Validate the child's persisted `verification` contract with `python3 .claude/hooks/workflow-verification.py validate-state <child-state.json>` and use it as the full verification scope; do not infer a different scope from its final diff. If `verification.browser_check` is `required` and that child's `verification.smoke_auth.required` is `true`, resolve test-login credentials exactly as single-project execute does: check the child's configured `username_env`/`password_env`; if both are set, proceed without printing them; if either is missing, ask the human for that child's test account (or to set the env vars). Pass credentials ephemerally for this run only. Never persist them to any state, plan, report, or repo file, and never pass them on a Bash command line (the audit hook logs Bash input verbatim). Credentials are per child.
   d. Set the child `phase: "retest"`; invoke `workflow-retest` (same child-root directive). It runs THIS child's own `project-profile.json` commands. Save its JSON to the child run's `retest.json`.
      - Verdict `fail`: set child `status: "failed"`, parent `phase: "repair"`, write the parent `repair.md` naming the failed child and its failures, set `active_child: null`, and STOP. Do not proceed to any downstream child.
      - Verdict `blocked`: set child and parent `status: "blocked"`, set `active_child: null`, and STOP.
   e. Set the child `phase: "review"`; invoke `workflow-review`. Save its response to the child run's `review.md`. If it says `repair-required`: set parent `phase: "repair"`, write `repair.md`, set `active_child: null`, and STOP.
   f. Set the child `phase: "changelog"`, compute and store the child `changelog_file` under `<child-path>/.agent-workflow/changelog/`, and invoke `workflow-changelog`. Confirm it exists. Set the child `phase: "complete"`, `status: "passed"`. Update the parent ledger entry to `status: "passed"`.
5. When every touched child is `passed`: set parent `active_child: null`, invoke `workflow-mono-changelog` to write one aggregated parent changelog under `.agent-workflow/changelog/`, then set parent `phase: "complete"`, `status: "passed"`, and `completed_at`.

Never skip a child's Retest, Review, or Changelog. Never start a downstream child while a child it depends on is not `passed`. Never commit, push, deploy, publish, or modify files outside the active child's approved plan without a new plan and approval.
