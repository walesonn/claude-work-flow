---
description: Initialize the disciplined workflow for a new or existing repository.
argument-hint: "new|existing"
disable-model-invocation: true
---

Initialize this repository for the workflow. Mode: `$ARGUMENTS`.

1. Require `new` or `existing`; ask the user if absent.
2. Create missing `.agent-workflow/` directories and preserve all existing content.
3. For `existing`, inspect manifests, lockfiles, CI, test locations, instruction files, service definitions, and Git state. Create `.agent-workflow/project-profile.json` from observed facts only. Record unknown commands as `null`; do not guess or run install/build/test commands.
4. For `new`, create `.agent-workflow/requirements/requirements.md` from the template if absent, and record `mode: new` in the profile.
5. Create or refresh `.agent-workflow/runs/README.md` and `.agent-workflow/changelog/README.md` only when absent.
6. Report created files and unknowns. Do not implement application code.

Never overwrite requirements, architecture, project-profile, or user files without explicit approval.
