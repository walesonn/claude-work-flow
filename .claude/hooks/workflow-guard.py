#!/usr/bin/env python3
"""PreToolUse guard: enforce the approved workflow scope for one tool call.

Reads the hook event on stdin and either stays silent (allow) or prints a
PreToolUse deny decision. One process, one JSON parse — this replaces the former
`workflow-guard.sh` + `workflow-scope.sh` pair, which spawned up to ten
short-lived interpreters per tool call and re-parsed the same event in each.

Rules, in order:
  0. A project with no `.agent-workflow/` is not a workflow project, so every
     rule below stands down. This matters for a user-level install, which sees
     every repository on the machine rather than only the initialized ones.
  1. protected_paths are never readable or writable, whatever the phase or run
     state.
  2. Destructive, remote, or unreviewed shell commands are always blocked,
     and `agent-browser` runs only in the retest phase.
  3. Otherwise the resolved run state decides (see workflow_scope.py):
     - inactive   -> allow; no run governs this call
     - restricted -> run artifacts only (read-only phases, monorepo parent
                     orchestration, and every fail-closed case)
     - enforce    -> execute may write its approved_files, changelog may write
                     its one changelog file, every other phase is artifacts-only

Unexpected failures deny rather than allow: this hook is the only thing standing
between an agent and an unapproved write.
"""

import json
import os
import re
import sys

# Set before importing the shared module so an import never creates a
# __pycache__ directory inside .claude/hooks/.
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import workflow_scope  # noqa: E402  (path setup must precede this import)

WRITE_TOOLS = frozenset({"Edit", "Write", "NotebookEdit"})

# Claude Code sends capitalized tool names ("Read", "Bash"); DSH sends lowercase
# ones ("read", "bash") through the same Claude-Code PreToolUse payload shape.
# Canonicalizing here keeps every rule below harness-agnostic, so this guard
# enforces identically under either harness. An unrecognized name maps to itself
# and falls through to check()'s no-op tail.
TOOL_ALIASES = {
    "read": "Read",
    "read_image": "Read",
    "edit": "Edit",
    "write": "Write",
    "notebook_edit": "NotebookEdit",
    "bash": "Bash",
    "grep": "Grep",
    "glob": "Glob",
}

# Tools that name a directory to search rather than a single file to open.
SEARCH_TOOLS = frozenset({"Grep", "Glob"})

# Candidate file words inside an opaque shell command. A heuristic, NOT a
# boundary: Bash hands the hook one unparsed string, so an obfuscated read
# ("cat .en''v", "base64 .env", any interpreter) can still slip past. This
# closes the ordinary "cat .env" case. A secret that must be unreadable belongs
# outside this process's uid, not behind a string match.
_SHELL_WORD = re.compile(r"[A-Za-z0-9_.~/*?\[\]-]+")

DESTRUCTIVE_COMMAND = re.compile(
    r"(^|[\s;|&])("
    r"git\s+(push|reset|clean|checkout|restore|commit|rebase|merge)"
    r"|rm\s+-rf"
    r"|sudo"
    r"|curl\s+.*\|\s*(sh|bash)"
    r"|wget\s+.*\|\s*(sh|bash)"
    r")"
)

# Driving a browser is the retest phase's job and no other phase's. Browser
# access used to be scoped by per-agent MCP tool grants, which a CLI has no
# equivalent of: every phase holding Bash reaches `agent-browser`. Matching here keeps
# the boundary hard and keeps it in one place, because OpenCode and DSH route
# their shell calls through this same hook. Word-bounded so a path or filename
# that merely contains the name ("./agent-browser.json") does not match.
BROWSER_COMMAND = re.compile(r"(^|[\s;|&(])agent-browser(\s|$)")

BROWSER_PHASE = "retest"

READ_ONLY_PHASES = ("recap", "plan", "approval", "retest", "review")

# Every phase that may write nothing but run artifacts, with the message that
# explains why. `repair` and `complete` are included deliberately: the former
# shell guard had no rule for either, so both silently allowed unrestricted
# writes — `repair` being precisely the state entered when changes outside the
# approved plan were already detected.
ARTIFACT_ONLY_PHASES = {
    phase: f"The {phase} phase is read-only. Only the coordinator may persist run artifacts."
    for phase in READ_ONLY_PHASES
}
ARTIFACT_ONLY_PHASES["repair"] = (
    "The repair phase is read-only: this run detected changes outside the "
    "approved plan. Re-plan and obtain new approval before editing files again."
)
ARTIFACT_ONLY_PHASES["complete"] = (
    "This run is already complete. Start a new run before editing files again."
)


def deny(reason):
    """Emit a PreToolUse deny decision and stop. Never returns."""
    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        },
        sys.stdout,
    )
    sys.stdout.write("\n")
    raise SystemExit(0)


def protected_word_in_command(scope_root, command):
    """First word in `command` naming a protected path, else None."""
    for word in _SHELL_WORD.findall(command):
        if workflow_scope.is_protected(scope_root, word):
            return word
    return None


def check(event):
    """Apply the guard rules. Returns normally to allow; calls deny() to block."""
    raw_tool_name = event.get("tool_name") or ""
    tool_name = TOOL_ALIASES.get(raw_tool_name, raw_tool_name)
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        tool_input = {}

    project_dir = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    scope = workflow_scope.resolve(project_dir)

    # 0. Not a workflow project. Every rule below, including the always-on ones,
    #    belongs to initialized projects only.
    if scope.mode == workflow_scope.DISABLED:
        return

    is_write = tool_name in WRITE_TOOLS
    is_read = tool_name == "Read"
    is_search = tool_name in SEARCH_TOOLS
    if is_search:
        path_value = tool_input.get("path")
    elif is_write or is_read:
        path_value = tool_input.get("file_path")
    else:
        path_value = ""
    path_value = path_value if isinstance(path_value, str) else ""

    # 1. Protected paths, for reads as well as writes: these files hold secrets,
    #    so the workflow must not copy their contents into a transcript either.
    #    In a monorepo, scope_root points at the active child, so that child's
    #    own config.yml governs its protected paths.
    if (is_write or is_read or is_search) and workflow_scope.is_protected(scope.scope_root, path_value):
        deny(
            "This path matches protected_paths in .agent-workflow/config.yml and "
            "may not be read or modified by the workflow."
        )

    # A read or search that is not protected is never subject to the write rules below.
    if is_read or is_search:
        return

    # 2. Shell commands. Bash is never subject to the write rules below.
    if tool_name == "Bash":
        command = tool_input.get("command")
        if isinstance(command, str):
            if DESTRUCTIVE_COMMAND.search(command):
                deny("Workflow guard blocked a destructive, remote, or unreviewed shell command.")
            word = protected_word_in_command(scope.scope_root, command)
            if word:
                deny(
                    f"This command references '{word}', which matches a protected "
                    "path in .agent-workflow/config.yml and may not be read or "
                    "modified by the workflow."
                )
            if BROWSER_COMMAND.search(command) and scope.mode != workflow_scope.INACTIVE:
                # RESTRICTED carries no state, so an unresolvable run reports no
                # phase and is denied with the rest — fail closed, as everywhere.
                state = scope.state if isinstance(scope.state, dict) else {}
                phase = state.get("phase")
                phase = phase if isinstance(phase, str) else ""
                if phase != BROWSER_PHASE:
                    deny(
                        f"Only the {BROWSER_PHASE} phase may drive a browser, so the "
                        f"{phase or 'current'} phase may not run agent-browser."
                    )
        return

    if not is_write:
        return

    if scope.mode == workflow_scope.INACTIVE:
        return

    # 3. Run artifacts are writable in every mode that reaches this point, so a
    #    coordinator can always persist state and recover from a bad run.
    if workflow_scope.is_run_artifact(scope.project_dir, path_value):
        return

    if scope.mode == workflow_scope.RESTRICTED:
        deny(scope.reason)

    phase = scope.state.get("phase")
    phase = phase if isinstance(phase, str) else ""

    if phase == "execute":
        approved_raw = scope.state.get("approved_files")
        approved = {
            os.path.normpath(item)
            for item in (approved_raw if isinstance(approved_raw, list) else [])
            if isinstance(item, str) and item
        }
        relative = workflow_scope.scope_relative(scope.scope_root, path_value)
        if relative and os.path.normpath(relative) in approved:
            return
        deny(
            "This path is outside the human-approved plan. Update the plan and "
            "obtain new approval before editing it."
        )

    if phase == "changelog":
        changelog_file = scope.state.get("changelog_file")
        if isinstance(changelog_file, str) and changelog_file:
            written = workflow_scope.scope_relative(scope.scope_root, path_value)
            allowed = workflow_scope.scope_relative(scope.scope_root, changelog_file)
            if written and os.path.normpath(written) == os.path.normpath(allowed):
                return
        deny("The Changelog phase may write only the current run's changelog file.")

    if phase in ARTIFACT_ONLY_PHASES:
        deny(ARTIFACT_ONLY_PHASES[phase])

    # Unknown phase: a hand-edited or future state must not open write access.
    deny(
        f"Run state reports an unrecognized phase '{phase}', so the approved "
        "scope is unknown. Writes are limited to run artifacts."
    )


def main():
    try:
        event = json.loads(sys.stdin.read())
    except (OSError, ValueError):
        deny("Workflow guard could not parse the tool event, so the call is blocked rather than allowed.")
    if not isinstance(event, dict):
        deny("Workflow guard received an unexpected tool event shape, so the call is blocked rather than allowed.")
    check(event)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException as error:  # noqa: BLE001 - fail closed on anything unexpected
        # A crashing hook exits non-zero, which Claude Code treats as a
        # non-blocking error and ALLOWS the call. Deny explicitly instead.
        print(f"workflow guard: internal error: {error}", file=sys.stderr)
        deny(f"Workflow guard failed internally ({type(error).__name__}), so the call is blocked rather than allowed.")
