# `tasker`

Central registry of tasks, ideas, plans, and project memory.

**Usage**:

```console
$ tasker [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--version`: Show the version and exit.
* `--help`: Show this message and exit.

**Commands**:

* [`init`](#tasker-init): Make a folder the tasker data root (the tasker repository).
* [`where`](#tasker-where): Show the project resolved for the current directory and the rule that matched.
* [`add`](#tasker-add): Add a task or an idea.
* [`edit`](#tasker-edit): Change fields of an item.
* [`start`](#tasker-start): Move a task from the backlog to current work and name the terminal tab and agent session after it.
* [`defer`](#tasker-defer): Move a current task back to the backlog.
* [`reopen`](#tasker-reopen): Reopen a done or cancelled item.
* [`done`](#tasker-done): Mark a task as done and close its open GitHub issues as completed; its attachments stay unless deleted.
* [`cancel`](#tasker-cancel): Cancel a task or an idea and close its open GitHub issues as not planned; attachments stay unless deleted.
* [`to-task`](#tasker-to-task): Turn an idea into a task.
* [`to-idea`](#tasker-to-idea): Turn a task into an idea, or make a task or an open project idea global with --global.
* [`move`](#tasker-move): Move an open item to another project.
* [`link`](#tasker-link): Link an item to an issue, PR, branch, URL, or item; issues and PRs must exist on GitHub.
* [`unlink`](#tasker-unlink): Remove a link from an item.
* [`list`](#tasker-list): List tasks and ideas.
* [`search`](#tasker-search): Search items and memories in all projects (or one with --project).
* [`show`](#tasker-show): Show an item with its links and history.
* [`context`](#tasker-context): Show a project&#x27;s memory, current work, backlog, open ideas, unlinked plans, and issue hints.
* [`work`](#tasker-work): Open a coding agent on an item: in a new Rex or cmux tab, else in this terminal.
* [`hook`](#tasker-hook): Agent hook: name the session after the task it works on (installed by `tasker install`).
* [`install`](#tasker-install): Install the tasker skill, global instructions, and (Claude Code) session naming hooks into coding agents.
* [`uninstall`](#tasker-uninstall): Remove the tasker skill, global instructions, and hooks from coding agents (default: wherever installed).
* [`upgrade`](#tasker-upgrade): Upgrade tasker (`uv tool upgrade tasker`) and refresh the agent skills, instructions, and hooks it installed.
* [`instructions`](#tasker-instructions): Print the agent workflow for tasker.
* [`restore`](#tasker-restore): Replace the database with a snapshot; the current database is kept as a pre-restore copy.
* [`doctor`](#tasker-doctor): Check the database, data root, project folders, repository links, snapshots, and integrations.
* [`completions`](#tasker-completions): Print the shell completion script, for example for `eval &quot;$(tasker completions zsh)&quot;` in ~/.zshrc.
* [`tui`](#tasker-tui): Open the terminal UI.
* [`project`](#tasker-project): Manage projects and their repositories.
* [`memory`](#tasker-memory): Project memory: what is known about a project (facts, procedures, exceptions, decisions, instructions).
* [`session`](#tasker-session): Name the terminal tab and the agent session after an item.
* [`plan`](#tasker-plan): Create, file, list, move, and remove the plans of an item.
* [`attachment`](#tasker-attachment): Copy files into the folder of an item, list them, and remove them.
* [`issue`](#tasker-issue): Create GitHub issues from items.
* [`backup`](#tasker-backup): Snapshot the database.

## `tasker init`

Make a folder the tasker data root (the tasker repository).

**Usage**:

```console
$ tasker init [OPTIONS] [path]
```

**Arguments**:

* `path <path>`: Folder to use as the tasker data root. Default: the current folder.

**Options**:

* `--switch`: Replace the configured data root.
* `--restore / --no-restore`: Restore the newest snapshot when the local database is new.
* `-y, --yes`: Do not ask for confirmation.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker where`

Show the project resolved for the current directory and the rule that matched.

**Usage**:

```console
$ tasker where [OPTIONS]
```

**Options**:

* `--workspace <path>`: VS Code workspace file the caller has open.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker add`

Add a task or an idea.

**Usage**:

```console
$ tasker add [OPTIONS] {kind} [title]
```

**Arguments**:

* `kind <str>`: task or idea.  [required]
* `title <str>`: Title (not with --from-issue).

**Options**:

* `--body <str>`: Body text (Markdown).
* `--body-file <str>`: Read the body from a file; `-` reads standard input.
* `--type <str>`: bug, feature, improvement, or chore.
* `--severity <str>`: Critical, High, Medium, or Low (bugs only).
* `--priority <str>`: High, Medium, or Low.
* `--group <str>`: Group within the project.
* `--repo <str>`: Repository of the project (label or remote).
* `--current`: Start the task right away.
* `--global`: Create a global idea (no project).
* `--from <str>`: Item this work was discovered while doing.
* `--from-issue <str>`: Create the task from a GitHub issue: #N, owner/repo#N, or a URL.
* `-p, --project <str>`: Project slug. Default: resolved from the current directory.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker edit`

Change fields of an item.

**Usage**:

```console
$ tasker edit [OPTIONS] {item_id}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]

**Options**:

* `--title <str>`: New title.
* `--body <str>`: Body text (Markdown).
* `--body-file <str>`: Read the body from a file; `-` reads standard input.
* `--type <str>`: bug, feature, improvement, or chore.
* `--severity <str>`: Critical, High, Medium, or Low; empty clears it.
* `--priority <str>`: High, Medium, or Low.
* `--group <str>`: Group within the project; empty clears it.
* `--repo <str>`: Repository of the project (label or remote).
* `--no-repo`: Clear the repository.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker start`

Move a task from the backlog to current work and name the terminal tab and agent session after it.

On a task that is already current, only names the tab and the session.

**Usage**:

```console
$ tasker start [OPTIONS] {item_id}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker defer`

Move a current task back to the backlog.

**Usage**:

```console
$ tasker defer [OPTIONS] {item_id}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker reopen`

Reopen a done or cancelled item.

**Usage**:

```console
$ tasker reopen [OPTIONS] {item_id}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker done`

Mark a task as done and close its open GitHub issues as completed; its attachments stay unless deleted.

**Usage**:

```console
$ tasker done [OPTIONS] {item_id}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]

**Options**:

* `--summary <str>`: What was done.
* `--keep-issues`: Do not close linked open GitHub issues (and do not ask GitHub).
* `--delete-attachments`: Delete the item&#x27;s attachments; its plans stay.
* `-y, --yes`: Do not ask for confirmation.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker cancel`

Cancel a task or an idea and close its open GitHub issues as not planned; attachments stay unless deleted.

**Usage**:

```console
$ tasker cancel [OPTIONS] {item_id}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]

**Options**:

* `--reason <str>`: Why the item is cancelled.  [required]
* `--keep-issues`: Do not close linked open GitHub issues (and do not ask GitHub).
* `--delete-attachments`: Delete the item&#x27;s attachments; its plans stay.
* `-y, --yes`: Do not ask for confirmation.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker to-task`

Turn an idea into a task.

**Usage**:

```console
$ tasker to-task [OPTIONS] {item_id}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]

**Options**:

* `--current`: Start the task right away.
* `-p, --project <str>`: Project slug. Default: resolved from the current directory.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker to-idea`

Turn a task into an idea, or make a task or an open project idea global with --global.

**Usage**:

```console
$ tasker to-idea [OPTIONS] {item_id}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]

**Options**:

* `--global`: Make it a global idea (no project); also for open project ideas.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker move`

Move an open item to another project.

**Usage**:

```console
$ tasker move [OPTIONS] {item_id}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]

**Options**:

* `--repo <str>`: Repository of the project (label or remote).
* `-p, --project <str>`: Project slug. Default: resolved from the current directory.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker link`

Link an item to an issue, PR, branch, URL, or item; issues and PRs must exist on GitHub.

**Usage**:

```console
$ tasker link [OPTIONS] {item_id} {kind} {ref}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]
* `kind <str>`: issue, pr, branch, url, or discovered-from.  [required]
* `ref <str>`: owner/repo#N, #N, a GitHub URL, a branch, a path, a URL, or an ID.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker unlink`

Remove a link from an item.

**Usage**:

```console
$ tasker unlink [OPTIONS] {item_id} {kind} {ref}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]
* `kind <str>`: issue, pr, branch, url, or discovered-from.  [required]
* `ref <str>`: The reference that was linked.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker list`

List tasks and ideas.

**Usage**:

```console
$ tasker list [OPTIONS] [kind]
```

**Arguments**:

* `kind <str>`: task or idea; default: both.

**Options**:

* `--status <list[str]>`: Status to include (repeatable); default: open ones.
* `--global`: Global ideas only.
* `--all`: Items of all projects and global ideas.
* `--group <str>`: Group within the project.
* `-p, --project <str>`: Project slug. Default: resolved from the current directory.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker search`

Search items and memories in all projects (or one with --project).

**Usage**:

```console
$ tasker search [OPTIONS] {text}
```

**Arguments**:

* `text <str>`: An item ID, or words to look for in titles, bodies, and summaries.  [required]

**Options**:

* `--kind <str>`: task or idea.
* `--limit <int>`: Maximum number of results.  [default: 50]
* `-p, --project <str>`: Project slug. Default: resolved from the current directory.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker show`

Show an item with its links and history.

**Usage**:

```console
$ tasker show [OPTIONS] {item_id}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]

**Options**:

* `--offline`: Do not fetch issue and PR states from GitHub.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker context`

Show a project&#x27;s memory, current work, backlog, open ideas, unlinked plans, and issue hints.

**Usage**:

```console
$ tasker context [OPTIONS]
```

**Options**:

* `-p, --project <str>`: Project slug. Default: resolved from the current directory.
* `--path`: Print the path of the project&#x27;s context.md while it is not converted yet.
* `--offline`: Do not fetch issue and PR states from GitHub.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker work`

Open a coding agent on an item: in a new Rex or cmux tab, else in this terminal.

The agent starts in the item&#x27;s repository with a prompt that loads the item and discusses it with you
before any code changes.

**Usage**:

```console
$ tasker work [OPTIONS] {item_id}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]

**Options**:

* `--harness <str>`: claude, codex, copilot, or opencode. Default:  harness, else the last one used, else the only one installed.
* `--here`: Run the agent in this terminal instead of a new tab.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker hook`

Agent hook: name the session after the task it works on (installed by `tasker install`).

**Usage**:

```console
$ tasker hook [OPTIONS] {harness}
```

**Arguments**:

* `harness <str>`: The agent harness that calls the hook: claude.  [required]

**Options**:

* `--help`: Show this message and exit.

## `tasker install`

Install the tasker skill, global instructions, and (Claude Code) session naming hooks into coding agents.

Default: all detected agents. tasker asks before editing a file it did not create.

**Usage**:

```console
$ tasker install [OPTIONS] [harnesses]...
```

**Arguments**:

* `harnesses... <list[str]>`: Harnesses: codex, claude, copilot, opencode.

**Options**:

* `--link`: Symlink the packaged skill instead of copying it.
* `--no-instructions`: Do not add the tasker block to global instructions.
* `--no-hooks`: Do not add the Claude Code hooks that name sessions after the task.
* `-y, --yes`: Do not ask for confirmation.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker uninstall`

Remove the tasker skill, global instructions, and hooks from coding agents (default: wherever installed).

**Usage**:

```console
$ tasker uninstall [OPTIONS] [harnesses]...
```

**Arguments**:

* `harnesses... <list[str]>`: Harnesses: codex, claude, copilot, opencode.

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker upgrade`

Upgrade tasker (`uv tool upgrade tasker`) and refresh the agent skills, instructions, and hooks it installed.

Only integrations that are already installed are refreshed, each keeping its copy or --link mode. Then the new
version upgrades the data folder to its format (`tasker doctor --migrate`).

**Usage**:

```console
$ tasker upgrade [OPTIONS]
```

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker instructions`

Print the agent workflow for tasker.

**Usage**:

```console
$ tasker instructions [OPTIONS] [topic]
```

**Arguments**:

* `topic <str>`: Topic. Default: the overview.

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker restore`

Replace the database with a snapshot; the current database is kept as a pre-restore copy.

**Usage**:

```console
$ tasker restore [OPTIONS] {snapshot}
```

**Arguments**:

* `snapshot <str>`: Snapshot file path, or a file name in the backup folder.  [required]

**Options**:

* `-y, --yes`: Do not ask for confirmation.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker doctor`

Check the database, data root, project folders, repository links, snapshots, and integrations.

Exits with 1 when a check fails with an error; warnings keep the exit code 0.

**Usage**:

```console
$ tasker doctor [OPTIONS]
```

**Options**:

* `--fix`: Create missing links, exclude entries, and project folders; forget clone paths and workspace files that no longer exist (asks first).
* `--migrate`: Upgrade the data folder to this version&#x27;s format first and report what changed (other commands do it when needed; `tasker upgrade` runs this). Without it, doctor only warns.
* `-y, --yes`: Do not ask for confirmation.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker completions`

Print the shell completion script, for example for `eval &quot;$(tasker completions zsh)&quot;` in ~/.zshrc.

**Usage**:

```console
$ tasker completions [OPTIONS] [shell]
```

**Arguments**:

* `shell <str>`: bash, zsh, fish, powershell, pwsh. Default: the login shell ($SHELL).

**Options**:

* `--help`: Show this message and exit.

## `tasker tui`

Open the terminal UI.

**Usage**:

```console
$ tasker tui [OPTIONS]
```

**Options**:

* `-p, --project <str>`: Project slug. Default: resolved from the current directory.
* `--help`: Show this message and exit.

## `tasker project`

Manage projects and their repositories.

**Usage**:

```console
$ tasker project [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* [`new`](#tasker-project-new): Create a project, optionally from an idea and with a new GitHub repository.
* [`list`](#tasker-project-list): List projects with their item counts.
* [`show`](#tasker-project-show): Show a project with its repositories, workspaces, and item counts.
* [`edit`](#tasker-project-edit): Change the name or description of a project.
* [`archive`](#tasker-project-archive): Archive a project (hidden from lists).
* [`pause`](#tasker-project-pause): Pause a project.
* [`activate`](#tasker-project-activate): Make a paused or archived project active again.
* [`rename`](#tasker-project-rename): Change the slug of a project, rename its folder, and repoint the links in its clones.
* [`delete`](#tasker-project-delete): Permanently delete a project with its items, plans, and repositories; offers to archive it instead.
* [`attach`](#tasker-project-attach): Attach a repository to a project and, for a local clone, link docs/plans and .tasker to its folders.
* [`detach`](#tasker-project-detach): Detach a repository from a project; its items keep the project.
* [`alias`](#tasker-project-alias): Add another remote URL that resolves to a repository.
* [`create-repo`](#tasker-project-create-repo): Create a GitHub repository, attach it to a project, and optionally clone it.
* [`link-dirs`](#tasker-project-link-dirs): Link docs/plans and .tasker to the project&#x27;s folders in every known clone.
* [`import-workspace`](#tasker-project-import-workspace): Attach the repositories of a VS Code workspace to a project and bind the workspace to it.

### `tasker project new`

Create a project, optionally from an idea and with a new GitHub repository.

**Usage**:

```console
$ tasker project new [OPTIONS] {slug}
```

**Arguments**:

* `slug <str>`: Project slug.  [required]

**Options**:

* `--name <str>`: Display name.
* `--description <str>`: One-paragraph description.
* `--repo <str>`: Repository URL to attach.
* `--from-idea <str>`: Open idea to promote; it keeps its plans and attachments.
* `--create-repo <str>`: Create this GitHub repository (owner/name) and attach it.
* `--public`: Make the repository public (default: private).
* `--clone`: Clone it to &lt;clone_dir&gt;/&lt;name&gt;.
* `--clone-dir <str>`: Clone it to this folder.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker project list`

List projects with their item counts.

**Usage**:

```console
$ tasker project list [OPTIONS]
```

**Options**:

* `--all`: Include archived projects.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker project show`

Show a project with its repositories, workspaces, and item counts.

**Usage**:

```console
$ tasker project show [OPTIONS] [slug]
```

**Arguments**:

* `slug <str>`: Project slug. Default: the resolved project.

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker project edit`

Change the name or description of a project.

**Usage**:

```console
$ tasker project edit [OPTIONS] {slug}
```

**Arguments**:

* `slug <str>`: Project slug.  [required]

**Options**:

* `--name <str>`: Display name.
* `--description <str>`: One-paragraph description.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker project archive`

Archive a project (hidden from lists).

**Usage**:

```console
$ tasker project archive [OPTIONS] {slug}
```

**Arguments**:

* `slug <str>`: Project slug.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker project pause`

Pause a project.

**Usage**:

```console
$ tasker project pause [OPTIONS] {slug}
```

**Arguments**:

* `slug <str>`: Project slug.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker project activate`

Make a paused or archived project active again.

**Usage**:

```console
$ tasker project activate [OPTIONS] {slug}
```

**Arguments**:

* `slug <str>`: Project slug.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker project rename`

Change the slug of a project, rename its folder, and repoint the links in its clones.

**Usage**:

```console
$ tasker project rename [OPTIONS] {slug} {new_slug}
```

**Arguments**:

* `slug <str>`: Project slug.  [required]
* `new_slug <str>`: New project slug.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker project delete`

Permanently delete a project with its items, plans, and repositories; offers to archive it instead.

**Usage**:

```console
$ tasker project delete [OPTIONS] {slug}
```

**Arguments**:

* `slug <str>`: Project slug.  [required]

**Options**:

* `-y, --yes`: Do not ask for confirmation.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker project attach`

Attach a repository to a project and, for a local clone, link docs/plans and .tasker to its folders.

**Usage**:

```console
$ tasker project attach [OPTIONS] [target]
```

**Arguments**:

* `target <str>`: Repository path or remote URL. Default: the current directory.

**Options**:

* `-p, --project <str>`: Project slug. Default: resolved from the current directory.
* `--label <str>`: Short name of the repository.
* `--no-link`: Do not create the docs/plans and .tasker links in the clone; doctor then skips them.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker project detach`

Detach a repository from a project; its items keep the project.

**Usage**:

```console
$ tasker project detach [OPTIONS] {repo}
```

**Arguments**:

* `repo <str>`: Repository label or remote.  [required]

**Options**:

* `-p, --project <str>`: Project slug. Default: resolved from the current directory.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker project alias`

Add another remote URL that resolves to a repository.

**Usage**:

```console
$ tasker project alias [OPTIONS] {repo} {remote}
```

**Arguments**:

* `repo <str>`: Repository label or remote.  [required]
* `remote <str>`: Another remote URL (or host/owner/repo) of the same repository.  [required]

**Options**:

* `-p, --project <str>`: Project slug. Default: resolved from the current directory.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker project create-repo`

Create a GitHub repository, attach it to a project, and optionally clone it.

**Usage**:

```console
$ tasker project create-repo [OPTIONS] {full_name}
```

**Arguments**:

* `full_name <str>`: New GitHub repository, owner/name.  [required]

**Options**:

* `-p, --project <str>`: Project slug. Default: resolved from the current directory.
* `--public`: Make the repository public (default: private).
* `--clone`: Clone it to &lt;clone_dir&gt;/&lt;name&gt;.
* `--clone-dir <str>`: Clone it to this folder.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker project link-dirs`

Link docs/plans and .tasker to the project&#x27;s folders in every known clone.

A real docs/plans directory is moved into the central plans folder first. Exits with 1 when a clone could
not be linked.

**Usage**:

```console
$ tasker project link-dirs [OPTIONS]
```

**Options**:

* `-p, --project <str>`: Project slug. Default: resolved from the current directory.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker project import-workspace`

Attach the repositories of a VS Code workspace to a project and bind the workspace to it.

**Usage**:

```console
$ tasker project import-workspace [OPTIONS] {file}
```

**Arguments**:

* `file <path>`: VS Code .code-workspace file.  [required]

**Options**:

* `-p, --project <str>`: Project slug. Default: resolved from the first repository folder.
* `--no-link`: Do not create the docs/plans and .tasker links in the clone; doctor then skips them.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker memory`

Project memory: what is known about a project (facts, procedures, exceptions, decisions, instructions).

**Usage**:

```console
$ tasker memory [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* [`add`](#tasker-memory-add): Save a memory in the project.
* [`edit`](#tasker-memory-edit): Change a memory&#x27;s title, kind, priority, or body.
* [`delete`](#tasker-memory-delete): Delete memories; this cannot be undone.
* [`show`](#tasker-memory-show): Show memories in full.
* [`list`](#tasker-memory-list): List a project&#x27;s memories.
* [`search`](#tasker-memory-search): Search the project&#x27;s memories (or every project&#x27;s with --all).
* [`unconverted`](#tasker-memory-unconverted): List the projects whose context.md is not converted into memories yet.

### `tasker memory add`

Save a memory in the project.

**Usage**:

```console
$ tasker memory add [OPTIONS] {title}
```

**Arguments**:

* `title <str>`: A short, self-contained title.  [required]

**Options**:

* `--kind <str>`: instruction, fact, procedure, exception, decision, reference, or status.  [default: fact]
* `--priority <str>`: Critical, High, Medium, or Low; Critical and High are loaded at every session start.
* `--from <str>`: The item this was learned from.
* `--body <str>`: Body text (Markdown).
* `--body-file <str>`: Read the body from a file; `-` reads standard input.
* `-p, --project <str>`: Project slug. Default: resolved from the current directory.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker memory edit`

Change a memory&#x27;s title, kind, priority, or body.

**Usage**:

```console
$ tasker memory edit [OPTIONS] {memory_id}
```

**Arguments**:

* `memory_id <str>`: Memory ID, for example M-12 or 12.  [required]

**Options**:

* `--title <str>`: New title.
* `--kind <str>`: instruction, fact, procedure, exception, decision, reference, or status.
* `--priority <str>`: Critical, High, Medium, or Low; Critical and High are loaded at every session start. `none` clears it.
* `--body <str>`: Body text (Markdown).
* `--body-file <str>`: Read the body from a file; `-` reads standard input.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker memory delete`

Delete memories; this cannot be undone.

**Usage**:

```console
$ tasker memory delete [OPTIONS] {memory_ids}...
```

**Arguments**:

* `memory_ids... <list[str]>`: Memory IDs, for example M-12 or 12.  [required]

**Options**:

* `-y, --yes`: Do not ask for confirmation.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker memory show`

Show memories in full.

**Usage**:

```console
$ tasker memory show [OPTIONS] {memory_ids}...
```

**Arguments**:

* `memory_ids... <list[str]>`: Memory IDs, for example M-12 or 12.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker memory list`

List a project&#x27;s memories.

**Usage**:

```console
$ tasker memory list [OPTIONS]
```

**Options**:

* `--full`: Print every memory with its body.
* `-p, --project <str>`: Project slug. Default: resolved from the current directory.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker memory search`

Search the project&#x27;s memories (or every project&#x27;s with --all).

**Usage**:

```console
$ tasker memory search [OPTIONS] {text}
```

**Arguments**:

* `text <str>`: A memory ID, or words to look for in titles and bodies.  [required]

**Options**:

* `--all`: Search the memories of every project.
* `--limit <int>`: Maximum number of results.  [default: 50]
* `-p, --project <str>`: Project slug. Default: resolved from the current directory.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker memory unconverted`

List the projects whose context.md is not converted into memories yet.

**Usage**:

```console
$ tasker memory unconverted [OPTIONS]
```

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker session`

Name the terminal tab and the agent session after an item.

**Usage**:

```console
$ tasker session [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* [`name`](#tasker-session-name): Name the terminal tab and the agent session after an item, without changing the item.

### `tasker session name`

Name the terminal tab and the agent session after an item, without changing the item.

**Usage**:

```console
$ tasker session name [OPTIONS] {item_id}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker plan`

Create, file, list, move, and remove the plans of an item.

**Usage**:

```console
$ tasker plan [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* [`new`](#tasker-plan-new): Create a plan file in the item&#x27;s plans folder.
* [`link`](#tasker-plan-link): Move a plan from the project&#x27;s inbox (docs/plans) to the item; a taken name gets a number.
* [`list`](#tasker-plan-list): List an item&#x27;s plans, or the plans waiting in the project&#x27;s inbox (docs/plans) for an item.
* [`path`](#tasker-plan-path): Print the absolute path of an item&#x27;s plan.
* [`move`](#tasker-plan-move): Move a plan to another item; a taken name there gets a number.
* [`remove`](#tasker-plan-remove): Delete a plan; this cannot be undone.

### `tasker plan new`

Create a plan file in the item&#x27;s plans folder.

**Usage**:

```console
$ tasker plan new [OPTIONS] {title}
```

**Arguments**:

* `title <str>`: Plan title.  [required]

**Options**:

* `--item <str>`: Item the plan belongs to.  [required]
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker plan link`

Move a plan from the project&#x27;s inbox (docs/plans) to the item; a taken name gets a number.

**Usage**:

```console
$ tasker plan link [OPTIONS] {item_id} {file}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]
* `file <str>`: Plan in the project&#x27;s inbox (docs/plans in a clone): its name, or a path to it.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker plan list`

List an item&#x27;s plans, or the plans waiting in the project&#x27;s inbox (docs/plans) for an item.

**Usage**:

```console
$ tasker plan list [OPTIONS] [item_id]
```

**Arguments**:

* `item_id <str>`: Item whose plans to list. Default: the project&#x27;s inbox.

**Options**:

* `-p, --project <str>`: Project slug. Default: resolved from the current directory.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker plan path`

Print the absolute path of an item&#x27;s plan.

**Usage**:

```console
$ tasker plan path [OPTIONS] {item_id} {name}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]
* `name <str>`: Plan file name.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker plan move`

Move a plan to another item; a taken name there gets a number.

**Usage**:

```console
$ tasker plan move [OPTIONS] {item_id} {name} {to}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]
* `name <str>`: Plan file name.  [required]
* `to <str>`: Item to move the plan to.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker plan remove`

Delete a plan; this cannot be undone.

**Usage**:

```console
$ tasker plan remove [OPTIONS] {item_id} {name}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]
* `name <str>`: Plan file name.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker attachment`

Copy files into the folder of an item, list them, and remove them.

**Usage**:

```console
$ tasker attachment [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* [`add`](#tasker-attachment-add): Copy a file into the item&#x27;s folder; a taken name becomes NAME-1.ext, NAME-2.ext, and so on.
* [`list`](#tasker-attachment-list): List the attachments of an item.
* [`remove`](#tasker-attachment-remove): Delete an attachment; this cannot be undone.
* [`move`](#tasker-attachment-move): Move an attachment to another item; a taken name there gets a number.
* [`path`](#tasker-attachment-path): Print the absolute path of an attachment.

### `tasker attachment add`

Copy a file into the item&#x27;s folder; a taken name becomes NAME-1.ext, NAME-2.ext, and so on.

**Usage**:

```console
$ tasker attachment add [OPTIONS] {item_id} {file}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]
* `file <str>`: File to copy; the original stays where it is.  [required]

**Options**:

* `--name <str>`: Name of the copy. Default: the file&#x27;s name.
* `--force`: Replace an attachment with the same name instead of numbering the copy.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker attachment list`

List the attachments of an item.

**Usage**:

```console
$ tasker attachment list [OPTIONS] {item_id}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker attachment remove`

Delete an attachment; this cannot be undone.

**Usage**:

```console
$ tasker attachment remove [OPTIONS] {item_id} {name}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]
* `name <str>`: Attachment file name.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker attachment move`

Move an attachment to another item; a taken name there gets a number.

**Usage**:

```console
$ tasker attachment move [OPTIONS] {item_id} {name} {to}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]
* `name <str>`: Attachment file name.  [required]
* `to <str>`: Item to move the attachment to.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

### `tasker attachment path`

Print the absolute path of an attachment.

**Usage**:

```console
$ tasker attachment path [OPTIONS] {item_id} {name}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]
* `name <str>`: Attachment file name.  [required]

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker issue`

Create GitHub issues from items.

**Usage**:

```console
$ tasker issue [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* [`create`](#tasker-issue-create): Create a GitHub issue from an item and link it.

### `tasker issue create`

Create a GitHub issue from an item and link it.

**Usage**:

```console
$ tasker issue create [OPTIONS] {item_id}
```

**Arguments**:

* `item_id <str>`: Item ID, for example T-12 or 12.  [required]

**Options**:

* `--repo <str>`: Target repository (owner/repo). Default: the item&#x27;s repository.
* `--label <list[str]>`: Issue label (repeatable).
* `--dry-run`: Print the issue without creating it.
* `-y, --yes`: Do not ask for confirmation.
* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

## `tasker backup`

Snapshot the database.

**Usage**:

```console
$ tasker backup [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.

**Commands**:

* [`list`](#tasker-backup-list): List database snapshots, newest first.

### `tasker backup list`

List database snapshots, newest first.

**Usage**:

```console
$ tasker backup list [OPTIONS]
```

**Options**:

* `--json`: Print machine-readable JSON.
* `--help`: Show this message and exit.
