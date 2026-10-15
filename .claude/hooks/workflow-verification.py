#!/usr/bin/env python3
"""Validate and persist the machine-readable verification contract in a workflow plan."""

import json
import re
import sys
from pathlib import Path


REASONS = {
    "ui_change",
    "api_or_route_change",
    "auth_or_authorization_change",
    "three_or_more_source_files_changed",
    "not_applicable",
}
HEADING = re.compile(r"^## Verification Contract\s*$", re.MULTILINE)
JSON_FENCE = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL)
FILES_HEADING = re.compile(r"^## Files\s*$", re.MULTILINE)
NEXT_HEADING = re.compile(r"^## ", re.MULTILINE)
CONTRACT_KEYS = {
    "browser_check",
    "reasons",
    "commands",
    "browser_scenarios",
    "scenario_file",
    "regression_scenarios",
}
DEFAULT_MAX_REGRESSION_SCENARIOS = 3
# Only the small YAML subset config.yml uses for this key: an int under the
# top-level `verification:` block. Same no-dependency approach as
# workflow_scope.protected_patterns.
_VERIFICATION_KEY = re.compile(r"^verification\s*:\s*(?:#.*)?$")
_TOP_LEVEL_KEY = re.compile(r"^[^\s#]")
_MAX_REGRESSION_KEY = re.compile(r"^\s+max_regression_scenarios\s*:\s*(\d+)\s*(?:#.*)?$")


def fail(message):
    print(f"workflow verification: {message}", file=sys.stderr)
    raise SystemExit(1)


def read_plan(plan_path):
    try:
        return plan_path.read_text(encoding="utf-8")
    except OSError as error:
        fail(f"cannot read plan {plan_path}: {error}")


def extract_contract(text):
    heading = HEADING.search(text)
    if not heading:
        fail("plan is missing a '## Verification Contract' heading")
    match = JSON_FENCE.search(text, heading.end())
    if not match:
        fail("verification contract must be a fenced json block")
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError as error:
        fail(f"verification contract is not valid JSON: {error.msg}")


def plan_file_paths(text):
    """Paths in the first column of the plan's `## Files` table."""
    heading = FILES_HEADING.search(text)
    if not heading:
        return set()
    following = NEXT_HEADING.search(text, heading.end())
    section = text[heading.end() : following.start() if following else len(text)]
    paths = set()
    for line in section.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 2 or not cells[0] or set(cells[0]) <= {"-", ":", " "}:
            continue
        path = cells[0].strip("`")
        if path.lower() != "path":
            paths.add(path)
    return paths


def max_regression_scenarios(project_root):
    config_path = project_root / ".agent-workflow" / "config.yml"
    try:
        lines = config_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return DEFAULT_MAX_REGRESSION_SCENARIOS
    inside = False
    for line in lines:
        if _VERIFICATION_KEY.match(line):
            inside = True
            continue
        if not inside:
            continue
        if _TOP_LEVEL_KEY.match(line):
            break
        match = _MAX_REGRESSION_KEY.match(line)
        if match:
            return int(match.group(1))
    return DEFAULT_MAX_REGRESSION_SCENARIOS


def require_project_path(value, field):
    require_string(value, field)
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        fail(f"{field} must be a project-relative path without '..'")
    if path.suffix != ".md":
        fail(f"{field} must be a Markdown (.md) scenario file")


def require_string(value, field):
    if not isinstance(value, str) or not value.strip():
        fail(f"{field} must be a non-empty string")


def validate(contract, project_root, planned_files):
    """Validate the contract shape plus its scenario-file rules.

    `planned_files` is the set of paths the plan (or state) approves for this
    run: a required browser check must create or modify its scenario file there.
    `project_root` resolves regression scenarios, which must already exist.
    """
    if not isinstance(contract, dict):
        fail("verification contract must be an object")
    if set(contract) != CONTRACT_KEYS:
        fail(
            "verification contract must contain only browser_check, reasons, commands, "
            "browser_scenarios, scenario_file, and regression_scenarios"
        )

    browser_check = contract["browser_check"]
    if browser_check not in {"required", "not_required"}:
        fail("browser_check must be 'required' or 'not_required'")

    reasons = contract["reasons"]
    if not isinstance(reasons, list) or not reasons or len(set(reasons)) != len(reasons):
        fail("reasons must be a non-empty list of unique values")
    if any(reason not in REASONS for reason in reasons):
        fail("reasons contains an unsupported value")

    commands = contract["commands"]
    if not isinstance(commands, list) or not commands:
        fail("commands must contain at least one approved command")
    for index, command in enumerate(commands):
        if not isinstance(command, dict) or set(command) != {"name", "command", "expected_evidence"}:
            fail(f"commands[{index}] must contain name, command, and expected_evidence")
        for key in ("name", "command", "expected_evidence"):
            require_string(command[key], f"commands[{index}].{key}")

    scenarios = contract["browser_scenarios"]
    if not isinstance(scenarios, list) or any(not isinstance(item, str) or not item.strip() for item in scenarios):
        fail("browser_scenarios must be a list of non-empty strings")
    if len(set(scenarios)) != len(scenarios):
        fail("browser_scenarios must not contain duplicates")

    scenario_file = contract["scenario_file"]
    regression = contract["regression_scenarios"]
    if not isinstance(regression, list):
        fail("regression_scenarios must be a list of scenario file paths")
    for index, item in enumerate(regression):
        require_project_path(item, f"regression_scenarios[{index}]")
    if len(set(regression)) != len(regression):
        fail("regression_scenarios must not contain duplicates")

    if browser_check == "required":
        if "not_applicable" in reasons:
            fail("required browser checks cannot use not_applicable")
        if len(scenarios) < 2:
            fail("required browser checks need happy-path and edge/error scenarios")
        require_project_path(scenario_file, "scenario_file")
        if scenario_file not in planned_files:
            fail(
                f"scenario_file {scenario_file} must be listed in the plan's Files table "
                "(Create or Modify) so execute may write it"
            )
        if scenario_file in regression:
            fail("regression_scenarios must not repeat scenario_file")
        limit = max_regression_scenarios(project_root)
        if len(regression) > limit:
            fail(
                f"regression_scenarios lists {len(regression)} files; "
                f"verification.max_regression_scenarios allows {limit}"
            )
        for item in regression:
            if not (project_root / item).is_file():
                fail(f"regression scenario {item} does not exist")
    elif reasons != ["not_applicable"] or scenarios:
        fail("not_required browser checks require reasons [\"not_applicable\"] and no scenarios")
    elif scenario_file is not None or regression:
        fail("not_required browser checks require scenario_file null and no regression_scenarios")

    return contract


def load_state(state_path):
    try:
        return json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        fail(f"cannot read state {state_path}: {error}")


def project_root(state):
    """The project the contract's paths are relative to: a monorepo child's
    state records its own root; a single repository's is `.`."""
    return Path(state.get("repository_root") or ".")


def main(argv):
    if len(argv) < 2:
        fail("usage: workflow-verification.py attach PLAN STATE | validate-state STATE")
    action = argv[1]
    if action == "attach" and len(argv) == 4:
        text = read_plan(Path(argv[2]))
        state_path = Path(argv[3])
        state = load_state(state_path)
        contract = validate(extract_contract(text), project_root(state), plan_file_paths(text))
        state["verification"] = contract
        state_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        return
    if action == "validate-state" and len(argv) == 3:
        state = load_state(Path(argv[2]))
        if "verification" not in state:
            fail("state is missing the approved verification contract")
        validate(state["verification"], project_root(state), set(state.get("approved_files", [])))
        return
    fail("usage: workflow-verification.py attach PLAN STATE | validate-state STATE")


if __name__ == "__main__":
    main(sys.argv)
