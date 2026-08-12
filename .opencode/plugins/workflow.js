import { spawn } from "node:child_process"
import { existsSync } from "node:fs"
import { homedir } from "node:os"
import { basename, join } from "node:path"

const AUDITED_TOOLS = new Set(["bash", "edit", "write", "apply_patch"])
const TIMEOUT_MS = 10_000
const MAX_OUTPUT_BYTES = 1024 * 1024

function unique(items) {
  return [...new Set(items)]
}

/** Locate a Python hook, preferring the project's own copy over the global one.
 *
 * The hooks may be installed per repository or once at user level. Either way
 * they read their run state from CLAUDE_PROJECT_DIR, so only the script's own
 * location varies. A missing project copy is the normal case for a global
 * install, not an error — but if neither exists, return the project path so the
 * spawn failure names the location an install would have used.
 */
export function resolveHook(directory, script) {
  const projectHook = join(directory, ".claude", "hooks", script)
  if (existsSync(projectHook)) return projectHook

  const globalHooks = process.env.CLAUDE_CONFIG_DIR || join(homedir(), ".claude")
  const globalHook = join(globalHooks, "hooks", script)
  return existsSync(globalHook) ? globalHook : projectHook
}

/** Extract every path affected by an OpenCode apply_patch call. */
export function patchPaths(patchText) {
  if (typeof patchText !== "string" || !patchText.trim()) return []

  const paths = []
  const marker = /^\*\*\* (?:Add|Update|Delete) File: (.+)$/gm
  const move = /^\*\*\* Move to: (.+)$/gm
  let match

  while ((match = marker.exec(patchText)) !== null) paths.push(match[1].trim())
  while ((match = move.exec(patchText)) !== null) paths.push(match[1].trim())
  return unique(paths.filter(Boolean))
}

/** Convert one OpenCode tool call into calls understood by workflow-guard.py. */
export function normalizeGuardEvents(tool, args = {}) {
  switch (tool) {
    case "bash":
      return [{ tool_name: "Bash", tool_input: { command: args.command } }]
    case "edit":
      if (typeof args.filePath !== "string" || !args.filePath) {
        throw new Error("Workflow guard blocked an edit call with no filePath.")
      }
      return [{ tool_name: "Edit", tool_input: { file_path: args.filePath } }]
    case "write":
      if (typeof args.filePath !== "string" || !args.filePath) {
        throw new Error("Workflow guard blocked a write call with no filePath.")
      }
      return [{ tool_name: "Write", tool_input: { file_path: args.filePath } }]
    case "apply_patch": {
      const paths = patchPaths(args.patchText)
      if (paths.length === 0) {
        throw new Error("Workflow guard blocked an apply_patch call with no recognizable file markers.")
      }
      return paths.map((filePath) => ({
        tool_name: "Write",
        tool_input: { file_path: filePath },
      }))
    }
    default:
      return []
  }
}

function isDotEnvRead(tool, args) {
  return tool === "read" && typeof args?.filePath === "string" && basename(args.filePath) === ".env"
}

function runHook(script, event, directory) {
  return new Promise((resolve, reject) => {
    const child = spawn("python3", [script], {
      cwd: directory,
      env: {
        ...process.env,
        CLAUDE_PROJECT_DIR: directory,
        PYTHONDONTWRITEBYTECODE: "1",
      },
      stdio: ["pipe", "pipe", "pipe"],
    })

    let stdout = ""
    let stderr = ""
    let outputBytes = 0
    let settled = false
    let timer

    const finish = (error, result) => {
      if (settled) return
      settled = true
      clearTimeout(timer)
      if (error) reject(error)
      else resolve(result)
    }

    const collect = (target) => (chunk) => {
      outputBytes += chunk.length
      if (outputBytes > MAX_OUTPUT_BYTES) {
        child.kill("SIGKILL")
        finish(new Error(`Workflow hook ${basename(script)} exceeded its output limit.`))
        return
      }
      if (target === "stdout") stdout += chunk.toString()
      else stderr += chunk.toString()
    }

    child.stdout.on("data", collect("stdout"))
    child.stderr.on("data", collect("stderr"))
    child.on("error", (error) => finish(error))
    child.on("close", (code) => {
      if (code !== 0) {
        finish(new Error(`Workflow hook ${basename(script)} exited ${code}: ${stderr.trim() || "no error output"}`))
        return
      }
      finish(null, { stdout, stderr })
    })

    timer = setTimeout(() => {
      child.kill("SIGKILL")
      finish(new Error(`Workflow hook ${basename(script)} timed out after ${TIMEOUT_MS}ms.`))
    }, TIMEOUT_MS)

    child.stdin.end(JSON.stringify(event))
  })
}

async function enforce(event, directory) {
  const script = resolveHook(directory, "workflow-guard.py")
  const { stdout } = await runHook(script, event, directory)
  if (!stdout.trim()) return

  let decision
  try {
    decision = JSON.parse(stdout)
  } catch {
    throw new Error("Workflow guard returned malformed JSON and the tool call was blocked.")
  }

  const hook = decision?.hookSpecificOutput
  if (hook?.permissionDecision === "deny") {
    throw new Error(hook.permissionDecisionReason || "Workflow guard denied this tool call.")
  }
}

async function audit(event, directory) {
  const script = resolveHook(directory, "workflow-audit.py")
  await runHook(script, event, directory)
}

export const WorkflowPlugin = async ({ directory, client }) => ({
  config: async (config) => {
    config.mcp ??= {}
    config.mcp.playwright ??= {
      type: "local",
      command: ["npx", "-y", "@playwright/mcp@latest"],
      enabled: true,
    }

    config.permission ??= {}
    config.permission["playwright_*"] = "deny"
  },

  "tool.execute.before": async (input, output) => {
    if (isDotEnvRead(input.tool, output.args)) {
      throw new Error("Workflow guard blocked reading a .env file.")
    }

    const events = normalizeGuardEvents(input.tool, output.args)
    for (const event of events) await enforce(event, directory)
  },

  "tool.execute.after": async (input, output) => {
    if (!AUDITED_TOOLS.has(input.tool)) return

    try {
      await audit(
        {
          runtime: "opencode",
          session_id: input.sessionID,
          call_id: input.callID,
          tool_name: input.tool,
          tool_input: input.args,
          tool_output: {
            title: output.title,
            output: output.output,
            metadata: output.metadata,
          },
        },
        directory,
      )
    } catch (error) {
      // Audit is evidence, not a gate. Match workflow-audit.py's fail-quiet
      // behavior so a logging problem never turns a completed edit into an
      // apparent tool failure.
      try {
        await client?.app?.log?.({
          body: {
            service: "disciplined-workflow",
            level: "error",
            message: `workflow audit failed: ${error instanceof Error ? error.message : String(error)}`,
          },
        })
      } catch {
        // Structured logging itself is best-effort.
      }
    }
  },
})
