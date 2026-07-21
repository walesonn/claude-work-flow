# Claude Code Disciplined Workflow

A Claude Code-native agent workflow based on the disciplined loop:

```text
Recap -> Plan -> Human Approval -> Execute -> Retest -> Review -> Changelog
```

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

Restart Claude Code once after cloning this configuration if `.claude/agents/` did not exist when the session started.
