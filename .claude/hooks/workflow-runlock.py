#!/usr/bin/env python3
"""Refuse a run that would overlap an active run in an enclosing repository.

`.agent-workflow/current-run` is a mutex, but only within the directory that
holds it. A monorepo child has its own, so a session started inside the child
cannot see that the monorepo root is mid-run over the very same files: the
parent's Execute phase resolves `approved_files` against the child, and the
child's own run resolves them against itself. Both are individually approved and
both are allowed to write, which is precisely what the single-run rule exists to
prevent.

Nothing in the hooks can detect this, because a hook only ever sees one
CLAUDE_PROJECT_DIR. So it is checked where a run is created: this script walks
the ancestors of a project directory and reports any active run above it.

Exit 0 with a one-line summary when the project is clear to start a run, 1 when
it is not, and 2 on a usage error. Like the rest of the workflow it fails closed:
an ancestor marker whose state cannot be read blocks rather than waved through,
because "cannot tell" and "no conflict" are not the same answer.
"""

import json
import os
import re
import sys

RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def fail(message, code=1):
    print(f"workflow runlock: {message}", file=sys.stderr)
    raise SystemExit(code)


def load_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def ancestors(project_dir):
    """Every directory strictly above `project_dir`, nearest first."""
    current = project_dir
    while True:
        parent = os.path.dirname(current)
        if parent == current:
            return
        yield parent
        current = parent


def read_marker(directory):
    """The run id named by a directory's current-run marker, or None."""
    marker = os.path.join(directory, ".agent-workflow", "current-run")
    if not os.path.isfile(marker):
        return None
    try:
        with open(marker, encoding="utf-8") as handle:
            run_id = handle.read().strip()
    except OSError:
        fail(
            f"'{marker}' exists but could not be read, so whether it governs this "
            "project is unknown. Inspect that file before starting a run here."
        )
    if not run_id:
        return None
    if not RUN_ID_PATTERN.match(run_id):
        fail(
            f"'{marker}' does not contain a valid run id, so whether it governs "
            "this project is unknown. Repair that file before starting a run here."
        )
    return run_id


def child_entry(state, project_dir, ancestor):
    """The parent's ledger entry for `project_dir`, when it registers one."""
    children = state.get("children")
    for child in children if isinstance(children, list) else []:
        if not isinstance(child, dict):
            continue
        path = child.get("path")
        if not isinstance(path, str) or not path:
            continue
        resolved = os.path.normpath(os.path.join(ancestor, path))
        if resolved == project_dir:
            return child
    return None


def describe(ancestor, run_id, state, project_dir):
    """The conflict message for an active ancestor run, or None if there is none."""
    phase = state.get("phase")
    if phase == "complete":
        return None

    location = f"'{ancestor}' (run {run_id}, phase {phase or 'unknown'})"
    if state.get("mono") is not True:
        return (
            f"An enclosing repository has an active workflow run: {location}. Its "
            "approved files are resolved against that root and may overlap this "
            "project, so finish or complete it before starting a run here."
        )

    active = state.get("active_child")
    entry = child_entry(state, project_dir, ancestor)
    if entry is not None and entry.get("name") == active:
        return (
            f"The monorepo parent run in {location} is executing this project as "
            f"child '{active}' right now. A second run over the same files would "
            "be approved separately and enforced separately. Continue that run "
            "from the monorepo root instead."
        )
    if entry is not None:
        return (
            f"This project is registered as child '{entry.get('name')}' of the "
            f"active monorepo parent run in {location}. Starting a separate run "
            "here would leave the parent's dependency order and its children "
            "ledger describing work it no longer controls."
        )
    return (
        f"An enclosing monorepo has an active parent run: {location}. This project "
        "is not in its children ledger, so it is not orchestrated by that run — "
        "but confirm that before running the two concurrently."
    )


def check(project_dir):
    project_dir = os.path.normpath(os.path.abspath(project_dir))
    if not os.path.isdir(project_dir):
        fail(f"no such directory: {project_dir}", code=2)

    for ancestor in ancestors(project_dir):
        run_id = read_marker(ancestor)
        if run_id is None:
            continue
        state = load_json(
            os.path.join(ancestor, ".agent-workflow", "runs", run_id, "state.json")
        )
        if not isinstance(state, dict):
            fail(
                f"'{ancestor}' names active run '{run_id}' but its state.json is "
                "missing or unreadable, so whether it governs this project is "
                "unknown. Inspect that run before starting one here."
            )
        conflict = describe(ancestor, run_id, state, project_dir)
        if conflict:
            fail(conflict)

    print(f"runlock clear: no active run above {project_dir}")


def main(argv):
    if len(argv) != 3 or argv[1] != "check":
        fail("usage: workflow-runlock.py check PROJECT_DIR", code=2)
    check(argv[2])


if __name__ == "__main__":
    main(sys.argv)
