import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def markdown_names(directory):
    return {path.name for path in directory.glob("*.md")}


class OpenCodeAdapterLayoutTests(unittest.TestCase):
    def test_command_sets_stay_in_sync(self):
        claude = ROOT / ".claude" / "commands"
        opencode = ROOT / ".opencode" / "commands"
        self.assertEqual(markdown_names(claude), markdown_names(opencode))

        for path in opencode.glob("*.md"):
            text = path.read_text()
            self.assertIn("agent: build", text, path.name)
            self.assertIn("subtask: false", text, path.name)
            self.assertNotIn("disable-model-invocation", text, path.name)

    def test_agent_sets_and_frontmatter_stay_in_sync(self):
        claude = ROOT / ".claude" / "agents"
        opencode = ROOT / ".opencode" / "agents"
        self.assertEqual(markdown_names(claude), markdown_names(opencode))

        claude_only_fields = (
            "permissionMode:",
            "maxTurns:",
            "disallowedTools:",
            "mcpServers:",
            "model: haiku",
            "model: sonnet",
        )
        for path in opencode.glob("*.md"):
            text = path.read_text()
            self.assertIn("mode: subagent", text, path.name)
            self.assertIn("permission:", text, path.name)
            self.assertIn("task: deny", text, path.name)
            for field in claude_only_fields:
                self.assertNotIn(field, text, path.name)

    def test_run_creating_commands_check_for_an_enclosing_run(self):
        """Both runtimes must gate on workflow-runlock.py, not just one."""
        for runtime in (".claude", ".opencode"):
            for name in (
                "workflow-plan.md",
                "workflow-execute.md",
                "workflow-resume.md",
            ):
                path = ROOT / runtime / "commands" / name
                with self.subTest(command=str(path.relative_to(ROOT))):
                    self.assertIn("workflow-runlock.py check", path.read_text())

    def test_helper_scripts_referenced_by_commands_exist(self):
        hooks = ROOT / ".claude" / "hooks"
        referenced = set()
        for runtime in (".claude", ".opencode"):
            for path in (ROOT / runtime / "commands").glob("*.md"):
                for fragment in path.read_text().split("python3 .claude/hooks/")[1:]:
                    referenced.add(fragment.split()[0])
        self.assertTrue(referenced)
        for script in sorted(referenced):
            with self.subTest(script=script):
                self.assertTrue((hooks / script).is_file(), script)

    def test_orchestrating_commands_name_the_opencode_task_tool(self):
        for name in (
            "workflow-plan.md",
            "workflow-execute.md",
            "workflow-mono-plan.md",
            "workflow-mono-execute.md",
        ):
            text = (ROOT / ".opencode" / "commands" / name).read_text()
            self.assertIn("the `task` tool", text, name)


if __name__ == "__main__":
    unittest.main()
