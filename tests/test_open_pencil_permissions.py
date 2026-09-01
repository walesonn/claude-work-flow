"""Both runtimes must expose only the inspection half of the open-pencil server.

`test_adapter_layout.py` checks that a *server* granted to an agent is one
`config.yml` opted into. That is server granularity; this file is tool
granularity, the level the permission gate actually operates at. A design-canvas
server is exactly where the difference bites: `get_node` reads someone's canvas,
`update_node` rewrites it, and only the second one is a mutation the workflow
must never make on the far side of an MCP server.
"""

import re
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))

from workflow_test_support import ROOT, frontmatter, mcp_phase_servers

SERVER = "open-pencil"

# Inspection only: nothing here changes a document, the canvas session, or disk.
READ_TOOLS = (
    "analyze_clusters", "analyze_colors", "analyze_overlaps", "analyze_spacing",
    "analyze_typography", "calc", "describe", "design_to_component_map", "design_to_tokens",
    "diff_jsx", "diff_show", "find_nodes", "find_variables", "get_codegen_prompt",
    "get_collection", "get_components", "get_current_page", "get_font_status", "get_jsx",
    "get_node", "get_page_tree", "get_selection", "get_variable", "list_available_fonts",
    "list_collections", "list_documents", "list_fonts", "list_libraries", "list_pages",
    "list_variables", "node_ancestors", "node_bindings", "node_bounds", "node_children",
    "node_tree", "open_file", "page_bounds", "path_get", "query_nodes", "render",
    "search_icons", "viewport_get",
)

# Document mutations, plus the `export_*` writes that would land files outside the
# guard and the selection/page/viewport tools that move a canvas a human is using.
WRITE_TOOLS = (
    "arrange", "batch_update", "bind_variable", "boolean_exclude", "boolean_intersect",
    "boolean_subtract", "boolean_union", "clone_node", "combine_as_variants",
    "create_collection", "create_component", "create_instance", "create_page", "create_shape",
    "create_slice", "create_variable", "create_vector", "delete_collection", "delete_node",
    "delete_variable", "diff_create", "export_image", "export_pdf", "export_svg",
    "fetch_icons", "flatten_nodes", "group_nodes", "import_svg", "insert_icon",
    "insert_library_component", "new_document", "node_move", "node_replace_with",
    "node_resize", "node_to_component", "path_flip", "path_move", "path_scale", "path_set",
    "rename_node", "reparent_node", "save_file", "select_nodes", "set_blend",
    "set_constraints", "set_effects", "set_fill", "set_font", "set_font_range",
    "set_image_fill", "set_layout", "set_layout_child", "set_locked", "set_minmax",
    "set_opacity", "set_radius", "set_rotation", "set_stroke", "set_stroke_align", "set_text",
    "set_text_properties", "set_text_resize", "set_variable", "set_visible", "stock_photo",
    "switch_page", "unbind_variable", "ungroup_node", "update_node", "viewport_set",
    "viewport_zoom_to_fit",
)

# The phases this checkout opts into the server, and the agent implementing each.
PHASE_AGENTS = {
    "plan": "workflow-plan.md",
    "mono_plan": "workflow-mono-plan.md",
    "execute": "workflow-execute.md",
    "retest": "workflow-retest.md",
}


def claude_tool_names(text):
    """Exact `mcp__open-pencil__<tool>` names in a frontmatter section."""
    return set(re.findall(rf"mcp__{re.escape(SERVER)}__([A-Za-z0-9_]+)", text))


class OpenPencilPermissionTests(unittest.TestCase):
    def test_claude_agents_expose_only_named_read_tools(self):
        for agent in PHASE_AGENTS.values():
            fm = frontmatter(ROOT / ".claude" / "agents" / agent)
            allow, _, deny = fm.partition("disallowedTools:")
            self.assertTrue(deny, agent)
            with self.subTest(agent=agent):
                self.assertEqual(claude_tool_names(allow), set(READ_TOOLS))
                self.assertEqual(claude_tool_names(deny), set(WRITE_TOOLS))
                self.assertNotIn(f"mcp__{SERVER}\n", fm)
                self.assertNotIn(f"mcp__{SERVER},", fm)

    def test_opencode_agents_deny_by_default_and_allow_only_reads(self):
        for agent in PHASE_AGENTS.values():
            fm = frontmatter(ROOT / ".opencode" / "agents" / agent)
            allowed = set(
                re.findall(rf'"{re.escape(SERVER)}_([A-Za-z0-9_]+)":\s*allow', fm)
            )
            with self.subTest(agent=agent):
                self.assertLess(fm.index('"*": deny'), fm.index(f'"{SERVER}_'))
                self.assertEqual(allowed, set(READ_TOOLS))
                self.assertNotIn(f'"{SERVER}_*": allow', fm)
                for tool in WRITE_TOOLS:
                    self.assertNotIn(f'"{SERVER}_{tool}": allow', fm, tool)

    def test_read_and_write_sets_are_disjoint(self):
        self.assertEqual(set(READ_TOOLS) & set(WRITE_TOOLS), set())

    def test_every_granted_phase_opts_in_through_config(self):
        servers = mcp_phase_servers()
        for phase in PHASE_AGENTS:
            with self.subTest(phase=phase):
                self.assertIn(SERVER, servers[phase])


if __name__ == "__main__":
    unittest.main()
