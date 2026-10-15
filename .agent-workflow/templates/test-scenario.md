<!--
TEMPLATE — the durable, human-readable browser scenario for one feature.

Every run whose verification contract has `browser_check: required` creates or
updates exactly one of these at the contract's `scenario_file`, inside
project-profile.json -> `browser.scenarios_dir` (default `.agent-workflow/tests/`).
workflow-execute copies this file there, replaces every <placeholder>, covers
exactly the approved `browser_scenarios`, then deletes this comment. Retest
drives the steps below with `agent-browser`, and a later run may select this
file under `regression_scenarios` to replay it as a regression check.

FOUR RULES THAT KEEP IT REPLAYABLE:

1. NO LITERAL CREDENTIALS. Log in by following the project's resolved login
   file (instructions.md §Browser Checks). When a step needs a secret, name the
   environment variable that login file names — never a value. This file is
   committed repository text.
2. EACH SCENARIO IS SELF-CONTAINED. Its prerequisites set up the state it needs.
   Never depend on another scenario or another file having run first, so one
   failure cannot cascade and any scenario can be replayed alone.
3. EVERY STEP HAS AN OBSERVABLE EXPECTED RESULT. Visible text, a URL, an
   element's state. A step nothing can contradict is not a test.
4. ADDRESS ELEMENTS SEMANTICALLY. By label, role and accessible name, visible
   text, or test id — never by a snapshot ref such as `@e3`, which belongs to
   one live browser session.

Reproduce a bug fix with its own scenario: the steps that showed the bug, with
the corrected behavior as the Expected result.
-->
# <Feature name>

**Covers:** <requirement IDs, or the task summary when there are none> — last updated by run `<run-id>`
**Login:** <"resolved login file as <role>" | "none — runs unauthenticated">
**Prerequisites:** <state each scenario creates for itself, e.g. "a board the scenario creates in step 1">

---

## Scenario 1: <the approved happy path>

1. Open `<path relative to verification.base_url>`.
   - **Expected:** <what is visible once the page has loaded>
2. <action, addressing the element by label, role and name, text, or test id>
   - **Expected:** <observable outcome>

## Scenario 2: <the approved error or edge path>

1. <action>
   - **Expected:** <observable outcome, e.g. the exact validation message>

---

## Notes

- <cleanup the scenario leaves behind, feature flags it depends on, or `None`>
