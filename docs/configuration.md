# Configuration

## `~/.tasker/config.toml`

`tasker init` creates the file; tasker rewrites it when settings change (the data root, the TUI theme and layout). Only values
that differ from the defaults are written, so the file stays short and new defaults apply.

```toml
data_root = "/Users/me/tasker-data"     # set by `tasker init`
clone_dir = "/Users/me/Work"            # where new GitHub repositories are cloned

[backup]
interval_minutes = 0                    # 0: snapshot after every change; N: at most one snapshot per N minutes
keep_recent = 50                        # newest snapshots to keep
keep_daily = 30                         # days for which one snapshot per day is kept

[tui]
icons = true                            # false: letters instead of emoji in the lists
theme = "nord"                          # saved when you change the theme in the TUI
detail = "right"                        # project tabs: details "right" of the list or at the "bottom"; saved by L
idea_detail = "right"                   # the same for global ideas
sidebar_width = 40                      # panel sizes in columns or rows, saved when you drag a separator; delete one for the default
detail_width = 60                       # details right of the list
files_height = 10                       # files under the details, in the same layout
detail_height = 20                      # details under the list
files_width = 50                        # files beside the details, in the same layout
sort_backlog = "priority desc"          # saved by the header menus; also sort_current, sort_ideas, sort_global
filter_backlog = "priority=High;group=TUI,-"  # the same; - is "(blank)"; also filter_current, …_ideas, …_global

[session]
rename = true                           # false: starting a task does not rename the tab or the agent session
name_format = "{ref} {title}"           # fields: {ref} (T-12), {id} (12), {title}, {project}
max_length = 30                         # longer names are cut and end in …

[work]
harness = "claude"                      # agent for `tasker work`; default: the last one used
last_harness = "claude"                 # saved by `tasker work` and the TUI

[updates]
check_interval_minutes = 60             # how often to look for a new tasker release; 0: never
```

Every setting except `data_root` and `[work]` has the default shown; both `[work]` settings are unset by default.

## Environment variables

| Variable | Effect |
|---|---|
| `TASKER_HOME` | Folder for `config.toml` and the database instead of `~/.tasker` |
| `TASKER_NO_UPDATE_CHECK` | When set, tasker never looks for new releases |
| `TASKER_PROJECT` | Project slug to use when `--project` is not given (rule 2 of project resolution) |
| `VISUAL`, `EDITOR` | Editor used by the TUI |
| `CODEX_HOME`, `CLAUDE_CONFIG_DIR`, `COPILOT_HOME`, `XDG_CONFIG_HOME` | Where `tasker install` finds each agent's configuration |
| `REX_BLOCK`, `CMUX_TAB_ID`, `AGTERM_SESSION_ID` | Tell `tasker start` that the tab belongs to Rex, cmux, or agterm, so it renames the tab through that terminal's CLI |
| `CLAUDE_CODE_SESSION_ID`, `TASKER_AGENT_SESSION` | The agent session that starts a task (`TASKER_AGENT_SESSION` is `<harness>:<id>`, for agent plugins) |
| `OPENCODE_DISABLE_CLAUDE_CODE_PROMPT` | When set, `tasker install` writes opencode's block to its own `AGENTS.md` (opencode then doesn't read `~/.claude/CLAUDE.md`) |

## Files

| Path | Content |
|---|---|
| `~/.tasker/config.toml` | Settings |
| `~/.tasker/tasker.db` | The database (SQLite, WAL mode) |
| `~/.tasker/snapshot.lock` | Lock that lets one tasker command at a time write a snapshot |
| `~/.tasker/update-check.json` | When tasker last looked for a release, the latest one found, and when it last printed the notice |
| `~/.tasker/integrations.json` | Settings tasker added to agent configurations, so that `tasker uninstall` removes only those |
| `~/.tasker/pre-restore-<time>.db` | The database as it was before a `tasker restore` |
| `<data root>/tasker.toml` | Marks the data root; holds its format version |
| `<data root>/projects/<slug>/` | `plans/`: the inbox for plans not yet filed with an item; project-wide files; `context.md` until it is converted into memories |
| `<data root>/items/T-<id>/` | Attachments of an item, and its plans in `plans/` |
| `<data root>/backup/` | Database snapshots |
| `<clone>/docs/plans`, `<clone>/.tasker` | Links to the project's folders, listed in `.git/info/exclude` |

## Update check

tasker asks GitHub for the latest release (`api.github.com/repos/pbeast/tasker/releases/latest`, without
credentials) at most once per `check_interval_minutes`, and remembers the answer in `~/.tasker/update-check.json`.
Offline or on any error it stays silent and tries again after the next interval. When a newer release exists:

- every command prints a `notice:` line on standard error, at most once per interval; standard output, and so
  `--json` output, is unchanged;
- `tasker context` reports it every time (`update` in `--json`);
- `tasker doctor` warns about it;
- the TUI shows it when it starts.

Upgrade with `tasker upgrade`: it runs `uv tool upgrade tasker`, refreshes the agent integrations that are installed,
and lets the new version upgrade the data folder when its format changed (`tasker doctor --migrate`). Turn the check off with `check_interval_minutes = 0` or `TASKER_NO_UPDATE_CHECK=1`.

## `tasker doctor`

```sh
tasker doctor
tasker doctor --fix
tasker doctor --migrate
tasker doctor --json
```

| Check | What it looks at |
|---|---|
| database | SQLite integrity check |
| data root | The folder exists, is writable, and has `tasker.toml` |
| data format | The data folder is at this version's format; otherwise a warning to run `tasker doctor --migrate`, or an error when the data folder is older than an already migrated database (restored without it) |
| project folders | Every project has its plans inbox (`--fix` creates it), and no plan waits there unfiled |
| clone … | Every known clone still exists and has correct links and exclude entries (`--fix` repairs links, but never moves a real `docs/plans` folder; it forgets clones that no longer exist after asking, or with `--yes`). Clones attached with `--no-link` are not checked for links until `tasker project link-dirs` links them |
| workspace … | Every bound VS Code workspace file still exists (`--fix` forgets missing ones, as for clones) |
| snapshots | A snapshot exists and the newest is less than 7 days old |
| integration … | Each detected agent has the skill installed, at the current version |
| cloud storage | On macOS, for a data root under `~/Library/CloudStorage` (OneDrive, Dropbox, Google Drive): files under `projects/` that are online-only |
| github | `gh` is installed and logged in; shows the active account |
| updates | A newer tasker release exists (always asks GitHub; skipped when the update check is off) |

Problems are reported as warnings or errors with a hint; the exit code is 1 when any check is an error.

`--migrate` first upgrades the data folder to this version's format and reports what it changed, or that it is up to
date (`migration` in `--json`). Without `--migrate`, doctor changes nothing and the data format check warns. Other
commands upgrade the data folder when they first open it, reporting it as `notice:` lines on stderr; `tasker upgrade`
runs `tasker doctor --migrate` with the new version so it happens at once.
