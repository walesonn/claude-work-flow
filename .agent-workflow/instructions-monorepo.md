# Monorepo Parent Orchestration

This file holds the parent-orchestration mechanics referenced by rule 11 of `instructions.md`. Only the monorepo parent phases (`workflow-mono-recap`, `workflow-mono-plan`, `workflow-mono-changelog`) and the `/workflow-mono-*` commands need it. A single-repo phase — including one running as a child inside a parent run — acts on `instructions.md` alone; the mechanics below are the orchestrator's job, not the phase's.

A monorepo root may orchestrate several child projects, each of which holds its own `.agent-workflow/` state in its own subdirectory. The parent commands are `/workflow-mono-init`, `/workflow-mono-plan`, `/workflow-mono-execute`, `/workflow-mono-status`, and `/workflow-mono-resume`.

Parent pipeline:

```
mono-recap → (per-child recap → plan)* → mono-plan → [ONE APPROVAL GATE]
  → for each child in dependency order: execute → retest → review → changelog
  → mono-changelog → complete
```

- **Registry.** `.agent-workflow/mono.yml` lists children (`name`, `path`, `depends_on`). The touched subset is topologically sorted into the parent state `order`; cycles are rejected.
- **Parent run state.** The parent run lives at `.agent-workflow/runs/<parent-id>/state.json`, is marked `mono: true`, and is validated against `mono-run-state.schema.json`. It carries `order`, `active_child`, and a `children` ledger. `.agent-workflow/current-run` points at the parent run.
- **Single-active-child invariant.** The parent executes children strictly one at a time. `active_child` is a single scalar; while it is set, the guard resolves the active child's own `state.json` and enforces that child's real phase and its child-relative `approved_files`, scoped to the child directory. While `active_child` is null (recap/plan/approval), writes are limited to run artifacts. Because the orchestrator advances the child state's `phase` as it drives each sub-phase, a child's retest and review remain hook-enforced read-only — independent verification still holds.
- **No parallel parent execution.** Parent orchestration intentionally serializes children during execution instead of locking by child or file path. Independent monorepo work must be modeled as separate sequential parent runs, or run from independently opened child project roots that have their own workflow state. The read-only planning half is exempt: per-child recap and plan write no cross-child state and may be gathered concurrently.
- **Enclosing-run check.** `.agent-workflow/current-run` is a mutex only within the directory holding it, so a session started inside a child cannot see a parent run already executing that child — both runs would be approved and enforced separately against the same files. `/workflow-plan`, `/workflow-execute`, and `/workflow-resume` therefore run `python3 .claude/hooks/workflow-runlock.py check .` before creating or advancing a run, which walks the ancestors and refuses when one is mid-run. It fails closed: an ancestor marker whose state cannot be read blocks rather than passes.
- **Change attribution across a single Git repository.** `git status --porcelain` reports paths relative to the *repository* root, not to the directory passed with `-C`. `workflow-changes.py` therefore scopes each snapshot with a pathspec and strips the child's prefix, so a child's `baseline.json` and `changed-files.json` describe only its own subtree. Without that, every child would see its siblings' uncommitted work as its own `unexpected_changes`.
- **Aggregated approval.** The human approves the parent plan once. Each child's approved scope is stored in that child's own state and is what the guard checks when the child is active; the parent's own `approved_files` stays empty.
- **Per-project verification.** Each child's retest and review use that child's own `project-profile.json` commands, `config.yml` browser triggers and `base_url`, and that child's own `.claude/skills/smoke-login/SKILL.md` when present.
- **Enforcement note.** Both runtime adapters enforce from the monorepo-root session; a child's own hooks/plugins are inert during a parent session. All enforcement therefore comes from the root guard via the active-child indirection above, with each runtime's phase-agent permissions providing an additional per-phase boundary. Because of this, duplicating the runtime adapter into every child buys nothing: install it once at user level (`install.sh --global`) and give each child only its state (`install.sh <child> --state-only`).
- **No cross-project atomicity.** Commits, pushes, and resets stay banned. A partial run (an upstream child passed, a downstream child failed) leaves uncommitted changes across subdirectories; the parent reports per-child status and the human owns version control. There is deliberately no rollback.
