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
