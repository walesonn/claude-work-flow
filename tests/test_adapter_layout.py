import re
import subprocess
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))

from workflow_test_support import (
    ROOT,
    body,
    claude_granted_servers,
    mcp_phase_servers,
    opencode_granted_servers,
    phase_for_agent,
)


def markdown_names(directory):
    return {path.name for path in directory.glob("*.md")}


PATH_TOKEN = re.compile(r"`([^`\n]+)`")


def referenced_paths(text):
    """Backtick-quoted tokens that look like file paths, ignoring placeholders."""
    found = set()
    for token in PATH_TOKEN.findall(text):
        token = token.strip()
        if " " in token:
            continue
        if "/" not in token and not token.endswith((".md", ".json", ".yml", ".jsonl")):
            continue
        # `<child-path>/...` differs only by a placeholder; normalize it away.
        found.add(re.sub(r"<[^>]+>", "<x>", token))
    return found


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

    def test_no_agent_grants_an_unconfigured_mcp_server(self):
        """`config.yml` is the source of truth for MCP access, in both directions.

        A server granted in an agent but absent from `mcp.<phase>` is a silent
        capability the project never opted into — that is how a whole design-tool
        server reached four Claude agents while the OpenCode adapter, the docs, and
        the tests knew nothing about it. A server listed in config but missing from
        the agent is the opposite bug: a phase told to use a server it cannot reach.
        """
        configured = mcp_phase_servers()
        known = set().union(*configured.values())

        for runtime, extract in (
            (".claude", lambda p: claude_granted_servers(p)),
            (".opencode", lambda p: opencode_granted_servers(p, known)),
        ):
            for path in sorted((ROOT / runtime / "agents").glob("*.md")):
                phase = phase_for_agent(path.name)
                with self.subTest(agent=f"{runtime}/{path.name}"):
                    self.assertIsNotNone(
                        phase, f"{path.name} has no config.yml mcp phase mapping"
                    )
                    allowed = set(configured[phase])
                    granted = extract(path)
                    self.assertEqual(
                        granted,
                        allowed,
                        f"{runtime}/{path.name}: granted {sorted(granted)} but "
                        f"config.yml mcp.{phase} authorizes {sorted(allowed)}",
                    )

    def test_agent_bodies_reference_the_same_paths(self):
        """The two adapters must describe the same workflow, not merely have the
        same filenames. Comparing referenced paths catches a dropped paragraph or a
        stray server without failing on the cosmetic whitespace and table-separator
        drift that already exists between the two prose copies.
        """
        for name in sorted(markdown_names(ROOT / ".claude" / "agents")):
            claude = referenced_paths(body(ROOT / ".claude" / "agents" / name))
            opencode = referenced_paths(body(ROOT / ".opencode" / "agents" / name))
            with self.subTest(agent=name):
                self.assertEqual(
                    claude,
                    opencode,
                    f"{name}: only in .claude {sorted(claude - opencode)}; "
                    f"only in .opencode {sorted(opencode - claude)}",
                )

    def test_run_creating_commands_check_for_an_enclosing_run(self):
        """Both runtimes must gate on workflow-runlock.py, not just one."""
        for runtime in (".claude", ".opencode"):
            for name in (
                "workflow-plan.md",
                "workflow-execute.md",
                "workflow-resume.md",
                # A repair re-enters Execute, so it needs the same enclosing-run
                # gate: a monorepo parent may have claimed this project while the
                # run sat in `repair`.
                "workflow-repair.md",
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
            "workflow-repair.md",
            "workflow-mono-plan.md",
            "workflow-mono-execute.md",
        ):
            text = (ROOT / ".opencode" / "commands" / name).read_text()
            self.assertIn("the `task` tool", text, name)


class BrowserCheckTemplateTests(unittest.TestCase):
    """The replay script template is executed by humans, so it must stay sound."""

    TEMPLATE = ROOT / ".agent-workflow" / "templates" / "browser-check.sh"

    def test_template_is_valid_bash(self):
        result = subprocess.run(
            ["bash", "-n", str(self.TEMPLATE)], capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_template_uses_no_snapshot_refs(self):
        """`@eN` refs belong to one live session and break on a later run.

        This is the single mistake that would make a generated script look right
        and fail for the human who runs it, so the template must never model it.
        """
        body = self.TEMPLATE.read_text()
        commands = [
            line
            for line in body.splitlines()
            if "agent-browser" in line and not line.lstrip().startswith("#")
        ]
        self.assertTrue(commands, "template contains no agent-browser commands")
        for line in commands:
            self.assertNotRegex(line, r"@e\d", line)

    def test_template_fails_fast_and_references_no_literal_secret(self):
        body = self.TEMPLATE.read_text()
        self.assertIn("set -euo pipefail", body)
        # Credentials must arrive as environment variables, never as literals.
        self.assertIn("${WORKFLOW_TEST_PASSWORD:?", body)


if __name__ == "__main__":
    unittest.main()
