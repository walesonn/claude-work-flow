#!/usr/bin/env bash
#
# Dependency preflight for the PreToolUse guard — and nothing else.
#
# The guard itself is workflow-guard.py. This wrapper exists for exactly one
# reason: Claude Code treats any PreToolUse exit status other than 2 as a
# non-blocking error and ALLOWS the tool call. So if python3 were missing, or the
# guard script were deleted, invoking Python directly from settings.json would
# fail the hook open and silently disable every scope check. Exit code 2 is the
# only way to fail closed, and deciding that requires no interpreter.
#
# Uses shell builtins only (no dirname, no cat): a broken PATH is one of the
# conditions this script has to be able to report, so it must not depend on
# anything found through PATH to print its own diagnostics.
#
# Keep this file trivial. All enforcement logic belongs in workflow-guard.py,
# where it is one process, one JSON parse, and unit-testable.
set -uo pipefail

SELF="${BASH_SOURCE[0]}"
HOOK_DIR="${SELF%/*}"
[[ "$HOOK_DIR" == "$SELF" ]] && HOOK_DIR="."
GUARD_PY="$HOOK_DIR/workflow-guard.py"

if ! command -v python3 >/dev/null 2>&1; then
  printf '%s\n' \
    'Workflow guard cannot run: python3 was not found on PATH.' \
    'The guard is what enforces the human-approved plan, so this call is blocked' \
    'rather than allowed. Install python3 (3.8 or newer) and retry.' >&2
  exit 2
fi

if [[ ! -f "$GUARD_PY" ]]; then
  printf 'Workflow guard cannot run: %s is missing, so this call is blocked rather than allowed.\n' \
    "$GUARD_PY" >&2
  exit 2
fi

exec python3 "$GUARD_PY"
