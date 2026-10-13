---
description: Inspect a workflow run and resume only its safe next action.
argument-hint: "run-id"
disable-model-invocation: true
---

Inspect `.agent-workflow/runs/$ARGUMENTS/state.json`, reports, and current Git state. Do not edit source code merely to resume.

- Before resuming any phase, run `python3 .claude/hooks/workflow-runlock.py check .` and stop if it fails: an enclosing monorepo run may have taken over this project since the run was interrupted.
- If status is `awaiting-human-approval`, display the plan and tell the user to invoke `/workflow-execute $ARGUMENTS` after approval.
- If phase is `repair`, invoke `/workflow-repair $ARGUMENTS`: it plans the fix inside this same run, reusing its `recap.md`, and stops at a fresh approval gate. Do not re-run Recap and do not start a second run. A new `/workflow-plan` run is needed only once `repair_attempt` reaches `repair.max_attempts`, or when the task itself changed. An old approval never covers a repair.
- If status is `blocked`, name the exact missing prerequisite — a `null` command in `.agent-workflow/project-profile.json`, a `null` `verification.base_url` in `.agent-workflow/config.yml`, or a login file that does not resolve (set `browser.login` in `project-profile.json` to the project's existing login description, or create one from `.agent-workflow/templates/smoke-login.SKILL.md`) — and ask the user to supply it. Do not write those files yourself: a human decides what verification runs.
- Once it exists, re-run **Retest only**, in place, with no new plan and no new approval: `approved_files` and the approved `verification` contract are untouched, so there is no new scope. Allowed only when `python3 .claude/hooks/workflow-changes.py compare . .agent-workflow/runs/$ARGUMENTS .agent-workflow/runs/$ARGUMENTS/state.json` reports no `unexpected_changes`, its `workflow_changed` set matches the blocked pass, and nothing changed meanwhile outside `config.yml`, `project-profile.json`, and the resolved login file. A source change makes it a repair instead — go to `/workflow-repair $ARGUMENTS`. If Retest reports `blocked` again, leave the status and report why: a blocked check never becomes a pass.
- If the process was interrupted in `recap`, `plan`, `retest`, `review`, or `changelog`, continue only that phase after confirming no source changes occurred since the stored snapshot. Otherwise, return to planning.
- If status is `passed`, summarize the evidence and make no changes.
