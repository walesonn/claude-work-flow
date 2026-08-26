#!/usr/bin/env bash
#
# install.sh — Install the Disciplined Workflow into a Claude Code/OpenCode/DSH repo.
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
#   ./install.sh [target-repo-dir] [--platform claude|opencode|dsh|both|all]
#                [--global | --state-only] [--force] [--dry-run] [--ref <branch|tag>]
#
#   target-repo-dir   Repo to install into (default: current directory).
#   --platform        Runtime adapter(s) to install (default: claude). Accepts a
#                     comma-separated list (e.g. claude,dsh); "both" is
#                     claude,opencode and "all" is every adapter.
#   --global          Install the adapter ONCE at user level (~/.claude honouring
#                     CLAUDE_CONFIG_DIR, ~/.config/opencode, ~/.dsh honouring
#                     DSH_HOME) instead of into a repo. Writes no project
#                     files at all. Cannot be combined with a target directory.
#   --state-only      Install only the project half: .agent-workflow state, the
#                     instruction-file section, and .gitignore entries. No adapter.
#                     Use this per repo (and per monorepo child) alongside --global.
#   --force           Refresh user-editable .agent-workflow files too.
#   --dry-run         Print what would happen without changing anything.
#   --ref <ref>       Branch or tag of the workflow to install (default: repo default).
#
# Monorepo with a global adapter:
#   ./install.sh --global
#   ./install.sh /repo/mono --state-only        # parent: also holds mono.yml
#   ./install.sh /repo/mono/api --state-only    # each child: state only
#
set -euo pipefail

REPO_URL="https://github.com/walesonn/claude-work-flow"
REPO_SLUG="walesonn/claude-work-flow"
MARKER_BEGIN="<!-- BEGIN claude-work-flow (managed by install.sh) -->"
MARKER_END="<!-- END claude-work-flow (managed by install.sh) -->"
OPENCODE_MARKER_BEGIN="<!-- BEGIN agent-work-flow for OpenCode (managed by install.sh) -->"
OPENCODE_MARKER_END="<!-- END agent-work-flow for OpenCode (managed by install.sh) -->"
DSH_MARKER_BEGIN="<!-- BEGIN agent-work-flow for DSH (managed by install.sh) -->"
DSH_MARKER_END="<!-- END agent-work-flow for DSH (managed by install.sh) -->"

FORCE=0
DRY_RUN=0
REF=""
TARGET=""
PLATFORM="claude"
GLOBAL=0
STATE_ONLY=0

# ---- args -------------------------------------------------------------------
while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help)
      grep '^#' "$0" | sed 's/^# \{0,1\}//' | sed '1d'
      exit 0
      ;;
    --force)      FORCE=1; shift ;;
    --dry-run)    DRY_RUN=1; shift ;;
    --global)     GLOBAL=1; shift ;;
    --state-only) STATE_ONLY=1; shift ;;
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

# A platform is a set, not a single choice: the three adapters share one hook core
# and one .agent-workflow state, so any combination installs cleanly side by side.
# "both" keeps its historical meaning (claude + opencode) so older invocations and
# documentation keep working after DSH joined the list.
WANT_CLAUDE=0
WANT_OPENCODE=0
WANT_DSH=0
IFS=',' read -r -a REQUESTED_PLATFORMS <<< "$PLATFORM"
for want in "${REQUESTED_PLATFORMS[@]:-}"; do
  case "$want" in
    claude)   WANT_CLAUDE=1 ;;
    opencode) WANT_OPENCODE=1 ;;
    dsh)      WANT_DSH=1 ;;
    both)     WANT_CLAUDE=1; WANT_OPENCODE=1 ;;
    all)      WANT_CLAUDE=1; WANT_OPENCODE=1; WANT_DSH=1 ;;
    *)
      echo "Error: --platform must be one of: claude, opencode, dsh, both, all" >&2
      echo "       (or a comma-separated list of them; got: $PLATFORM)" >&2
      exit 2 ;;
  esac
done

# The install splits cleanly in two halves, because the workflow's code and its
# state already resolve independently: the hooks find their own module via
# __file__ and the run state via CLAUDE_PROJECT_DIR. --global installs the code
# half once for every repository; --state-only installs the state half per repo.
if [ "$GLOBAL" -eq 1 ] && [ "$STATE_ONLY" -eq 1 ]; then
  echo "Error: --global and --state-only are opposite halves of an install; pass at most one." >&2
  exit 2
fi
if [ "$GLOBAL" -eq 1 ] && [ -n "$TARGET" ]; then
  echo "Error: --global installs at user level and writes no project files, so it takes no target directory." >&2
  echo "       Use '--state-only $TARGET' to install that repo's .agent-workflow state." >&2
  exit 2
fi

WANT_ADAPTER=1
WANT_STATE=1
[ "$GLOBAL" -eq 1 ] && WANT_STATE=0
[ "$STATE_ONLY" -eq 1 ] && WANT_ADAPTER=0

# Default target is the current directory (natural for `curl ... | bash`).
TARGET="${TARGET:-$PWD}"
if [ ! -d "$TARGET" ]; then
  echo "Error: target directory does not exist: $TARGET" >&2
  exit 1
fi
TARGET="$(cd "$TARGET" && pwd)"

# Adapter destinations. Under --global these are the user-level config dirs that
# both runtimes already search for agents, commands, and settings; otherwise they
# are the target repo's own adapter dirs, exactly as before.
if [ "$GLOBAL" -eq 1 ]; then
  CLAUDE_DEST="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
  OPENCODE_DEST="${XDG_CONFIG_HOME:-$HOME/.config}/opencode"
  # DSH resolves its home as $DSH_HOME, else ~/.dsh, and scans <dshHome>/skills
  # (source "user-dsh") — note there is no ".dsh" segment inside the home itself.
  DSH_DEST="${DSH_HOME:-$HOME/.dsh}"
else
  CLAUDE_DEST="$TARGET/.claude"
  OPENCODE_DEST="$TARGET/.opencode"
  # Per project DSH scans <projectRoot>/.dsh/skills (source "project-dsh"), which
  # outranks the user-level root, so a repo copy wins over a global one.
  DSH_DEST="$TARGET/.dsh"
fi
DSH_SKILLS_DEST="$DSH_DEST/skills"
# Absolute hooks dir, baked into the global command files and settings.json so a
# hook command never depends on the cwd or on CLAUDE_PROJECT_DIR — which points at
# the project being worked on, never at the directory the adapter lives in.
HOOKS_DIR="$CLAUDE_DEST/hooks"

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

if [ "$WANT_DSH" -eq 1 ] && ! command -v dsh >/dev/null 2>&1; then
  echo "Warning: dsh was not found on PATH; skills will be installed but runtime discovery cannot be checked." >&2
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
STAGE_DIR=""
cleanup() {
  [ -n "$TMP_DIR" ] && rm -rf "$TMP_DIR"
  [ -n "$STAGE_DIR" ] && rm -rf "$STAGE_DIR"
  return 0
}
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
if [ "$WANT_DSH" -eq 1 ] && [ ! -d "$SOURCE_DIR/.dsh/skills" ]; then
  echo "Error: fetched source has no DSH skills: $SOURCE_DIR" >&2
  exit 1
fi
# The DSH skills carry no phase-agent copies of their own: they read
# .claude/agents/<agent>.md and delegate its body, so that directory is part of
# the DSH install even when the Claude Code command half is not requested.
if [ "$WANT_DSH" -eq 1 ] && [ ! -d "$SOURCE_DIR/.claude/agents" ]; then
  echo "Error: fetched source has no phase agents for the DSH skills: $SOURCE_DIR" >&2
  exit 1
fi

# Only meaningful when project files are being written. A --global install writes
# nothing into the cwd, so running it from inside the workflow checkout is fine.
if [ "$WANT_STATE" -eq 1 ] && [ "$TARGET" = "$SOURCE_DIR" ]; then
  echo "Error: target is the workflow source itself. Choose a different repo." >&2
  exit 1
fi

# ---- stage the adapter for a global install ---------------------------------
# The shipped command files call the helper scripts as `python3 .claude/hooks/…`,
# which resolves against the cwd — correct for a per-repo install, meaningless for
# a user-level one. Rewrite those calls to the absolute hooks dir in a staging
# copy rather than in place, so the source tree stays project-relative and the
# copy step's `cmp -s` still reports "unchanged" on a re-install.
ADAPTER_SRC="$SOURCE_DIR"
if [ "$GLOBAL" -eq 1 ] && [ "$WANT_ADAPTER" -eq 1 ]; then
  STAGE_DIR="$(mktemp -d)"
  mkdir -p "$STAGE_DIR/.claude"
  cp -R "$SOURCE_DIR/.claude/hooks" "$STAGE_DIR/.claude/hooks"
  { [ "$WANT_CLAUDE" -eq 1 ] || [ "$WANT_DSH" -eq 1 ]; } && cp -R "$SOURCE_DIR/.claude/agents" "$STAGE_DIR/.claude/"
  [ "$WANT_CLAUDE" -eq 1 ] && cp -R "$SOURCE_DIR/.claude/commands" "$STAGE_DIR/.claude/"
  [ "$WANT_OPENCODE" -eq 1 ] && cp -R "$SOURCE_DIR/.opencode" "$STAGE_DIR/.opencode"
  if [ "$WANT_DSH" -eq 1 ]; then
    mkdir -p "$STAGE_DIR/.dsh"
    cp -R "$SOURCE_DIR/.dsh/skills" "$STAGE_DIR/.dsh/skills"
  fi
  REWRITTEN="$(STAGE_DIR="$STAGE_DIR" HOOKS_DIR="$HOOKS_DIR" CLAUDE_DEST="$CLAUDE_DEST" python3 - <<'PY'
import os
from pathlib import Path

stage = Path(os.environ["STAGE_DIR"])
hooks_dir = os.environ["HOOKS_DIR"]
claude_dest = os.environ["CLAUDE_DEST"]
# Only the hook helper calls move. `.claude/skills/` stays project-relative: a
# smoke-test skill names one project's credential sources and belongs to it.
needle = "python3 .claude/hooks/"
replacement = f'python3 "{hooks_dir}/'
count = 0
for path in sorted(stage.rglob("*.md")):
    text = path.read_text(encoding="utf-8")
    if needle not in text:
        continue
    out = []
    for line in text.splitlines(keepends=True):
        while needle in line:
            head, _, tail = line.partition(needle)
            script, sep, rest = tail.partition(" ")
            line = f"{head}{replacement}{script}\"{sep}{rest}"
        out.append(line)
    path.write_text("".join(out), encoding="utf-8")
    count += 1

# The DSH skills additionally READ the phase agents as files (DSH has no
# named-subagent registry), so their `.claude/agents/<agent>.md` references have
# to name the user-level agents dir as well. This pass is confined to the staged
# .dsh tree: Claude Code and OpenCode resolve their agents by name, so rewriting
# the same string in their files would be wrong.
agents_needle = ".claude/agents/"
agents_replacement = f"{claude_dest}/agents/"
agents_count = 0
for path in sorted((stage / ".dsh").rglob("*.md")):
    text = path.read_text(encoding="utf-8")
    if agents_needle not in text:
        continue
    path.write_text(text.replace(agents_needle, agents_replacement), encoding="utf-8")
    agents_count += 1
print(count)
print(agents_count)
PY
)"
  HOOK_REWRITES="$(printf '%s\n' "$REWRITTEN" | sed -n 1p)"
  AGENT_REWRITES="$(printf '%s\n' "$REWRITTEN" | sed -n 2p)"
  say "Staged the global adapter: rewrote hook helper paths in $HOOK_REWRITES command/skill file(s)."
  [ "$WANT_DSH" -eq 1 ] && say "  and phase-agent paths in $AGENT_REWRITES DSH skill file(s)."
  ADAPTER_SRC="$STAGE_DIR"
fi

say "Installing Disciplined Workflow"
say "  source: $SOURCE_DIR"
if [ "$GLOBAL" -eq 1 ]; then
  say "  target: $CLAUDE_DEST (user level; no project files written)"
  [ "$WANT_OPENCODE" -eq 1 ] && say "          $OPENCODE_DEST"
  [ "$WANT_DSH" -eq 1 ] && say "          $DSH_SKILLS_DEST"
elif [ "$STATE_ONLY" -eq 1 ]; then
  say "  target: $TARGET (.agent-workflow state only; no adapter)"
else
  say "  target: $TARGET"
fi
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
if [ "$WANT_ADAPTER" -eq 1 ]; then
say "1. Copying runtime machinery..."
run "mkdir -p '$HOOKS_DIR'"

# The hook core is shared by every adapter. The DSH skills also need the phase
# agents as readable files; only Claude Code consumes .claude/commands.
CLAUDE_SUBDIRS="hooks"
[ "$WANT_DSH" -eq 1 ] && CLAUDE_SUBDIRS="agents hooks"
[ "$WANT_CLAUDE" -eq 1 ] && CLAUDE_SUBDIRS="agents commands hooks"
for sub in $CLAUDE_SUBDIRS; do
  say "   $CLAUDE_DEST/$sub/"
  ( cd "$ADAPTER_SRC/.claude/$sub" && find . -type f ! -path '*/__pycache__/*' -print0 ) | \
  while IFS= read -r -d '' f; do
    rel="${f#./}"
    copy_with_sidecar_backup \
      "$ADAPTER_SRC/.claude/$sub/$f" \
      "$CLAUDE_DEST/$sub/$f" \
      "$sub/$rel"
  done
done

if [ "$WANT_OPENCODE" -eq 1 ]; then
  for sub in agents commands plugins; do
    say "   $OPENCODE_DEST/$sub/"
    ( cd "$ADAPTER_SRC/.opencode/$sub" && find . -type f -print0 ) | \
    while IFS= read -r -d '' f; do
      rel="${f#./}"
      copy_with_sidecar_backup \
        "$ADAPTER_SRC/.opencode/$sub/$f" \
        "$OPENCODE_DEST/$sub/$f" \
        "$sub/$rel"
    done
  done
fi

# DSH has no .claude/commands loader: each workflow command ships as a flat skill
# file that its filesystem skill provider discovers. .dsh/README.md documents the
# port and plays no functional role, so — like the repo README — it is not copied.
if [ "$WANT_DSH" -eq 1 ]; then
  say "   $DSH_SKILLS_DEST/"
  ( cd "$ADAPTER_SRC/.dsh/skills" && find . -type f -print0 ) | \
  while IFS= read -r -d '' f; do
    rel="${f#./}"
    copy_with_sidecar_backup \
      "$ADAPTER_SRC/.dsh/skills/$f" \
      "$DSH_SKILLS_DEST/$f" \
      "skills/$rel"
  done
fi
# ensure hook scripts stay executable
if [ "$DRY_RUN" -eq 0 ] && [ -d "$HOOKS_DIR" ]; then
  chmod +x "$HOOKS_DIR/"*.sh 2>/dev/null || true
fi

# ---- 1b. drop hook files this version replaced ------------------------------
# `cp -R` only ever adds, so a repo updated from an older install would keep the
# superseded shell hooks. That matters for workflow-audit.sh in particular: the
# settings.json merge below unions hook entries, so a stale entry would keep
# firing the old audit hook alongside the new one and double-write every event.
# The merge prunes those entries; this removes the files they pointed at.
OBSOLETE_HOOKS="workflow-audit.sh workflow-scope.sh"
for stale in $OBSOLETE_HOOKS; do
  if [ -e "$HOOKS_DIR/$stale" ]; then
    run "rm -f '$HOOKS_DIR/$stale'"
    say "   hooks/$stale -> removed (superseded by the Python hook)"
  fi
done
fi  # WANT_ADAPTER

if [ "$WANT_STATE" -eq 1 ]; then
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
fi  # WANT_STATE

# ---- 4. merge settings.json ------------------------------------------------
if [ "$WANT_CLAUDE" -eq 1 ] && [ "$WANT_ADAPTER" -eq 1 ]; then
  say "4. Merging settings.json..."
  SRC_SETTINGS="$SOURCE_DIR/.claude/settings.json"
  DST_SETTINGS="$CLAUDE_DEST/settings.json"

  # A user-level settings.json applies to every project, so it carries the hooks
  # and nothing else. permissions.deny cannot be conditioned on whether a project
  # is workflow-initialized, and a machine-wide `Bash(git push *)` deny is not what
  # installing a workflow asks for. The guard covers the same ground and does know:
  # its destructive-command and protected-path rules are always on inside an
  # initialized project and stand down everywhere else.
  if [ "$GLOBAL" -eq 1 ]; then
    GLOBAL_SETTINGS="$STAGE_DIR/settings.global.json"
    SRC_SETTINGS_IN="$SRC_SETTINGS" OUT="$GLOBAL_SETTINGS" HOOKS_DIR="$HOOKS_DIR" python3 - <<'PY'
import json
import os

with open(os.environ["SRC_SETTINGS_IN"], encoding="utf-8") as handle:
    shipped = json.load(handle)

hooks_dir = os.environ["HOOKS_DIR"]
# Matchers, timeouts, and the async flag are taken from the shipped file so the
# two install shapes cannot drift; only the interpolated path changes.
groups = {}
for event, entries in (shipped.get("hooks") or {}).items():
    for group in entries:
        for hook in group.get("hooks") or []:
            command = hook.get("command") or ""
            hook["command"] = command.replace("${CLAUDE_PROJECT_DIR}/.claude/hooks", hooks_dir)
    groups[event] = entries

payload = {"$schema": shipped.get("$schema"), "hooks": groups}
payload = {key: value for key, value in payload.items() if value is not None}
with open(os.environ["OUT"], "w", encoding="utf-8") as handle:
    json.dump(payload, handle, indent=2)
    handle.write("\n")
PY
    SRC_SETTINGS="$GLOBAL_SETTINGS"
    say "   hooks-only settings generated for user level (no permissions.deny)"
  fi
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
        # Guarded so a settings file with no deny list on either side does not
        # gain an empty one — the user-level install ships hooks only, and an
        # unguarded assignment made every re-install rewrite the file.
        | (( ($t.permissions.deny // []) + ($s.permissions.deny // []) ) | unique) as $deny
        | (if ($deny | length) > 0 then .permissions.deny = $deny else . end)
        | .hooks.PreToolUse  = (( ($t.hooks.PreToolUse  // []) + ($s.hooks.PreToolUse  // []) ) | unique
            | prune([ $s.hooks.PreToolUse[]?.hooks[]?.command // empty ]))
        | .hooks.PostToolUse = (( ($t.hooks.PostToolUse // []) + ($s.hooks.PostToolUse // []) ) | unique
            | prune([ $s.hooks.PostToolUse[]?.hooks[]?.command // empty ]))
      ' "$DST_SETTINGS.bak" "$SRC_SETTINGS" > "$tmp"
      mv "$tmp" "$DST_SETTINGS"
      say "   merged (deny + hooks unioned; backup at settings.json.bak)"
    fi
  else
    run "cp '$SRC_SETTINGS' '$CLAUDE_DEST/settings.workflow.json'"
    say "   jq not found — wrote $CLAUDE_DEST/settings.workflow.json instead."
    say "   >> Manually merge its hooks (and permissions.deny, if present) into settings.json."
  fi
fi

# ---- 5. append workflow section to CLAUDE.md -------------------------------
if [ "$WANT_CLAUDE" -eq 1 ] && [ "$WANT_STATE" -eq 1 ]; then
  say "5. Updating CLAUDE.md..."
  DST_CLAUDE="$TARGET/CLAUDE.md"
  read -r -d '' CLAUDE_BLOCK <<EOF || true
$MARKER_BEGIN
## Disciplined Workflow

Use \`/workflow-init existing\` once before the workflow in a repository. Use
\`/workflow-plan <task>\` to create an approval-ready plan. Implementation begins
only through \`/workflow-execute <run-id>\` after explicit human approval.

Phase agents and hooks come from the Claude Code install — either this repo's
\`.claude/\` or the user-level one. Durable task state always lives in this repo's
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
if [ "$WANT_OPENCODE" -eq 1 ] && [ "$WANT_STATE" -eq 1 ]; then
  say "5b. Updating AGENTS.md..."
  DST_AGENTS="$TARGET/AGENTS.md"
  read -r -d '' OPENCODE_BLOCK <<EOF || true
$OPENCODE_MARKER_BEGIN
## Disciplined Workflow

Use \`/workflow-init existing\` once before the workflow in a repository. Use
\`/workflow-plan <task>\` to create an approval-ready plan. Implementation begins
only through \`/workflow-execute <run-id>\` after explicit human approval.

Phase agents, commands, and the OpenCode adapter come from the OpenCode install —
either this repo's \`.opencode/\` or the user-level one — and shared hook
enforcement from its \`.claude/hooks/\`. Durable task state always lives in this
repo's \`.agent-workflow/\`. Read \`.agent-workflow/instructions.md\` before
participating in any workflow phase.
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

# ---- 5c. append DSH workflow section to AGENTS.md --------------------------
# DSH reads AGENTS.md and CLAUDE.md in every directory from the project root down,
# so a repo that already carries either file is covered for content — but not for
# the DSH-specific facts: where the skills come from and that invocation is by
# /skill token. Its own marked block states them and is skipped once present.
if [ "$WANT_DSH" -eq 1 ] && [ "$WANT_STATE" -eq 1 ]; then
  say "5c. Updating AGENTS.md for DSH..."
  DST_AGENTS_DSH="$TARGET/AGENTS.md"
  read -r -d '' DSH_BLOCK <<EOF || true
$DSH_MARKER_BEGIN
## Disciplined Workflow (DeepSeek Harness)

Use \`/workflow-init existing\` once before the workflow in a repository. Use
\`/workflow-plan <task>\` to create an approval-ready plan. Implementation begins
only through \`/workflow-execute <run-id>\` after explicit human approval.

Under DSH each of those commands is a skill: they come from this repo's
\`.dsh/skills/\` or from the user-level \`\$DSH_HOME/skills\` (default
\`~/.dsh/skills\`), and a whitespace-bounded \`/name\` token in your message invokes
one. A skill delegates each phase by reading \`.claude/agents/<agent>.md\` and calls
the shared hooks in \`.claude/hooks/\`. Durable task state always lives in this
repo's \`.agent-workflow/\`. Read \`.agent-workflow/instructions.md\` before
participating in any workflow phase.
$DSH_MARKER_END
EOF
  if [ -f "$DST_AGENTS_DSH" ] && grep -qF "$DSH_MARKER_BEGIN" "$DST_AGENTS_DSH"; then
    say "   AGENTS.md already contains the DSH workflow section — skipping"
  elif [ "$DRY_RUN" -eq 1 ]; then
    if [ -f "$DST_AGENTS_DSH" ]; then
      say "  [dry-run] would append DSH workflow section to existing AGENTS.md"
    else
      say "  [dry-run] would create AGENTS.md with DSH workflow section"
    fi
  else
    { [ -f "$DST_AGENTS_DSH" ] && printf '\n'; printf '%s\n' "$DSH_BLOCK"; } >> "$DST_AGENTS_DSH"
    say "   DSH workflow section appended"
  fi
fi

# ---- 6. append .gitignore lines --------------------------------------------
if [ "$WANT_STATE" -eq 1 ]; then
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
fi  # WANT_STATE

# ---- done -------------------------------------------------------------------
say ""
say "Done."
if [ "$GLOBAL" -eq 1 ]; then
  say "The adapter is installed for every project on this machine. The hooks stand"
  say "down in any directory without an .agent-workflow/, so uninitialized"
  say "repositories are unaffected."
  say ""
  say "Next steps:"
  if [ "$WANT_CLAUDE" -eq 1 ]; then
    say "  - Restart Claude Code so it picks up the user-level agents and commands."
  fi
  if [ "$WANT_OPENCODE" -eq 1 ]; then
    say "  - Restart OpenCode so it picks up the user-level agents, commands, and plugin."
    if command -v opencode >/dev/null 2>&1; then
      say "  - Optional check: opencode debug agent workflow-plan"
    fi
  fi
  if [ "$WANT_DSH" -eq 1 ]; then
    say "  - Start a new DSH session so it picks up the user-level skills in"
    say "    $DSH_SKILLS_DEST (a project's own .dsh/skills still wins)."
  fi
  say "  - Per repo:  $0 /path/to/repo --state-only"
  say "  - Then run:  /workflow-init existing"
  say ""
  say "If a repo also has its own .claude/ install, both levels' hooks fire. The"
  say "guard reaches the same verdict either way, but every tool event is audited"
  say "twice; remove the repo-local .claude/hooks and settings.json hook entries."
else
  say "Next steps in the target repo:"
  if [ "$WANT_ADAPTER" -eq 1 ] && [ "$WANT_CLAUDE" -eq 1 ]; then
    say "  - Restart Claude Code so it picks up .claude/agents and commands."
  fi
  if [ "$WANT_ADAPTER" -eq 1 ] && [ "$WANT_OPENCODE" -eq 1 ]; then
    say "  - Restart OpenCode so it picks up .opencode agents, commands, and plugin."
    if command -v opencode >/dev/null 2>&1; then
      say "  - Optional check: opencode debug agent workflow-plan"
    fi
  fi
  if [ "$WANT_ADAPTER" -eq 1 ] && [ "$WANT_DSH" -eq 1 ]; then
    say "  - Start a new DSH session so it picks up .dsh/skills and .claude/agents."
  fi
  if [ "$STATE_ONLY" -eq 1 ]; then
    say "  - This repo has state only. The adapter must come from a --global install."
  fi
  say "  - Run: /workflow-init existing"
  say "  - Run: /workflow-plan \"your task\"  then review the generated plan."
fi
say ""
say "Monorepo: the parent root and every child need their own .agent-workflow state."
say "  Recommended:  $0 --global   then  $0 <dir> --state-only  per project."
say "  Per-repo:     $0 <child>    for each child, then once at the monorepo root."
say "Either way, run /workflow-mono-init at the root to register the children."
