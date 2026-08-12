#!/usr/bin/env python3
"""Create per-run Git baselines and change-attribution manifests."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path


def fail(message):
    print(f"workflow changes: {message}", file=sys.stderr)
    raise SystemExit(1)


def run_git(repo, *args):
    result = subprocess.run(
        ["git", "-C", str(repo), *args], text=False, capture_output=True
    )
    if result.returncode:
        fail(result.stderr.decode("utf-8", "replace").strip() or "not a Git repository")
    return result.stdout


def prefix(repo):
    """The repository-root-relative path of `repo`, as `sub/dir/` or ``.

    Non-empty whenever `repo` is a subdirectory of a larger Git repository —
    the normal case for a monorepo child, whether it is being worked on by a
    parent orchestration run or by a standalone session started inside it.
    """
    return run_git(repo, "rev-parse", "--show-prefix").decode("utf-8", "replace").strip()


def status(repo):
    """Working-tree status for `repo`'s own subtree, in `repo`-relative paths.

    Both translations matter. `--porcelain` paths are always relative to the
    repository root, not to `-C`, so in a monorepo child they arrive carrying a
    `api/` prefix that no longer matches the child-relative `approved_files` and
    resolves to a nonexistent path under `fingerprint`. The `-- .` pathspec is
    what keeps a sibling project's uncommitted work out of this child's
    baseline; without it every child sees every other child's edits as its own
    unexpected changes.
    """
    raw = run_git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--", ".")
    fields = raw.decode("utf-8", "surrogateescape").split("\0")
    scope = prefix(repo)
    entries = {}
    index = 0
    while index < len(fields) - 1:
        record = fields[index]
        index += 1
        if not record:
            continue
        code, path = record[:2], record[3:]
        # Porcelain v1 supplies an additional original path for renames/copies.
        if "R" in code or "C" in code:
            index += 1
        if scope:
            if not path.startswith(scope):
                continue
            path = path[len(scope):]
        entries[path] = code
    return entries


def fingerprint(repo, relative_path):
    path = repo / relative_path
    try:
        stat = path.lstat()
    except FileNotFoundError:
        return None
    if path.is_symlink():
        return "symlink:" + os.readlink(path)
    if not path.is_file():
        return f"special:{stat.st_mode:o}"
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def ignored(path):
    return path == ".agent-workflow/runs" or path.startswith(".agent-workflow/runs/")


def snapshot(repo, run_dir):
    entries = status(repo)
    files = {
        path: {"status": code, "fingerprint": fingerprint(repo, path)}
        for path, code in sorted(entries.items())
        if not ignored(path)
    }
    baseline = {
        "version": 1,
        "repository_root": str(repo.resolve()),
        # `head` and `repository_prefix` describe the ENCLOSING Git repository.
        # For a monorepo child they are the monorepo's HEAD and the child's path
        # within it; `pre_existing_changes` keys stay child-relative.
        "repository_prefix": prefix(repo),
        "head": run_git(repo, "rev-parse", "HEAD").decode().strip(),
        "pre_existing_changes": files,
    }
    output = run_dir / "baseline.json"
    output.write_text(json.dumps(baseline, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def load_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        fail(f"cannot read {path}: {error}")


def compare(repo, run_dir, state_path):
    baseline = load_json(run_dir / "baseline.json")
    state = load_json(state_path)
    previous = baseline.get("pre_existing_changes", {})
    current = {
        path: {"status": code, "fingerprint": fingerprint(repo, path)}
        for path, code in status(repo).items()
        if not ignored(path)
    }
    approved = set(state.get("approved_files", []))
    workflow_changed = []
    preserved = []
    altered_pre_existing = []

    for path in sorted(set(previous) | set(current)):
        before, after = previous.get(path), current.get(path)
        if before is None:
            reason = "introduced_after_baseline" if after["status"] == "??" else "changed_after_baseline"
            workflow_changed.append({"path": path, "reason": reason})
        elif after is None:
            altered_pre_existing.append({"path": path, "reason": "returned_to_clean_or_removed"})
            workflow_changed.append({"path": path, "reason": "changed_pre_existing_work"})
        elif before == after:
            preserved.append(path)
        else:
            altered_pre_existing.append({"path": path, "reason": "content_or_git_status_changed"})
            workflow_changed.append({"path": path, "reason": "changed_pre_existing_work"})

    unexpected = [item for item in workflow_changed if item["path"] not in approved]
    manifest = {
        "version": 1,
        "baseline": "baseline.json",
        "approved_files": sorted(approved),
        "workflow_changed": workflow_changed,
        "pre_existing_changes_preserved": preserved,
        "pre_existing_changes_modified": altered_pre_existing,
        "unexpected_changes": unexpected,
    }
    (run_dir / "changed-files.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def main(argv):
    if len(argv) < 2 or argv[1] not in {"snapshot", "compare"}:
        fail("usage: workflow-changes.py snapshot|compare REPOSITORY_ROOT RUN_DIR [STATE_JSON]")
    if (argv[1] == "snapshot" and len(argv) != 4) or (argv[1] == "compare" and len(argv) != 5):
        fail("usage: workflow-changes.py snapshot|compare REPOSITORY_ROOT RUN_DIR [STATE_JSON]")
    action, repo, run_dir = argv[1], Path(argv[2]), Path(argv[3])
    if not repo.is_dir() or not run_dir.is_dir():
        fail("repository root and run directory must exist")
    if action == "snapshot":
        snapshot(repo, run_dir)
        return
    if len(argv) != 5:
        fail("compare requires a state JSON path")
    compare(repo, run_dir, Path(argv[4]))


if __name__ == "__main__":
    main(sys.argv)
