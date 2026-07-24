---
description: Show concise cross-project status and evidence for a monorepo orchestration run.
argument-hint: "parent-run-id"
disable-model-invocation: true
---

Read `.agent-workflow/runs/$ARGUMENTS/state.json` and, for each child in the ledger, its `<child-path>/.agent-workflow/runs/<child-run-id>/` artifacts. Return:

## Parent Run
## Dependency Order And Progress
<table: project | order | depends_on | child-run | phase | status>
## Active Child
## Aggregated Verification
<per-child retest verdict>
## Aggregated Review
<per-child review verdict>
## Changelogs
<per-child and parent>
## Next Safe Action

Do not modify files.
