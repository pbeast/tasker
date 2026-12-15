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
| `plan` | a plan file name (see Plans) |
| `discovered-from` | another item, set with `tasker add … --from T-12` for work found while doing T-12 |

### History

Every change writes an event: created, edited (with the changed fields), status and kind changes, moves, links,
plan moves, and attachments added or removed. `tasker show ID` lists them. Events are never edited.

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
    context.md                # the project's context
    plans/                    # active plans
    plans/executed/           # finished plans
  ideas/T-<id>/plans/         # plans and research of a global idea
  items/T-<id>/               # attachments of an item
  backup/tasker-<time>.db     # database snapshots
```

### Plans

A **plan** is a Markdown file: a design, research notes, or an implementation plan. Plans are linked to items and
never live in git.

- `tasker plan new "Title" --item T-12` creates `YYYY-MM-DD-title.md` in the item's plans folder and links it.
- In a linked clone, `docs/plans/` is the project's plans folder, so tools that write plans there just work; link
  such a file with `tasker plan link T-12 <file>`.
- Closing an item (`tasker done`, `tasker cancel`) moves its plans to `executed/`, except plans that another open
  item still links; `tasker plan done <file>` moves a plan by hand. `tasker plan list` and `tasker plan path <file>`
  find plans.
- Plans follow their item: when an item moves to another project, when a global idea becomes a task or a project, or
  when a task becomes a global idea, its plans move to the new plans folder. A global idea's folder moves as a
  whole. A plan that other items also link is not moved silently: the command stops, and `--plans move` or
  `--plans copy` decides.

### Attachments

An **attachment** is a file that belongs to an item, open or closed: a screenshot, an export, a spec, sample data.

- `tasker attachment add T-12 <file>` copies the file into `items/T-12/`; the original stays where it is.
  `--name` names the copy. A taken name gets a number (`mockup-1.png`, `mockup-2.png`, …); `--force` replaces the
  attachment instead.
- `tasker attachment list T-12` and `tasker show T-12` list them; `tasker attachment path T-12 <name>` prints a path.
- `tasker attachment remove T-12 <name>` deletes the copy; it cannot be undone.
- Adding and removing are recorded in the item's history. The folder is named after the item's ID, so attachments
  stay where they are when the item moves to another project or becomes a task, an idea, or a project. Deleting a
  project deletes its items' attachments.

Project-wide material that belongs to no item goes to `projects/<slug>/` and is linked from `context.md`.

### Context

`projects/<slug>/context.md` holds what is true for the whole project but doesn't belong in a repository: what is
deployed where, how to reach environments, accepted findings, current status. `tasker context` shows it first;
`tasker context --path` prints its path for editing. Facts about the code itself belong in the repository's
`AGENTS.md` instead.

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
