---
name: workflow-mono-init
description: Initialize monorepo parent orchestration over child workflow installs.
argument-hint: "new|existing"
disable-model-invocation: true
---

**Arguments** — the text following the `/workflow-mono-init` token in the user's message that triggered this skill, called `<mode>` below. If it is empty, ask the user before doing anything else.

Initialize this monorepo root for parent orchestration. Mode: `<mode>`.

1. Require `new` or `existing`; ask the user if absent.
2. Discover children: every directory containing its own `.agent-workflow/project-profile.json` with a `mode` other than `unset`. Search immediate subdirectories first, then one level deeper through container directories that hold no project of their own (`packages/`, `apps/`, `services/`, `libs/`); a child's path may be nested, so do not stop at depth 1. Never descend into a discovered child. List each with its stack summary from that profile. If a candidate subproject has no `.agent-workflow/` state, tell the user to run `/workflow-init` inside it (or `install.sh <child> --state-only`) first; never initialize a child from here.
3. Create missing parent `.agent-workflow/` directories and preserve all existing content. The parent reuses `.agent-workflow/runs/` and `.agent-workflow/changelog/`.
4. Create `.agent-workflow/mono.yml` from observed facts if absent: one `children` entry per discovered child (`name`, `path`, empty `depends_on`). Never overwrite an existing `mono.yml` without explicit approval.
5. Ask the user to confirm or supply the inter-child dependency edges (e.g. `web depends_on api`). Record them under each child's `depends_on`. Reject cycles; if edges form a cycle, report it and stop.
6. Report discovered children, recorded dependency edges, and any subproject still missing a real `project-profile.json`. Name any nested candidate you skipped, so the user can hand-register it. Do not implement application code.

Never overwrite `mono.yml`, child profiles, requirements, architecture, or user files without explicit approval.
