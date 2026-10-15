import json
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CHANGES = ROOT / ".claude" / "hooks" / "workflow-changes.py"


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True,
        capture_output=True,
        check=True,
    ).stdout


class ChangeAttributionTests(unittest.TestCase):
    """`git status --porcelain` reports repository-root-relative paths.

    A monorepo child is a subdirectory of one Git repository, so without
    translation every child's baseline captures its siblings' uncommitted work
    and records paths the child's own `approved_files` can never match.
    """

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.repo = Path(self.temp.name)
        for child in ("api", "web"):
            (self.repo / child / "src").mkdir(parents=True)
            (self.repo / child / "src" / "app.ts").write_text("base\n")
        git(self.repo, "init", "-q", ".")
        git(self.repo, "config", "user.email", "workflow-tests@example.com")
        git(self.repo, "config", "user.name", "workflow tests")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "init")

        self.child = self.repo / "api"
        self.run_dir = self.child / ".agent-workflow" / "runs" / "child-1"
        self.run_dir.mkdir(parents=True)

    def tearDown(self):
        self.temp.cleanup()

    def changes(self, *args):
        return subprocess.run(
            ["python3", str(CHANGES), *args],
            text=True,
            capture_output=True,
            check=False,
        )

    def snapshot(self):
        result = self.changes("snapshot", str(self.child), str(self.run_dir))
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads((self.run_dir / "baseline.json").read_text())

    def compare(self, approved):
        state = self.run_dir / "state.json"
        state.write_text(json.dumps({"approved_files": approved}))
        result = self.changes(
            "compare", str(self.child), str(self.run_dir), str(state)
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads((self.run_dir / "changed-files.json").read_text())

    def test_baseline_ignores_sibling_projects(self):
        (self.repo / "web" / "src" / "app.ts").write_text("sibling work\n")
        baseline = self.snapshot()
        self.assertEqual(baseline["pre_existing_changes"], {})
        self.assertEqual(baseline["repository_prefix"], "api/")

    def test_child_relative_paths_are_attributed_to_the_approved_plan(self):
        self.snapshot()
        (self.child / "src" / "app.ts").write_text("workflow change\n")
        (self.repo / "web" / "src" / "app.ts").write_text("sibling work\n")

        manifest = self.compare(["src/app.ts"])
        self.assertEqual(
            [item["path"] for item in manifest["workflow_changed"]], ["src/app.ts"]
        )
        self.assertEqual(manifest["unexpected_changes"], [])

    def test_unapproved_child_path_is_still_unexpected(self):
        self.snapshot()
        (self.child / "src" / "surprise.ts").write_text("unplanned\n")

        manifest = self.compare(["src/app.ts"])
        self.assertEqual(
            [item["path"] for item in manifest["unexpected_changes"]],
            ["src/surprise.ts"],
        )

    def test_pre_existing_child_work_is_preserved_across_the_run(self):
        (self.child / "src" / "app.ts").write_text("uncommitted before the run\n")
        baseline = self.snapshot()
        self.assertEqual(list(baseline["pre_existing_changes"]), ["src/app.ts"])

        manifest = self.compare(["src/other.ts"])
        self.assertEqual(manifest["pre_existing_changes_preserved"], ["src/app.ts"])
        self.assertEqual(manifest["unexpected_changes"], [])

    def test_if_absent_keeps_the_first_baseline_of_the_run(self):
        """A repair pass re-enters Execute; the run keeps its original baseline."""
        original = (self.run_dir / "baseline.json")
        self.snapshot()
        first = original.read_bytes()

        # Pass 1 of the run edits an approved file.
        (self.child / "src" / "app.ts").write_text("pass one\n")

        result = self.changes(
            "snapshot", str(self.child), str(self.run_dir), "--if-absent"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(original.read_bytes(), first)

    def test_repair_pass_still_attributes_the_earlier_pass(self):
        """Without one baseline per run, pass-1 files vanish from the changelog."""
        self.snapshot()
        (self.child / "src" / "app.ts").write_text("pass one\n")

        # The repair pass re-enters Execute, then touches a different file.
        self.changes("snapshot", str(self.child), str(self.run_dir), "--if-absent")
        (self.child / "src" / "fix.ts").write_text("pass two\n")

        manifest = self.compare(["src/app.ts", "src/fix.ts"])
        self.assertEqual(
            sorted(item["path"] for item in manifest["workflow_changed"]),
            ["src/app.ts", "src/fix.ts"],
        )
        self.assertEqual(manifest["pre_existing_changes_preserved"], [])
        self.assertEqual(manifest["unexpected_changes"], [])

    def test_snapshot_without_if_absent_still_overwrites(self):
        self.snapshot()
        (self.child / "src" / "app.ts").write_text("later\n")

        self.assertEqual(
            self.changes("snapshot", str(self.child), str(self.run_dir)).returncode, 0
        )
        baseline = json.loads((self.run_dir / "baseline.json").read_text())
        self.assertEqual(list(baseline["pre_existing_changes"]), ["src/app.ts"])

    def test_if_absent_is_rejected_for_compare(self):
        state = self.run_dir / "state.json"
        state.write_text(json.dumps({"approved_files": []}))
        result = self.changes(
            "compare", str(self.child), str(self.run_dir), str(state), "--if-absent"
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("usage:", result.stderr)

    def test_standalone_repository_is_unaffected(self):
        standalone = Path(self.temp.name) / "solo"
        (standalone / "src").mkdir(parents=True)
        (standalone / "src" / "app.ts").write_text("base\n")
        git(standalone, "init", "-q", ".")
        git(standalone, "config", "user.email", "workflow-tests@example.com")
        git(standalone, "config", "user.name", "workflow tests")
        git(standalone, "add", "-A")
        git(standalone, "commit", "-qm", "init")
        run_dir = standalone / ".agent-workflow" / "runs" / "run-1"
        run_dir.mkdir(parents=True)

        result = self.changes("snapshot", str(standalone), str(run_dir))
        self.assertEqual(result.returncode, 0, result.stderr)
        baseline = json.loads((run_dir / "baseline.json").read_text())
        self.assertEqual(baseline["repository_prefix"], "")
        self.assertEqual(baseline["pre_existing_changes"], {})

    def test_repository_without_commits_gets_a_baseline(self):
        """A `/workflow-init new` project often has no commit before its first run."""
        fresh = Path(self.temp.name) / "fresh"
        fresh.mkdir()
        (fresh / "JIRA.md").write_text("backlog\n")
        git(fresh, "init", "-q", ".")
        run_dir = fresh / ".agent-workflow" / "runs" / "run-1"
        run_dir.mkdir(parents=True)

        result = self.changes("snapshot", str(fresh), str(run_dir))
        self.assertEqual(result.returncode, 0, result.stderr)
        baseline = json.loads((run_dir / "baseline.json").read_text())
        self.assertIsNone(baseline["head"])
        self.assertIn("JIRA.md", baseline["pre_existing_changes"])

        (fresh / "app.js").write_text("new\n")
        state = run_dir / "state.json"
        state.write_text(json.dumps({"approved_files": ["app.js"]}))
        result = self.changes("compare", str(fresh), str(run_dir), str(state))
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads((run_dir / "changed-files.json").read_text())
        self.assertEqual(
            [item["path"] for item in manifest["workflow_changed"]], ["app.js"]
        )
        self.assertEqual(manifest["unexpected_changes"], [])
        self.assertIn("JIRA.md", manifest["pre_existing_changes_preserved"])


if __name__ == "__main__":
    unittest.main()
