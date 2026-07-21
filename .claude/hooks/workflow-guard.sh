#!/usr/bin/env bash
set -euo pipefail

INPUT="$(cat)"
PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$PWD}"
CURRENT_RUN_FILE="$PROJECT_DIR/.agent-workflow/current-run"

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

read_state() {
  if [[ ! -f "$CURRENT_RUN_FILE" ]]; then
    return 0
  fi

  local run_id state_file
  run_id="$(tr -d '[:space:]' < "$CURRENT_RUN_FILE")"
  state_file="$PROJECT_DIR/.agent-workflow/runs/$run_id/state.json"
  [[ -f "$state_file" ]] || return 0
  cat "$state_file"
}

relative_path() {
  local path_value="$1"
  if [[ "$path_value" == "$PROJECT_DIR/"* ]]; then
    printf '%s\n' "${path_value#"$PROJECT_DIR/"}"
  else
    printf '%s\n' "$path_value"
  fi
}

STATE="$(read_state || true)"
TOOL_NAME="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_name", ""))' <<< "$INPUT")"

if [[ "$TOOL_NAME" == "Bash" ]]; then
  COMMAND="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input", {}).get("command", ""))' <<< "$INPUT")"
  if [[ "$COMMAND" =~ (^|[[:space:];|&])(git[[:space:]]+(push|reset|clean|checkout|restore|commit|rebase|merge)|rm[[:space:]]+-rf|sudo|curl[[:space:]]+.*\|[[:space:]]*(sh|bash)|wget[[:space:]]+.*\|[[:space:]]*(sh|bash)) ]]; then
    deny "Workflow guard blocked a destructive, remote, or unreviewed shell command."
    exit 0
  fi
fi

[[ -n "$STATE" ]] || exit 0

PHASE="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("phase", ""))' <<< "$STATE")"

if [[ "$PHASE" =~ ^(recap|plan|approval|retest|review)$ ]] && [[ "$TOOL_NAME" =~ ^(Edit|Write|NotebookEdit)$ ]]; then
  PATH_VALUE="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input", {}).get("file_path", ""))' <<< "$INPUT")"
  RELATIVE_PATH="$(relative_path "$PATH_VALUE")"
  if [[ "$RELATIVE_PATH" != .agent-workflow/runs/* ]]; then
    deny "The $PHASE phase is read-only. Only the coordinator may persist run artifacts."
    exit 0
  fi
fi

if [[ "$PHASE" == "changelog" ]] && [[ "$TOOL_NAME" =~ ^(Edit|Write|NotebookEdit)$ ]]; then
  PATH_VALUE="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input", {}).get("file_path", ""))' <<< "$INPUT")"
  CHANGELOG_FILE="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("changelog_file", ""))' <<< "$STATE")"
  RELATIVE_PATH="$(relative_path "$PATH_VALUE")"
  if [[ "$RELATIVE_PATH" != .agent-workflow/runs/* ]] && [[ "$RELATIVE_PATH" != "$(relative_path "$CHANGELOG_FILE")" ]]; then
    deny "The Changelog phase may write only the current run's changelog file."
    exit 0
  fi
fi

if [[ "$PHASE" == "execute" ]] && [[ "$TOOL_NAME" =~ ^(Edit|Write|NotebookEdit)$ ]]; then
  PATH_VALUE="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input", {}).get("file_path", ""))' <<< "$INPUT")"
  if ! STATE_JSON="$STATE" PROJECT_DIR="$PROJECT_DIR" python3 - "$PATH_VALUE" <<'PY'
import json
import os
import sys

state = json.loads(os.environ["STATE_JSON"])
project_dir = os.path.normpath(os.environ["PROJECT_DIR"])
path = os.path.normpath(sys.argv[1])
if os.path.isabs(path):
    path = os.path.relpath(path, project_dir)
approved = {os.path.normpath(item) for item in state.get("approved_files", [])}
allowed_artifact_prefix = os.path.normpath(".agent-workflow/runs/")

if path in approved or path.startswith(allowed_artifact_prefix):
    raise SystemExit(0)
raise SystemExit(1)
PY
  then
    deny "This path is outside the human-approved plan. Update the plan and obtain new approval before editing it."
    exit 0
  fi
fi
