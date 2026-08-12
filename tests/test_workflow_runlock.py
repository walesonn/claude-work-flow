import json
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUNLOCK = ROOT / ".claude" / "hooks" / "workflow-runlock.py"


class RunLockTests(unittest.TestCase):
    """A child's own current-run marker cannot see a run above it.

    Without this check a monorepo child could plan and execute a run while the
    parent root is mid-run over the same files, each approved and enforced
    against its own state.
    """

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.mono = Path(self.temp.name) / "mono"
        self.child = self.mono / "api"
        (self.child / "src").mkdir(parents=True)
        (self.child / ".agent-workflow" / "runs").mkdir(parents=True)
        (self.mono / ".agent-workflow" / "runs").mkdir(parents=True)

    def tearDown(self):
        self.temp.cleanup()

    def check(self, project):
        return subprocess.run(
            ["python3", str(RUNLOCK), "check", str(project)],
            text=True,
            capture_output=True,
            check=False,
        )

    def write_parent_run(self, run_id="parent-1", **overrides):
        run_dir = self.mono / ".agent-workflow" / "runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        state = {
            "run_id": run_id,
            "mono": True,
            "phase": "execute",
            "status": "running",
            "active_child": None,
            "children": [{"name": "api", "path": "api"}],
        }
        state.update(overrides)
        (run_dir / "state.json").write_text(json.dumps(state))
        (self.mono / ".agent-workflow" / "current-run").write_text(f"{run_id}\n")

    def test_clear_when_no_ancestor_run_exists(self):
        result = self.check(self.child)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("runlock clear", result.stdout)

    def test_clear_when_the_ancestor_marker_is_empty(self):
        (self.mono / ".agent-workflow" / "current-run").write_text("")
        result = self.check(self.child)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_clear_when_the_ancestor_run_is_complete(self):
        self.write_parent_run(phase="complete", status="passed")
        result = self.check(self.child)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_blocked_while_the_parent_executes_this_child(self):
        self.write_parent_run(active_child="api")
        result = self.check(self.child)
        self.assertEqual(result.returncode, 1)
        self.assertIn("executing this project as child 'api'", result.stderr)

    def test_blocked_when_registered_as_a_child_of_an_active_parent(self):
        self.write_parent_run(phase="plan", active_child=None)
        result = self.check(self.child)
        self.assertEqual(result.returncode, 1)
        self.assertIn("registered as child 'api'", result.stderr)

    def test_warns_when_the_active_parent_does_not_register_this_project(self):
        self.write_parent_run(children=[{"name": "web", "path": "web"}])
        result = self.check(self.child)
        self.assertEqual(result.returncode, 1)
        self.assertIn("not in its children ledger", result.stderr)

    def test_blocked_by_an_active_standalone_run_above(self):
        run_dir = self.mono / ".agent-workflow" / "runs" / "solo-1"
        run_dir.mkdir(parents=True)
        (run_dir / "state.json").write_text(
            json.dumps({"run_id": "solo-1", "phase": "execute", "status": "running"})
        )
        (self.mono / ".agent-workflow" / "current-run").write_text("solo-1\n")

        result = self.check(self.child)
        self.assertEqual(result.returncode, 1)
        self.assertIn("enclosing repository has an active workflow run", result.stderr)

    def test_unreadable_ancestor_state_fails_closed(self):
        (self.mono / ".agent-workflow" / "current-run").write_text("parent-1\n")
        result = self.check(self.child)
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing or unreadable", result.stderr)

    def test_traversing_run_id_is_rejected(self):
        (self.mono / ".agent-workflow" / "current-run").write_text("../../etc\n")
        result = self.check(self.child)
        self.assertEqual(result.returncode, 1)
        self.assertIn("valid run id", result.stderr)

    def test_the_parent_root_itself_is_never_blocked_by_its_own_run(self):
        """Only ancestors are inspected, so the root can always run."""
        self.write_parent_run(active_child="api")
        result = self.check(self.mono)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_nested_child_paths_are_matched(self):
        nested = self.mono / "packages" / "api"
        (nested / ".agent-workflow" / "runs").mkdir(parents=True)
        self.write_parent_run(
            active_child="api", children=[{"name": "api", "path": "packages/api"}]
        )
        result = self.check(nested)
        self.assertEqual(result.returncode, 1)
        self.assertIn("executing this project as child 'api'", result.stderr)

    def test_usage_errors_exit_two(self):
        self.assertEqual(self.check(self.child / "missing").returncode, 2)
        result = subprocess.run(
            ["python3", str(RUNLOCK)], text=True, capture_output=True, check=False
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("usage:", result.stderr)


if __name__ == "__main__":
    unittest.main()
