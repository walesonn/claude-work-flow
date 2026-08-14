"""Shared helpers for the workflow adapter tests.

Parsing here is deliberately hand-rolled rather than PyYAML-based, matching
`.claude/hooks/workflow_scope.py`: the workflow must not acquire a third-party
dependency just to read its own config.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Phase key in config.yml's `mcp:` map -> agent file implementing that phase.
PHASE_AGENTS = {
    "recap": "workflow-recap.md",
    "plan": "workflow-plan.md",
    "mono_plan": "workflow-mono-plan.md",
    "execute": "workflow-execute.md",
    "retest": "workflow-retest.md",
    "review": "workflow-review.md",
    "changelog": "workflow-changelog.md",
}

# Agents with no `mcp.<phase>` key of their own. The monorepo parent recap and
# changelog reuse the single-repo policy for their phase, which is empty.
UNMAPPED_AGENTS = {
    "workflow-mono-recap.md": "recap",
    "workflow-mono-changelog.md": "changelog",
}

# `retest` provisions Playwright in its own agent definition rather than through
# `mcp.retest`, because driving a browser against the running app IS that phase's
# job. This is the single documented exemption; see instructions.md §MCP Servers.
BUILTIN_SERVERS = {"workflow-retest.md": {"playwright"}}


def mcp_phase_servers():
    """Return {phase: set(server names)} from .agent-workflow/config.yml."""
    text = (ROOT / ".agent-workflow" / "config.yml").read_text()
    body = re.search(r"^mcp:\n((?:[ \t]+.*\n|\n)*)", text, re.MULTILINE)
    assert body, "config.yml has no `mcp:` block"
    servers = {}
    for line in body.group(1).splitlines():
        entry = re.match(r"^\s+([A-Za-z_][A-Za-z0-9_]*):\s*\[(.*)\]\s*(?:#.*)?$", line)
        if entry:
            names = [n.strip() for n in entry.group(2).split(",") if n.strip()]
            servers[entry.group(1)] = set(names)
    return servers


def frontmatter(path):
    """Return the YAML frontmatter block of a markdown agent file."""
    text = path.read_text()
    assert text.startswith("---\n"), path
    return text.split("---", 2)[1]


def body(path):
    """Return everything after the frontmatter."""
    return path.read_text().split("---", 2)[2]


def claude_granted_servers(path):
    """MCP server names a Claude Code agent grants in `tools:` (not disallowed)."""
    fm = frontmatter(path)
    allow = fm.split("disallowedTools:", 1)[0]
    # `mcp__server__tool` and the server-wide `mcp__server` form.
    return {m.group(1) for m in re.finditer(r"mcp__([A-Za-z0-9-]+)", allow)}


def opencode_granted_servers(path, known_servers):
    """MCP server names an OpenCode agent allows.

    OpenCode keys are `"<server>_<tool>": allow`, and may use a server-wide
    wildcard (`"playwright_*": allow`).
    """
    fm = frontmatter(path)
    granted = set()
    for key in re.finditer(r'^\s+"([A-Za-z0-9_*-]+)":\s*allow\s*$', fm, re.MULTILINE):
        name = key.group(1)
        for server in known_servers:
            if name == server or name.startswith(f"{server}_"):
                granted.add(server)
    return granted


def phase_for_agent(filename):
    """Config phase key governing an agent file, or None if it has no MCP policy."""
    for phase, agent in PHASE_AGENTS.items():
        if agent == filename:
            return phase
    return UNMAPPED_AGENTS.get(filename)
