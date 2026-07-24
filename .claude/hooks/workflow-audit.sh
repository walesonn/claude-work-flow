#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$PWD}"
HOOK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CURRENT_RUN_FILE="$PROJECT_DIR/.agent-workflow/current-run"
[[ -f "$CURRENT_RUN_FILE" ]] || exit 0

RUN_ID="$(tr -d '[:space:]' < "$CURRENT_RUN_FILE")"
[[ -n "$RUN_ID" ]] || exit 0
RUN_DIR="$PROJECT_DIR/.agent-workflow/runs/$RUN_ID"
[[ -d "$RUN_DIR" ]] || exit 0

# For a monorepo parent run with an active child, resolve that child's run dir so
# each child keeps a self-contained audit trail; the parent run always keeps an
# aggregate copy for cross-project visibility.
SCOPE_JSON="$(bash "$HOOK_DIR/workflow-scope.sh" "$PROJECT_DIR" 2>/dev/null || true)"
CHILD_RUN_DIR=""
if [[ -n "$SCOPE_JSON" ]]; then
  CHILD_RUN_DIR="$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("child_run_dir") or "")' <<< "$SCOPE_JSON")"
fi

INPUT="$(cat)"
TIMESTAMP="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

append_event() {
  # $1 = log file, $2 = optional child name to annotate
  local log_file="$1" child_name="${2:-}"
  [[ -d "$(dirname "$log_file")" ]] || return 0
  TIMESTAMP="$TIMESTAMP" LOG_FILE="$log_file" CHILD_NAME="$child_name" EVENT_JSON="$INPUT" python3 <<'PY'
import json
import os

timestamp = os.environ["TIMESTAMP"]
log_file = os.environ["LOG_FILE"]
child_name = os.environ.get("CHILD_NAME", "")
event = json.loads(os.environ["EVENT_JSON"])
record = {"timestamp": timestamp, "event": event}
if child_name:
    record["child"] = child_name
with open(log_file, "a", encoding="utf-8") as handle:
    handle.write(json.dumps(record, separators=(",", ":")) + "\n")
PY
}

if [[ -n "$CHILD_RUN_DIR" && -d "$CHILD_RUN_DIR" ]]; then
  CHILD_NAME="$(basename "$(dirname "$(dirname "$(dirname "$CHILD_RUN_DIR")")")")"
  append_event "$CHILD_RUN_DIR/tool-events.jsonl"
  append_event "$RUN_DIR/tool-events.jsonl" "$CHILD_NAME"
else
  append_event "$RUN_DIR/tool-events.jsonl"
fi
