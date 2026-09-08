import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / ".claude" / "hooks" / "workflow-guard.py"
AUDIT = ROOT / ".claude" / "hooks" / "workflow-audit.py"


class WorkflowGuardIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name)
        (self.project / ".agent-workflow" / "runs" / "run-1").mkdir(parents=True)
        (self.project / ".agent-workflow" / "current-run").write_text("run-1\n")
        (self.project / ".agent-workflow" / "config.yml").write_text(
            "protected_paths:\n  - .env\n"
        )

    def tearDown(self):
        self.temp.cleanup()

    def write_state(self, **overrides):
        state = {
            "run_id": "run-1",
            "phase": "plan",
            "status": "running",
            "repository_root": ".",
            "approved_files": [],
        }
        state.update(overrides)
        (self.project / ".agent-workflow" / "runs" / "run-1" / "state.json").write_text(
            json.dumps(state)
        )

    def call(self, tool_name, tool_input):
        env = dict(os.environ)
        env["CLAUDE_PROJECT_DIR"] = str(self.project)
        return subprocess.run(
            ["python3", str(GUARD)],
            input=json.dumps({"tool_name": tool_name, "tool_input": tool_input}),
            text=True,
            capture_output=True,
            cwd=self.project,
            env=env,
            check=False,
        )

    def call_audit(self, event):
        env = dict(os.environ)
        env["CLAUDE_PROJECT_DIR"] = str(self.project)
        return subprocess.run(
            ["python3", str(AUDIT)],
            input=json.dumps(event),
            text=True,
            capture_output=True,
            cwd=self.project,
            env=env,
            check=False,
        )

    def assert_denied(self, result, phrase):
        self.assertEqual(result.returncode, 0)
        payload = json.loads(result.stdout)
        hook = payload["hookSpecificOutput"]
        self.assertEqual(hook["permissionDecision"], "deny")
        self.assertIn(phrase, hook["permissionDecisionReason"])

    def test_plan_blocks_source_write_but_allows_run_artifact(self):
        self.write_state(phase="plan")
        denied = self.call("Write", {"file_path": "src/app.js"})
        self.assert_denied(denied, "read-only")

        allowed = self.call(
            "Write", {"file_path": ".agent-workflow/runs/run-1/plan.md"}
        )
        self.assertEqual(allowed.returncode, 0)
        self.assertEqual(allowed.stdout, "")

    def test_execute_allows_only_approved_files(self):
        self.write_state(phase="execute", approved_files=["src/approved.js"])
        allowed = self.call("Edit", {"file_path": "src/approved.js"})
        self.assertEqual(allowed.stdout, "")

        denied = self.call("Write", {"file_path": "src/surprise.js"})
        self.assert_denied(denied, "outside the human-approved plan")

    def test_changelog_allows_only_declared_changelog(self):
        self.write_state(
            phase="changelog",
            changelog_file=".agent-workflow/changelog/run-1.md",
        )
        allowed = self.call(
            "Write", {"file_path": ".agent-workflow/changelog/run-1.md"}
        )
        self.assertEqual(allowed.stdout, "")

        denied = self.call("Write", {"file_path": "CHANGELOG.md"})
        self.assert_denied(denied, "may write only")

    def test_repair_plans_as_an_artifact_but_never_patches_source(self):
        """`/workflow-repair` needs no guard loosening: it only writes artifacts.

        A repair is planned inside the failed run, so the flow must be able to
        write `repair-plan-<n>.md` and archive the failed pass under
        `attempts/<n>/`. It must still be unable to touch source: the fix waits
        for a new approval, which is the whole point of the repair phase.
        """
        self.write_state(
            phase="repair",
            repair_attempt=0,
            active_plan="plan.md",
            approved_files=["src/approved.js"],
        )

        for artifact in (
            ".agent-workflow/runs/run-1/repair-plan-1.md",
            ".agent-workflow/runs/run-1/attempts/1/retest.json",
            ".agent-workflow/runs/run-1/state.json",
        ):
            allowed = self.call("Write", {"file_path": artifact})
            self.assertEqual(allowed.stdout, "", artifact)

        # Approved during the previous pass is not approval to patch now.
        denied = self.call("Edit", {"file_path": "src/approved.js"})
        self.assert_denied(denied, "Re-plan and obtain new approval")

    def test_destructive_commands_and_protected_paths_are_always_blocked(self):
        self.write_state(phase="execute", approved_files=[".env"])
        protected = self.call("Write", {"file_path": ".env"})
        self.assert_denied(protected, "protected_paths")

        destructive = self.call("Bash", {"command": "git push origin main"})
        self.assert_denied(destructive, "destructive")

    def test_agent_browser_runs_only_in_the_retest_phase(self):
        """Browser access is scoped by the guard now that it is a CLI, not MCP.

        Browser access was reachable only by the retest agent while it came from an
        MCP server that agent alone was granted. A shell command has no such
        per-agent gate, so every phase holding Bash could otherwise drive a browser
        against the running app.
        """
        self.write_state(phase="execute", approved_files=["src/app.js"])
        self.assert_denied(
            self.call("Bash", {"command": "agent-browser open http://localhost:3000"}),
            "retest",
        )

        # The lowercase DSH/OpenCode spelling reaches the same rule.
        self.assert_denied(
            self.call("bash", {"command": "agent-browser snapshot -i"}), "retest"
        )

        # Chained and sub-shelled forms are the same command.
        for command in (
            "cd app && agent-browser open http://localhost:3000",
            "(agent-browser close --all)",
        ):
            with self.subTest(command=command):
                self.assert_denied(self.call("Bash", {"command": command}), "retest")

        self.write_state(phase="retest")
        allowed = self.call("Bash", {"command": "agent-browser open http://localhost:3000"})
        self.assertEqual(allowed.stdout, "")

    def test_agent_browser_rule_does_not_match_lookalike_words(self):
        """The rule is word-bounded, so paths and filenames are not commands."""
        self.write_state(phase="execute", approved_files=["src/app.js"])
        for command in (
            "cat ./agent-browser.json",
            "ls .agent-workflow/runs",
            "grep -r agent-browser-notes docs/",
        ):
            with self.subTest(command=command):
                result = self.call("Bash", {"command": command})
                self.assertEqual(result.stdout, "", command)

    def test_agent_browser_is_allowed_between_runs(self):
        """No active run means no phase to violate; ordinary sessions stay free."""
        (self.project / ".agent-workflow" / "current-run").write_text("")
        result = self.call("Bash", {"command": "agent-browser open http://localhost:3000"})
        self.assertEqual(result.stdout, "")

    def test_protected_paths_are_not_readable(self):
        self.write_state(phase="execute", approved_files=["src/app.js"])
        for path in (".env", "sub/.env", ".env.production", "secrets/token.json"):
            with self.subTest(path=path):
                self.assert_denied(
                    self.call("Read", {"file_path": path}), "protected_paths"
                )

        allowed = self.call("Read", {"file_path": "src/app.js"})
        self.assertEqual(allowed.returncode, 0)
        self.assertEqual(allowed.stdout, "")

    def test_dsh_lowercase_tool_names_are_enforced(self):
        """DSH sends lowercase tool names; Claude Code sends capitalized ones.

        Both harnesses deliver the same PreToolUse payload shape, so a name the
        guard does not recognize silently allows the call. That is exactly how
        this guard was inert under DSH, so pin both spellings.
        """
        self.write_state(phase="execute", approved_files=["src/app.js"])

        for tool, args in (
            ("read", {"file_path": ".env"}),
            ("read_image", {"file_path": ".env"}),
            ("write", {"file_path": ".env"}),
            ("edit", {"file_path": ".env"}),
            # A search rooted inside a protected tree. Note the builtin pattern
            # is "secrets/**", which fnmatch does NOT match against the bare
            # directory "secrets" — only against paths under it. Listing the
            # directory itself is therefore allowed; reading anything in it is not.
            ("glob", {"path": "secrets/nested"}),
            ("grep", {"path": "secrets/nested"}),
        ):
            with self.subTest(tool=tool):
                self.assert_denied(self.call(tool, args), "protected_paths")

        # Bash hands the guard one opaque string; the ordinary read must still fail.
        for command in ("cat .env", "base64 .env", "cp .env /tmp/x"):
            with self.subTest(command=command):
                self.assert_denied(self.call("bash", {"command": command}), "protected path")

        self.assert_denied(self.call("bash", {"command": "git push origin main"}), "destructive")

        # Lowercase names must not over-block ordinary work.
        allowed = self.call("read", {"file_path": "src/app.js"})
        self.assertEqual(allowed.returncode, 0)
        self.assertEqual(allowed.stdout, "")

    def test_uninitialized_project_is_left_alone(self):
        """A user-level install sees every repository, not only workflow ones."""
        with tempfile.TemporaryDirectory() as plain:
            env = dict(os.environ)
            env["CLAUDE_PROJECT_DIR"] = plain

            def call(tool_name, tool_input):
                return subprocess.run(
                    ["python3", str(GUARD)],
                    input=json.dumps(
                        {"tool_name": tool_name, "tool_input": tool_input}
                    ),
                    text=True,
                    capture_output=True,
                    cwd=plain,
                    env=env,
                    check=False,
                )

            for tool_name, tool_input in (
                ("Bash", {"command": "git commit -m 'unrelated repository'"}),
                ("Write", {"file_path": "src/app.js"}),
                ("Write", {"file_path": ".env"}),
                ("Read", {"file_path": ".env"}),
            ):
                with self.subTest(tool=tool_name, input=tool_input):
                    result = call(tool_name, tool_input)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout, "")

    def test_initialized_project_between_runs_keeps_the_always_on_rules(self):
        """`.agent-workflow/` present but no run: DISABLED must not swallow this."""
        (self.project / ".agent-workflow" / "current-run").write_text("")
        self.assert_denied(
            self.call("Bash", {"command": "git push origin main"}), "destructive"
        )
        self.assert_denied(self.call("Write", {"file_path": ".env"}), "protected_paths")
        allowed = self.call("Write", {"file_path": "src/app.js"})
        self.assertEqual(allowed.stdout, "")

    def test_guard_resolves_state_when_installed_outside_the_project(self):
        """The global install case: hook code and project state live apart."""
        self.write_state(phase="execute", approved_files=["src/approved.js"])
        with tempfile.TemporaryDirectory() as hooks_home:
            hooks = Path(hooks_home) / "hooks"
            hooks.mkdir()
            for name in ("workflow-guard.py", "workflow_scope.py"):
                (hooks / name).write_bytes((GUARD.parent / name).read_bytes())

            env = dict(os.environ)
            env["CLAUDE_PROJECT_DIR"] = str(self.project)
            # Deliberately not cwd=self.project: only CLAUDE_PROJECT_DIR should
            # decide which project's state governs the call.
            def call(tool_input):
                return subprocess.run(
                    ["python3", str(hooks / "workflow-guard.py")],
                    input=json.dumps(
                        {"tool_name": "Write", "tool_input": tool_input}
                    ),
                    text=True,
                    capture_output=True,
                    cwd=hooks_home,
                    env=env,
                    check=False,
                )

            allowed = call({"file_path": "src/approved.js"})
            self.assertEqual(allowed.returncode, 0, allowed.stderr)
            self.assertEqual(allowed.stdout, "")
            self.assert_denied(
                call({"file_path": "src/surprise.js"}),
                "outside the human-approved plan",
            )

    def test_monorepo_guard_uses_the_active_child_scope(self):
        child_run = self.project / "api" / ".agent-workflow" / "runs" / "child-1"
        child_run.mkdir(parents=True)
        child_state = {
            "run_id": "child-1",
            "phase": "execute",
            "status": "running",
            "repository_root": "api",
            "approved_files": ["src/api.py"],
        }
        (child_run / "state.json").write_text(json.dumps(child_state))
        self.write_state(
            mono=True,
            active_child="api",
            children=[
                {
                    "name": "api",
                    "state_file": "api/.agent-workflow/runs/child-1/state.json",
                }
            ],
        )

        approved = self.call(
            "Write", {"file_path": str(self.project / "api" / "src" / "api.py")}
        )
        self.assertEqual(approved.stdout, "")
        denied = self.call(
            "Write", {"file_path": str(self.project / "api" / "src" / "extra.py")}
        )
        self.assert_denied(denied, "outside the human-approved plan")

    def test_opencode_event_is_recorded_in_the_active_run_audit(self):
        self.write_state(phase="execute", approved_files=["src/app.js"])
        event = {
            "runtime": "opencode",
            "tool_name": "edit",
            "tool_input": {"filePath": "src/app.js"},
        }
        result = self.call_audit(event)
        self.assertEqual(result.returncode, 0, result.stderr)
        records = (
            self.project
            / ".agent-workflow"
            / "runs"
            / "run-1"
            / "tool-events.jsonl"
        ).read_text().splitlines()
        self.assertEqual(len(records), 1)
        self.assertEqual(json.loads(records[0])["event"], event)


if __name__ == "__main__":
    unittest.main()
