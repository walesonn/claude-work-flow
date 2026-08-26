---
name: workflow-execute
description: Execute a previously approved workflow plan, verify it, review it, and write its changelog.
argument-hint: "run-id"
disable-model-invocation: true
---

**Arguments** — the text following the `/workflow-execute` token in the user's message that triggered this skill, called `<run-id>` below. If it is empty, ask the user which run to execute; never guess.

**Phase agents under DSH** — DSH has no named-subagent registry, so a phase agent is invoked by delegation. To invoke `<agent>`: read `.claude/agents/<agent>.md`, discard its YAML frontmatter, and pass the remaining body as the opening of a `subagent` prompt, followed by the concrete assignment (run id, run directory, artifact paths, task text, and any child-root directive this skill specifies) and this closing line: "Honor the tool limits declared for this phase — allowed `tools`, disallowed `disallowedTools` from that frontmatter — return exactly the required sections, and make no edits outside that mandate." Call it with `run_in_background: false`, because the next step consumes its answer. The subagent's final text IS its response: save it verbatim, never edited or summarized. A failed or empty delegation is a phase failure — stop and report it, do not write the phase artifact yourself.

**Scope guard under DSH** — the `.claude/` PreToolUse guard does not run in this harness unless Claude Code hooks are explicitly configured for the session. Enforce approved scope yourself: before every edit, confirm the target path is listed in `approved_files`, and stop and report instead of editing when it is not. The post-hoc `workflow-changes.py compare` check in step 5 stays mandatory and is not a substitute for that discipline.

Resume workflow run `<run-id>`.

1. Read `.agent-workflow/runs/<run-id>/state.json`; fail safely if missing. Below, "the approved plan" always means the file named by `active_plan` (`plan.md` when absent) — a `repair-plan-<n>.md` on a repair pass, whose predecessor is archived under `attempts/<n>/`.
2. Require `phase: "approval"` and `status: "awaiting-human-approval"`. Ask the human to explicitly confirm that they approve the saved plan before changing state. A prior chat message is not approval unless it unambiguously names this run.
2b. Re-check the enclosing repositories with `python3 .claude/hooks/workflow-runlock.py check .`; stop before changing any state if it fails. A monorepo parent run may have started after this plan was approved.
3. On approval, validate the persisted `verification` contract with `python3 .claude/hooks/workflow-verification.py validate-state .agent-workflow/runs/<run-id>/state.json`. On success, set `phase: "execute"`, `status: "running"`, and `approved_at` in state. Snapshot Git status and diff, then run `python3 .claude/hooks/workflow-changes.py snapshot . .agent-workflow/runs/<run-id> --if-absent` to write `baseline.json` before any Execute work. A run keeps one baseline; see `instructions.md` §Change Attribution.
4. Invoke `workflow-execute` with the approved plan named by `active_plan`. Save its response as `execution.md`. Verify it contains `## Durable Context Used`; if absent, request a corrected report-only response from `workflow-execute` that reads the same artifacts and current diff, makes no further edits, and includes durable-context citations. If the corrected response still lacks the section, set phase to `repair`, write `repair.md`, and stop; the next safe action is `/workflow-repair <run-id>`.
5. Run `python3 .claude/hooks/workflow-changes.py compare . .agent-workflow/runs/<run-id> .agent-workflow/runs/<run-id>/state.json` to write `changed-files.json`. If it lists `unexpected_changes`, set phase to `repair`, write `repair.md`, and stop; the next safe action is `/workflow-repair <run-id>`. Otherwise set phase to `retest`.
6. Read the approved `verification` contract from state. Run exactly its listed commands and scenarios; do not infer a different verification scope from the final diff. Do not resolve, request, or pass any login credentials: if the browser check needs a login, `workflow-retest` reads `.claude/skills/smoke-login/SKILL.md` and handles it, and reports `blocked` when it cannot.
7. Invoke `workflow-retest`. Save exactly its JSON output as `retest.json`.
8. If Retest verdict is `fail`, set phase to `repair`, save the failures in `repair.md`, and stop. Do not write a changelog or claim completion. Tell the user to invoke `/workflow-repair <run-id>`: it plans a scoped repair inside this same run and stops at a fresh approval gate. Nothing is patched without that approval.
9. If Retest verdict is `blocked`, set `status: "blocked"` and stop. Do not write a changelog or claim completion. Verification could not run, which is not an implementation failure: name the missing prerequisite and tell the user `/workflow-resume <run-id>` re-runs Retest in place once it exists, with no new approval.
10. If Retest passes, set phase to `review`, invoke `workflow-review` against the `active_plan`, and save its response as `review.md`. Verify it contains `## Durable Context Used`; if absent, stop, keep the phase as `review`, and report that Review failed to cite requirements/architecture/fallback evidence. On a repair pass, give Review the archived `attempts/<n>/` artifacts too, so it judges the whole run.
11. If Review says `repair-required`, set phase to `repair`, save the findings in `repair.md`, and stop; the next safe action is `/workflow-repair <run-id>`.
12. If Review passes, set phase to `changelog`, compute and store `changelog_file`, then invoke `workflow-changelog`.
13. Confirm the changelog exists. Set `phase: "complete"`, `status: "passed"`, and `completed_at`.

Never skip Retest, Review, or Changelog. Never commit, push, deploy, publish, or modify files outside the approved plan without a new plan and approval.
