#!/usr/bin/env bash
#
# install.sh — Install the Disciplined Workflow into a Claude Code/OpenCode repo.
#
# Fetches the workflow from GitHub and copies the selected runtime adapter plus
# shared .agent-workflow state into a target repository,
# backing up replaced managed files in place as <file>.bak and SAFELY MERGING
# the files that commonly already exist there
# (.claude/settings.json, CLAUDE.md, .gitignore) instead of overwriting them.
# README.md is intentionally never copied — it documents the workflow repo and
# plays no functional role.
#
# Quick install (run inside the repo you want to add the workflow to):
#   curl -fsSL https://raw.githubusercontent.com/walesonn/claude-work-flow/refs/heads/master/install.sh | bash
#
# Or clone and run:
#   ./install.sh [target-repo-dir] [--platform claude|opencode|both]
#                [--force] [--dry-run] [--ref <branch|tag>]
#
#   target-repo-dir   Repo to install into (default: current directory).
#   --platform        Runtime adapter to install (default: claude).
#   --force           Refresh user-editable .agent-workflow files too.
#   --dry-run         Print what would happen without changing anything.
#   --ref <ref>       Branch or tag of the workflow to install (default: repo default).
#
set -euo pipefail

REPO_URL="https://github.com/walesonn/claude-work-flow"
REPO_SLUG="walesonn/claude-work-flow"
MARKER_BEGIN="<!-- BEGIN claude-work-flow (managed by install.sh) -->"
MARKER_END="<!-- END claude-work-flow (managed by install.sh) -->"
OPENCODE_MARKER_BEGIN="<!-- BEGIN agent-work-flow for OpenCode (managed by install.sh) -->"
OPENCODE_MARKER_END="<!-- END agent-work-flow for OpenCode (managed by install.sh) -->"

FORCE=0
DRY_RUN=0
REF=""
TARGET=""
PLATFORM="claude"

# ---- args -------------------------------------------------------------------
while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help)
      grep '^#' "$0" | sed 's/^# \{0,1\}//' | sed '1d'
      exit 0
      ;;
    --force)    FORCE=1; shift ;;
    --dry-run)  DRY_RUN=1; shift ;;
    --ref)
      [ $# -ge 2 ] || { echo "Error: --ref requires a value" >&2; exit 2; }
      REF="$2"; shift 2 ;;
    --platform)
      [ $# -ge 2 ] || { echo "Error: --platform requires a value" >&2; exit 2; }
      PLATFORM="$2"; shift 2 ;;
    -*)
      echo "Unknown option: $1" >&2; exit 2 ;;
    *)
      if [ -z "$TARGET" ]; then TARGET="$1"; else
        echo "Unexpected argument: $1" >&2; exit 2
      fi
      shift ;;
  esac
done

case "$PLATFORM" in
  claude)   WANT_CLAUDE=1; WANT_OPENCODE=0 ;;
  opencode) WANT_CLAUDE=0; WANT_OPENCODE=1 ;;
  both)     WANT_CLAUDE=1; WANT_OPENCODE=1 ;;
  *)
    echo "Error: --platform must be one of: claude, opencode, both (got: $PLATFORM)" >&2
    exit 2 ;;
esac

# Default target is the current directory (natural for `curl ... | bash`).
TARGET="${TARGET:-$PWD}"
if [ ! -d "$TARGET" ]; then
  echo "Error: target directory does not exist: $TARGET" >&2
  exit 1
fi
TARGET="$(cd "$TARGET" && pwd)"

# ---- helpers ----------------------------------------------------------------
say() { printf '%s\n' "$*"; }

# ---- preflight: required interpreters ---------------------------------------
# The workflow hooks are Python. workflow-guard.py enforces the human-approved
# plan and deliberately fails CLOSED when it cannot run, so installing without
# python3 would hand back a repository where every edit is blocked. Refuse the
# install and name the dependency instead of leaving that surprise behind.
if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 was not found on PATH, but the workflow hooks require it." >&2
  echo "       (workflow-guard.py enforces the approved plan; workflow-verification.py" >&2
  echo "        and workflow-changes.py gate approval and change attribution.)" >&2
  echo "       Install python3 (3.8 or newer) and re-run this installer." >&2
  exit 1
fi

if [ "$WANT_OPENCODE" -eq 1 ] && ! command -v opencode >/dev/null 2>&1; then
  echo "Warning: opencode was not found on PATH; files will be installed but runtime discovery cannot be checked." >&2
fi

# ---- fetch the workflow source from GitHub ---------------------------------
# Use a local checkout if the script is being run from inside the repo;
# otherwise download from GitHub into a temp dir.
# Resolve SCRIPT_DIR only when we were invoked from a real file on disk. Under a pipe
# (e.g. the `… | bash` one-liner) BASH_SOURCE is empty and $0 is the interpreter, which
# would make SCRIPT_DIR resolve to $PWD and misdetect an already-installed target repo as
# the workflow source — aborting every reinstall/update. An empty SCRIPT_DIR forces the
# GitHub download path below.
SELF="${BASH_SOURCE[0]:-}"
if [ -n "$SELF" ] && [ -f "$SELF" ]; then
  SCRIPT_DIR="$(cd "$(dirname "$SELF")" 2>/dev/null && pwd || echo "")"
else
  SCRIPT_DIR=""
fi
SOURCE_DIR=""
TMP_DIR=""
cleanup() { [ -n "$TMP_DIR" ] && rm -rf "$TMP_DIR"; return 0; }
trap cleanup EXIT

if [ -n "$SCRIPT_DIR" ] && [ -f "$SCRIPT_DIR/install.sh" ] && [ -d "$SCRIPT_DIR/.claude/agents" ] && [ -d "$SCRIPT_DIR/.agent-workflow" ] && [ -z "$REF" ]; then
  SOURCE_DIR="$SCRIPT_DIR"
  say "Using local workflow checkout: $SOURCE_DIR"
else
  TMP_DIR="$(mktemp -d)"
  say "Fetching workflow from $REPO_URL${REF:+ (ref: $REF)} ..."
  if command -v git >/dev/null 2>&1; then
    git clone --quiet --depth 1 ${REF:+--branch "$REF"} "$REPO_URL" "$TMP_DIR/src"
    SOURCE_DIR="$TMP_DIR/src"
  elif command -v curl >/dev/null 2>&1; then
    # Fall back to a tarball. With no --ref, the API redirect gives the default branch.
    if [ -n "$REF" ]; then
      TARBALL="https://codeload.github.com/$REPO_SLUG/tar.gz/refs/heads/$REF"
    else
      TARBALL="https://api.github.com/repos/$REPO_SLUG/tarball"
    fi
    curl -fsSL "$TARBALL" | tar -xz -C "$TMP_DIR"
    SOURCE_DIR="$(find "$TMP_DIR" -maxdepth 1 -type d -name '*claude-work-flow*' | head -n1)"
    [ -z "$SOURCE_DIR" ] && SOURCE_DIR="$(find "$TMP_DIR" -mindepth 1 -maxdepth 1 -type d | head -n1)"
  else
    echo "Error: need either 'git' or 'curl' to download the workflow." >&2
    exit 1
  fi
fi

if [ ! -d "$SOURCE_DIR/.claude/hooks" ] || [ ! -d "$SOURCE_DIR/.agent-workflow" ]; then
  echo "Error: fetched source doesn't look like the workflow repo: $SOURCE_DIR" >&2
  exit 1
fi
if [ "$WANT_CLAUDE" -eq 1 ] && { [ ! -d "$SOURCE_DIR/.claude/agents" ] || [ ! -d "$SOURCE_DIR/.claude/commands" ]; }; then
  echo "Error: fetched source has no Claude Code adapter: $SOURCE_DIR" >&2
  exit 1
fi
if [ "$WANT_OPENCODE" -eq 1 ] && [ ! -d "$SOURCE_DIR/.opencode" ]; then
  echo "Error: fetched source has no OpenCode adapter: $SOURCE_DIR" >&2
  exit 1
fi

if [ "$TARGET" = "$SOURCE_DIR" ]; then
  echo "Error: target is the workflow source itself. Choose a different repo." >&2
  exit 1
fi

say "Installing Disciplined Workflow"
say "  source: $SOURCE_DIR"
say "  target: $TARGET"
say "  platform: $PLATFORM"
[ "$DRY_RUN" -eq 1 ] && say "  mode:   DRY RUN (no changes will be written)"
say ""

run() {
  if [ "$DRY_RUN" -eq 1 ]; then
    say "  [dry-run] $*"
  else
    eval "$@"
  fi
}

copy_with_sidecar_backup() {
  src="$1"
  dest="$2"
  label="$3"

  if [ -e "$dest" ] && [ ! -f "$dest" ]; then
    echo "Error: cannot replace non-file path: $dest" >&2
    exit 1
  fi

  if [ ! -e "$dest" ]; then
    if [ "$DRY_RUN" -eq 1 ]; then
      say "     + $label -> would add"
    else
      mkdir -p "$(dirname "$dest")"
      cp "$src" "$dest"
      say "     + $label -> added"
    fi
    return 0
  fi

  if cmp -s "$src" "$dest"; then
    say "     = $label -> unchanged"
    return 0
  fi

  if [ "$DRY_RUN" -eq 1 ]; then
    say "     ~ $label -> would back up to $(basename "$dest").bak"
    say "     ~ $label -> would update"
  else
    cp -p "$dest" "$dest.bak"
    cp "$src" "$dest"
    say "     ~ $label -> backed up to $(basename "$dest").bak"
    say "     ~ $label -> updated"
  fi
}

# ---- 1. copy runtime adapters and shared hook machinery ---------------------
# These are the tool itself and are safe to overwrite on install/update. Both
# runtimes use the Python hook core; OpenCode reaches it through its JS plugin.
say "1. Copying runtime machinery..."
run "mkdir -p '$TARGET/.claude/hooks'"

CLAUDE_SUBDIRS="hooks"
[ "$WANT_CLAUDE" -eq 1 ] && CLAUDE_SUBDIRS="agents commands hooks"
for sub in $CLAUDE_SUBDIRS; do
  say "   .claude/$sub/"
  ( cd "$SOURCE_DIR/.claude/$sub" && find . -type f ! -path '*/__pycache__/*' -print0 ) | \
  while IFS= read -r -d '' f; do
    rel="${f#./}"
    copy_with_sidecar_backup \
      "$SOURCE_DIR/.claude/$sub/$f" \
      "$TARGET/.claude/$sub/$f" \
      ".claude/$sub/$rel"
  done
done

if [ "$WANT_OPENCODE" -eq 1 ]; then
  for sub in agents commands plugins; do
    say "   .opencode/$sub/"
    ( cd "$SOURCE_DIR/.opencode/$sub" && find . -type f -print0 ) | \
    while IFS= read -r -d '' f; do
      rel="${f#./}"
      copy_with_sidecar_backup \
        "$SOURCE_DIR/.opencode/$sub/$f" \
        "$TARGET/.opencode/$sub/$f" \
        ".opencode/$sub/$rel"
    done
  done
fi
# ensure hook scripts stay executable
if [ "$DRY_RUN" -eq 0 ] && [ -d "$TARGET/.claude/hooks" ]; then
  chmod +x "$TARGET/.claude/hooks/"*.sh 2>/dev/null || true
fi

# ---- 1b. drop hook files this version replaced ------------------------------
# `cp -R` only ever adds, so a repo updated from an older install would keep the
# superseded shell hooks. That matters for workflow-audit.sh in particular: the
# settings.json merge below unions hook entries, so a stale entry would keep
# firing the old audit hook alongside the new one and double-write every event.
# The merge prunes those entries; this removes the files they pointed at.
OBSOLETE_HOOKS="workflow-audit.sh workflow-scope.sh"
for stale in $OBSOLETE_HOOKS; do
  if [ -e "$TARGET/.claude/hooks/$stale" ]; then
    run "rm -f '$TARGET/.claude/hooks/$stale'"
    say "   .claude/hooks/$stale -> removed (superseded by the Python hook)"
  fi
done

# ---- 2. copy .agent-workflow state -----------------------------------------
# User-editable files (config.yml, requirements, instructions) are preserved
# unless --force is given. Machinery files are copied when absent.
say "2. Copying .agent-workflow state..."
if [ ! -d "$TARGET/.agent-workflow" ]; then
  run "cp -R '$SOURCE_DIR/.agent-workflow' '$TARGET/.agent-workflow'"
  say "   .agent-workflow/ -> created (fresh copy)"
else
  say "   .agent-workflow/ exists — preserving user content"
  ( cd "$SOURCE_DIR/.agent-workflow" && find . -type f -print0 ) | \
  while IFS= read -r -d '' f; do
    # config.yml is user-editable and handled by the dedicated merge step below,
    # so it is never overwritten here (not even with --force). mono.yml is the
    # user-editable monorepo registry, handled by the copy-if-absent step below.
    case "$f" in
      ./config.yml) continue ;;
      ./mono.yml) continue ;;
    esac
    rel="${f#./}"
    dest="$TARGET/.agent-workflow/$f"
    if [ ! -e "$dest" ]; then
      copy_with_sidecar_backup \
        "$SOURCE_DIR/.agent-workflow/$f" \
        "$dest" \
        ".agent-workflow/$rel"
    elif [ "$FORCE" -eq 1 ]; then
      copy_with_sidecar_backup \
        "$SOURCE_DIR/.agent-workflow/$f" \
        "$dest" \
        ".agent-workflow/$rel"
    else
      say "     = .agent-workflow/$rel -> preserved"
    fi
  done
fi

# ---- 3. merge .agent-workflow/config.yml -----------------------------------
# config.yml is user-editable. On update we ADD any keys the shipped config has but
# the user's is missing (e.g. new feature knobs), without ever overwriting existing
# user values. Uses ruamel.yaml (preserves comments) if present, else PyYAML.
say "3. Merging .agent-workflow/config.yml..."
SRC_CONFIG="$SOURCE_DIR/.agent-workflow/config.yml"
DST_CONFIG="$TARGET/.agent-workflow/config.yml"
if [ ! -f "$DST_CONFIG" ]; then
  run "cp '$SRC_CONFIG' '$DST_CONFIG'"
  say "   no existing config.yml — copied ours"
elif [ "$DRY_RUN" -eq 1 ]; then
  say "  [dry-run] would add any missing config keys (backup: config.yml.bak)"
else
  MERGE_OUT="$(SRC_CONFIG="$SRC_CONFIG" DST_CONFIG="$DST_CONFIG" python3 - <<'PY'
import os, sys, shutil

src_path = os.environ["SRC_CONFIG"]
dst_path = os.environ["DST_CONFIG"]

loader = None
try:
    from ruamel.yaml import YAML
    _y = YAML()
    _y.preserve_quotes = True
    def load(p):
        with open(p) as fh:
            return _y.load(fh)
    def dump(data, p):
        with open(p, "w") as fh:
            _y.dump(data, fh)
    loader = "ruamel"
except Exception:
    try:
        import yaml
        def load(p):
            with open(p) as fh:
                return yaml.safe_load(fh)
        def dump(data, p):
            with open(p, "w") as fh:
                yaml.safe_dump(data, fh, sort_keys=False, default_flow_style=False)
        loader = "pyyaml"
    except Exception:
        print("NOLIB")
        sys.exit(0)

ship = load(src_path) or {}
user = load(dst_path) or {}
added = []

def merge(u, s, path):
    for k in s:
        if k not in u:
            u[k] = s[k]
            added.append(".".join(path + [str(k)]))
        elif isinstance(u.get(k), dict) and isinstance(s[k], dict):
            merge(u[k], s[k], path + [str(k)])

merge(user, ship, [])

if not added:
    print("UPTODATE")
    sys.exit(0)

shutil.copyfile(dst_path, dst_path + ".bak")
dump(user, dst_path)
print("MERGED:" + loader)
for a in added:
    print("KEY:" + a)
PY
)" || MERGE_OUT="ERROR"
  case "$MERGE_OUT" in
    UPTODATE*)
      say "   config.yml already has all keys — unchanged" ;;
    NOLIB*)
      cp "$SRC_CONFIG" "$TARGET/.agent-workflow/config.yml.workflow"
      say "   no Python YAML library — wrote config.yml.workflow instead."
      say "   >> Manually merge any new keys into config.yml." ;;
    MERGED*)
      loaderused="${MERGE_OUT#MERGED:}"; loaderused="${loaderused%%$'\n'*}"
      say "   added missing keys (backup at config.yml.bak):"
      printf '%s\n' "$MERGE_OUT" | while IFS= read -r line; do
        case "$line" in KEY:*) say "     + ${line#KEY:}" ;; esac
      done
      [ "$loaderused" = "pyyaml" ] && say "   note: PyYAML rewrote the file without comments; original saved at config.yml.bak." ;;
    *)
      say "   could not merge config.yml automatically; left unchanged." ;;
  esac
fi

# ---- 3b. mono.yml: copy when absent, never overwrite -----------------------
# The monorepo parent registry is user-editable; ship the empty template only
# when the target has none, and never clobber a populated one (even --force).
SRC_MONO="$SOURCE_DIR/.agent-workflow/mono.yml"
DST_MONO="$TARGET/.agent-workflow/mono.yml"
if [ -f "$SRC_MONO" ] && [ ! -f "$DST_MONO" ]; then
  run "cp '$SRC_MONO' '$DST_MONO'"
  say "3b. mono.yml -> added (monorepo parent registry template)"
fi

# ---- 4. merge .claude/settings.json ----------------------------------------
if [ "$WANT_CLAUDE" -eq 1 ]; then
  say "4. Merging .claude/settings.json..."
  SRC_SETTINGS="$SOURCE_DIR/.claude/settings.json"
  DST_SETTINGS="$TARGET/.claude/settings.json"
  if [ ! -f "$DST_SETTINGS" ]; then
    run "cp '$SRC_SETTINGS' '$DST_SETTINGS'"
    say "   no existing settings.json — copied ours"
  elif command -v jq >/dev/null 2>&1; then
    if [ "$DRY_RUN" -eq 1 ]; then
      say "  [dry-run] would deep-merge deny list + hooks via jq (backup: settings.json.bak)"
    else
      cp "$DST_SETTINGS" "$DST_SETTINGS.bak"
      tmp="$(mktemp)"
      # Hook arrays are unioned, which alone would accumulate stale workflow
      # entries every time a hook is renamed, re-quoted, or dropped — leaving the
      # old and new command both firing. prune keeps only the workflow hooks this
      # version actually ships ($shipped), while leaving any hook the user added
      # for their own tooling untouched. Groups emptied by the prune are dropped;
      # groups with no "hooks" key are left alone.
      jq -s '
        def prune($shipped):
          map(if has("hooks")
              then .hooks |= map(. as $h | select(
                     ((($h.command // "") | test("\\.claude/hooks/workflow[-_]")) | not)
                     or (($shipped | index($h.command // "")) != null)))
              else . end)
          | map(select(if has("hooks") then (.hooks | length) > 0 else true end));
        .[0] as $t | .[1] as $s |
        ($t * $s)
        | .permissions.deny = (( ($t.permissions.deny // []) + ($s.permissions.deny // []) ) | unique)
        | .hooks.PreToolUse  = (( ($t.hooks.PreToolUse  // []) + ($s.hooks.PreToolUse  // []) ) | unique
            | prune([ $s.hooks.PreToolUse[]?.hooks[]?.command // empty ]))
        | .hooks.PostToolUse = (( ($t.hooks.PostToolUse // []) + ($s.hooks.PostToolUse // []) ) | unique
            | prune([ $s.hooks.PostToolUse[]?.hooks[]?.command // empty ]))
      ' "$DST_SETTINGS.bak" "$SRC_SETTINGS" > "$tmp"
      mv "$tmp" "$DST_SETTINGS"
      say "   merged (deny + hooks unioned; backup at settings.json.bak)"
    fi
  else
    run "cp '$SRC_SETTINGS' '$TARGET/.claude/settings.workflow.json'"
    say "   jq not found — wrote .claude/settings.workflow.json instead."
    say "   >> Manually merge its permissions.deny + hooks into settings.json."
  fi
fi

# ---- 5. append workflow section to CLAUDE.md -------------------------------
if [ "$WANT_CLAUDE" -eq 1 ]; then
  say "5. Updating CLAUDE.md..."
  DST_CLAUDE="$TARGET/CLAUDE.md"
  read -r -d '' CLAUDE_BLOCK <<EOF || true
$MARKER_BEGIN
## Disciplined Workflow

Use \`/workflow-init existing\` once before the workflow in a repository. Use
\`/workflow-plan <task>\` to create an approval-ready plan. Implementation begins
only through \`/workflow-execute <run-id>\` after explicit human approval.

Phase agents and hooks live in \`.claude/\`. Durable task state lives in
\`.agent-workflow/\`. Read \`.agent-workflow/instructions.md\` before participating
in any workflow phase.
$MARKER_END
EOF
  if [ -f "$DST_CLAUDE" ] && grep -qF "$MARKER_BEGIN" "$DST_CLAUDE"; then
    say "   CLAUDE.md already contains the workflow section — skipping"
  elif [ "$DRY_RUN" -eq 1 ]; then
    if [ -f "$DST_CLAUDE" ]; then
      say "  [dry-run] would append workflow section to existing CLAUDE.md"
    else
      say "  [dry-run] would create CLAUDE.md with workflow section"
    fi
  else
    { [ -f "$DST_CLAUDE" ] && printf '\n'; printf '%s\n' "$CLAUDE_BLOCK"; } >> "$DST_CLAUDE"
    say "   workflow section appended"
  fi
fi

# ---- 5b. append workflow section to AGENTS.md ------------------------------
if [ "$WANT_OPENCODE" -eq 1 ]; then
  say "5b. Updating AGENTS.md..."
  DST_AGENTS="$TARGET/AGENTS.md"
  read -r -d '' OPENCODE_BLOCK <<EOF || true
$OPENCODE_MARKER_BEGIN
## Disciplined Workflow

Use \`/workflow-init existing\` once before the workflow in a repository. Use
\`/workflow-plan <task>\` to create an approval-ready plan. Implementation begins
only through \`/workflow-execute <run-id>\` after explicit human approval.

Phase agents, commands, and the OpenCode adapter live in \`.opencode/\`. Shared
hook enforcement lives in \`.claude/hooks/\`. Durable task state lives in
\`.agent-workflow/\`. Read \`.agent-workflow/instructions.md\` before participating
in any workflow phase.
$OPENCODE_MARKER_END
EOF
  if [ -f "$DST_AGENTS" ] && grep -qF "$OPENCODE_MARKER_BEGIN" "$DST_AGENTS"; then
    say "   AGENTS.md already contains the OpenCode workflow section — skipping"
  elif [ "$DRY_RUN" -eq 1 ]; then
    if [ -f "$DST_AGENTS" ]; then
      say "  [dry-run] would append OpenCode workflow section to existing AGENTS.md"
    else
      say "  [dry-run] would create AGENTS.md with OpenCode workflow section"
    fi
  else
    { [ -f "$DST_AGENTS" ] && printf '\n'; printf '%s\n' "$OPENCODE_BLOCK"; } >> "$DST_AGENTS"
    say "   OpenCode workflow section appended"
  fi
fi

# ---- 6. append .gitignore lines --------------------------------------------
say "6. Updating .gitignore..."
DST_IGNORE="$TARGET/.gitignore"
IGNORE_LINES=(
  "# Agent workflow runtime state"
  ".agent-workflow/current-run"
  ".agent-workflow/runs/*"
  "!.agent-workflow/runs/README.md"
)
if [ -f "$DST_IGNORE" ] && grep -qF ".agent-workflow/current-run" "$DST_IGNORE"; then
  say "   .gitignore already has workflow entries — skipping"
elif [ "$DRY_RUN" -eq 1 ]; then
  say "  [dry-run] would append ${#IGNORE_LINES[@]} workflow lines to .gitignore"
else
  { [ -f "$DST_IGNORE" ] && printf '\n'; printf '%s\n' "${IGNORE_LINES[@]}"; } >> "$DST_IGNORE"
  say "   workflow entries appended"
fi

# The hooks set sys.dont_write_bytecode, so __pycache__ should never appear in
# .claude/hooks/. Ignore it anyway as a backstop, and top it up separately so
# repos installed before the Python hooks landed also get the entry.
if [ "$DRY_RUN" -eq 0 ] && ! { [ -f "$DST_IGNORE" ] && grep -qF "__pycache__" "$DST_IGNORE"; }; then
  { [ -f "$DST_IGNORE" ] && printf '\n'; printf '%s\n' "# Python hook bytecode" "__pycache__/"; } >> "$DST_IGNORE"
  say "   __pycache__/ entry appended"
fi

# ---- done -------------------------------------------------------------------
say ""
say "Done."
say "Next steps in the target repo:"
if [ "$WANT_CLAUDE" -eq 1 ]; then
  say "  - Restart Claude Code so it picks up .claude/agents and commands."
fi
if [ "$WANT_OPENCODE" -eq 1 ]; then
  say "  - Restart OpenCode so it picks up .opencode agents, commands, and plugin."
  if command -v opencode >/dev/null 2>&1; then
    say "  - Optional check: opencode debug agent workflow-plan"
  fi
fi
say "  - Run: /workflow-init existing"
say "  - Run: /workflow-plan \"your task\"  then review the generated plan."
say ""
say "Monorepo: install once inside each sub-project, then once at the monorepo"
say "root and run /workflow-mono-init to orchestrate them from a parent workflow."
