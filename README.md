# Claude Code Disciplined Workflow

A Claude Code-native agent workflow based on the disciplined loop:

```text
Recap -> Plan -> Human Approval -> Execute -> Retest -> Review -> Changelog
```

## Install into another project

Run this **inside the repo you want to add the workflow to**:

```bash
curl -fsSL https://raw.githubusercontent.com/walesonn/claude-work-flow/refs/heads/master/install.sh | bash
```

Or clone this repo and run the installer against a target directory:

```bash
./install.sh /path/to/your/repo          # target defaults to the current dir
./install.sh /path/to/your/repo --dry-run   # preview without writing
```

The installer copies the machinery (`.claude/agents`, `.claude/commands`,
`.claude/hooks`, `.agent-workflow/`) and **safely merges** the files your project
likely already has:

- Replaced managed workflow files under `.claude/{agents,commands,hooks}` and force-refreshed `.agent-workflow/` files are backed up in place as `<file>.bak`.
- `.claude/settings.json` — unions the `deny` list and hook entries (backup at `settings.json.bak`).
- `CLAUDE.md` — appends a marked workflow section; your existing content is untouched.
- `.gitignore` — appends the workflow runtime lines.

`README.md` is never copied — it only documents this repo. Re-running is
idempotent, and `settings.json` merging uses `jq` when available (otherwise it
drops `.claude/settings.workflow.json` for you to merge by hand).

After installing, restart Claude Code so it picks up the new agents and commands.

## Use

```text
/workflow-init existing
/workflow-plan "Implement a clear task"
# Review .agent-workflow/runs/<run-id>/plan.md
/workflow-execute <run-id>
/workflow-status <run-id>
```

For a greenfield project, start with `/workflow-init new`, complete `.agent-workflow/requirements/requirements.md`, then use `/workflow-plan` to create and approve architecture before implementation.

The workflow uses six scoped agents under `.claude/agents/`. Hooks prevent writes during read-only phases, restrict Execute writes to files approved in the plan, block destructive Git commands, and record tool events per run.

Only one workflow run may be active from a repository root at a time. In monorepos, parent orchestration executes children sequentially through one `active_child`; it does not provide child-scoped or file-scoped concurrent locking.

Restart Claude Code once after cloning this configuration if `.claude/agents/` did not exist when the session started.
