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
   Also record the `browser` block from `instructions.md` §Browser Checks, from observed files only:
   - `login`: an existing file that describes or performs this app's login — a skill under `.claude/skills/` whose name or description is about logging in, a contributor doc on test accounts, or the e2e suite's auth setup (Playwright `globalSetup`/`storageState` setup files, a Cypress `login` command). `null` when none exists.
   - `runner`: `project` when an e2e framework is configured (`playwright.config.*`, `cypress.config.*`, `wdio.conf.*`, or an equivalent) and has at least one test; otherwise `agent-browser`.
   - `exemplar`: one representative existing e2e test, preferably one that logs in. `null` when there is none.
   - `run_command`: the manifest script or framework command that runs one e2e test file, with `{file}` for its path. `null` unless it is evident from the manifest or the framework's documented CLI.
   - `scenarios_dir`: an existing directory of human-readable Markdown browser scenarios — files of numbered steps with expected results, such as `specs/tests/` or `docs/test-scenarios/` — outside `.agent-workflow/`. `null` when there is none, which means `.agent-workflow/tests/` (`instructions.md` §Feature scenarios).
   When several candidates fit `login`, `exemplar`, or `scenarios_dir`, pick none and list them under unknowns for the user to choose.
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

Never overwrite user-authored requirements, architecture, project-profile, or user files without explicit approval. One narrow exception needs approval but not a full rewrite: when an existing `project-profile.json` has no `browser` block, or its `browser` block has no `scenarios_dir`, detect the missing part as in step 3, show it, and add only that key once the user agrees.
