import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from workflow_test_support import ROOT

HOOK = ROOT / ".claude" / "hooks" / "workflow-verification.py"

SCENARIO = ".agent-workflow/tests/checkout.md"
EXISTING = ".agent-workflow/tests/login.md"


def required_contract(**overrides):
    contract = {
        "browser_check": "required",
        "reasons": ["ui_change"],
        "commands": [
            {"name": "unit", "command": "npm test", "expected_evidence": "0 failures"}
        ],
        "browser_scenarios": ["checkout succeeds", "declined card shows an error"],
        "scenario_file": SCENARIO,
        "regression_scenarios": [EXISTING],
    }
    contract.update(overrides)
    return contract


def not_required_contract(**overrides):
    contract = {
        "browser_check": "not_required",
        "reasons": ["not_applicable"],
        "commands": [
            {"name": "unit", "command": "npm test", "expected_evidence": "0 failures"}
        ],
        "browser_scenarios": [],
        "scenario_file": None,
        "regression_scenarios": [],
    }
    contract.update(overrides)
    return contract


def plan_text(contract, files=(SCENARIO,)):
    rows = "\n".join(f"| `{path}` | Create | scenario |" for path in files)
    return (
        "## Goal\n\nShip checkout.\n\n"
        "## Files\n\n| Path | Action | Change |\n| ---- | ------ | ------ |\n"
        f"| src/checkout.ts | Modify | logic |\n{rows}\n\n"
        "## Verification Contract\n\n```json\n"
        f"{json.dumps(contract, indent=2)}\n```\n\n"
        "## Acceptance Criteria\n\n- [ ] works\n"
    )


class VerificationContractTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        tests = self.root / ".agent-workflow" / "tests"
        tests.mkdir(parents=True)
        (tests / "login.md").write_text("# Login\n")
        (tests / "search.md").write_text("# Search\n")
        (tests / "profile.md").write_text("# Profile\n")
        (tests / "boards.md").write_text("# Boards\n")
        self.state = self.root / "state.json"
        self.state.write_text(
            json.dumps({"phase": "plan", "approved_files": [], "repository_root": "."})
        )

    def tearDown(self):
        self._tmp.cleanup()

    def run_hook(self, *args):
        return subprocess.run(
            [sys.executable, str(HOOK), *args],
            cwd=self.root,
            capture_output=True,
            text=True,
        )

    def attach(self, contract, files=(SCENARIO,)):
        plan = self.root / "plan.md"
        plan.write_text(plan_text(contract, files))
        return self.run_hook("attach", str(plan), str(self.state))

    def assert_refused(self, result, message):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(message, result.stderr)

    def test_required_contract_with_scenario_file_is_attached(self):
        result = self.attach(required_contract())
        self.assertEqual(result.returncode, 0, result.stderr)
        stored = json.loads(self.state.read_text())["verification"]
        self.assertEqual(stored["scenario_file"], SCENARIO)
        self.assertEqual(stored["regression_scenarios"], [EXISTING])

    def test_not_required_contract_is_attached(self):
        result = self.attach(not_required_contract(), files=())
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_required_check_without_scenario_file_is_refused(self):
        self.assert_refused(
            self.attach(required_contract(scenario_file=None)),
            "scenario_file must be a non-empty string",
        )

    def test_scenario_file_must_be_in_the_files_table(self):
        self.assert_refused(
            self.attach(required_contract(), files=()),
            "must be listed in the plan's Files table",
        )

    def test_scenario_file_must_be_markdown(self):
        self.assert_refused(
            self.attach(
                required_contract(scenario_file="e2e/checkout.spec.ts"),
                files=("e2e/checkout.spec.ts",),
            ),
            "must be a Markdown (.md) scenario file",
        )

    def test_scenario_file_may_not_escape_the_project(self):
        self.assert_refused(
            self.attach(
                required_contract(scenario_file="../other/checkout.md"),
                files=("../other/checkout.md",),
            ),
            "project-relative path",
        )

    def test_missing_regression_scenario_is_refused(self):
        self.assert_refused(
            self.attach(
                required_contract(regression_scenarios=[".agent-workflow/tests/nope.md"])
            ),
            "does not exist",
        )

    def test_duplicate_regression_scenarios_are_refused(self):
        self.assert_refused(
            self.attach(required_contract(regression_scenarios=[EXISTING, EXISTING])),
            "must not contain duplicates",
        )

    def test_regression_scenarios_may_not_repeat_the_scenario_file(self):
        self.assert_refused(
            self.attach(
                required_contract(scenario_file=EXISTING, regression_scenarios=[EXISTING]),
                files=(EXISTING,),
            ),
            "must not repeat scenario_file",
        )

    def test_regression_scenarios_are_capped_by_default(self):
        four = [f".agent-workflow/tests/{name}.md" for name in ("login", "search", "profile", "boards")]
        self.assert_refused(
            self.attach(required_contract(regression_scenarios=four)),
            "allows 3",
        )

    def test_regression_cap_is_read_from_config(self):
        (self.root / ".agent-workflow" / "config.yml").write_text(
            "version: 1\nverification:\n  require_review: true\n"
            "  max_regression_scenarios: 1 # tight\nrepair:\n  max_attempts: 2\n"
        )
        two = [EXISTING, ".agent-workflow/tests/search.md"]
        self.assert_refused(
            self.attach(required_contract(regression_scenarios=two)),
            "allows 1",
        )
        self.assertEqual(
            self.attach(required_contract(regression_scenarios=[EXISTING])).returncode, 0
        )

    def test_not_required_check_may_not_name_scenario_files(self):
        self.assert_refused(
            self.attach(not_required_contract(scenario_file=SCENARIO)),
            "scenario_file null",
        )
        self.assert_refused(
            self.attach(not_required_contract(regression_scenarios=[EXISTING]), files=()),
            "scenario_file null",
        )

    def test_old_four_key_contract_is_refused(self):
        contract = required_contract()
        del contract["scenario_file"]
        del contract["regression_scenarios"]
        self.assert_refused(self.attach(contract), "must contain only")

    def test_validate_state_checks_scenario_file_against_approved_files(self):
        state = {
            "phase": "approval",
            "approved_files": ["src/checkout.ts", SCENARIO],
            "repository_root": ".",
            "verification": required_contract(),
        }
        self.state.write_text(json.dumps(state))
        self.assertEqual(self.run_hook("validate-state", str(self.state)).returncode, 0)

        state["approved_files"] = ["src/checkout.ts"]
        self.state.write_text(json.dumps(state))
        self.assert_refused(
            self.run_hook("validate-state", str(self.state)),
            "must be listed in the plan's Files table",
        )

    def test_monorepo_child_resolves_paths_from_its_own_root(self):
        child = self.root / "packages" / "web"
        (child / ".agent-workflow" / "tests").mkdir(parents=True)
        (child / ".agent-workflow" / "tests" / "login.md").write_text("# Login\n")
        self.state.write_text(
            json.dumps({"phase": "plan", "approved_files": [], "repository_root": "packages/web"})
        )
        (self.root / ".agent-workflow" / "tests" / "login.md").unlink()
        self.assertEqual(self.attach(required_contract()).returncode, 0)


class ScenarioTemplateTests(unittest.TestCase):
    """The scenario template is copied into projects, so it must model the rules."""

    TEMPLATE = ROOT / ".agent-workflow" / "templates" / "test-scenario.md"

    def test_template_models_steps_with_expected_results(self):
        body = self.TEMPLATE.read_text()
        self.assertIn("## Scenario 1:", body)
        self.assertIn("## Scenario 2:", body)
        self.assertIn("**Expected:**", body)
        self.assertIn("**Prerequisites:**", body)

    def test_template_defers_login_and_holds_no_credential(self):
        body = self.TEMPLATE.read_text()
        self.assertIn("login file", body)
        self.assertNotRegex(body.lower(), r"password\s*[:=]\s*\S")
        self.assertNotRegex(body, r"@e\d+\b(?!`)")


if __name__ == "__main__":
    unittest.main()
