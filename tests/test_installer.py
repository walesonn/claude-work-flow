import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "install.sh"


class InstallerPlatformTests(unittest.TestCase):
    def install(self, target, platform=None, *extra):
        command = [str(INSTALLER), str(target)]
        if platform:
            command.extend(["--platform", platform])
        command.extend(extra)
        return subprocess.run(
            command,
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )

    def home_env(self, home):
        """Point every user-level config lookup at a throwaway home."""
        env = dict(os.environ)
        env["HOME"] = str(home)
        env["CLAUDE_CONFIG_DIR"] = str(Path(home) / ".claude")
        env["XDG_CONFIG_HOME"] = str(Path(home) / ".config")
        return env

    def install_global(self, home, platform=None, *extra):
        command = [str(INSTALLER), "--global"]
        if platform:
            command.extend(["--platform", platform])
        command.extend(extra)
        return subprocess.run(
            command,
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
            env=self.home_env(home),
        )

    def test_default_installs_only_claude_adapter(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            result = self.install(target)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((target / ".claude/agents/workflow-plan.md").is_file())
            self.assertTrue((target / ".claude/settings.json").is_file())
            self.assertTrue((target / "CLAUDE.md").is_file())
            self.assertFalse((target / ".opencode").exists())
            self.assertFalse((target / "AGENTS.md").exists())

            second = self.install(target)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(
                (target / "CLAUDE.md").read_text().count("BEGIN claude-work-flow"),
                1,
            )

    def test_opencode_installs_adapter_and_shared_hooks_without_claude_ui(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            (target / "AGENTS.md").write_text("# Existing project rules\n")
            result = self.install(target, "opencode")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((target / ".opencode/agents/workflow-plan.md").is_file())
            self.assertTrue((target / ".opencode/commands/workflow-plan.md").is_file())
            self.assertTrue((target / ".opencode/plugins/workflow.js").is_file())
            self.assertTrue((target / ".claude/hooks/workflow-guard.py").is_file())
            self.assertFalse((target / ".claude/agents").exists())
            self.assertFalse((target / ".claude/settings.json").exists())
            self.assertFalse((target / "CLAUDE.md").exists())
            agents = (target / "AGENTS.md").read_text()
            self.assertIn("# Existing project rules", agents)
            self.assertIn("`/workflow-init existing`", agents)
            self.assertEqual(agents.count("BEGIN agent-work-flow for OpenCode"), 1)
            plan_agent = (target / ".opencode/agents/workflow-plan.md").read_text()
            mono_plan_agent = (
                target / ".opencode/agents/workflow-mono-plan.md"
            ).read_text()
            self.assertIn('"atlassian_getJiraIssue": allow', plan_agent)
            self.assertIn('"atlassian_getConfluencePage": allow', mono_plan_agent)
            self.assertNotIn('"atlassian_createJiraIssue": allow', plan_agent)
            config = (target / ".agent-workflow/config.yml").read_text()
            self.assertRegex(config, r"\n  plan: \[[^\]]*\batlassian\b")
            self.assertRegex(config, r"\n  mono_plan: \[[^\]]*\batlassian\b")

            second = self.install(target, "opencode")
            self.assertEqual(second.returncode, 0, second.stderr)
            agents = (target / "AGENTS.md").read_text()
            self.assertEqual(agents.count("BEGIN agent-work-flow for OpenCode"), 1)

    def test_both_installs_both_adapters(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            result = self.install(target, "both")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((target / ".claude/agents/workflow-plan.md").is_file())
            self.assertTrue((target / ".opencode/agents/workflow-plan.md").is_file())
            self.assertTrue((target / "CLAUDE.md").is_file())
            self.assertTrue((target / "AGENTS.md").is_file())

    def test_dry_run_does_not_write(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            result = self.install(target, "both", "--dry-run")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(list(target.iterdir()), [])

    def test_invalid_platform_fails_before_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            result = self.install(target, "unknown")
            self.assertEqual(result.returncode, 2)
            self.assertIn("--platform must be one of", result.stderr)
            self.assertEqual(list(target.iterdir()), [])

    def test_global_installs_the_adapter_and_no_project_files(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            result = self.install_global(home)
            self.assertEqual(result.returncode, 0, result.stderr)

            config = home / ".claude"
            self.assertTrue((config / "agents/workflow-plan.md").is_file())
            self.assertTrue((config / "commands/workflow-plan.md").is_file())
            self.assertTrue((config / "hooks/workflow-guard.py").is_file())
            self.assertTrue((config / "settings.json").is_file())
            # The state half belongs to each repository, never to the home dir.
            self.assertFalse((config / ".agent-workflow").exists())
            self.assertFalse((home / ".agent-workflow").exists())
            self.assertFalse((home / "CLAUDE.md").exists())
            self.assertFalse((home / ".gitignore").exists())

    def test_global_settings_carry_absolute_hooks_and_no_deny_list(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            self.assertEqual(self.install_global(home).returncode, 0)

            hooks = home / ".claude" / "hooks"
            settings = json.loads((home / ".claude" / "settings.json").read_text())
            # permissions.deny cannot be scoped to workflow projects, so a
            # user-level install must not carry one.
            self.assertNotIn("permissions", settings)

            commands = [
                hook["command"]
                for group in settings["hooks"].values()
                for entry in group
                for hook in entry["hooks"]
            ]
            self.assertTrue(commands)
            for command in commands:
                with self.subTest(command=command):
                    self.assertNotIn("${CLAUDE_PROJECT_DIR}", command)
                    self.assertIn(str(hooks), command)

    def test_global_command_files_call_helpers_by_absolute_path(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            self.assertEqual(self.install_global(home).returncode, 0)

            hooks = home / ".claude" / "hooks"
            rewritten = 0
            for command_file in (home / ".claude" / "commands").glob("*.md"):
                text = command_file.read_text()
                with self.subTest(command=command_file.name):
                    # A cwd-relative helper path resolves against the project
                    # being worked on, where a global install has no hooks.
                    self.assertNotIn("python3 .claude/hooks/", text)
                for helper in ("workflow-verification.py", "workflow-changes.py"):
                    if helper in text:
                        rewritten += 1
                        self.assertIn(f'"{hooks}/{helper}"', text)
                        self.assertTrue((hooks / helper).is_file())
            self.assertGreater(rewritten, 0)

    def test_global_is_idempotent_and_rejects_a_target(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / "home"
            repo = Path(directory) / "repo"
            home.mkdir()
            repo.mkdir()
            self.assertEqual(self.install_global(home).returncode, 0)
            settings = (home / ".claude" / "settings.json").read_text()

            second = self.install_global(home)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual((home / ".claude" / "settings.json").read_text(), settings)

            rejected = subprocess.run(
                [str(INSTALLER), str(repo), "--global"],
                cwd=ROOT,
                text=True,
                capture_output=True,
                check=False,
                env=self.home_env(home),
            )
            self.assertEqual(rejected.returncode, 2)
            self.assertIn("takes no target directory", rejected.stderr)
            self.assertEqual(list(repo.iterdir()), [])

    def test_global_and_state_only_are_mutually_exclusive(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [str(INSTALLER), "--global", "--state-only"],
                cwd=ROOT,
                text=True,
                capture_output=True,
                check=False,
                env=self.home_env(Path(directory)),
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("opposite halves", result.stderr)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_state_only_installs_state_without_any_adapter(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            result = self.install(target, None, "--state-only")
            self.assertEqual(result.returncode, 0, result.stderr)

            self.assertTrue((target / ".agent-workflow/config.yml").is_file())
            self.assertTrue((target / ".agent-workflow/instructions.md").is_file())
            self.assertTrue((target / "CLAUDE.md").is_file())
            self.assertIn(
                ".agent-workflow/current-run", (target / ".gitignore").read_text()
            )
            self.assertFalse((target / ".claude").exists())
            self.assertFalse((target / ".opencode").exists())

            second = self.install(target, None, "--state-only")
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(
                (target / "CLAUDE.md").read_text().count("BEGIN claude-work-flow"), 1
            )

    def test_state_only_dry_run_does_not_write(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            result = self.install(target, "both", "--state-only", "--dry-run")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(list(target.iterdir()), [])

    def test_global_dry_run_does_not_write(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            result = self.install_global(home, "both", "--dry-run")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(list(home.iterdir()), [])

    def test_platform_requires_a_value(self):
        result = subprocess.run(
            [str(INSTALLER), "--platform"],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--platform requires a value", result.stderr)

    @unittest.skipUnless(shutil.which("opencode"), "opencode is not installed")
    def test_installed_adapter_is_discovered_by_opencode_globally(self):
        """A user-level install must satisfy OpenCode's own discovery."""
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / "home"
            project = Path(directory) / "project"
            home.mkdir()
            project.mkdir()
            subprocess.run(
                ["git", "init", "--quiet"], cwd=project, check=True, capture_output=True
            )
            result = self.install_global(home, "opencode")
            self.assertEqual(result.returncode, 0, result.stderr)

            agent = subprocess.run(
                ["opencode", "debug", "agent", "workflow-execute"],
                cwd=project,
                text=True,
                capture_output=True,
                check=False,
                timeout=30,
                env=self.home_env(home),
            )
            self.assertEqual(agent.returncode, 0, agent.stderr)
            self.assertEqual(json.loads(agent.stdout)["mode"], "subagent")

    @unittest.skipUnless(shutil.which("opencode"), "opencode is not installed")
    def test_installed_adapter_is_discovered_by_opencode(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            subprocess.run(
                ["git", "init", "--quiet"], cwd=target, check=True, capture_output=True
            )
            result = self.install(target, "opencode")
            self.assertEqual(result.returncode, 0, result.stderr)

            agent = subprocess.run(
                ["opencode", "debug", "agent", "workflow-execute"],
                cwd=target,
                text=True,
                capture_output=True,
                check=False,
                timeout=30,
            )
            self.assertEqual(agent.returncode, 0, agent.stderr)
            resolved = json.loads(agent.stdout)
            self.assertEqual(resolved["mode"], "subagent")
            self.assertTrue(resolved["tools"]["apply_patch"])
            self.assertFalse(resolved["tools"]["task"])

            config = subprocess.run(
                ["opencode", "debug", "config"],
                cwd=target,
                text=True,
                capture_output=True,
                check=False,
                timeout=30,
            )
            self.assertEqual(config.returncode, 0, config.stderr)
            resolved_config = json.loads(config.stdout)
            self.assertEqual(resolved_config["command"]["workflow-plan"]["agent"], "build")
            self.assertIn("playwright", resolved_config["mcp"])


if __name__ == "__main__":
    unittest.main()
