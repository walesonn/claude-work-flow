---
name: smoke-login
description: How to log into this app for the retest browser smoke test. Read by workflow-retest when a browser check is required and this file is the project's resolved login file.
---

<!--
TEMPLATE — only for a project that has no login description yet. Rewrite it for
your app, then delete these comments. Save it either:

- at `.claude/skills/smoke-login/SKILL.md`, the fallback retest looks for, or
- anywhere you like, e.g. under a name your team already uses, and point
  `.agent-workflow/project-profile.json` → `browser.login` at it.

If your project ALREADY describes its login — an existing skill under another
name, a doc, or an e2e suite's auth setup — do not copy this at all. Set
`browser.login` to that file instead.

The workflow does NOT parse this file. There is no schema, no required section,
and no key it looks for. It is instructions for the agent that runs the browser
smoke test, so write whatever that agent needs in order to log in. The headings
below are a suggested starting shape, not a contract.

The workflow does not handle credentials at all — it never declares, checks,
prompts for, resolves, or transports them. This file is the only place that tells
the testing agent what the login needs and where its values come from.

TWO RULES THAT DO MATTER:

1. Never put a literal secret in this file. It is committed repository text and
   is NOT covered by the `.env` / `**/secrets/**` read denials in
   `.claude/settings.json`. Name where a value comes from (an env var, your
   password manager's CLI, a local file outside the repo) — never the value.

2. `.claude/settings.json` denies `Read(.env)`, `Read(.env.*)`, `Read(**/.env*)`,
   and `Read(**/secrets/**)`. If you tell the agent to read a credential from one
   of those paths, the harness refuses it and the smoke test reports `blocked`.
   Point at something reachable instead.

If no login file resolves, retest drives its scenarios unauthenticated. If it
exists but the login cannot be completed, retest reports `blocked` — never `pass`.

Use a test-only, non-production account.
-->

## Credentials

The login needs:

- **Email** — from the `WORKFLOW_TEST_EMAIL` environment variable.
- **Password** — from the `WORKFLOW_TEST_PASSWORD` environment variable.

If either is unset, stop and report `blocked`, naming the variable that was missing.
Do not guess, invent, or reuse a credential from anywhere else.

## Steps

1. Navigate to `/login` (relative to `verification.base_url` in `.agent-workflow/config.yml`).
2. Fill the field labelled **Email address** with the email.
3. Fill the field labelled **Password** with the password.
4. Click the **Sign in** button.
5. Wait for navigation to settle.

Never write a literal credential value into a command. Reference it as an unexpanded shell
variable — `agent-browser fill @e2 "$WORKFLOW_TEST_PASSWORD"` — so the shell expands it inside
the command and only the variable NAME is recorded in `tool-events.jsonl`. Never `echo`, `cat`,
`printf`, or otherwise print a credential to stdout: the audit records Bash output as well as
input.

## Success Signal

You are logged in when the URL is `/dashboard` and the **Sign out** menu item is visible.
If you are still on `/login`, or an error banner is showing, the login failed — report
`blocked` with the visible error text. Do not retry more than twice.

## Stronger Alternative: The Credential Vault

`agent-browser` has its own encrypted credential vault, and it is the strongest option
available: the run never references the secret at all, not even by variable name.

A human runs this ONCE, out of band — never the workflow, and never inside a run:

    printf '%s' "$PASSWORD" | agent-browser auth save myapp \
      --url https://app.example.com/login --username someone@example.com --password-stdin

After that, this whole file's credential section collapses to a single step:

    agent-browser auth login myapp

The cost is that one-time setup, which has to happen on every machine that runs the smoke
test. Use the env-var form above when you would rather keep the test self-contained.

<!--
=============================================================================
OTHER LOGIN SHAPES — delete whichever you don't need
=============================================================================

--- Extra fields beyond user + password ---------------------------------------

## Credentials
- **Workspace slug** — `WORKFLOW_TEST_WORKSPACE` (not secret, but still keep it a
  variable so the file stays portable across environments).
- **Email** — `WORKFLOW_TEST_EMAIL`
- **Password** — `WORKFLOW_TEST_PASSWORD`

## Steps
1. Navigate to `/login`.
2. Fill **Workspace** with the workspace slug and click **Continue** — the form is
   two-stage and the password field does not render until the workspace resolves.
3. Fill **Email** and **Password**, then click **Sign in**.

--- Multi-step / OTP ----------------------------------------------------------

## Credentials
- **Phone** — `WORKFLOW_TEST_PHONE`
- **TOTP secret** — `WORKFLOW_TEST_TOTP_SECRET`. Generate the current 6-digit code
  with `oathtool --totp -b "$WORKFLOW_TEST_TOTP_SECRET"`.

Generate and consume the code in one command so neither the secret nor the code is
ever expanded into the audit log or printed as intermediate output:

    agent-browser fill @e3 "$(oathtool --totp -b "$WORKFLOW_TEST_TOTP_SECRET")"

That line is recorded verbatim, with nothing expanded. Splitting it in two — generating
the code, reading it back, then filling it — DOES put the code in `tool-events.jsonl`,
because the audit records Bash output too. A 30-second code is a small exposure, but
there is no reason to take it.

## Steps
1. Navigate to `/login`, fill **Phone**, click **Send code**.
2. Wait for the **Verification code** field to appear.
3. Fill it with the current code and click **Verify**.
4. If the code is rejected once, generate a fresh one and retry exactly once — codes
   expire in 30s and a stale code is the common cause.

--- Token-only, no user or password -------------------------------------------

## Credentials
- **API token** — `WORKFLOW_TEST_API_TOKEN`. This app has no login form; the SPA
  reads its token from `localStorage`.

## Steps
1. Navigate to the base URL (this will bounce to `/unauthorized` — expected).
2. Seed the token into `localStorage` under the key `app.auth.token`, feeding the
   expression through stdin so the token stays unexpanded in the logged command:

       printf 'localStorage.setItem("app.auth.token", "%s")' "$WORKFLOW_TEST_API_TOKEN" \
         | agent-browser eval --stdin

3. Reload. The app now boots authenticated.

## Success Signal
The **Unauthorized** page is gone and the main nav is rendered.

--- Not automatable (SSO, magic link, hardware key) ---------------------------

## Credentials
None available. This app authenticates through Okta SSO with a hardware key, which
cannot be driven from a browser automation session.

## Steps
Do not attempt to log in. Report `blocked` immediately with the reason: "login
requires Okta SSO + hardware key, which cannot be automated." Verify whatever is
reachable unauthenticated (public marketing pages, the login page rendering itself)
and list every scenario you could not reach under `untested`.

Prefer this over letting an agent flail at an unautomatable login: an honest
`blocked` is a real result, and `blocked` never becomes a passing run.
-->
