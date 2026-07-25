#!/usr/bin/env python3
"""PostToolUse audit: append the tool event to the active run's JSONL trail.

Runs async and is a log, not a gate, so it fails quiet: a missing run, an
unreadable marker, or an unwritable log never interferes with the session. The
one thing it will not do is drop an event silently — an unparseable payload is
recorded verbatim under `event_raw` rather than discarded.

For a monorepo parent run with an active child, the event is written twice: once
to that child's run dir so each project keeps a self-contained trail, and once to
the parent run dir annotated with the child name for cross-project visibility.

Replaces the former workflow-audit.sh, which shelled out to python3 twice per
event (three times with an active child) and derived the child name from path
basenames instead of the parent ledger.
"""

import json
import os
import sys
from datetime import datetime, timezone

# Set before importing the shared module so an import never creates a
# __pycache__ directory inside .claude/hooks/.
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import workflow_scope  # noqa: E402  (path setup must precede this import)

LOG_NAME = "tool-events.jsonl"


def append_event(log_dir, record):
    """Append one JSONL record, skipping silently if the directory is gone."""
    if not log_dir or not os.path.isdir(log_dir):
        return
    try:
        with open(os.path.join(log_dir, LOG_NAME), "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, separators=(",", ":")) + "\n")
    except OSError as error:
        print(f"workflow audit: could not write {LOG_NAME}: {error}", file=sys.stderr)


def main():
    project_dir = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    scope = workflow_scope.resolve(project_dir)

    # No active run means nothing to audit.
    if not scope.run_dir:
        return

    raw = sys.stdin.read()
    try:
        event = json.loads(raw)
        payload = {"event": event}
    except ValueError:
        # Never lose an event just because it did not parse.
        payload = {"event_raw": raw}

    record = {"timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    record.update(payload)

    if scope.child_run_dir:
        append_event(scope.child_run_dir, record)
        parent_record = dict(record)
        parent_record["child"] = scope.child_name
        append_event(scope.run_dir, parent_record)
    else:
        append_event(scope.run_dir, record)


if __name__ == "__main__":
    try:
        main()
    except BaseException as error:  # noqa: BLE001 - an audit failure must never break a session
        print(f"workflow audit: {error}", file=sys.stderr)
