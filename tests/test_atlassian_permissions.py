import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))

from workflow_test_support import ROOT, mcp_phase_servers

READ_TOOLS = (
    "atlassianUserInfo",
    "getAccessibleAtlassianResources",
    "getJiraIssue",
    "getJiraIssueRemoteIssueLinks",
    "getJiraIssueTypeMetaWithFields",
    "getJiraProjectIssueTypesMetadata",
    "getIssueLinkTypes",
    "getTransitionsForJiraIssue",
    "getVisibleJiraProjects",
    "lookupJiraAccountId",
    "searchJiraIssuesUsingJql",
    "getConfluencePage",
    "getConfluencePageDescendants",
    "getConfluencePageFooterComments",
    "getConfluencePageInlineComments",
    "getConfluenceCommentChildren",
    "getConfluenceSpaces",
    "getPagesInConfluenceSpace",
    "searchConfluenceUsingCql",
    # The Atlassian MCP server has shipped the generic search/fetch pair under two
    # spellings. Granting both keeps planning working regardless of server version;
    # granting only the long form left the generic tools silently ungranted.
    "search",
    "fetch",
    "searchAtlassian",
    "fetchAtlassian",
)

WRITE_TOOLS = (
    "addCommentToJiraIssue",
    "addWorklogToJiraIssue",
    "createJiraIssue",
    "editJiraIssue",
    "transitionJiraIssue",
    "createConfluencePage",
    "updateConfluencePage",
    "createConfluenceFooterComment",
    "createConfluenceInlineComment",
    "updateJsmOpsAlert",
    "addTeamworkGraphContext",
    "createCompassComponent",
    "createCompassComponentRelationship",
    "createCompassCustomFieldDefinition",
)


class AtlassianPlanningPermissionTests(unittest.TestCase):
    def test_opencode_planners_allow_reads_and_deny_everything_else(self):
        for name, config_key in (
            ("workflow-plan.md", "mcp.plan"),
            ("workflow-mono-plan.md", "mcp.mono_plan"),
        ):
            text = (ROOT / ".opencode" / "agents" / name).read_text()
            self.assertLess(text.index('  "*": deny'), text.index('atlassian_'))
            self.assertIn(f"`{config_key}`", text)
            for tool in READ_TOOLS:
                self.assertIn(f'  "atlassian_{tool}": allow', text, (name, tool))
            for tool in WRITE_TOOLS:
                self.assertNotIn(f'"atlassian_{tool}": allow', text, (name, tool))
            self.assertNotIn('"atlassian_*": allow', text)

    def test_claude_planners_expose_only_named_read_tools(self):
        for name, config_key in (
            ("workflow-plan.md", "mcp.plan"),
            ("workflow-mono-plan.md", "mcp.mono_plan"),
        ):
            text = (ROOT / ".claude" / "agents" / name).read_text()
            frontmatter = text.split("---", 2)[1]
            tools, disallowed = frontmatter.split("disallowedTools:", 1)
            self.assertIn(f"`{config_key}`", text)
            self.assertNotIn("mcp__*", disallowed)
            for tool in READ_TOOLS:
                self.assertIn(f"mcp__atlassian__{tool}", tools, (name, tool))
                self.assertNotIn(f"mcp__atlassian__{tool}", disallowed, (name, tool))
            for tool in WRITE_TOOLS:
                self.assertNotIn(f"mcp__atlassian__{tool}", tools, (name, tool))
                self.assertIn(f"mcp__atlassian__{tool}", disallowed, (name, tool))

    def test_both_planning_phases_opt_in_to_atlassian(self):
        servers = mcp_phase_servers()
        self.assertIn("atlassian", servers["plan"])
        self.assertIn("atlassian", servers["mono_plan"])


if __name__ == "__main__":
    unittest.main()
