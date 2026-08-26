---
name: workflow-init
description: Initialize the disciplined workflow for a new or existing repository.
argument-hint: "new|existing"
disable-model-invocation: true
---

**Arguments** — the text following the `/workflow-init` token in the user's message that triggered this skill, called `<mode>` below. If it is empty, ask the user before doing anything else.

Initialize this repository for the workflow. Mode: `<mode>`.

1. Require `new` or `existing`; ask the user if absent.
2. Create missing `.agent-workflow/` directories and preserve all existing content.
3. For `existing`, inspect manifests, lockfiles, CI, test locations, instruction files, service definitions, and Git state. Create `.agent-workflow/project-profile.json` from observed facts only. Record unknown commands as `null`; do not guess or run install/build/test commands.
4. For `existing`, inspect `.agent-workflow/architecture/` after scaffolding exists:
   - If it contains any non-README file, do not create or update architecture/requirements context automatically; preserve the existing durable context and only report the files found.
   - If it is absent, empty, or contains only `README.md`, also perform this durable-context seeding step as part of init:
     - Inspect this existing project and create concise durable workflow context.
     - Update `.agent-workflow/requirements/requirements.md` with observed product goals, major user-visible requirements, constraints, and open questions. Preserve existing user-authored content; fill placeholders or append clearly marked observed context instead of overwriting.
     - Create architecture notes under `.agent-workflow/architecture/` describing the current system structure, key modules, data flow, external integrations, auth/security model, persistence model, testing strategy, and important implementation constraints.
     - Do not change application code. Cite the files inspected. Keep the docs concise and useful for future workflow planning.
5. For `new`, create `.agent-workflow/requirements/requirements.md` from the template if absent, and record `mode: new` in the profile.
6. Create or refresh `.agent-workflow/runs/README.md` and `.agent-workflow/changelog/README.md` only when absent.
7. Report created files and unknowns. Do not implement application code.

Never overwrite user-authored requirements, architecture, project-profile, or user files without explicit approval.
