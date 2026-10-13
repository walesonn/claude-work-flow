---
name: workflow-mono-resume
description: Inspect a monorepo orchestration run and resume only its safe next action.
argument-hint: "parent-run-id"
disable-model-invocation: true
---

**Arguments** — the text following the `/workflow-mono-resume` token in the user's message that triggered this skill, called `<parent-run-id>` below. If it is empty, read `.agent-workflow/current-run` and confirm that run id with the user before acting.

**Phase agents under DSH** — DSH has no named-subagent registry, so a phase agent is invoked by delegation. To invoke `<agent>`: read `.claude/agents/<agent>.md`, discard its YAML frontmatter, and pass the remaining body as the opening of a `subagent` prompt, followed by the concrete assignment (run id, run directory, artifact paths, task text, and any child-root directive this skill specifies) and this closing line: "Honor the tool limits declared for this phase — allowed `tools`, disallowed `disallowedTools` from that frontmatter — return exactly the required sections, and make no edits outside that mandate." Call it with `run_in_background: false`, because the next step consumes its answer. The subagent's final text IS its response: save it verbatim, never edited or summarized. A failed or empty delegation is a phase failure — stop and report it, do not write the phase artifact yourself.

Inspect the parent `state.json`, the child ledger, each child's reports, and current Git state. Do not edit source merely to resume.

- If parent status is `awaiting-human-approval`, display the parent plan and tell the user to invoke `/workflow-mono-execute <parent-run-id>` after approval.
- If parent phase is `repair`, identify the failed or blocked child from the ledger and create a NEW parent plan through `/workflow-mono-plan`, scoped to the remaining work: the failed child's repair sub-plan plus any not-yet-started downstream children. Do not reuse the prior approval. Children already `passed` are not re-touched.
- If parent status is `blocked`, name the exact missing prerequisite for the active child (e.g. a null `project-profile.json` command, an unset `verification.base_url`, or a login file that is missing or incomplete — the child's `browser.login`, else its `smoke-login` skill) and ask for the minimum user action.
- If execution was interrupted mid-child, resume from the active child's safe next phase after confirming no unexpected source changes since the snapshot; children already `passed` are skipped.
- If parent status is `passed`, summarize the aggregated evidence and make no changes.
