---
description: Inspect a monorepo orchestration run and resume only its safe next action.
argument-hint: "parent-run-id"
disable-model-invocation: true
---

Inspect the parent `state.json`, the child ledger, each child's reports, and current Git state. Do not edit source merely to resume.

- If parent status is `awaiting-human-approval`, display the parent plan and tell the user to invoke `/workflow-mono-execute $ARGUMENTS` after approval.
- If parent phase is `repair`, identify the failed or blocked child from the ledger and create a NEW parent plan through `/workflow-mono-plan`, scoped to the remaining work: the failed child's repair sub-plan plus any not-yet-started downstream children. Do not reuse the prior approval. Children already `passed` are not re-touched.
- If parent status is `blocked`, name the exact missing prerequisite for the active child (e.g. a null `project-profile.json` command, an unset `verification.base_url`, or a login file that is missing or incomplete — the child's `browser.login`, else its `smoke-login` skill) and ask for the minimum user action.
- If execution was interrupted mid-child, resume from the active child's safe next phase after confirming no unexpected source changes since the snapshot; children already `passed` are skipped.
- If parent status is `passed`, summarize the aggregated evidence and make no changes.
