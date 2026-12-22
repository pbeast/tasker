# Concepts

## Items: tasks and ideas

Everything tasker tracks is an **item** with an ID such as `T-12`. Commands accept `T-12`, `t-12`, and `12`. The ID
never changes, whatever happens to the item.

| | Task | Idea |
|---|---|---|
| What it is | Work to do | Something not decided yet |
| Project | Always in a project | In a project, or global |
| Statuses | `backlog`, `current`, `done`, `cancelled` | `open`, `promoted`, `cancelled` |

Every item has:

- **type**: `bug`, `feature`, `improvement`, or `chore`;
- **priority**: `High`, `Medium`, or `Low`;
- **severity**: `Critical`, `High`, `Medium`, or `Low`, for bugs only;
- **group**: free text that sections a project's lists, for example `Checkout` or `Platform`;
- **repository**: optionally, one of the project's repositories;
- **title** and **body**: Markdown; the body should make sense to a reader without any other context;
- **summary**: set when the item is closed: what was done, or why not;
- **links** and **history** (below).

### Status changes

| Command | Change |
|---|---|
| `tasker start ID` | task: backlog → current; names the terminal tab and the agent session after the task (also for a current task) |
| `tasker defer ID` | task: current → backlog |
| `tasker done ID [--summary S]` | task → done; linked open GitHub issues are closed as "completed" (see [GitHub](github.md)) |
| `tasker cancel ID --reason R` | task or idea → cancelled; the reason becomes the summary; linked open GitHub issues are closed as "not planned" (see [GitHub](github.md)) |
| `tasker reopen ID` | done or cancelled → backlog (task) or open (idea) |
| `tasker to-task ID [-p P] [--current]` | idea → task |
| `tasker to-idea ID [--global]` | task → idea in the same project, or a global idea; `--global` also turns an open project idea into a global idea |
| `tasker move ID -p P [--repo R]` | an open item → another project |
| `tasker project new SLUG --from-idea ID` | an open idea → a new project; the idea becomes `promoted` |

A change that isn't allowed from the item's status fails with exit code 5 and says why.

Closed items (done, cancelled, promoted) are not deleted: they leave the current, backlog, and idea lists and stay
searchable, so "what did we do about X" has an answer.

### Links

`tasker link ID KIND REF` adds a link; `tasker unlink` removes it.

| Kind | Reference |
|---|---|
| `issue`, `pr` | `owner/repo#N`, a GitHub URL, or `#N` (the item's repository, else the current folder's) |
| `branch`, `url` | as written |
| `discovered-from` | another item, set with `tasker add … --from T-12` for work found while doing T-12 |

### History

Every change writes an event: created, edited (with the changed fields), status and kind changes, moves, links,
and plans and attachments added, moved, or removed. `tasker show ID` lists them. Events are never edited.

## Projects and repositories

A **project** has a slug, a name, a description, a status (`active`, `paused`, `archived`), and zero or more
**repositories**. A repository belongs to exactly one project and is identified by:

- its canonical remote, normalized to `host/owner/repo` (SSH and HTTPS forms of a URL are the same remote). An SSH
  host alias from `~/.ssh/config`, as in `git@github-work:owner/repo`, is replaced by its real host name;
- aliases: other remotes that mean the same repository, for example after a rename (`tasker project alias`, which
  also accepts `host/owner/repo`);
- the hash of its first commit, for repositories without a remote;
- the local paths where it is cloned, which tasker learns as you use it.

### Which project am I in?

Commands that need a project use `-p/--project`; without it, tasker resolves the project in this order:

1. `--project`;
2. the `TASKER_PROJECT` environment variable;
3. a VS Code workspace given with `--workspace` (`tasker where`);
4. the remotes of the git repository around the current folder (`origin` first), matched against canonical remotes
   and aliases;
5. the repository's first commit; a clone of a repository that was attached before it had a remote is recognized
   this way, and its new remote is recorded;
6. a known clone path containing the current folder.

`tasker where` shows the result and the rule that matched. When no project matches, it suggests projects with
similar names.

## The data root

```
<data root>/
  tasker.toml                 # marks the folder as a tasker data root
  projects/<slug>/
    context.md                # before project memory: converted into memories, then deleted
    plans/                    # the inbox: docs/plans in a clone, for plans not yet filed with an item
  items/T-<id>/               # attachments of an item
  items/T-<id>/plans/         # plans of an item
  backup/tasker-<time>.db     # database snapshots
```

### Plans

A **plan** is a Markdown file: a design, research notes, or an implementation plan. Every plan belongs to one item,
open or closed, and lives in the item's folder in the data root, never in git.

- `tasker plan new "Title" --item T-12` creates `YYYY-MM-DD-title.md` in `items/T-12/plans/` and prints its path.
- In a linked clone, `docs/plans/` is the project's **inbox**, so tools that write plans there just work. File such a
  plan with its item: `tasker plan link T-12 <file>` moves it to `items/T-12/plans/` (a taken name gets a number).
  `tasker plan list` lists the inbox; `tasker context` and `tasker doctor` mention files waiting there.
- `tasker plan list T-12` and `tasker show T-12` list an item's plans; `tasker plan path T-12 <name>` prints a path.
- `tasker plan move T-12 <name> T-15` moves a plan to another item; `tasker plan remove T-12 <name>` deletes it.
- Plans stay with their item when it moves to another project, becomes a task, an idea, or a project, and when it
  is closed. Creating, filing, moving, and removing plans are recorded in the item's history.

Before version 0.7, plans lived in the project's folder and were linked to items. `tasker upgrade` moves them right
after installing the new version (after `uv tool upgrade tasker`, the first command that opens the data does it), takes
a database snapshot first, and prints what it did: a linked plan moves to its item (a plan that
several items linked is copied to each), a global idea's plans move to the idea, and plans that no item linked go to
a new task per project, **Handle dangling plans**, from where `tasker plan move` files them with their items. `tasker doctor --migrate` runs the same step on demand
and says whether there was anything to do. The database records that it was migrated: if the data folder is
later restored from before the upgrade but the database is not, nothing is moved (that would file every plan as
dangling); each command says so, and `tasker doctor` reports an error until both come from the same time.

### Attachments

An **attachment** is a file that belongs to an item, open or closed: a screenshot, an export, a spec, sample data.

- `tasker attachment add T-12 <file>` copies the file into `items/T-12/`; the original stays where it is.
  `--name` names the copy. A taken name gets a number (`mockup-1.png`, `mockup-2.png`, …); `--force` replaces the
  attachment instead.
- `tasker attachment list T-12` and `tasker show T-12` list them; `tasker attachment path T-12 <name>` prints a path.
- `tasker attachment move T-12 <name> T-15` moves an attachment to another item.
- `tasker attachment remove T-12 <name>` deletes the copy; it cannot be undone.
- Closing an item keeps its attachments; `tasker done` and `tasker cancel` delete them with `--delete-attachments`.
- Adding and removing are recorded in the item's history. The folder is named after the item's ID, so attachments
  stay where they are when the item moves to another project or becomes a task, an idea, or a project. Deleting a
  project deletes its items' attachments.

Project-wide material that belongs to no item goes to `projects/<slug>/` and is referenced by path from a memory.

### Project memory

A project's **memory** is what you and your agents learn about it, kept as small separate records (`M-12`) in the
database: facts, procedures, exceptions, decisions, instructions to agents, references, and current status. Every
agent in every clone of the project's repositories shares it.

- A memory has a title, a body (Markdown), a **kind** (`instruction`, `fact`, `procedure`, `exception`, `decision`,
  `reference`, `status`), an optional **priority** (Critical, High, Medium, Low), and optionally the item it was
  learned from. It belongs to a project, like a task.
- `tasker context` prints the Critical and High memories in full and an index of the others (the 60 most recently
  updated); agents read the rest with `tasker memory show`. Above 50 memories, agents suggest an optimization.
- `tasker memory add|edit|delete|show|list|search` manage them; `tasker search` finds items and memories. In the
  TUI, the **Memory** tab searches and edits them.
- Agents save and change memories on their own when they are confident and tell you what they saved; deleting asks
  you first. You can ask an agent to remember, change, or forget anything.
- **Optimization**, when you ask for it, has an agent read every memory and merge, split, rewrite, and delete them,
  without asking along the way.
- Memories keep no history; a database snapshot is taken after every change.

Before project memory, each project had one `projects/<slug>/context.md` file. After the upgrade, each project that
still has one gets a Critical instruction memory that asks the agent to offer converting it: for this project or
for all of them. The agent turns the file into several memories, deletes the instruction, and deletes the file after
you confirm. `tasker memory unconverted` lists the projects still waiting; until then `tasker context` also prints
the file's text, and `tasker context --json` keeps the file's text in `context` (with `context_path`, and the
memories in `memories`). A project counts as converted once its conversion memory is gone, so answering
"never" keeps the file but ends the reminders; then `context` holds the memories.

## Storage and backups

The database is `~/.tasker/tasker.db` (SQLite in WAL mode), so several agents and the terminal UI can write at the
same time. The model's rules are enforced by the database as well as by the code: a task has a project, severity is
for bugs only, an item's repository belongs to its project.

After every command that changed data (and after every change in the TUI), tasker copies a snapshot of the database
into `<data root>/backup/`. In a synced data root, that is the database's backup: when the machine is lost, a new
machine restores the newest snapshot, which includes every change made until then. The copy is made by SQLite
itself (`VACUUM INTO`), written under a temporary name, and renamed, so a sync client never uploads a half-written or
inconsistent file. tasker keeps the newest 50 snapshots and one per day for 30 days.

- `tasker backup` makes a snapshot now; `tasker backup list` lists them.
- `tasker restore <snapshot>` checks the snapshot, keeps the current database as `~/.tasker/pre-restore-<time>.db`,
  and replaces it.
