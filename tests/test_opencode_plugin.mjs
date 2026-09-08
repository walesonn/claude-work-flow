import assert from "node:assert/strict"
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import test from "node:test"

import {
  WorkflowPlugin,
  normalizeGuardEvents,
  patchPaths,
  resolveHook,
} from "../.opencode/plugins/workflow.js"

const ROOT = new URL("..", import.meta.url).pathname.replace(/\/$/, "")

test("patchPaths extracts and de-duplicates every affected path", () => {
  const patch = `*** Begin Patch
*** Update File: src/a.js
@@
-old
+new
*** Move to: src/b.js
*** Add File: test/new.test.js
+test
*** Update File: src/a.js
@@
-again
+done
*** End Patch`

  assert.deepEqual(patchPaths(patch), [
    "src/a.js",
    "test/new.test.js",
    "src/b.js",
  ])
})

test("normalizeGuardEvents maps OpenCode file tools to the Python hook protocol", () => {
  assert.deepEqual(normalizeGuardEvents("edit", { filePath: "src/a.js" }), [
    { tool_name: "Edit", tool_input: { file_path: "src/a.js" } },
  ])
  assert.deepEqual(normalizeGuardEvents("write", { filePath: "src/new.js" }), [
    { tool_name: "Write", tool_input: { file_path: "src/new.js" } },
  ])
  assert.deepEqual(normalizeGuardEvents("bash", { command: "git status" }), [
    { tool_name: "Bash", tool_input: { command: "git status" } },
  ])
})

test("normalizeGuardEvents expands apply_patch into one guarded event per path", () => {
  const events = normalizeGuardEvents("apply_patch", {
    patchText: `*** Begin Patch
*** Delete File: src/old.js
*** Add File: src/new.js
+replacement
*** End Patch`,
  })

  assert.deepEqual(events, [
    { tool_name: "Write", tool_input: { file_path: "src/old.js" } },
    { tool_name: "Write", tool_input: { file_path: "src/new.js" } },
  ])
})

test("normalizeGuardEvents fails closed for malformed write calls and patches", () => {
  assert.throws(() => normalizeGuardEvents("edit", {}), /no filePath/)
  assert.throws(
    () => normalizeGuardEvents("apply_patch", { patchText: "not a patch" }),
    /no recognizable file markers/,
  )
})

test("normalizeGuardEvents ignores tools that do not mutate repository files", () => {
  assert.deepEqual(normalizeGuardEvents("read", { filePath: "README.md" }), [])
  assert.deepEqual(normalizeGuardEvents("open-pencil_get_node", { id: "1" }), [])
})

test("normalizeGuardEvents routes agent-browser calls to the guard as shell commands", () => {
  // Browser automation used to be an MCP server the guard never saw. As a CLI it
  // is an ordinary bash call, which is exactly what lets workflow-guard.py scope
  // it to the retest phase under OpenCode as well as Claude Code.
  assert.deepEqual(normalizeGuardEvents("bash", { command: "agent-browser open http://localhost:3000" }), [
    { tool_name: "Bash", tool_input: { command: "agent-browser open http://localhost:3000" } },
  ])
})

test("resolveHook prefers the project hooks and falls back to the global install", () => {
  const previous = process.env.CLAUDE_CONFIG_DIR
  const sandbox = mkdtempSync(join(tmpdir(), "workflow-hooks-"))
  const config = join(sandbox, "config")
  const project = join(sandbox, "project")
  mkdirSync(join(config, "hooks"), { recursive: true })
  mkdirSync(project, { recursive: true })
  writeFileSync(join(config, "hooks", "workflow-guard.py"), "")
  process.env.CLAUDE_CONFIG_DIR = config

  try {
    // A project copy always wins, so a repo-local install keeps working.
    assert.equal(
      resolveHook(ROOT, "workflow-guard.py"),
      join(ROOT, ".claude", "hooks", "workflow-guard.py"),
    )
    // No project copy is the normal case for a user-level install.
    assert.equal(
      resolveHook(project, "workflow-guard.py"),
      join(config, "hooks", "workflow-guard.py"),
    )
    // Neither present: name the project path so the failure is actionable.
    assert.equal(
      resolveHook(project, "workflow-audit.py"),
      join(project, ".claude", "hooks", "workflow-audit.py"),
    )
  } finally {
    if (previous === undefined) delete process.env.CLAUDE_CONFIG_DIR
    else process.env.CLAUDE_CONFIG_DIR = previous
  }
})

test("plugin blocks destructive shell calls and .env reads through the Python bridge", async () => {
  const hooks = await WorkflowPlugin({ directory: ROOT })
  await assert.rejects(
    hooks["tool.execute.before"](
      { tool: "bash", sessionID: "test", callID: "call" },
      { args: { command: "git push origin main" } },
    ),
    /destructive/,
  )
  await assert.rejects(
    hooks["tool.execute.before"](
      { tool: "read", sessionID: "test", callID: "call" },
      { args: { filePath: "/tmp/project/.env" } },
    ),
    /reading a \.env file/,
  )
})

test("audit failures remain non-blocking after a tool has completed", async () => {
  const hooks = await WorkflowPlugin({ directory: "/definitely/missing/workflow-root" })
  await assert.doesNotReject(
    hooks["tool.execute.after"](
      {
        tool: "edit",
        sessionID: "test",
        callID: "call",
        args: { filePath: "src/a.js" },
      },
      { title: "edit", output: "done", metadata: {} },
    ),
  )
})
