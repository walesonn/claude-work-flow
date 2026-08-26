# DeepSeek Harness port

DSH equivalent of `.claude/commands/`. Eleven user-invocable **skills** — DSH has no
`.claude/commands` loader, so each command is ported to a flat skill file that DSH's
filesystem skill provider discovers under `<projectRoot>/.dsh/skills` (rank 100).

| Command | Skill file |
|---|---|
| `/workflow-init` | `.dsh/skills/workflow-init.md` |
| `/workflow-plan` | `.dsh/skills/workflow-plan.md` |
| `/workflow-execute` | `.dsh/skills/workflow-execute.md` |
| `/workflow-resume` | `.dsh/skills/workflow-resume.md` |
| `/workflow-repair` | `.dsh/skills/workflow-repair.md` |
| `/workflow-status` | `.dsh/skills/workflow-status.md` |
| `/workflow-mono-init` | `.dsh/skills/workflow-mono-init.md` |
| `/workflow-mono-plan` | `.dsh/skills/workflow-mono-plan.md` |
| `/workflow-mono-execute` | `.dsh/skills/workflow-mono-execute.md` |
| `/workflow-mono-resume` | `.dsh/skills/workflow-mono-resume.md` |
| `/workflow-mono-status` | `.dsh/skills/workflow-mono-status.md` |

Invocation is unchanged: type `/workflow-plan <task>` in a DSH session. A whitespace-bounded
`/name` token in direct user input injects that skill's body as a user-role instruction block
appended after the message.

## Port rules

Bodies are otherwise verbatim copies of `.claude/commands/`; only these four things differ.

1. **Frontmatter.** DSH requires `name` and `description`. `disable-model-invocation: true`
   carries over unchanged and keeps every skill out of the model-facing catalog, exactly like the
   Claude Code commands — the model cannot self-trigger a workflow phase. `argument-hint` is not a
   DSH field; it is retained as documentation and ignored by the parser.
2. **`$ARGUMENTS`.** DSH performs no argument substitution. Each skill opens with an
   `**Arguments**` paragraph binding the text after the `/name` token to a named placeholder
   (`<run-id>`, `<task-description>`, `<mode>`), and the body uses that placeholder.
3. **Phase agents.** DSH has no named-subagent registry, so `.claude/agents/*.md` is not loaded
   automatically and is NOT duplicated here — it stays the single source of truth. Skills that
   invoke a phase carry a `**Phase agents under DSH**` block instructing the agent to read
   `.claude/agents/<agent>.md`, drop its frontmatter, and pass the body as the preamble of a
   `subagent` delegation, restating that phase's `tools`/`disallowedTools` limits as instructions.
   The delegation runs in the foreground and its final text is saved verbatim as the phase artifact.
4. **Scope guard.** The `.claude/` PreToolUse guard does not run under DSH unless Claude Code hooks
   are configured for the session, so `workflow-execute` and `workflow-mono-execute` carry a
   `**Scope guard under DSH**` block requiring the agent to check each edit against
   `approved_files` itself. The post-hoc `workflow-changes.py compare` attribution check is
   unchanged and remains mandatory.

Hooks and state are shared, not forked: the skills still call `python3 .claude/hooks/*.py` and
still read and write `.agent-workflow/`. A run created under DSH is inspectable and resumable from
Claude Code and OpenCode, and the reverse.

## Known gaps versus Claude Code

- **No hard scope enforcement.** Rule 4 above is instruction-level discipline, not a guard that can
  refuse a write. To restore enforcement, wire `.claude/settings.json` through DSH's Claude Code
  hooks compatibility package (`dsh-hooks-claude-code`, PreToolUse supported).
- **No per-phase model, `permissionMode`, or `maxTurns`.** `.claude/agents/*.md` declares
  `model: haiku` and `permissionMode: plan` for read-only phases; a DSH `subagent` delegation
  inherits the session's model and permissions instead.
- **Tool restrictions are advisory.** `disallowedTools` is restated in the delegation prompt rather
  than enforced by the runtime.
