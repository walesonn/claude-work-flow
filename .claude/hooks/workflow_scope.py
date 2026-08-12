"""Shared enforcement-scope resolution for the workflow hooks.

Both hooks — `workflow-guard.py` (PreToolUse) and `workflow-audit.py`
(PostToolUse) — need the same answer to one question: which run state governs
the current tool call, and which directory do its `approved_files` resolve
against? For a standalone run that is the run under the project dir. For a
monorepo parent run it redirects to the active child's own state, so the guard
enforces that child's real phase and its child-relative approved files.

Resolution is FAIL-CLOSED. Any input that is missing, unreadable, malformed, or
tries to escape the project dir yields `RESTRICTED` (run artifacts only) rather
than "no enforcement", so a broken or hand-edited state can never widen write
scope. The single exception is a genuinely absent or finished run, which yields
`INACTIVE` — that must stay permissive, because `.agent-workflow/current-run` is
never cleared and the repository has to remain usable outside a workflow.

`DISABLED` is a distinct answer to a distinct question. An absent
`.agent-workflow/` directory means "this is not a workflow project at all", which
is not the same as "a workflow project between runs" (`INACTIVE`). The
distinction only matters once the hooks are installed globally: the always-on
rules — protected paths and destructive shell commands — must keep applying in
every workflow project, and must not reach the unrelated repositories a
user-level install also sees.

This module is imported, not executed. Import it with `sys.dont_write_bytecode`
already set so it never litters `.claude/hooks/` with a `__pycache__`.
"""

import fnmatch
import json
import os
import re

# Enforcement modes, ordered from most to least permissive.
DISABLED = "disabled"      # not a workflow project; the hooks stand down entirely
INACTIVE = "inactive"      # no run governs this call; only the always-on rules apply
RESTRICTED = "restricted"  # read-only except run artifacts (also the fail-closed result)
ENFORCE = "enforce"        # a valid state was resolved; apply its phase rules

# Secret-bearing paths the workflow may never read or write, even if config.yml
# is malformed, absent, or has had these entries removed. `.env` is listed twice
# because fnmatch's `*` spans separators: `.env` alone cannot match `sub/.env`,
# and `**/.env` alone cannot match a top-level `.env`.
BUILTIN_PROTECTED_PATHS = (".env", "**/.env", ".env.prod*", "secrets/**")

# A run id becomes a path segment under .agent-workflow/runs/, so it must not be
# able to traverse. The former shell hook interpolated it unchecked.
RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

_PROTECTED_PATHS_KEY = re.compile(r"^protected_paths\s*:\s*(?:#.*)?$")
_TOP_LEVEL_KEY = re.compile(r"^[^\s#]")
_LIST_ITEM = re.compile(r"^\s*-\s*(.*?)\s*(?:#.*)?$")


class Scope:
    """The resolved enforcement context for one tool call."""

    def __init__(
        self,
        mode,
        project_dir,
        scope_root=None,
        state=None,
        run_dir=None,
        child_run_dir=None,
        child_name=None,
        reason="",
    ):
        self.mode = mode
        self.project_dir = project_dir
        # Root that approved_files / changelog_file resolve against: the child
        # root for an active monorepo child, the project dir otherwise.
        self.scope_root = scope_root or project_dir
        self.state = state
        # Top-level run dir under the project dir (used by the audit trail).
        self.run_dir = run_dir
        self.child_run_dir = child_run_dir
        self.child_name = child_name
        # Human-readable explanation, surfaced in the guard's deny message.
        self.reason = reason


def load_json(path):
    """Return the parsed object, or None if unreadable or malformed."""
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def is_safe_relative(path):
    """True when a state-supplied path is relative and cannot traverse upward."""
    return (
        isinstance(path, str)
        and bool(path)
        and not os.path.isabs(path)
        and ".." not in path.replace(os.sep, "/").split("/")
    )


def scope_relative(scope_root, path_value):
    """Express a tool-supplied path relative to the enforcement scope root."""
    if not path_value:
        return ""
    path = os.path.normpath(path_value)
    if os.path.isabs(path):
        return os.path.relpath(path, scope_root)
    return path


def is_run_artifact(project_dir, path_value):
    """True when the path lives under any `.agent-workflow/runs/` directory.

    Checked at any depth so it covers both the parent run dir and nested child
    run dirs in a monorepo. Run artifacts are the one thing every read-only mode
    still permits, so the coordinator can always record state and recover.
    """
    if not path_value:
        return False
    path = os.path.normpath(path_value)
    if os.path.isabs(path):
        path = os.path.relpath(path, project_dir)
    segments = os.path.normpath(path).split(os.sep)
    return any(
        segments[i] == ".agent-workflow" and segments[i + 1] == "runs"
        for i in range(len(segments) - 1)
    )


def protected_patterns(scope_root):
    """Built-in secret globs plus `protected_paths` from the scope's config.yml.

    Parses only the small YAML subset config.yml actually uses for this key (a
    top-level block list), so the hooks need no PyYAML/ruamel dependency.
    """
    patterns = list(BUILTIN_PROTECTED_PATHS)
    config_path = os.path.join(scope_root, ".agent-workflow", "config.yml")
    try:
        with open(config_path, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return patterns

    inside = False
    for line in lines:
        if _PROTECTED_PATHS_KEY.match(line):
            inside = True
            continue
        if not inside:
            continue
        if _TOP_LEVEL_KEY.match(line):
            break
        match = _LIST_ITEM.match(line)
        if not match:
            continue
        pattern = match.group(1).strip().strip("'\"")
        if pattern:
            patterns.append(pattern)
    return patterns


def is_protected(scope_root, path_value):
    """True when the path matches a protected glob for its own project scope."""
    relative = scope_relative(scope_root, path_value)
    if not relative:
        return False
    # A protected glob only applies inside the project that declared it.
    if relative == ".." or relative.startswith(".." + os.sep):
        return False
    normalized = relative.replace(os.sep, "/")
    return any(
        fnmatch.fnmatchcase(normalized, pattern)
        for pattern in protected_patterns(scope_root)
    )


def _resolve_scope_root(project_dir, repository_root):
    """Resolve a state's repository_root, rejecting anything outside the project."""
    if not isinstance(repository_root, str) or not repository_root:
        return None
    resolved = os.path.normpath(os.path.join(project_dir, repository_root))
    try:
        if os.path.commonpath([project_dir, resolved]) != project_dir:
            return None
    except ValueError:
        return None
    return resolved


def _resolve_mono(project_dir, state, run_dir):
    """Redirect enforcement to the active child of a monorepo parent run."""

    def restricted(reason):
        return Scope(RESTRICTED, project_dir, run_dir=run_dir, reason=reason)

    active = state.get("active_child")
    if not active:
        if state.get("phase") == "complete":
            return Scope(INACTIVE, project_dir, run_dir=run_dir)
        return restricted(
            "Parent orchestration is read-only. Only run artifacts may be "
            "written until a child is active."
        )

    children = state.get("children")
    children = children if isinstance(children, list) else []
    child = next(
        (c for c in children if isinstance(c, dict) and c.get("name") == active),
        None,
    )
    if child is None:
        return restricted(
            f"The parent run names active_child '{active}' but has no such entry "
            "in its children ledger. Writes are limited to run artifacts."
        )

    child_state_file = child.get("state_file")
    if not is_safe_relative(child_state_file):
        return restricted(
            f"The ledger entry for child '{active}' has no usable state_file. "
            "Writes are limited to run artifacts."
        )

    child_state_path = os.path.join(project_dir, child_state_file)
    child_state = load_json(child_state_path)
    if not isinstance(child_state, dict):
        return restricted(
            f"The state file for child '{active}' is missing or unreadable. "
            "Writes are limited to run artifacts."
        )

    scope_root = _resolve_scope_root(project_dir, child_state.get("repository_root", "."))
    if scope_root is None:
        return restricted(
            f"The repository_root for child '{active}' resolves outside the "
            "monorepo. Writes are limited to run artifacts."
        )

    return Scope(
        ENFORCE,
        project_dir,
        scope_root=scope_root,
        state=child_state,
        run_dir=run_dir,
        child_run_dir=os.path.dirname(child_state_path),
        child_name=active,
    )


def resolve(project_dir):
    """Resolve the enforcement scope governing the current tool call."""
    project_dir = os.path.normpath(os.path.abspath(project_dir))

    def restricted(reason):
        return Scope(RESTRICTED, project_dir, reason=reason)

    # No .agent-workflow/ at all: the workflow was never initialized here, so
    # nothing about this project is ours to police. A user-level install sees
    # every repository on the machine and must stay out of the way in all of
    # them. Checked before current-run so the answer never depends on run state.
    if not os.path.isdir(os.path.join(project_dir, ".agent-workflow")):
        return Scope(DISABLED, project_dir)

    current_run = os.path.join(project_dir, ".agent-workflow", "current-run")
    if not os.path.isfile(current_run):
        return Scope(INACTIVE, project_dir)

    try:
        with open(current_run, encoding="utf-8") as handle:
            run_id = handle.read().strip()
    except OSError:
        return restricted(
            "`.agent-workflow/current-run` exists but could not be read, so the "
            "approved scope is unknown. Writes are limited to run artifacts."
        )

    # An empty marker is how an initialized repo with no run yet looks.
    if not run_id:
        return Scope(INACTIVE, project_dir)

    if not RUN_ID_PATTERN.match(run_id):
        return restricted(
            "`.agent-workflow/current-run` does not contain a valid run id, so "
            "the approved scope is unknown. Writes are limited to run artifacts."
        )

    run_dir = os.path.join(project_dir, ".agent-workflow", "runs", run_id)
    state = load_json(os.path.join(run_dir, "state.json"))
    run_dir = run_dir if os.path.isdir(run_dir) else None

    if not isinstance(state, dict):
        return restricted(
            f"Run '{run_id}' is active but its state.json is missing or "
            "unreadable, so the approved scope is unknown. Writes are limited "
            "to run artifacts."
        )

    if state.get("mono") is True:
        return _resolve_mono(project_dir, state, run_dir)

    # current-run is never cleared, so a finished run must not leave the
    # repository read-only for ordinary work between runs.
    if state.get("phase") == "complete":
        return Scope(INACTIVE, project_dir, run_dir=run_dir)

    scope_root = _resolve_scope_root(project_dir, state.get("repository_root", "."))
    if scope_root is None:
        return restricted(
            f"The repository_root for run '{run_id}' resolves outside the "
            "project directory. Writes are limited to run artifacts."
        )

    return Scope(
        ENFORCE,
        project_dir,
        scope_root=scope_root,
        state=state,
        run_dir=run_dir,
    )
