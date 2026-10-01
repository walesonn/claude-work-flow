# Requirements

## Goal

Keep the workflow's durable context discovery predictable and auditable without forcing agents to load irrelevant documentation.

## Functional Requirements

- REQ-001: Workflow phases that depend on product context should use explicit durable-context paths instead of vague references to "architecture documents."
- REQ-002: Recap is the single durable-context discovery phase: it reads `.agent-workflow/architecture/README.md` and `.agent-workflow/requirements/requirements.md`, then only task-relevant files under `.agent-workflow/architecture/**/*.md`. Plan, Execute, and Review read only the files Recap or the approved plan cites.
- REQ-003: Recap reports a compact `## Durable Context Used` (paths and requirement IDs only, or an explicit statement that none were relevant); Plan traces each requirement ID or fallback source in `## Requirement Traceability`.
- REQ-004: Monorepo parent phases should report per-child durable context and explicitly cite fallback source/test/profile evidence when a child has no requirements or architecture docs.

## Constraints

- Do not require agents to read every architecture file unconditionally; this should improve reliability and auditability without increasing token usage on large architecture directories.
- Phases after Recap must not repeat durable-context discovery or re-report it in their outputs.
- Missing requirements or architecture files must not block planning by themselves; phases must report the absence and cite fallback evidence instead.

## Acceptance Criteria

- Starting a workflow phase makes the expected durable-context read path clear and bounded.
- Phase outputs make it visible which architecture and requirement context was considered.

## Open Questions

- None.
