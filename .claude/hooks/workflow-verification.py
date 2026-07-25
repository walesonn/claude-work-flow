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


def fail(message):
    print(f"workflow verification: {message}", file=sys.stderr)
    raise SystemExit(1)


def extract_contract(plan_path):
    try:
        text = plan_path.read_text(encoding="utf-8")
    except OSError as error:
        fail(f"cannot read plan {plan_path}: {error}")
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


def require_string(value, field):
    if not isinstance(value, str) or not value.strip():
        fail(f"{field} must be a non-empty string")


def validate(contract):
    if not isinstance(contract, dict):
        fail("verification contract must be an object")
    expected = {"browser_check", "reasons", "commands", "browser_scenarios"}
    if set(contract) != expected:
        fail("verification contract must contain only browser_check, reasons, commands, and browser_scenarios")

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

    if browser_check == "required":
        if "not_applicable" in reasons:
            fail("required browser checks cannot use not_applicable")
        if len(scenarios) < 2:
            fail("required browser checks need happy-path and edge/error scenarios")
    elif reasons != ["not_applicable"] or scenarios:
        fail("not_required browser checks require reasons [\"not_applicable\"] and no scenarios")

    return contract


def load_state(state_path):
    try:
        return json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        fail(f"cannot read state {state_path}: {error}")


def main(argv):
    if len(argv) < 2:
        fail("usage: workflow-verification.py attach PLAN STATE | validate-state STATE")
    action = argv[1]
    if action == "attach" and len(argv) == 4:
        contract = validate(extract_contract(Path(argv[2])))
        state_path = Path(argv[3])
        state = load_state(state_path)
        state["verification"] = contract
        state_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        return
    if action == "validate-state" and len(argv) == 3:
        state = load_state(Path(argv[2]))
        if "verification" not in state:
            fail("state is missing the approved verification contract")
        validate(state["verification"])
        return
    fail("usage: workflow-verification.py attach PLAN STATE | validate-state STATE")


if __name__ == "__main__":
    main(sys.argv)
