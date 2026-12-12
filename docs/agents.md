# Coding agents

tasker is designed to be used by coding agents as much as by people. Agents use the same CLI, with `--json` output
and fixed exit codes, and learn the workflow from `tasker instructions`.

## Install

```sh
tasker install                     # every detected agent
tasker install codex claude        # only these
tasker install --link              # symlink the skill instead of copying it (for tasker development)
tasker install --no-instructions   # only the skill
```

An agent is detected when its configuration folder exists or its command is on `PATH`.

| Agent | Name | Skill | Global instructions |
|---|---|---|---|
| Codex | `codex` | `~/.agents/skills/tasker` | block in `$CODEX_HOME/AGENTS.md` (`~/.codex/AGENTS.md`) |
| Claude Code | `claude` | `~/.claude/skills/tasker` | block in `~/.claude/CLAUDE.md` (`$CLAUDE_CONFIG_DIR` is honoured) |
| Copilot CLI | `copilot` | `~/.copilot/skills/tasker` | own file `~/.copilot/instructions/tasker.instructions.md` (`$COPILOT_HOME` is honoured) |
| opencode | `opencode` | `~/.config/opencode/skills/tasker` | block in `~/.config/opencode/AGENTS.md`; see below |

**opencode and `CLAUDE.md`.** While `~/.config/opencode/AGENTS.md` does not exist, opencode reads
`~/.claude/CLAUDE.md` as its global instructions. Creating that `AGENTS.md` would make opencode stop reading your
`CLAUDE.md`, so tasker puts the block into `~/.claude/CLAUDE.md` instead and leaves the fallback in place.

### What changes

- **The skill** is a folder with a short `SKILL.md`: its description tells the agent when tasker is relevant, and its
  body tells it to run `tasker instructions`. Copies carry the tasker version, so `tasker doctor` can report an
  outdated skill; re-running `tasker install` updates it. A `tasker` skill folder that tasker did not create is never
  overwritten.
- **The instruction block** is two lines between markers:

  ```
  <!-- tasker:begin -->
  In a git repository, run `tasker context` at the start of task-related work. Record tasks, ideas, and plans with the `tasker` skill (`tasker instructions`), not in repository files.
  <!-- tasker:end -->
  ```

  tasker asks before adding it to a file that exists and has no block yet (`--yes` skips the question); it never
  changes anything outside the markers.

### Undo

```sh
tasker uninstall            # every agent where tasker is installed
tasker uninstall copilot
```

This removes the skill and the block (or the Copilot file). A block that another installed agent also reads (Claude
Code and opencode share `~/.claude/CLAUDE.md`) stays until both are uninstalled.

## The workflow agents follow

`tasker instructions` prints the overview; `tasker instructions <topic>` prints a topic: `items`, `projects`,
`plans`, `github`, `migration`. The text ships with the CLI, so it always matches the installed commands. In short:

1. **Orient**: `tasker where`. When the folder belongs to no project, the agent offers to attach it to a project,
   to create one, or to work with global ideas only.
2. **Context**: `tasker context` at the start of task-related work. Operational and cross-repository facts go to the
   project's `context.md` (`tasker context --path`); facts about the code go to the repository's `AGENTS.md`.
3. **Adding items**: search for duplicates first, ask about priority and severity instead of guessing, write a body
   that stands on its own, and use `--from` for work discovered along the way.
4. **Closing**: `done` with a summary; `cancel` with a reason, after telling the user which linked issues will be
   closed.
5. **Plans**: link plans written to `docs/plans/` to their item, or create one with `tasker plan new`.
6. **GitHub**: preview issues before creating them (`--dry-run`), and add `Fixes #N` to pull requests for tasks
   with a linked issue.

Agents never read or write the database directly, never commit tasker files or links, and report the IDs of
everything they change.

### Importing existing task files

The `migration` topic describes a one-time import of Markdown task files (a current-work file and a backlog file) into
tasker: the agent proposes a mapping (sections to groups, records to backlog tasks, reference notes to
`context.md`), waits for approval, creates the items, and deletes the files after you confirm.

## JSON output and exit codes

Every command accepts `--json`. Errors are printed as `{"error": {"code", "message", "hint", "candidates"}}`.

| Exit code | Meaning |
|---|---|
| 0 | Success |
| 2 | Usage error, including "not initialized" |
| 3 | Not found |
| 4 | Ambiguous; `candidates` lists the matches |
| 5 | Status change not allowed |
| 6 | `gh` or git failed |

`tasker doctor` exits with 1 when a check fails.
