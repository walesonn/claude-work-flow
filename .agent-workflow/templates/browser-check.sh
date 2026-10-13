#!/usr/bin/env bash
#
# TEMPLATE — used when project-profile.json -> `browser.runner` is `agent-browser`
# (or absent). workflow-execute copies this into the project's own test
# directory, writes `login()` from the project's login file, fills in the
# approved `browser_scenarios`, then deletes these comments. A project whose
# runner is `project` never sees this file: its test follows `browser.exemplar`.
#
# This is the browser smoke check a HUMAN can re-run later without any AI. It
# reproduces exactly what the retest phase verified, using the `agent-browser`
# CLI. Run it headless in CI, or with --headed to watch it drive.
#
#   ./browser-check.sh            # headless (default)
#   ./browser-check.sh --headed   # visible browser
#
# THREE RULES THAT MAKE IT REPRODUCIBLE:
#
# 1. NEVER use `@eN` snapshot refs. They are assigned per snapshot and belong to
#    one live session — a later run gets "Unknown ref: e3". Address elements
#    semantically instead, which needs no prior snapshot:
#        agent-browser find label "Password" fill "..."
#        agent-browser find role button click --name "Sign in"
#        agent-browser find testid "submit" click
#    (Note the action comes BEFORE --name.)
#
# 2. NEVER write a literal credential. Reference an environment variable, so the
#    secret is not in the file, not in your shell history, and not in the audit
#    log. `${VAR:?message}` fails fast with a clear message when it is unset.
#    Use the variable names the project's login file names, not the ones below.
#
# 3. Assert every step. There is no `assert` verb: a failed action exits non-zero
#    on its own, and `set -e` turns that into a failed run. Use `wait --text` /
#    `wait --url` for outcomes and `is visible` for state. A script that cannot
#    fail is not a test.
#
set -euo pipefail

# --- Configuration ----------------------------------------------------------
# Keep this in step with `verification.base_url` in .agent-workflow/config.yml.
BASE_URL="${BASE_URL:-http://localhost:3000}"

# An isolated session, so this never disturbs a browser you already have open.
export AGENT_BROWSER_SESSION="${AGENT_BROWSER_SESSION:-browser-check}"

HEADED=""
[ "${1:-}" = "--headed" ] && HEADED="--headed"

cleanup() { agent-browser close --all >/dev/null 2>&1 || true; }
trap cleanup EXIT

# --- Preflight --------------------------------------------------------------
command -v agent-browser >/dev/null 2>&1 || {
  echo "agent-browser is not installed. Run: npm i -g agent-browser && agent-browser install" >&2
  exit 1
}
agent-browser doctor --offline --quick >/dev/null 2>&1 || {
  echo "agent-browser doctor reported a failure. Run 'agent-browser doctor' to see it." >&2
  exit 1
}

# --- Login ------------------------------------------------------------------
# REWRITE from the project's login file: project-profile.json -> `browser.login`,
# else .claude/skills/smoke-login/SKILL.md. The body below is only a worked
# example of a plain email + password form; no app is assumed to look like it.
# Credentials come from the env vars that file names. If the file uses the
# credential vault, this whole body is `agent-browser auth login <name>`.
# Delete this function and its calls if the app needs no login.
login() {
  agent-browser open $HEADED "$BASE_URL/login"
  agent-browser find label "Email address" fill "${WORKFLOW_TEST_EMAIL:?set WORKFLOW_TEST_EMAIL}"
  agent-browser find label "Password" fill "${WORKFLOW_TEST_PASSWORD:?set WORKFLOW_TEST_PASSWORD}"
  agent-browser find role button click --name "Sign in"
  # The login file's success signal, asserted.
  agent-browser wait --url "**/dashboard" --timeout 10000
}

# --- Scenario 1: <the approved happy path> ----------------------------------
echo "== Scenario 1: <happy path> =="
login
agent-browser find text "Sign out" >/dev/null
echo "   PASS: signed in and reached the dashboard"

# --- Scenario 2: <the approved error or edge path> --------------------------
echo "== Scenario 2: <error / edge path> =="
agent-browser open $HEADED "$BASE_URL/login"
agent-browser find label "Email address" fill "${WORKFLOW_TEST_EMAIL:?set WORKFLOW_TEST_EMAIL}"
agent-browser find label "Password" fill "definitely-not-the-password"
agent-browser find role button click --name "Sign in"
agent-browser wait --text "Invalid email or password" --timeout 10000
echo "   PASS: bad credentials are rejected"

echo
echo "ALL SCENARIOS PASSED"
