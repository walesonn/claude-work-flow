#!/usr/bin/env bash
# Resolves the effective workflow enforcement scope for the guard and audit hooks.
#
# Reads `.agent-workflow/current-run` under the project dir and, for monorepo
# parent runs (`mono: true`), redirects enforcement to the active child's state.
# Emits exactly one JSON object on stdout:
#   {
#     "effective_state": <state-object|null>,   # the state the guard enforces
#     "scope_root": "<absolute-path>",           # root that approved_files resolve against
#     "mono_parent_readonly": <bool>,            # parent orchestrating, no active child
#     "child_run_dir": "<absolute-path|null>"    # active child run dir (for audit)
#   }
#
# Fail-safe: any missing/unreadable/ambiguous input yields a "no enforcement"
# result for standalone runs, or a read-only parent result for mono runs. This
# is intentionally conservative so a malformed state never widens write scope.
set -euo pipefail

PROJECT_DIR="${1:-${CLAUDE_PROJECT_DIR:-$PWD}}"

PROJECT_DIR="$PROJECT_DIR" python3 <<'PY'
import json
import os

project_dir = os.path.normpath(os.environ["PROJECT_DIR"])


def emit(effective_state=None, scope_root=None, mono_parent_readonly=False, child_run_dir=None):
    print(json.dumps({
        "effective_state": effective_state,
        "scope_root": scope_root if scope_root is not None else project_dir,
        "mono_parent_readonly": mono_parent_readonly,
        "child_run_dir": child_run_dir,
    }))
    raise SystemExit(0)


def load_json(path):
    try:
        with open(path) as handle:
            return json.load(handle)
    except Exception:
        return None


def resolve_scope(repository_root):
    scope = os.path.normpath(os.path.join(project_dir, repository_root or "."))
    # Anti-escape: the resolved scope must stay inside the project dir.
    try:
        if os.path.commonpath([project_dir, scope]) != project_dir:
            return None
    except ValueError:
        return None
    return scope


def safe_relative(path):
    # A child state_file / changelog path must be relative and non-escaping.
    return not os.path.isabs(path) and ".." not in path.split("/")


current_run = os.path.join(project_dir, ".agent-workflow", "current-run")
if not os.path.isfile(current_run):
    emit()

try:
    run_id = open(current_run).read().strip()
except Exception:
    emit()
if not run_id:
    emit()

state_path = os.path.join(project_dir, ".agent-workflow", "runs", run_id, "state.json")
state = load_json(state_path)
if state is None:
    emit()

if state.get("mono") is True:
    active = state.get("active_child")
    if not active:
        # Parent is orchestrating recap/plan/approval: read-only except artifacts.
        emit(mono_parent_readonly=True)

    child = next((c for c in state.get("children", []) if c.get("name") == active), None)
    child_state_file = (child or {}).get("state_file")
    if not child or not child_state_file or not safe_relative(child_state_file):
        emit(mono_parent_readonly=True)

    child_state_path = os.path.join(project_dir, child_state_file)
    child_state = load_json(child_state_path)
    if child_state is None:
        emit(mono_parent_readonly=True)

    scope = resolve_scope(child_state.get("repository_root", "."))
    if scope is None:
        emit(mono_parent_readonly=True)

    emit(
        effective_state=child_state,
        scope_root=scope,
        mono_parent_readonly=False,
        child_run_dir=os.path.dirname(child_state_path),
    )

# Standalone (non-mono) run.
scope = resolve_scope(state.get("repository_root", "."))
if scope is None:
    # Escape attempt: keep scope at the project dir so nothing outside resolves.
    scope = project_dir
emit(effective_state=state, scope_root=scope)
PY
