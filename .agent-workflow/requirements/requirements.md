# Requirements

## Goal

Keep the workflow's durable context discovery predictable and auditable without forcing agents to load irrelevant documentation.

## Functional Requirements

- REQ-001: Workflow phases that depend on product context should use explicit durable-context paths instead of vague references to "architecture documents."
- REQ-002: Recap, Plan, Execute, and Review should read `.agent-workflow/architecture/README.md` and `.agent-workflow/requirements/requirements.md`, then read only task-relevant files under `.agent-workflow/architecture/**/*.md`.
- REQ-003: Recap, Plan, Execute, and Review outputs should cite the architecture files and requirement IDs they relied on, or explicitly state that none were relevant.
- REQ-004: Monorepo parent phases should report per-child durable context and explicitly cite fallback source/test/profile evidence when a child has no requirements or architecture docs.

## Constraints

- Do not require agents to read every architecture file unconditionally; this should improve reliability and auditability without increasing token usage on large architecture directories.
- Missing requirements or architecture files must not block planning by themselves; phases must report the absence and cite fallback evidence instead.

## Acceptance Criteria

- Starting a workflow phase makes the expected durable-context read path clear and bounded.
- Phase outputs make it visible which architecture and requirement context was considered.

## Open Questions

- None.
