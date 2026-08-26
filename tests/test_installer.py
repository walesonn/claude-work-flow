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

    def home_env(self, home, dsh_home=None):
        """Point every user-level config lookup at a throwaway home."""
        env = dict(os.environ)
        env["HOME"] = str(home)
        env["CLAUDE_CONFIG_DIR"] = str(Path(home) / ".claude")
        env["XDG_CONFIG_HOME"] = str(Path(home) / ".config")
        if dsh_home is None:
            # A DSH_HOME inherited from the surrounding session would send the
            # skills outside the throwaway home; drop it and exercise ~/.dsh.
            env.pop("DSH_HOME", None)
        else:
            env["DSH_HOME"] = str(dsh_home)
        return env

    def install_global(self, home, platform=None, *extra, dsh_home=None):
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
            env=self.home_env(home, dsh_home),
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

    def test_dsh_installs_skills_and_phase_agents_without_claude_ui(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            result = self.install(target, "dsh")
            self.assertEqual(result.returncode, 0, result.stderr)

            skills = target / ".dsh/skills"
            self.assertTrue((skills / "workflow-plan.md").is_file())
            self.assertTrue((skills / "workflow-mono-execute.md").is_file())
            self.assertTrue((skills / "workflow-repair.md").is_file())
            # Derived from the source tree so adding a skill does not need a
            # hand-edited count here; README.md is excluded below.
            shipped = {
                path.name
                for path in (ROOT / ".dsh" / "skills").glob("*.md")
                if path.name != "README.md"
            }
            self.assertEqual({p.name for p in skills.glob("*.md")}, shipped)
            # DSH has no named-subagent registry: the skills read the phase agents
            # as files, so those ship even though the Claude Code half does not.
            self.assertTrue((target / ".claude/agents/workflow-plan.md").is_file())
            self.assertTrue((target / ".claude/hooks/workflow-guard.py").is_file())
            self.assertFalse((target / ".claude/commands").exists())
            self.assertFalse((target / ".claude/settings.json").exists())
            self.assertFalse((target / "CLAUDE.md").exists())
            self.assertFalse((target / ".opencode").exists())
            # .dsh/README.md documents the port and is not part of the install.
            self.assertFalse((skills / "README.md").exists())
            self.assertFalse((target / ".dsh/README.md").exists())

            # A repo install stays project-relative for hooks and phase agents.
            plan_skill = (skills / "workflow-plan.md").read_text()
            self.assertIn("python3 .claude/hooks/", plan_skill)
            self.assertIn("`.claude/agents/<agent>.md`", plan_skill)

            agents = (target / "AGENTS.md").read_text()
            self.assertIn("`/workflow-plan <task>`", agents)
            self.assertIn(".dsh/skills/", agents)
            self.assertEqual(agents.count("BEGIN agent-work-flow for DSH"), 1)
            self.assertNotIn("BEGIN agent-work-flow for OpenCode", agents)

            second = self.install(target, "dsh")
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(
                (target / "AGENTS.md").read_text().count("BEGIN agent-work-flow for DSH"),
                1,
            )

    def test_all_installs_every_adapter(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            result = self.install(target, "all")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((target / ".claude/commands/workflow-plan.md").is_file())
            self.assertTrue((target / ".opencode/agents/workflow-plan.md").is_file())
            self.assertTrue((target / ".dsh/skills/workflow-plan.md").is_file())
            agents = (target / "AGENTS.md").read_text()
            self.assertEqual(agents.count("BEGIN agent-work-flow for OpenCode"), 1)
            self.assertEqual(agents.count("BEGIN agent-work-flow for DSH"), 1)

    def test_platform_accepts_a_comma_separated_list(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            result = self.install(target, "claude,dsh")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((target / ".claude/commands/workflow-plan.md").is_file())
            self.assertTrue((target / ".dsh/skills/workflow-plan.md").is_file())
            self.assertTrue((target / "CLAUDE.md").is_file())
            self.assertFalse((target / ".opencode").exists())

    def test_dsh_state_only_writes_state_and_no_skills(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            result = self.install(target, "dsh", "--state-only")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((target / ".agent-workflow/instructions.md").is_file())
            self.assertIn(
                "BEGIN agent-work-flow for DSH", (target / "AGENTS.md").read_text()
            )
            self.assertFalse((target / ".dsh").exists())
            self.assertFalse((target / ".claude").exists())

    def test_global_dsh_installs_skills_under_the_dsh_home(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            result = self.install_global(home, "dsh")
            self.assertEqual(result.returncode, 0, result.stderr)

            # DSH scans <dshHome>/skills, and the home defaults to ~/.dsh.
            skills = home / ".dsh" / "skills"
            self.assertTrue((skills / "workflow-plan.md").is_file())
            self.assertTrue((home / ".claude/agents/workflow-plan.md").is_file())
            self.assertTrue((home / ".claude/hooks/workflow-guard.py").is_file())
            self.assertFalse((home / ".claude/commands").exists())
            # The state half belongs to each repository, never to the home dir.
            self.assertFalse((home / ".agent-workflow").exists())
            self.assertFalse((home / "AGENTS.md").exists())

    def test_global_dsh_honours_dsh_home(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / "home"
            dsh_home = Path(directory) / "elsewhere"
            home.mkdir()
            result = self.install_global(home, "dsh", dsh_home=dsh_home)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((dsh_home / "skills/workflow-plan.md").is_file())
            self.assertFalse((home / ".dsh").exists())

    def test_global_dsh_skills_reference_user_level_hooks_and_agents(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            self.assertEqual(self.install_global(home, "dsh").returncode, 0)

            config = home / ".claude"
            rewritten = 0
            for skill in (home / ".dsh" / "skills").glob("*.md"):
                text = skill.read_text()
                with self.subTest(skill=skill.name):
                    # Both cwd-relative forms resolve against the project being
                    # worked on, where a user-level install has no .claude/.
                    self.assertNotIn("python3 .claude/hooks/", text)
                    self.assertNotIn("`.claude/agents/", text)
                for helper in ("workflow-runlock.py", "workflow-verification.py"):
                    if helper in text:
                        rewritten += 1
                        self.assertIn(f'"{config}/hooks/{helper}"', text)
                        self.assertTrue((config / "hooks" / helper).is_file())
                if "agents/<agent>.md" in text:
                    rewritten += 1
                    self.assertIn(f"{config}/agents/<agent>.md", text)
            self.assertGreater(rewritten, 0)

            # Staging must not rewrite the checkout the installer was run from.
            source = (ROOT / ".dsh/skills/workflow-plan.md").read_text()
            self.assertIn("python3 .claude/hooks/", source)
            self.assertIn("`.claude/agents/<agent>.md`", source)

    def test_global_dsh_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            self.assertEqual(self.install_global(home, "dsh").returncode, 0)
            skill = home / ".dsh" / "skills" / "workflow-plan.md"
            first = skill.read_text()

            second = self.install_global(home, "dsh")
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertIn("skills/workflow-plan.md -> unchanged", second.stdout)
            self.assertEqual(skill.read_text(), first)
            self.assertFalse((skill.parent / "workflow-plan.md.bak").exists())

    def test_dsh_dry_run_does_not_write(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            result = self.install(target, "dsh", "--dry-run")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(list(target.iterdir()), [])
            self.assertIn("skills/workflow-plan.md", result.stdout)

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

            # Redirect to a file rather than capturing a pipe. `opencode debug
            # config` embeds every command body, and once that dump passes
            # 64 KiB the process exits before flushing the tail to a pipe, so
            # capture_output() yields truncated JSON while a file redirect gets
            # all of it. The bug is in opencode's stdout flushing, not in the
            # adapter, and this test is here to prove opencode can resolve our
            # config — so read it the way that measures that.
            dump = target / "opencode-config.json"
            with dump.open("w") as handle:
                config = subprocess.run(
                    ["opencode", "debug", "config"],
                    cwd=target,
                    text=True,
                    stdout=handle,
                    stderr=subprocess.PIPE,
                    check=False,
                    timeout=30,
                )
            self.assertEqual(config.returncode, 0, config.stderr)
            resolved_config = json.loads(dump.read_text())
            self.assertEqual(
                resolved_config["command"]["workflow-repair"]["agent"], "build"
            )
            self.assertEqual(resolved_config["command"]["workflow-plan"]["agent"], "build")
            self.assertIn("playwright", resolved_config["mcp"])


if __name__ == "__main__":
    unittest.main()
