#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$PWD}"
CURRENT_RUN_FILE="$PROJECT_DIR/.agent-workflow/current-run"
[[ -f "$CURRENT_RUN_FILE" ]] || exit 0

RUN_ID="$(tr -d '[:space:]' < "$CURRENT_RUN_FILE")"
RUN_DIR="$PROJECT_DIR/.agent-workflow/runs/$RUN_ID"
[[ -d "$RUN_DIR" ]] || exit 0

TIMESTAMP="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
python3 -c '
import json
import sys

timestamp, log_file = sys.argv[1:]
event = json.load(sys.stdin)
with open(log_file, "a", encoding="utf-8") as handle:
    handle.write(json.dumps({"timestamp": timestamp, "event": event}, separators=(",", ":")) + "\n")
' "$TIMESTAMP" "$RUN_DIR/tool-events.jsonl"
