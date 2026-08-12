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
  assert.deepEqual(normalizeGuardEvents("playwright_browser_type", { text: "secret" }), [])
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

test("plugin config preserves a user Playwright server and keeps its tools globally denied", async () => {
  const hooks = await WorkflowPlugin({ directory: ROOT })
  const empty = {}
  await hooks.config(empty)
  assert.deepEqual(empty.mcp.playwright.command, ["npx", "-y", "@playwright/mcp@latest"])
  assert.equal(empty.permission["playwright_*"], "deny")

  const configured = {
    mcp: {
      playwright: { type: "local", command: ["custom-playwright"] },
    },
    permission: { "playwright_*": "ask" },
  }
  await hooks.config(configured)
  assert.deepEqual(configured.mcp.playwright.command, ["custom-playwright"])
  assert.equal(configured.permission["playwright_*"], "deny")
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
