# Getting started

## Install

tasker needs Python 3.12 or later and [uv](https://docs.astral.sh/uv/).

```sh
uv tool install git+https://github.com/pbeast/tasker.git
tasker --version
```

To upgrade tasker, refresh the agent skills, instructions, and hooks it installed, and bring the data folder up to the
new version:

```sh
tasker upgrade
```

tasker tells you when a new release is out (see [Update check](configuration.md#update-check)).

GitHub features (tasks from issues, issues from tasks, repository creation) use the
[GitHub CLI](https://cli.github.com/); log it in with `gh auth login`.

### Shell completion

Tab completes commands, options, and their values: types, priorities, item IDs (with their titles in zsh and
fish), project slugs, groups, repositories, plan files, and snapshots. Item IDs are the open items of the project in
the current folder and the global ideas, or every open item outside a project; `show` also offers closed items, and
`reopen` only those. Add one line to your shell's startup file:

| Shell | File | Line |
|---|---|---|
| zsh | `~/.zshrc` | `eval "$(tasker completions zsh)"` |
| bash | `~/.bashrc` | `eval "$(tasker completions bash)"` |
| fish | `~/.config/fish/config.fish` | `tasker completions fish \| source` |
| PowerShell | `$PROFILE` | `tasker completions powershell \| Out-String \| Invoke-Expression` |

The zsh script runs `compinit` itself if nothing has yet. Running `tasker` at every shell start takes about 50 ms; to
avoid it, save the script once (`tasker completions zsh > ~/.tasker-completion.zsh`) and `source` that file
instead, then save it again after upgrading tasker.

## Choose a data folder

tasker keeps two kinds of data:

- a SQLite database on the local disk, in `~/.tasker/tasker.db`;
- the **data root**: one folder with plans, attachments, and database snapshots.

The data root can live in a synced folder (OneDrive, Dropbox, iCloud Drive) so that plans and backups survive the
machine. The database itself never lives there: a sync client uploads a database that is being written (and its
write-ahead log) file by file, so the copy in the cloud can be inconsistent. Instead, tasker copies a consistent
snapshot of the database into the data root after every change; see [Moving to a new machine](#moving-to-a-new-machine).

```sh
mkdir -p ~/tasker-data && cd ~/tasker-data
tasker init
```

`tasker init [PATH]` uses the current folder when no path is given. It creates `tasker.toml`, `projects/`,
`ideas/`, and `backup/`, records the folder in `~/.tasker/config.toml`, and creates the database.

- A folder that already is a data root (it has `tasker.toml`), for example on a new machine, is adopted. If the
  local database is new and the folder has snapshots, `init` offers to restore the newest one
  (`--restore`/`--no-restore` decide without asking).
- A non-empty folder that is not a data root is used only after confirmation (`--yes`).
- To move to another data root, run `tasker init --switch <path>`.

If the data root is in a cloud folder, make it available offline ("Always keep on this device" or the equivalent),
so that plans can be read without a connection. On macOS, `tasker doctor` warns about files there that are not
downloaded.

## Connect your coding agents

```sh
tasker install            # every detected agent
tasker install claude     # or name them: codex, claude, copilot, opencode
```

This installs the `tasker` skill and adds a two-line instruction to each agent's global instructions. See
[Coding agents](agents.md) for exactly what changes and how to undo it (`tasker uninstall`).

## Create a project

```sh
tasker project new webshop --name "Web shop" --description "Storefront, checkout, and the order service."
```

A slug is lowercase letters, digits, and hyphens. A project can exist without any repository; attach repositories
when you have them.

## Attach repositories

```sh
cd ~/code/storefront
tasker project attach -p webshop          # the current folder
tasker project attach ~/code/orders -p webshop
tasker project attach https://github.com/example/admin -p webshop   # a repository you haven't cloned
```

A repository belongs to exactly one project. Attaching a local clone also creates two links in it, both excluded from
git through `.git/info/exclude`:

- `docs/plans` → the project's plans inbox in the data root (file each plan there with its item:
  `tasker plan link T-12 <file>`);
- `.tasker` → the project's folder in the data root.

An existing `docs/plans` folder is moved into the data root first; files that git tracks there are listed, and you
decide whether to stop tracking them (`git rm --cached`). `--no-link` attaches without links, and `tasker doctor`
then leaves the clone's links alone; `tasker project link-dirs` creates them later.

Check which project a folder belongs to, and why:

```sh
tasker where
```

### VS Code workspaces

A `.code-workspace` file with several folders can attach all of them at once and bind the workspace to the project:

```sh
tasker project import-workspace ~/code/webshop.code-workspace -p webshop
```

## Add and track work

```sh
tasker add task "Paginate the order history page" --type improvement --group Orders
tasker add task "Order emails are sent twice after a retry" --type bug --severity High --priority High --current
tasker add idea "Gift wrapping as an add-on"
tasker add idea "A tool that tracks tasks across all my repositories" --global

tasker list
tasker start T-1
tasker done T-1 --summary "Added cursor-based pagination to the API and the page."
tasker search "emails"
tasker show T-2
```

`tasker context` prints what an agent sees at the start of a session: the project's memory, current tasks
by group, the backlog by priority and severity, open ideas, plans in `docs/plans` that wait to be filed with an item, and hints about linked issues.

## Keep project memory

Agents save what they learn about a project on their own and tell you what they saved; you can add, change, and
remove memories yourself too:

```sh
tasker memory add "Staging is on host X" --kind fact --priority high
tasker memory add "Release checklist" --kind procedure --body-file checklist.md
tasker memory list
tasker memory search "staging"
tasker memory edit M-1 --body "Staging moved to host Y."
tasker memory delete M-1
```

Critical and High memories are printed in full by `tasker context`, so every session starts with them; the others
appear as an index the agent opens when it needs one. In the TUI, the **Memory** tab (`5`) lists, searches, and edits
them. See [Project memory](concepts.md#project-memory).

### Upgrading from a version without memory

Projects used to keep one `context.md` file instead. The first time the new version runs, each project that still
has one gets a Critical instruction memory, so the next agent session there asks whether to convert the file into
memories, for that project or for all of them. `tasker memory unconverted` lists the projects still waiting. Until a
project is converted, `tasker context` also prints its `context.md`.

## Start a project from an idea

```sh
tasker project new gift-wrap --from-idea T-3 --create-repo example/gift-wrap --clone
```

The idea becomes `promoted` and keeps its plans, the new repository is created on GitHub,
cloned into the clone folder (`~/Work` by default), attached, and linked.

## Open the terminal UI

```sh
tasker tui
```

See [Terminal UI](tui.md).

## Check the setup

```sh
tasker doctor
```

It checks the database, the data root, project folders, links in every clone, snapshots, agent integrations, cloud
availability, and the `gh` login. `tasker doctor --fix` repairs missing links and folders.

## Moving to a new machine

Your old machine doesn't need to be available: everything tasker needs is in the synced data root, which holds the
plans, attachments, and a snapshot of the database (with every project's memory) taken after every change.

1. Let the sync client download the data root completely, and keep it available offline.
2. Install tasker (and `gh auth login` for GitHub features).
3. Restore the database from the newest snapshot:

   ```sh
   cd <data root>
   tasker init --restore
   ```

4. Connect your coding agents: `tasker install`.
5. Clone the repositories you work on. In each clone, `tasker where` finds the project by its git remote;
   `tasker project attach -p <slug>` records the clone and creates its `docs/plans` and `.tasker` links.
6. Run `tasker doctor --fix`. It links known clones that lack their links and, after asking, forgets the clone
   paths and workspace files of the old machine, which no longer exist.
