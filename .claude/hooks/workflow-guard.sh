#!/usr/bin/env bash
set -euo pipefail

INPUT="$(cat)"
PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$PWD}"
HOOK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

deny() {
  python3 - "$1" <<'PY'
import json
import sys

print(json.dumps({
    "hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": sys.argv[1],
    }
}))
PY
}

# Resolve the effective enforcement scope. For a standalone run this is the run
# state under the project dir. For a monorepo parent run it redirects to the
# active child's state (or a read-only parent mode when no child is active).
SCOPE_JSON="$(bash "$HOOK_DIR/workflow-scope.sh" "$PROJECT_DIR" 2>/dev/null || true)"

STATE=""
SCOPE_ROOT="$PROJECT_DIR"
MONO_PARENT_RO="false"
if [[ -n "$SCOPE_JSON" ]]; then
  STATE="$(python3 -c 'import json,sys; d=json.load(sys.stdin); s=d.get("effective_state"); print(json.dumps(s) if s is not None else "")' <<< "$SCOPE_JSON")"
  SCOPE_ROOT="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("scope_root") or "")' <<< "$SCOPE_JSON")"
  MONO_PARENT_RO="$(python3 -c 'import json,sys; print("true" if json.load(sys.stdin).get("mono_parent_readonly") else "false")' <<< "$SCOPE_JSON")"
fi
[[ -n "$SCOPE_ROOT" ]] || SCOPE_ROOT="$PROJECT_DIR"

# Path relative to the enforcement scope root (used for approved_files / changelog).
scope_relative() {
  local path_value="$1"
  if [[ "$path_value" == "$SCOPE_ROOT/"* ]]; then
    printf '%s\n' "${path_value#"$SCOPE_ROOT/"}"
  else
    printf '%s\n' "$path_value"
  fi
}

# True when the (project-root-relative) path is a workflow run artifact, at any
# depth. This covers both the parent run dir and nested child run dirs.
is_run_artifact() {
  PROJECT_DIR="$PROJECT_DIR" python3 - "$1" <<'PY'
import os
import sys

project_dir = os.path.normpath(os.environ["PROJECT_DIR"])
path = os.path.normpath(sys.argv[1])
if os.path.isabs(path):
    path = os.path.relpath(path, project_dir)
segments = path.split(os.sep)
for i in range(len(segments) - 1):
    if segments[i] == ".agent-workflow" and segments[i + 1] == "runs":
        raise SystemExit(0)
raise SystemExit(1)
PY
}

# Return success when a path matches one of the protected-path globs configured
# for the effective project scope. This intentionally uses the small YAML subset
# accepted by config.yml (a top-level block list) so the hook has no optional
# PyYAML/ruamel dependency. The built-in secret patterns remain protected even
# if a malformed configuration omits them.
is_protected_path() {
  local path_value="$1"
  SCOPE_ROOT="$SCOPE_ROOT" PATH_VALUE="$path_value" python3 <<'PY'
import fnmatch
import os
import re

scope_root = os.path.normpath(os.environ["SCOPE_ROOT"])
raw_path = os.path.normpath(os.environ["PATH_VALUE"])
if os.path.isabs(raw_path):
    relative_path = os.path.relpath(raw_path, scope_root)
else:
    relative_path = raw_path

# A protected glob applies only inside its project scope.
if relative_path == ".." or relative_path.startswith(".." + os.sep):
    raise SystemExit(1)

patterns = [".env", ".env.*", "secrets/**"]
config_path = os.path.join(scope_root, ".agent-workflow", "config.yml")
try:
    lines = open(config_path, encoding="utf-8").read().splitlines()
except OSError:
    lines = []

inside_protected_paths = False
for line in lines:
    if re.match(r"^protected_paths\s*:\s*(?:#.*)?$", line):
        inside_protected_paths = True
        continue
    if inside_protected_paths and re.match(r"^[^\s#]", line):
        break
    if not inside_protected_paths:
        continue
    match = re.match(r"^\s*-\s*(.*?)\s*(?:#.*)?$", line)
    if not match:
        continue
    pattern = match.group(1).strip().strip("'\"")
    if pattern:
        patterns.append(pattern)

normalized = relative_path.replace(os.sep, "/")
if any(fnmatch.fnmatchcase(normalized, pattern) for pattern in patterns):
    raise SystemExit(0)
raise SystemExit(1)
PY
}

TOOL_NAME="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_name", ""))' <<< "$INPUT")"

# Protected paths are never editable, regardless of the current workflow phase
# or whether a run is active. In a monorepo, SCOPE_ROOT points to the active
# child, so its own config.yml controls its protected paths.
if [[ "$TOOL_NAME" =~ ^(Edit|Write|NotebookEdit)$ ]]; then
  PATH_VALUE="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input", {}).get("file_path", ""))' <<< "$INPUT")"
  if is_protected_path "$PATH_VALUE"; then
    deny "This path matches protected_paths in .agent-workflow/config.yml and may not be modified by the workflow."
    exit 0
  fi
fi

if [[ "$TOOL_NAME" == "Bash" ]]; then
  COMMAND="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input", {}).get("command", ""))' <<< "$INPUT")"
  if [[ "$COMMAND" =~ (^|[[:space:];|&])(git[[:space:]]+(push|reset|clean|checkout|restore|commit|rebase|merge)|rm[[:space:]]+-rf|sudo|curl[[:space:]]+.*\|[[:space:]]*(sh|bash)|wget[[:space:]]+.*\|[[:space:]]*(sh|bash)) ]]; then
    deny "Workflow guard blocked a destructive, remote, or unreviewed shell command."
    exit 0
  fi
fi

# Monorepo parent orchestration with no active child: read-only except run
# artifacts (parent or child). This also closes the gap where an empty state
# would otherwise allow every write below.
if [[ "$MONO_PARENT_RO" == "true" ]] && [[ "$TOOL_NAME" =~ ^(Edit|Write|NotebookEdit)$ ]]; then
  PATH_VALUE="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input", {}).get("file_path", ""))' <<< "$INPUT")"
  if ! is_run_artifact "$PATH_VALUE"; then
    deny "Parent orchestration is read-only. Only run artifacts may be written until a child is active."
    exit 0
  fi
  exit 0
fi

[[ -n "$STATE" ]] || exit 0

PHASE="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("phase", ""))' <<< "$STATE")"

if [[ "$PHASE" =~ ^(recap|plan|approval|retest|review)$ ]] && [[ "$TOOL_NAME" =~ ^(Edit|Write|NotebookEdit)$ ]]; then
  PATH_VALUE="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input", {}).get("file_path", ""))' <<< "$INPUT")"
  if ! is_run_artifact "$PATH_VALUE"; then
    deny "The $PHASE phase is read-only. Only the coordinator may persist run artifacts."
    exit 0
  fi
fi

if [[ "$PHASE" == "changelog" ]] && [[ "$TOOL_NAME" =~ ^(Edit|Write|NotebookEdit)$ ]]; then
  PATH_VALUE="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input", {}).get("file_path", ""))' <<< "$INPUT")"
  CHANGELOG_FILE="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("changelog_file", ""))' <<< "$STATE")"
  RELATIVE_PATH="$(scope_relative "$PATH_VALUE")"
  if ! is_run_artifact "$PATH_VALUE" && [[ "$RELATIVE_PATH" != "$(scope_relative "$CHANGELOG_FILE")" ]]; then
    deny "The Changelog phase may write only the current run's changelog file."
    exit 0
  fi
fi

if [[ "$PHASE" == "execute" ]] && [[ "$TOOL_NAME" =~ ^(Edit|Write|NotebookEdit)$ ]]; then
  PATH_VALUE="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input", {}).get("file_path", ""))' <<< "$INPUT")"
  if ! STATE_JSON="$STATE" SCOPE_ROOT="$SCOPE_ROOT" PROJECT_DIR="$PROJECT_DIR" python3 - "$PATH_VALUE" <<'PY'
import json
import os
import sys

state = json.loads(os.environ["STATE_JSON"])
scope_root = os.path.normpath(os.environ["SCOPE_ROOT"])
project_dir = os.path.normpath(os.environ["PROJECT_DIR"])
raw = os.path.normpath(sys.argv[1])

# approved_files are relative to the enforcement scope root (the child root for
# a monorepo child, the project dir for a standalone run).
scope_rel = os.path.relpath(raw, scope_root) if os.path.isabs(raw) else raw
approved = {os.path.normpath(item) for item in state.get("approved_files", [])}

# Run artifacts (parent or nested child) are always allowed.
root_rel = os.path.relpath(raw, project_dir) if os.path.isabs(raw) else raw
segments = os.path.normpath(root_rel).split(os.sep)
is_artifact = any(
    segments[i] == ".agent-workflow" and segments[i + 1] == "runs"
    for i in range(len(segments) - 1)
)

if os.path.normpath(scope_rel) in approved or is_artifact:
    raise SystemExit(0)
raise SystemExit(1)
PY
  then
    deny "This path is outside the human-approved plan. Update the plan and obtain new approval before editing it."
    exit 0
  fi
fi
