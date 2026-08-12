import json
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
            self.assertIn("  plan: [atlassian]", config)
            self.assertIn("  mono_plan: [atlassian]", config)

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
