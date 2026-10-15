# Disciplined Workflow — FAQ

This repository uses a **disciplined, human-gated delivery workflow**. Its whole point
is that an AI never edits your source code until a human has explicitly approved a
written plan, and that the change is then verified and reviewed by *independent* agents
that are not allowed to fix things. Work happens in small, bounded iterations called
**runs**.

> **Read this first:** `.agent-workflow/instructions.md` (the non-negotiable rules) and
> `.agent-workflow/config.yml` (the tunable knobs). This FAQ explains the *why* and the
> *how*; those two files are the authority.

---

## Getting started

### What is this workflow and why would I use it?

It's a fixed pipeline of phases — recap → plan → **approval** → execute → retest →
review → changelog → complete — where every source change must pass a human approval
gate and then survive independent verification and review. You use it when you want
strong guarantees that nothing ships unplanned, untested, or unreviewed. The rules are
actively enforced by hooks (see "What can the AI never do here?"), not just by
convention.

### What do I run first?

`/workflow-init new` or `/workflow-init existing` (one time per repository). This creates
the missing `.agent-workflow/` scaffolding and writes `project-profile.json` from
observed facts. It never overwrites your existing requirements, architecture, profile,
or user files without approval (`.claude/commands/workflow-init.md`).

### Do I have to install this in every repository?

No. The workflow has two halves that resolve independently, so the code can be installed
once and shared:

```bash
./install.sh --global                    # ~/.claude — honours CLAUDE_CONFIG_DIR
./install.sh /path/to/repo --state-only  # per repo — writes no .claude/
```

`--global` writes phase agents, commands, hooks, and a hooks-only `settings.json` at user
level and touches no project files. `--state-only` writes only `.agent-workflow/`, the
`CLAUDE.md` section, and the `.gitignore` entries. The full per-repo install still works
exactly as before and remains the default.

Installing globally does not police your other repositories. The guard resolves
`.agent-workflow/` from the project directory, and a project without one is not a workflow
project: the hook returns immediately, including its always-on protected-path and
destructive-command rules. That is also why the user-level `settings.json` carries no
`permissions.deny` list — a `deny` entry applies to every project unconditionally, while
the guard's equivalent rules know which projects are initialized.

### How do I install this in a monorepo?

Each child project needs its **own `.agent-workflow/` state** — its profile, config, runs,
and changelog all live under the child directory, and the parent only registers the
children in `mono.yml`. The runtime adapter does *not* need duplicating, because a child's
own hooks are inert during a parent session (all enforcement comes from the root guard via
`active_child`). So:

```bash
./install.sh --global
./install.sh /repo/mono     --state-only    # parent root: also gets mono.yml
./install.sh /repo/mono/api --state-only    # each child
./install.sh /repo/mono/web --state-only
# then, from the monorepo root:
/workflow-mono-init existing
```

`/workflow-mono-init` discovers children by looking for `.agent-workflow/project-profile.json`
in the subdirectories, including one level down through container dirs like `packages/`.
Anything deeper, or oddly placed, has to be added to `mono.yml` by hand — the `path` field
accepts any nested path relative to the root.

The pre-existing shape — a full install in each child plus one at the root — still works.
Just don't run both shapes in one repository: two levels of hooks means every tool event is
audited twice.

### Can I run the workflow from inside one monorepo child?

Yes. Start the session in the child directory and use the ordinary commands: the child has
its own `.agent-workflow/`, so `/workflow-plan` and `/workflow-execute` resolve everything
against that child, and the guard enforces its `approved_files` relative to it.

One thing is checked for you. `.agent-workflow/current-run` is a mutex only inside the
directory that holds it, so a child session cannot see that the monorepo root is already
mid-run over that same child — both runs would be separately approved and separately
enforced against the same files. `/workflow-plan`, `/workflow-execute`, and
`/workflow-resume` therefore also check the enclosing directories and refuse to start while
an ancestor repository has a non-complete run. If you hit that refusal, continue the parent
run from the root instead.

Recap and Plan also fall back to the monorepo root's `requirements/` and `architecture/`
when the child has none of its own, so shared durable context is still used when you work
from inside a child.

### What's the difference between `new` and `existing` init mode?

- **`existing`** inspects your manifests, lockfiles, CI, test locations, and Git state,
  then records what it *observed* into `project-profile.json`. Unknown commands are
  recorded as `null` — it will not guess or run install/build/test commands. It also
  checks `.agent-workflow/architecture/`: if that directory has no files beyond
  `README.md`, init seeds concise requirements and architecture context for future runs;
  if real architecture files already exist, init leaves them alone.
- **`new`** creates a `requirements/requirements.md` from the template (if absent) and
  records `mode: new`.

### What's the very first thing I should do after init?

Check `.agent-workflow/project-profile.json` and fill in the real commands. After
`/workflow-init`, any command it couldn't determine (install, lint, typecheck, unit,
build, etc.) is recorded as `null` rather than guessed. The retest phase runs those
commands to verify your change deterministically — if a command is still `null`,
verification has nothing to run and will likely come back `blocked`. Populate the ones
you actually use before your first real run.

---

## The core loop

### What are the phases?

`recap` → `plan` → `approval` → `execute` → `retest` → `review` → `changelog` →
`complete`, with a `repair` branch if verification or review fails:

```
recap → plan → [APPROVAL GATE] → execute → retest → review → changelog → complete
                     ↑                        ↓ fail / repair-required
                     └────── repair ←─────────┘
              /workflow-repair <run-id>   — same run, reuses recap.md,
                                            scoped plan, NEW approval

                                          ↓ blocked  (verification could not run)
                             /workflow-resume <run-id> re-runs retest in place
                             once the prerequisite exists — no new plan, no new approval
```

`repair` is a branch, not a dead end: the run stays the same run. `/workflow-repair` reuses
that run's `recap.md`, archives the failed pass under `attempts/<n>/`, and produces a
`repair-plan-<n>.md` scoped to the recorded failures, which you approve on its own before
Execute runs again. `repair.max_attempts` (default `2`) bounds the cycles.

The allowed phases and statuses are defined in `.agent-workflow/run-state.schema.json`.

### What's the normal command sequence?

1. `/workflow-plan <describe your task>` — runs recap + plan and stops at the approval
   gate. **No source code is touched.**
2. Read `.agent-workflow/runs/<run-id>/plan.md` — this is what you're approving.
3. `/workflow-execute <run-id>` — only after you approve. This runs execute → retest →
   review → changelog automatically.

Anytime: `/workflow-status <run-id>` (read-only summary) and
`/workflow-resume <run-id>` (do only the safe next action). If retest or review fails:
4. `/workflow-repair <run-id>` — plans the fix inside the same run and stops at a fresh
   approval gate. Then `/workflow-execute <run-id>` again.

### What is a "run"?

A run is **one bounded iteration**: one standalone feature, or at most two tightly
coupled changes (`.claude/agents/workflow-plan.md`). Each run gets its own directory,
`.agent-workflow/runs/<run-id>/`, holding `task.md`, `recap.md`, `plan.md`,
`execution.md`, `retest.json`, `review.md`, the changelog, `state.json`, and a
`tool-events.jsonl` audit trail (`.agent-workflow/instructions.md`).

### How big can one run be?

Deliberately small. The plan agent rejects scope it can't test in a single iteration,
and `config.yml` caps it with `max_features_per_iteration: 2`. If your idea is bigger
than that, it becomes several sequential runs (see "How does it handle work that would
span dozens of sprints?").

---

## The approval gate

### Why can't the AI just start coding?

Because rule #1 is: *a plan must be reviewed and explicitly approved by a human before
implementation* (`.agent-workflow/instructions.md`). The `/workflow-plan` command
produces the plan and then **stops** — it will not invoke execute or infer approval.

### Why isn't "looks good" in chat enough?

Approval must unambiguously name the specific run. `/workflow-execute` requires the run
to be in `phase: "approval"` / `status: "awaiting-human-approval"` and asks you to
explicitly confirm; "a prior chat message is not approval unless it unambiguously names
this run" (`.claude/commands/workflow-execute.md`). This prevents a casual comment from
being treated as a go-ahead.

### What exactly am I approving?

The **Files table** in `plan.md`. Every path listed there (with a `Create`, `Modify`, or
`Delete` action) is extracted into `approved_files` in `state.json`, and during execute
the guard hook **blocks any write to a path that isn't on that list**
(`.claude/hooks/workflow-guard.py`). So approving the plan is literally approving the
exact set of files the AI may edit.

---

## Verification & safety

### What's the difference between retest and review?

- **Retest** independently *runs* the checks (format/lint/typecheck/unit/build/e2e, and a
  real browser when required) and returns a machine verdict: `pass`, `fail`, or `blocked`.
- **Review** independently *reads* the plan, diff, and evidence and judges for
  regressions, security/authorization errors, data-loss risk, untested acceptance
  criteria, and scope creep, returning `pass` or `repair-required`.

Both are **read-only** and independent from execute — neither is allowed to repair the
implementation (`.agent-workflow/instructions.md`, rule #3).

### What happens when tests fail?

The run moves to the `repair` phase, the failures are saved to `repair.md`, and it
**stops** — no changelog, no "complete." You still cannot patch in place: a repair changes
scope, so it needs its own plan and its own approval (instructions rule #4).

What it does *not* need is a whole new run. `/workflow-repair <run-id>` stays inside the
failed run: it reuses that run's `recap.md` (Recap is **not** re-run), copies the failed
pass's `execution.md`, `retest.json`, `review.md`, `changed-files.json`, `repair.md`, and
plan into `attempts/<n>/`, then asks the plan agent for a `repair-plan-<n>.md` scoped to
the recorded failures only — every file in its table justified by a specific failure. It
rebuilds `approved_files` from that table, re-attaches the verification contract (which may
add checks but may never drop the one that failed), and parks the run at
`approval` / `awaiting-human-approval` with `repair_attempt` incremented. You review that
plan and run `/workflow-execute <run-id>` again if you approve it.

The run keeps its single `baseline.json`, so the final `changed-files.json` and changelog
describe everything the run changed, not just the last pass. `repair.max_attempts`
(default `2`) caps the cycles: past it, the run really does need re-planning from scratch
via `/workflow-plan`.

### What is "blocked" and how is it different from "fail"?

- **`fail`** = a real regression or a failed requirement was observed.
- **`blocked`** = required verification *could not run* (e.g. no configured test command,
  or the app couldn't be started with a known-safe dev command).

Crucially, **`blocked` never counts as a pass** (`.claude/agents/workflow-retest.md`;
instructions rule #4). This is the most common outcome when `project-profile.json`
commands are still `null`.

But `blocked` is not a repair, and it costs you nothing but the missing prerequisite. The
code is untouched and already approved, so there is no new scope to approve. Fill in the
`null` command, set `verification.base_url`, or point `browser.login` at your login file — you do
that yourself; the guard keeps the model out of those files mid-verification — then run
`/workflow-resume <run-id>` and **retest re-runs in place, with no new plan and no new
approval**. Resume allows that only when `changed-files.json` shows no
`unexpected_changes`, its `workflow_changed` set is unchanged from the blocked pass, and
nothing outside `config.yml`, `project-profile.json`, and the resolved login file was
edited. If a source file changed, it is a repair
instead — go to `/workflow-repair`. A blocked attempt does not consume a repair attempt.

### When does a real browser check run?

When the approved change matches any trigger in `config.yml` → `browser_required_when`:
a **UI change**, an **API/route change**, an **auth/authorization change**, or **three or
more source files changed**. Retest then drives the `agent-browser` CLI against `config.yml` →
`verification.base_url`, running a happy path plus one edge/error path. If `base_url` is
null, or there's no safe configured dev command to start the app, the browser check is
marked `blocked` rather than invented (`.claude/agents/workflow-retest.md`).

### My project already has its own browser tests and login. Will the workflow fight it?

No. The workflow assumes nothing about how your app logs in or how you write browser tests;
it reads `project-profile.json` → `browser`, which `/workflow-init existing` fills from what
it finds in the repository (`instructions.md` §Browser Checks):

```json
"browser": {
  "login": ".claude/skills/login-dev/SKILL.md",
  "runner": "project",
  "exemplar": "e2e/checkout.spec.ts",
  "run_command": "npx playwright test {file}",
  "scenarios_dir": "specs/tests"
}
```

- `login` points at whatever already describes your login — a skill with any name, a doc, or
  your e2e suite's auth setup. Leave it `null` and retest falls back to
  `.claude/skills/smoke-login/SKILL.md`, then to no login.
- `runner: project` makes the reproducible test a spec in *your* framework, modelled on
  `exemplar` and run with `run_command`. `runner: agent-browser` (the default) writes the
  shell script described below.
- `scenarios_dir` points at the directory where you already keep Markdown feature scenarios.
  Leave it `null` and they go in `.agent-workflow/tests/` (see "Where do my feature scenarios
  live?").

Retest itself always drives the approved scenarios with `agent-browser` as an independent
check; your project's test runs alongside it, never instead of it. If your profile predates
the `browser` block, `/workflow-init existing` offers to add just that key, or you can write it
yourself.

### Where do my feature scenarios live?

Every run with a required browser check creates or updates **one Markdown scenario file per
feature**: numbered steps, each with an **Expected** result, written from
`.agent-workflow/templates/test-scenario.md`. It lives in `project-profile.json` →
`browser.scenarios_dir`, or `.agent-workflow/tests/` when that is `null`. It stays after the
run ends, so the directory becomes a catalogue of every user-visible flow you have shipped
(`instructions.md` §Feature scenarios).

- **You approve it like any other file.** The plan names it as the contract's
  `scenario_file` and lists it in the Files table. The verification hook refuses a required
  browser check that has no scenario file, so the convention can't quietly lapse.
- **Retest drives it.** Retest follows the file's steps in a real browser, and its evidence
  names the file, scenario, and step.
- **Earlier scenarios become regression checks.** The plan may also list existing scenario
  files the change could break under `regression_scenarios`, at most
  `verification.max_regression_scenarios` (default `3`). Retest replays them, and a broken
  older flow fails the run.
- **They are safe to commit and to replay alone.** A scenario logs in by following your login
  file and names credentials only as environment variables, never values. Each scenario sets
  up its own state, so one failure never cascades into the next.

The scenario file is the readable specification. The reproducible test below is its
deterministic companion, for CI and for running without an agent.

### Can I re-run the browser check myself, without an agent?

Yes, when your project has somewhere to put the test. With `runner: project`, the plan lists a
new spec beside your existing ones, and you run it the way you run any other. With
`runner: agent-browser` and a non-empty `project-profile.json` → `test_locations`, the plan lists
one script path inside your existing test structure. Either way you approve the path at the normal
gate, `execute` writes it, and `retest` runs it alongside its own checks — so the test you are
handed is one that has actually passed.

Run the `agent-browser` script headless, or watch it drive:

    ./e2e/login-smoke.sh
    ./e2e/login-smoke.sh --headed

It is a plain `agent-browser` shell script with no agent involved. Two properties make it
reproducible: it addresses elements semantically (`find label "Password" fill ...`) rather than
by `@eN` snapshot refs, which belong to a single live session and resolve to nothing later; and
it reads credentials from environment variables, so no secret is committed. It asserts every
step under `set -euo pipefail`, so a regression exits non-zero.

If your project has no test directory, or a `project` runner has no `exemplar` or
`run_command`, no test is written — the workflow does not invent a place or a command for
one, and the browser check still runs normally.

### How does the smoke test log into my app?

**It follows a file you point it at.** There is no login configuration in `config.yml`,
and the workflow does not handle credentials — it never declares, checks, prompts for,
resolves, or transports them.

If your project already describes its login — a skill under any name, a doc, an e2e auth
setup — set `project-profile.json` → `browser.login` to that file. That's the whole setup.
If it doesn't, write one from the template:

```
cp .agent-workflow/templates/smoke-login.SKILL.md \
   .claude/skills/smoke-login/SKILL.md
```

and rewrite it for your app. That path is the fallback retest looks for when `browser.login`
is unset; save it elsewhere and set `browser.login` if you prefer. The **resolved file's
existence is the switch**: if one resolves and a browser check runs, retest reads it and
follows it; if none does, retest drives the scenarios unauthenticated.

Nothing in that file is parsed. There is no schema, no required section, and no key the
workflow looks for — it is instructions for the agent doing the testing, so anything you
can describe works: a tenant or workspace field, a two-stage form, an OTP step, an API
token seeded into `localStorage` for an app with no user at all, or an SSO login you
declare unautomatable so the check reports `blocked` instead of an agent flailing at it.
This is deliberate: no config schema can cover every way an app authenticates, and "how do
I log into *this* app" is prose, not schema.

Two rules that do matter:

- **Never put a literal secret in the login file.** It is committed repository text and is
  *not* covered by the `.env` / `**/secrets/**` read denials. Name where a value comes from
  — an env var, a password-manager CLI, a file outside the repo — never the value.
- **`settings.json` denies `Read(.env)`, `Read(.env.*)`, `Read(**/.env*)`, and
  `Read(**/secrets/**)`.** A skill that tells the agent to read a credential from one of
  those paths is refused by the harness, and the smoke test reports `blocked`.

Nothing is stored: credential values are never written to `state.json`, the plan, the
execution report, `retest.json`, or the repo, and never echoed through a logged tool.
The audit hook (`tool-events.jsonl`) records `Bash` input and output verbatim, and
`agent-browser` is a shell command, so the safety comes from HOW the value is passed: retest
references it as an unexpanded shell variable (`agent-browser fill @e2 "$WORKFLOW_TEST_PASSWORD"`),
which the shell expands inside the command, so only the variable name is ever recorded — and the
agent never handles the value itself. Provided the skill follows that rule and never `echo`s a
credential, the password does not land in the audit log. `agent-browser`'s credential vault
(`auth save --password-stdin`, then `auth login <name>`) avoids referencing the secret at all. Use **test-only,
non-production** accounts. If the login can't be completed, the browser check is `blocked`
(never a pass), naming exactly what was missing.

Retest *reads* this file rather than invoking it, even when it is a skill, so `skills.retest` stays empty and the
recommendation to keep the verifier phases skill-free still holds — see
"How do I set up which skills a phase is allowed to use?" below.

### What can the AI never do here?

The guard hook (`.claude/hooks/workflow-guard.py`) and `settings.json` permissions
actively **deny**, not merely discourage:

- Destructive/remote shell: `git push/reset/clean/checkout/restore/commit/rebase/merge`,
  `rm -rf`, `sudo`, and `curl … | sh` / `wget … | sh` pipes.
- **Writes outside the approved plan** during execute.
- **Writes at all** during any phase that is not execute or changelog — recap, plan,
  approval, retest, review, and `repair` — as well as any phase the guard does not
  recognize. Only run artifacts under `.agent-workflow/runs/` may be written.
- Reading **or** editing paths matched by `protected_paths` from `config.yml` — a
  configurable list of globs enforced by the guard for Claude file tools, shipping with
  `.env`, `**/.env`, `.env.prod*`, and `secrets/**` protected by default. A per-project
  install also denies `Read(.env)` through `settings.json` permissions; the guard rule is
  what carries that protection under a user-level install, and it additionally honours each
  project's own `protected_paths`.

The guard **fails closed**. If it cannot determine the approved scope — `state.json`
missing or malformed, `current-run` holding an unusable run id, a `repository_root` that
resolves outside the project, a monorepo child whose state cannot be read, or python3
absent entirely — it restricts writes to run artifacts rather than allowing them. The one
deliberately permissive case is a repository with no active run (or a run whose phase is
`complete`), so ordinary work between runs is unaffected; `protected_paths` and the
destructive-shell rules still apply there.

A directory with **no `.agent-workflow/` at all** is a separate case: it is not a workflow
project, so the guard stands down entirely, always-on rules included. That is what keeps a
user-level install from policing every repository on the machine, and it is distinct from an
initialized project between runs, where the always-on rules do apply.

It also must preserve your pre-existing working-tree changes — no reset, restore, clean,
amend, push, deploy, or credential changes (instructions rule #5).

### Can a workflow phase use a Claude Code Skill?

**Any phase can, if you opt it in — but the default and recommendation is `execute` only.**
Each phase has its own allowlist under the `skills` map in `.agent-workflow/config.yml`
(`skills.recap`, `skills.plan`, `skills.execute`, `skills.retest`, `skills.review`,
`skills.changelog`). Every list ships empty, so out of the box no phase invokes any skill —
identical to the original behavior. A phase may invoke only the skills named under its own
key. `Agent` stays blocked in every phase regardless.

**Why we recommend enabling skills for `execute` only** (and leaving the other lists empty):
`execute` is the one phase whose job is to *change code*, so a skill there just helps it
carry out the plan you already approved — and it still can't exceed that plan, because every
write passes the guard's `approved_files` check. The other phases are valuable precisely
because they are narrow: `recap`, `plan`, `retest`, and `review` are read-only fact-finders
and *independent* verifiers, and `changelog` writes a single file. A skill that auto-triggers
inside one of them can pull in extra behavior that blurs that boundary — most importantly, a
verifier (`retest`/`review`) that starts "helping" fix things is no longer an independent
check, which defeats the purpose of having a separate verification phase. Enabling those
phases is fully supported so you can decide for yourself; we just don't recommend it.

So you have three postures, all valid:
- **None** (ship default): every list empty — no phase uses skills.
- **Execute only** (recommended): populate `skills.execute`, leave the rest empty.
- **Everywhere / any subset**: populate whichever phase keys you want.

Note the gating is **soft**: it relies on each phase agent obeying its own list, not on the
guard hook. The guard's matcher covers only `Bash`/`Edit`/`Write`/`NotebookEdit`, so it never
intercepts `Skill` calls — though anything a skill *does* (writes, commands) still passes
through the guard's approved-file and destructive-command checks, so a skill can never let a
read-only phase write or let execute touch an unapproved file. See `instructions.md` §Skills.
If you want hard enforcement of the allowlist itself, add `Skill` to the guard matcher in
`settings.json` and have `workflow-guard.py` check the requested skill against `skills.<phase>`.

### How do I set up which skills a phase is allowed to use?

Skills are opt-in per project through the `skills` map in `.agent-workflow/config.yml`.
Each phase has its own list, all shipping empty (so no phase uses skills by default). To
allow a skill for a phase, list it by name under that phase — a skill's name is its
directory under `.claude/skills/<name>/SKILL.md`.

**1. Confirm the skill exists in the project.** Its folder must be present:

```
.claude/skills/
├── simplify/
│   └── SKILL.md
└── dataviz/
    └── SKILL.md
```

**2. Add the skill name(s) under the phase(s) you want.** Edit `.agent-workflow/config.yml`.

The **recommended** setup — skills for `execute` only, everything else empty:

```yaml
skills:
  recap: []
  plan: []
  execute:                        # only execute may use skills
    - simplify
    - dataviz
  retest: []
  review: []
  changelog: []
```

(The inline form `execute: [simplify, dataviz]` is equivalent.) Use the exact directory
name — `simplify`, not `/simplify` or `simplify/SKILL.md`.

If you deliberately want a skill in another phase — say a house-style skill during planning
— add it under that phase's key instead (see the caution below first):

```yaml
skills:
  plan:
    - house-style
  execute:
    - simplify
```

**3. That's it.** Each phase run reads its own list and may invoke only the skills named
there; any other skill is off-limits. To turn a phase's skills back off, empty its list
(`execute: []`).

**Which phases should you enable?** Three valid postures:

| Posture | Config | When |
|---|---|---|
| None (default) | every list empty | you don't use skills, or want maximum determinism |
| **Execute only (recommended)** | populate `skills.execute` only | you want skills to help *implement* the approved plan |
| Everywhere / any subset | populate any phase keys | you have a specific reason to run skills in other phases |

We recommend **execute only**. Execute is the sole phase meant to change code, so a skill
there just helps it carry out the plan you already approved, and it still cannot exceed that
plan (writes go through the guard's `approved_files` check). The read-only and reporting
phases (`recap`, `plan`, `retest`, `review`, `changelog`) earn their trust by being narrow;
letting a skill auto-trigger inside a verifier like `retest` or `review` turns an independent
check into one that "helps," which is exactly what the separate verification phase exists to
prevent. Enabling them is supported — it's your call — we just don't recommend it. See
`instructions.md` §Skills for the full rationale.

Notes:
- Gating is **soft** (each agent obeys its own list; it is not hook-enforced). Don't rely on
  it as a security boundary — see the previous question for the hard-enforcement path. A
  skill still can't make a read-only phase write or make execute touch an unapproved file,
  because the guard governs the writes/commands a skill produces.
- `config.yml` is user-editable and preserved across `install.sh` updates, so your selection
  is not overwritten when you update the workflow. On update, any phase keys missing from
  your file are added (empty) by the config merge.

### I have a skill that encodes house rules (e.g. how we write migrations). How do I actually use it in a run?

You, in the normal session, can invoke it anytime outside a phase — before
`/workflow-plan`, or between runs. There are two ways to get its guidance *into* a run:

- **As reference material (no config needed, works today).** Ask `/workflow-plan` to read
  `.claude/skills/<name>/SKILL.md` (it has `Read`/`Glob`/`Grep`) and write the relevant
  steps directly into the plan's `## Implementation Steps`. `workflow-execute` then follows
  that plan text. This keeps the skill's *content* in the run without any phase invoking the
  skill mechanism, and it's the lightest-touch option.
- **By letting execute invoke the skill directly.** Add the skill to `skills.execute` in
  `config.yml` (see "How do I set up which skills a phase is allowed to use?"). Use this when
  the skill does real work during implementation, not just supplies guidance.

### Where do I put a brand-new skill, and does the workflow track it?

Same place as any Claude Code project: `.claude/skills/<name>/SKILL.md`. The workflow has
no special handling for skills as a category — if the task is literally "add this skill,"
list its files under the plan's `## Files` table with `Create`/`Modify`/`Delete` like any
other repository file.

### Can a phase use an MCP server?

Yes, for **reading**, when the project opts in through the `mcp` map in
`.agent-workflow/config.yml`. This checkout enables Atlassian for both planning phases,
claude-design for `plan`, and open-pencil for the four phases that may need to read a
design, and leaves the rest empty:

```yaml
mcp:
  plan: [atlassian, claude-design, open-pencil]
  mono_plan: [atlassian, open-pencil]
  execute: [open-pencil]
  retest: [open-pencil]
```

The shipped Atlassian allowlist covers Jira and Confluence reads/searches only. It omits
all create, edit, comment, transition, and other mutation tools. It also omits Atlassian
tools whose single interface mixes read and write actions, because the agent permission
gate operates at tool granularity rather than inspecting tool arguments.

The open-pencil allowlist follows the same rule and is inspection only: `describe`, the
`get_*`, `list_*`, `find_*`, `query_*`, and `analyze_*` families, `render`, and `open_file`.
Every tool that changes a document — create, set, update, delete, clone, group, arrange,
boolean, path, import, insert, `save_file` — is denied by name, and so are the `export_*`
tools (they write files outside the guard) and the selection, `switch_page`, and viewport
tools (they move a canvas a human is working in). `execute` gets the same read-only set as
the planners: it may look at the design it is implementing, but the code still lands through
`Edit`/`Write` against `approved_files`.

`retest`'s browser access is separate: `agent-browser` is a CLI it runs through `Bash`, not an
MCP server, so it needs no `mcp` entry, exactly as the login file needs no `skills` entry. That one
is gated hard rather than softly — `workflow-guard.py` denies the command in every phase but
`retest`.

**Reads only, and that limit is not negotiable per project.** No phase may create, write,
delete, share, or publish through an MCP tool. The reason is the hooks: both the guard
(`PreToolUse`) and the audit hook (`PostToolUse`) are registered against the matcher
`Bash|Edit|Write|NotebookEdit`, so an MCP call matches neither. An MCP write would be
unchecked by the guard *and* missing from `tool-events.jsonl`, which is the run's own record
of what happened. A read that goes unrecorded changes nothing; a write that goes unrecorded
puts a phase outside the evidence trail the whole approval model rests on. So if you grep
`tool-events.jsonl` for MCP activity and find none, that is expected — not a bug.

**Widening MCP access is a change to the workflow, not a config edit.** `config.yml` records
which servers a phase may use, but the enforceable gate is the `tools:` allowlist in the
phase agent's frontmatter, which names permitted MCP tools one by one. `install.sh`
updates `.claude/agents/` on every update (`.claude/` is the tool itself) and backs up
changed managed files in place as `<file>.bak`, while preserving and key-merging
`config.yml` — so a hand-edited agent frontmatter is still replaced on the next update,
but the pre-update copy remains beside it. To add a server, add its read-only tools to the
shipped agent and send a patch.

If a listed server is not connected in the session, its tools are absent and the phase
carries on without them, noting the gap — a plan records it under `## Risks And Decisions`.
That is not `blocked`; only verification that must run and cannot is blocked.

---

## State, memory & scale

### Where does run state live?

In `.agent-workflow/runs/<run-id>/state.json`, validated against
`run-state.schema.json`. It tracks `run_id`, `phase`, `status`, `task_file`,
`approved_files`, `repository_root`, and timestamps. The active run is pointed to by
`.agent-workflow/current-run`, which the hooks read to enforce the current phase.

### Can I start multiple workflow tasks at once?

**No — not from the same repository root.** This workflow has one active run pointer,
`.agent-workflow/current-run`, and both `/workflow-plan` and `/workflow-mono-plan` must
refuse to create a new run while that pointer names any non-complete run. Use
`/workflow-status <run-id>` or `/workflow-resume <run-id>` to finish or unblock the
active run before starting another.

For monorepos, parent orchestration is also deliberately sequential: one parent run may
touch multiple children, but `/workflow-mono-execute` activates and verifies one child at
a time through the single `active_child` field. The workflow does not implement
child-scoped or file-scoped concurrent locking. If you need true parallel work, run
separate sessions from independent child project roots that each have their own workflow
state, not through one parent orchestration run.

Those child sessions are not fully independent, though, and the workflow enforces the
difference: a child session refuses to start a run while an enclosing repository has a
non-complete run of its own, because the parent's Execute phase writes to the very files
the child run would claim. Parallel child work is safe only while the root is idle.

### What if a project has no requirements or architecture docs?

The workflow does not require those files to exist before planning. Instead, Recap and
Mono Recap must include a compact `## Durable Context Used`: at most a few bullets of
paths and requirement IDs.

That section cites requirement IDs and architecture files when present. When they are
missing, Recap must say so explicitly and cite fallback evidence such as
`project-profile.json`, source files, tests, public APIs/routes, and recent changelogs.
For monorepos, Mono Recap checks each child first, then root workflow context, before
falling back to observed child evidence.

Discovery happens only once. Plan consumes the recap's section and records the mapping in
`## Requirement Traceability`; Execute and Review read only the files that plan cites, and
none of them re-report durable context.

### When I start a fresh run, does the agent read other run directories?

**No.** Runs are isolated. The recap and plan phases read only the *current* run's
artifacts plus `instructions.md`, `config.yml`, `requirements/`, relevant `architecture/`
docs, and **at most the latest 3 changelogs** (`recent_changelogs: 3`, which live in
`.agent-workflow/changelog/`, not in `runs/`). Sibling `runs/<other-id>/` directories are
never swept, so accumulating many of them won't confuse or slow a new run — they're
simply ignored (`.claude/agents/workflow-recap.md`).

### Does this workflow create a `sprints` directory?

**No.** There is no "sprint" concept anywhere in the workflow. The only directories it
creates under `.agent-workflow/` are `runs/<run-id>/`, `changelog/`, and the init
scaffolding (`requirements/`, `architecture/`, `tests/`). The unit of work is a **run**,
not a sprint.

### How does it handle work that would span dozens of "sprints"?

You **chain many small runs**. The workflow will *not* auto-decompose an epic, track
cross-run dependencies, or give you a burndown — that sequencing is your job. Continuity
flows through exactly three channels:

1. **`requirements/requirements.md`** — the durable backlog / roadmap. Give each item a
   `REQ-###` id; the plan phase does "Requirement Traceability" back to these ids.
2. **Changelogs** — each completed run writes one, including a "What Should Be Done Next"
   section. Recap reads the latest 3, so this is the short-term handoff between runs.
3. **The `## Deferred Work` section** of each plan — where cut scope is parked.

Practical tip: keep `requirements.md` and `architecture/` current — they are the *only*
long-term memory, since changelog visibility is bounded to 3. If you want each new run to
see more history, raise `recent_changelogs` in `config.yml`.

### Does the workflow analyze my codebase and generate documentation for future runs?

Partly. Init can seed durable context for an existing project when no architecture notes
exist yet, but normal workflow phases remain task-scoped. What it actually does is:

1. **Light factual profiling at init** (`existing` mode only): `/workflow-init existing`
   inspects manifests, lockfiles, CI, test locations, and Git state and writes
   `project-profile.json` **from observed facts only** — it records unknown commands as
   `null` and won't guess or run them (`.claude/commands/workflow-init.md`).
2. **One-time durable context seeding when architecture is empty**: if
   `.agent-workflow/architecture/` is absent, empty, or contains only `README.md`,
   `/workflow-init existing` also inspects the existing project, updates
   `.agent-workflow/requirements/requirements.md`, and creates concise architecture notes
   under `.agent-workflow/architecture/`. It preserves user-authored requirements content,
   cites inspected files, and does not change application code. If any non-README
   architecture file already exists, init preserves it and does not regenerate durable
   context.
3. **Per-run, task-scoped recap**: recap reads only "code and tests **relevant to the
   task**" and writes `recap.md` (`.claude/agents/workflow-recap.md`). It is scoped to the
   current task, not a repo-wide survey, and it lives in that run's directory — the next
   run does **not** read it.
4. **Changelogs**: the one artifact generated *for* future runs. Successful runs write an
   evidence-based entry to `changelog/`; the next run's recap reads the latest 3. It's a
   change log, not a codebase description.

The durable cross-run documentation is still intentionally bounded:
`requirements/`, `architecture/`, and changelogs. Init seeds the first two only when
architecture is otherwise empty; after that, maintain them deliberately as the project
evolves and fill in real `project-profile.json` commands before starting serious work.

### How do I check where a run stands, or resume an interrupted one?

- `/workflow-status <run-id>` — read-only summary: phase/status, approved scope,
  verification, review, changelog, and the next safe action.
- `/workflow-resume <run-id>` — inspects the run and does *only* the safe next step: shows
  the plan if awaiting approval, points you at `/workflow-repair` if in `repair`, names the
  missing prerequisite if `blocked` and re-runs retest in place once it exists, or continues
  an interrupted read-only phase after confirming no source changed.
- `/workflow-repair <run-id>` — for a run in `repair`: plans the fix inside that same run,
  reusing its recap, and stops at a fresh approval gate.

### What are the config knobs I can tune?

In `.agent-workflow/config.yml`:

- `context.recent_changelogs` (default `3`) — how many past changelogs a new run sees.
- `context.max_features_per_iteration` (default `2`) — the per-run scope cap.
- `verification.require_review` (default `true`) — whether Review must pass.
- `verification.base_url` (default `null`) — the URL the browser smoke test drives. Null
  means the browser check reports `blocked` rather than guessing an address.
- `verification.browser_required_when` — the four browser-check triggers.
- `verification.max_regression_scenarios` (default `3`) — how many existing feature
  scenarios one plan may select for retest to replay as regression. See "Where do my feature
  scenarios live?".
- `skills.<phase>` (all default empty) — per-phase allowlist of skills that phase may
  invoke. See "How do I set up which skills a phase is allowed to use?".
- `mcp.<phase>` — per-phase allowlist of MCP servers that phase may read from. `plan` ships
  with `[atlassian, claude-design, open-pencil]`, `mono_plan` with `[atlassian, open-pencil]`,
  `execute` and `retest` with `[open-pencil]`; `recap`, `review`, and `changelog` are empty.
  See "Can a phase use an MCP server?".
- `repair.max_attempts` (default `2`) — how many in-run repair passes one run may take
  before a brand-new run is required. Each pass still needs its own approval; this only
  bounds the loop. See "What happens when tests fail?".
- `protected_paths` — globs the workflow refuses to modify.

Smoke-test login and the project's browser-test harness are deliberately **not** config
knobs: they are project facts recorded in `project-profile.json` → `browser` (see "My project
already has its own browser tests and login" and "How does the smoke test log into my
app?").
