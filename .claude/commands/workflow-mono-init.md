---
description: Initialize monorepo parent orchestration over child workflow installs.
argument-hint: "new|existing"
disable-model-invocation: true
---

Initialize this monorepo root for parent orchestration. Mode: `$ARGUMENTS`.

1. Require `new` or `existing`; ask the user if absent.
2. Discover children: every immediate subdirectory that already contains its own `.agent-workflow/project-profile.json` with a `mode` other than `unset`. List each with its stack summary from that profile. If a candidate subproject has no workflow install, tell the user to run `/workflow-init` inside it first; never install into a child from here.
3. Create missing parent `.agent-workflow/` directories and preserve all existing content. The parent reuses `.agent-workflow/runs/` and `.agent-workflow/changelog/`.
4. Create `.agent-workflow/mono.yml` from observed facts if absent: one `children` entry per discovered child (`name`, `path`, empty `depends_on`). Never overwrite an existing `mono.yml` without explicit approval.
5. Ask the user to confirm or supply the inter-child dependency edges (e.g. `gef_ui depends_on gef_api`). Record them under each child's `depends_on`. Reject cycles; if edges form a cycle, report it and stop.
6. Report discovered children, recorded dependency edges, and any subproject still missing a real `project-profile.json`. Do not implement application code.

Never overwrite `mono.yml`, child profiles, requirements, architecture, or user files without explicit approval.
