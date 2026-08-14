# Disciplined Agent Workflow

A dual-runtime workflow for Claude Code and OpenCode based on the disciplined loop:

```text
Recap -> Plan -> Human Approval -> Execute -> Retest -> Review -> Changelog
```

The runtime adapters live in `.claude/` and `.opencode/`. Durable task state,
requirements, architecture notes, verification contracts, and reports are shared
under `.agent-workflow/`.

## Install once for every project (recommended)

The workflow's code and its state resolve independently, so the adapter can be
installed once at user level and each repository only needs its own
`.agent-workflow/` state:

```bash
./install.sh --global                    # ~/.claude (honours CLAUDE_CONFIG_DIR)
./install.sh /path/to/repo --state-only  # per repo — no .claude/ written
```

`--global` writes no project files, and `--state-only` writes no adapter. The
hooks stand down entirely in any directory without an `.agent-workflow/`, so a
user-level install is visible to every repository on the machine but governs only
the initialized ones. The user-level `settings.json` carries the hooks only: a
`permissions.deny` list cannot be scoped to workflow projects, and the guard's
own always-on rules already cover destructive commands and protected paths —
for reads as well as writes.

This is the recommended shape for a monorepo, where the per-child adapter is dead
weight: a child's own hooks are inert during a parent session anyway.

```text
~/.claude/{agents,commands,hooks}/   installed once
monorepo/.agent-workflow/            parent state + mono.yml
monorepo/api/.agent-workflow/        child state only
monorepo/web/.agent-workflow/        child state only
```

If a repository has both a local `.claude/` install and a user-level one, both
levels' hooks fire: the guard reaches the same verdict, but every tool event is
audited twice. Remove the repo-local copy.

## Install into a single project

Run this inside the repository that should receive the workflow. Claude Code
remains the default for backward compatibility:

```bash
curl -fsSL https://raw.githubusercontent.com/walesonn/claude-work-flow/refs/heads/master/install.sh | bash
```

For OpenCode or both runtimes, pass installer arguments through `bash -s`:

```bash
curl -fsSL https://raw.githubusercontent.com/walesonn/claude-work-flow/refs/heads/master/install.sh | bash -s -- --platform opencode
curl -fsSL https://raw.githubusercontent.com/walesonn/claude-work-flow/refs/heads/master/install.sh | bash -s -- --platform both
```

From a local checkout:

```bash
./install.sh /path/to/repo
./install.sh /path/to/repo --platform opencode
./install.sh /path/to/repo --platform both --dry-run
```

The installer accepts `--platform claude|opencode|both`, `--global`,
`--state-only`, `--force`, `--dry-run`, and `--ref <branch|tag>`. It safely
refreshes managed adapter files and shared hook scripts while preserving
project-owned workflow configuration and context.

- Replaced managed files are backed up beside the original as `<file>.bak`.
- `.agent-workflow/instructions.md` is project-owned, so an existing install keeps
  its own copy on update. New files (such as `instructions-monorepo.md`) are added,
  but rewrites of a file you already have need `--force`, which backs up the
  original first.
- `.claude/settings.json` is merged only when the Claude adapter is selected.
- `CLAUDE.md` and/or `AGENTS.md` receive marked workflow sections without
  replacing existing project instructions.
- `.agent-workflow/config.yml` gains missing shipped keys without overwriting
  project values.
- `.gitignore` receives the workflow runtime entries idempotently.
- `opencode.json` is never rewritten. The project-local OpenCode plugin adds a
  default Playwright MCP definition at runtime only when one is not already set.

Python 3.8 or newer is required. OpenCode support targets current OpenCode 1.x
and is initially verified with OpenCode 1.18.16. OpenCode phase agents inherit
the invoking primary agent's configured model and provider.

Restart the selected coding agent after installation so it discovers the new
commands, phase agents, and hooks/plugin.

## Use

Command names and durable artifacts are identical in both runtimes:

```text
/workflow-init existing
/workflow-plan "Implement a clear task"
# Review .agent-workflow/runs/<run-id>/plan.md
/workflow-execute <run-id>
/workflow-status <run-id>
```

For a greenfield project, start with `/workflow-init new`, complete
`.agent-workflow/requirements/requirements.md`, then use `/workflow-plan` to
create and approve architecture before implementation.

The workflow uses scoped phase agents. Runtime permissions and the guard block
file-tool writes during read-only phases, limit Execute file tools to paths
approved in the plan, block destructive Git commands, and record guarded tool
events per run.
OpenCode's adapter additionally parses every path in an `apply_patch` call and
rejects the whole patch when any path is outside the approved scope.

Only one workflow run may be active from a repository root at a time. In
monorepos, parent orchestration executes children sequentially through one
`active_child`; it does not provide child-scoped or file-scoped concurrent
locking. Because a child's `current-run` marker cannot see a run above it,
`/workflow-plan`, `/workflow-execute`, and `/workflow-resume` also check the
enclosing directories and refuse to start while an ancestor repository is
mid-run.

## Runtime layout

```text
.agent-workflow/       shared state, configuration, schemas, and durable context
.claude/agents/        Claude Code phase agents
.claude/commands/      Claude Code slash commands
.claude/hooks/         shared Python guard, audit, verification, and lock machinery
.opencode/agents/      OpenCode phase agents
.opencode/commands/    OpenCode slash commands
.opencode/plugins/     OpenCode event adapter and Playwright configuration
```

Under a `--global` install the three adapter directories move to
`~/.claude/{agents,commands,hooks}` and `~/.config/opencode/`, and
`.agent-workflow/` stays in every project. Nothing else changes: the hooks find
their own module relative to themselves and their run state relative to the
project.

### Where the install lives

The workflow has two halves that resolve independently, and either half may sit
anywhere the runtime looks for it:

- **Code** — phase agents, commands, and the `.claude/hooks/` scripts. The hooks
  locate their own shared module through `__file__` and the shell wrapper locates
  `workflow-guard.py` through `BASH_SOURCE`, so this half works from a repo's
  `.claude/`/`.opencode/` or from the user-level config dir (`install.sh --global`).
- **State** — `.agent-workflow/`, always in the project being worked on. The hooks
  read it from `CLAUDE_PROJECT_DIR` (falling back to the cwd), which is the project,
  never the directory the code lives in.

Consequences worth knowing:

- A project with **no `.agent-workflow/` directory is not a workflow project**, and
  the guard stands down completely there — including its always-on protected-path
  and destructive-command rules. That is what makes a user-level install safe: it is
  visible to every repository on the machine but governs only initialized ones. An
  initialized project between runs is a different state (`inactive`) and keeps the
  always-on rules.
- A user-level `settings.json` carries the **hooks only**. `permissions.deny` cannot
  be conditioned on whether a project is initialized, so a machine-wide
  `Bash(git push *)` deny is not part of a global install; the guard's own always-on
  rules cover the same commands, and its protected-path rule covers reads as well as
  writes.
- If a repository has its own `.claude/` install *and* a user-level one, both levels'
  hooks fire. The guard reaches the same verdict either way, but each tool event is
  audited twice — remove the repo-local copy.

The canonical shared skill location is `.claude/skills/<name>/SKILL.md`, which
both Claude Code and OpenCode discover. The committed smoke-login skill contains
instructions and credential-source names only; it must never contain secret
values.
