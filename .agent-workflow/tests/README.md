# Workflow Scenarios

Default home of the project's durable browser scenarios: one Markdown file per feature, used when `project-profile.json` → `browser.scenarios_dir` is not set. A project that already keeps Markdown scenarios elsewhere (for example `specs/tests/`) points `browser.scenarios_dir` there instead, and this directory stays empty.

Every workflow run whose verification contract has `browser_check: required` creates or updates one file here — the contract's `scenario_file` — from `.agent-workflow/templates/test-scenario.md`. A human approves its path at the plan gate, `workflow-execute` writes it, and `workflow-retest` drives its steps in a real browser. A later plan may list existing files under `regression_scenarios` so retest replays them as a regression check, bounded by `verification.max_regression_scenarios` in `config.yml`.

Rules (see `instructions.md` §Browser Checks):

- No literal credentials — log in by following the project's resolved login file and name environment variables only.
- Each scenario is self-contained; none depends on another having run first.
- Every step has an observable **Expected** result.
- Elements are addressed semantically, never by snapshot refs such as `@e3`.

Executable tests remain in the project's existing test structure. A scenario here is the readable specification; a planned reproducible test (`browser.runner`) is its deterministic, CI-friendly companion.
