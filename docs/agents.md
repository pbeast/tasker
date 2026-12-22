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
  outdated skill; `tasker upgrade` (or re-running `tasker install`) updates it. A `tasker` skill folder that tasker did not create is never
  overwritten.
- **The instruction block** is two lines between markers:

  ```
  <!-- tasker:begin -->
  In a git repository, run `tasker context` at the start of task-related work. Record tasks, ideas, and plans with the `tasker` skill (`tasker instructions`), not in repository files. tasker is the project memory: save what you learn about a project there (`tasker instructions memory`), not in your own memory, which keeps only the user's personal preferences. When asked for significant work that no item tracks, offer to create a task for it first.
  <!-- tasker:end -->
  ```

  tasker asks before adding it to a file that exists and has no block yet (`--yes` skips the question); it never
  changes anything outside the markers.

### Session names

When work on a task starts (`tasker start <id>`, also for a task that is already current, `add task --current`,
`to-task --current`, or `tasker session name <id>`), tasker names the terminal tab and the agent session after the task,
for example `T-47 Rename the agent session…`, so parallel agent tabs can be told apart.

- **Terminal tab.** In Rex, cmux, and agterm tasker runs the terminal's own command (`rex session rename`,
  `cmux tab rename`, `agtermctl session rename`), which works even when an agent runs tasker. In other terminals it
  sends the OSC 2 title sequence, which works when you run tasker in your shell (an agent's commands have no terminal).
- **Claude Code.** `tasker install claude` asks before adding three hooks to `~/.claude/settings.json`, all running
  `tasker hook claude`: `PostToolUse` (Bash) sets the tab title right after the task starts, `UserPromptSubmit` and
  `SessionStart` (resume) set the session title, as `/rename` does. Each name is applied once, so your own `/rename`
  stays. tasker then asks whether to set `CLAUDE_CODE_DISABLE_TERMINAL_TITLE=1`, because Claude Code otherwise keeps
  replacing the tab title. `--no-hooks` skips both; `--yes` accepts both. The hooks run the `tasker` on your PATH and
  never block a prompt; install warns when that `tasker` is missing or too old to have `tasker hook`.
- **Copilot CLI, opencode.** No hook can set the session name (opencode: planned plugin), so the agent suggests that
  you type `/rename <name>`.
- Turn it off with `[session] rename = false` (see [Configuration](configuration.md)).

### Upgrade

```sh
tasker upgrade
```

Runs `uv tool upgrade tasker`, then, with the new version, refreshes everything `tasker install` set up: the skill
in every agent that has it (keeping copy or `--link`), and the instruction blocks and Claude Code hooks where they
are present. It adds nothing new and asks nothing. Last, it lets the new version upgrade the data folder when its
format changed (`tasker doctor --migrate`) and prints what that did.

### Undo

```sh
tasker uninstall            # every agent where tasker is installed
tasker uninstall copilot
```

This removes the skill, the block (or the Copilot file), the Claude Code hooks, and the terminal title setting if
tasker added it. A block that another installed agent also reads (Claude
Code and opencode share `~/.claude/CLAUDE.md`) stays until both are uninstalled.

## Starting an agent on an item

`tasker work <id>` (or Enter on an item in the TUI) opens a coding agent on the item: in a new, focused tab in Rex or
cmux, else in the current terminal (`--here` forces that). The tab is named like a started task (see
[Session names](#session-names)). The agent starts in the item's repository: a known clone of the item's repository,
else of another repository of the project, else a project workspace; a global idea opens in the current folder.

The agent is the one given with `--harness`, else `[work] harness` from the
[configuration](configuration.md), else the last one used, else the only one installed. Its first message asks it to:

- **for a task**: load it (`tasker show`, `tasker context`, the task's plans), run `tasker start`, read the code the
  task touches, and discuss it with you, agreeing on the design before changing any code;
- **for an idea**: load it and discuss it with you, research it into the idea's plans folder where that helps, and at
  the end offer to turn it into a task or a project, or to cancel it.

Done, cancelled, and promoted items are refused; reopen them first.

## The workflow agents follow

`tasker instructions` prints the overview; `tasker instructions <topic>` prints a topic: `items`, `projects`,
`memory`, `plans`, `attachments`, `github`, `migration`. The text ships with the CLI, so it always matches the installed commands. In short:

1. **Orient**: `tasker where`. When the folder belongs to no project, the agent offers to attach it to a project,
   to create one, or to work with global ideas only.
2. **Context and memory**: `tasker context` at the start of task-related work. tasker is the project memory: what
   the agent learns about a project (facts, procedures, exceptions, decisions, instructions) goes to tasker memory
   (`tasker memory add`), not to the agent's own memory or the repository; the repository's `AGENTS.md` keeps only
   rules everyone working in it needs. See [Project memory](concepts.md#project-memory).
3. **Adding items**: search for duplicates first, ask about priority and severity instead of guessing, write a body
   that stands on its own, and use `--from` for work discovered along the way. When you ask for significant work
   that no item tracks (a feature, a fix beyond a one-liner, work for its own branch or pull request), the agent
   offers to create a task first, or to start a matching item; if you decline, it does the work untracked and
   doesn't ask again.
4. **Closing**: `done` with a summary; `cancel` with a reason, after telling the user which linked issues will be
   closed.
5. **Plans**: create a plan in the item with `tasker plan new`, or file a plan written to `docs/plans/` with its item
   (`tasker plan link`).
6. **GitHub**: preview issues before creating them (`--dry-run`), and add `Fixes #N` to pull requests for tasks
   with a linked issue.

Agents never read or write the database directly, never commit tasker files or links, and report the IDs of
everything they change.

### New versions

When a newer tasker release exists, commands print one line on standard error, at most once an hour (see
[Update check](configuration.md#update-check)), in text and `--json` mode alike:

```
notice: tasker 0.3.0 is available (you have 0.2.0). Tell the user; upgrade with: tasker upgrade
```

`tasker context` reports it every time: a `tasker update` section, or `"update": {"current", "latest", "command",
"instructions"}` in `--json` (`null` when there is none). Agents tell you once per session and don't upgrade on their
own.

### Importing existing task files

The `migration` topic describes a one-time import of Markdown task files (a current-work file and a backlog file) into
tasker: the agent proposes a mapping (sections to groups, records to backlog tasks, reference notes to
project memories), waits for approval, creates the items, and deletes the files after you confirm.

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
