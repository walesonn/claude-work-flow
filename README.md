# Disciplined Agent Workflow

A dual-runtime workflow for Claude Code and OpenCode based on the disciplined loop:

```text
Recap -> Plan -> Human Approval -> Execute -> Retest -> Review -> Changelog
```

The runtime adapters live in `.claude/` and `.opencode/`. Durable task state,
requirements, architecture notes, verification contracts, and reports are shared
under `.agent-workflow/`.

## Install into another project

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

The installer accepts `--platform claude|opencode|both`, `--force`, `--dry-run`,
and `--ref <branch|tag>`. It safely refreshes managed adapter files and shared
hook scripts while preserving project-owned workflow configuration and context.

- Replaced managed files are backed up beside the original as `<file>.bak`.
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
locking.

## Runtime layout

```text
.agent-workflow/       shared state, configuration, schemas, and durable context
.claude/agents/        Claude Code phase agents
.claude/commands/      Claude Code slash commands
.claude/hooks/         shared Python guard, audit, and verification machinery
.opencode/agents/      OpenCode phase agents
.opencode/commands/    OpenCode slash commands
.opencode/plugins/     OpenCode event adapter and Playwright configuration
```

The canonical shared skill location is `.claude/skills/<name>/SKILL.md`, which
both Claude Code and OpenCode discover. The committed smoke-login skill contains
instructions and credential-source names only; it must never contain secret
values.
