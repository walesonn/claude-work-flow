---
name: workflow-mono-execute
description: Execute an approved monorepo plan by driving each child's execute, retest, review, and changelog in dependency order under one aggregated approval.
argument-hint: "parent-run-id"
disable-model-invocation: true
---

**Arguments** — the text following the `/workflow-mono-execute` token in the user's message that triggered this skill, called `<parent-run-id>` below. If it is empty, ask the user which parent run to execute; never guess.

**Phase agents under DSH** — DSH has no named-subagent registry, so a phase agent is invoked by delegation. To invoke `<agent>`: read `.claude/agents/<agent>.md`, discard its YAML frontmatter, and pass the remaining body as the opening of a `subagent` prompt, followed by the concrete assignment (run id, run directory, artifact paths, task text, and any child-root directive this skill specifies) and this closing line: "Honor the tool limits declared for this phase — allowed `tools`, disallowed `disallowedTools` from that frontmatter — return exactly the required sections, and make no edits outside that mandate." Call it with `run_in_background: false`, because the next step consumes its answer. The subagent's final text IS its response: save it verbatim, never edited or summarized. A failed or empty delegation is a phase failure — stop and report it, do not write the phase artifact yourself.

**Scope guard under DSH** — the `.claude/` PreToolUse guard, including its `active_child` enforcement, does not run in this harness unless Claude Code hooks are explicitly configured for the session. Enforce the active child's approved scope yourself: before every edit, confirm the target path is inside the active child's root and listed in that child's `approved_files`, and stop and report instead of editing when it is not. The `workflow-changes.py compare` check per child stays mandatory and is not a substitute for that discipline.

Resume monorepo run `<parent-run-id>`.

1. Read `.agent-workflow/runs/<parent-run-id>/state.json`; fail safely if missing or if `mono` is not `true`.
2. Require parent `phase: "approval"` and `status: "awaiting-human-approval"`. Ask the human to explicitly confirm they approve the whole parent plan — all child sub-plans — before changing state. A prior chat message is not approval unless it unambiguously names this parent run. This is the ONE aggregated approval gate.
3. On approval, set parent `phase: "execute"`, `status: "running"`, and `approved_at`. Snapshot Git status and diff for the monorepo root and each touched child into the parent run directory.
4. For each child in the recorded `order`, skipping any already `status: "passed"`:
   a. Set parent `active_child` to this child's name. The guard now enforces this child's own `state.json` (its phase and its child-relative `approved_files`); keep that child state accurate at every step below.
   b. Set the child `state.json` `phase: "execute"`, `status: "running"`. Run `python3 .claude/hooks/workflow-changes.py snapshot <child-path> <child-path>/.agent-workflow/runs/<child-run-id>` before invoking `workflow-execute`, prefixed with: "Operate on the child project rooted at `<child-path>/`; the approved plan is `<child-path>/.agent-workflow/runs/<child-run-id>/plan.md`. Resolve every `.agent-workflow/...` and source path relative to `<child-path>/`." Save its response to the child run's `execution.md`. Then run `python3 .claude/hooks/workflow-changes.py compare <child-path> <child-path>/.agent-workflow/runs/<child-run-id> <child-path>/.agent-workflow/runs/<child-run-id>/state.json`; if `changed-files.json` lists `unexpected_changes`, mark the child failed, set the parent phase to `repair`, write `repair.md`, clear `active_child`, and stop.
   c. Validate the child's persisted `verification` contract with `python3 .claude/hooks/workflow-verification.py validate-state <child-state.json>` and use it as the full verification scope; do not infer a different scope from its final diff. Do not resolve, request, or pass any login credentials for the child: if its browser check needs a login, `workflow-retest` reads that child's own resolved login file (its `project-profile.json` → `browser.login`, else `<child-path>/.claude/skills/smoke-login/SKILL.md`) and handles it, and reports `blocked` when it cannot.
   d. Set the child `phase: "retest"`; invoke `workflow-retest` (same child-root directive). It runs THIS child's own `project-profile.json` commands. Save its JSON to the child run's `retest.json`.
      - Verdict `fail`: set child `status: "failed"`, parent `phase: "repair"`, write the parent `repair.md` naming the failed child and its failures, set `active_child: null`, and STOP. Do not proceed to any downstream child.
      - Verdict `blocked`: set child and parent `status: "blocked"`, set `active_child: null`, and STOP.
   e. Set the child `phase: "review"`; invoke `workflow-review`. Save its response to the child run's `review.md`. If it says `repair-required`: set parent `phase: "repair"`, write `repair.md`, set `active_child: null`, and STOP.
   f. Set the child `phase: "changelog"`, compute and store the child `changelog_file` under `<child-path>/.agent-workflow/changelog/`, and invoke `workflow-changelog`. Confirm it exists. Set the child `phase: "complete"`, `status: "passed"`. Update the parent ledger entry to `status: "passed"`.
5. When every touched child is `passed`: set parent `active_child: null`, invoke `workflow-mono-changelog` to write one aggregated parent changelog under `.agent-workflow/changelog/`, then set parent `phase: "complete"`, `status: "passed"`, and `completed_at`.

Never skip a child's Retest, Review, or Changelog. Never start a downstream child while a child it depends on is not `passed`. Never commit, push, deploy, publish, or modify files outside the active child's approved plan without a new plan and approval.
