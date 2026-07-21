# Disciplined Workflow

Use `/workflow-init` once before the workflow in a repository. Use `/workflow-plan <task>` to create an approval-ready plan. Implementation begins only through `/workflow-execute <run-id>` after explicit human approval.

Phase agents and hooks live in `.claude/`. Durable task state lives in `.agent-workflow/`. Read `.agent-workflow/instructions.md` before participating in any workflow phase.
