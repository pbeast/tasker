# Terminal UI

```sh
tasker tui                 # the project of the current folder
tasker tui -p webshop
```

![tasker tui](images/tui.svg)

## Layout

- **Sidebar**: global ideas and the projects, with the counts of current tasks, backlog tasks, and open ideas.
  Paused and archived projects are listed separately. `Enter` opens the selection.
- **Tabs** of a project: **Current** (grouped by group), **Backlog** (by priority, then severity), **Ideas**,
  **Done** (`f` switches between all, done, and cancelled), and **Memory** (the project's memories: type in the
  search field above the list to narrow it; the selected memory shows in Details; a project's `context.md` that is
  not converted yet shows under the list).

  ![The Memory tab: a search field above the project's memories, the selected memory's body in Details](images/tui-memory.svg)

- **Global ideas**: the global ideas.
- **Details**: the selected item: status, type, severity, priority, project, repository, group, summary, links with
  their GitHub states, items discovered from it, the body, and the history. On the **Memory** tab it shows the selected memory.
- **Files**: the plans of the selected item, then its attachments, share the details' room: a short row under them
  when they are right of the list, a narrow column beside them when they are under it. Global ideas have the same
  panel.

Details sit right of the list or under it. `L`, the `⇵` at the right of the Details frame, or **Details layout** in the
command palette (`Ctrl+P`) switches between the two. The project tabs and the global ideas keep their own layout, and
both are saved in `config.toml` (`detail` and `idea_detail` in [`[tui]`](configuration.md)).

Drag the separators to resize the panels: the sidebar's right border, the border between the list and Details, and the
one between Details and Files. A border lights up when it can be dragged. `[` and `]` also resize the sidebar. The
sizes are saved in `config.toml` ([`[tui]`](configuration.md)): one set for Details right of the list and one for
Details under it, shared by the project tabs and the global ideas.

![tasker tui with Details under the list](images/tui-bottom.svg)

When the current folder belongs to no project, the TUI opens the global ideas with a banner; the project menu (`p`)
then offers to attach the folder to a project or to create one for it.

The TUI refreshes itself within a second when an agent or another terminal changes the data.

## Sorting and filtering

Current, Backlog, Ideas, and Global ideas can be sorted and filtered by Severity, Priority, and Group (the idea lists
have no Severity), Current and Backlog also by type. Click the **Sev**, **Prio**, or **Group** header, or the **▾**
above the icons for the type, to open its menu:

- **Sort ▼ ▲ off**: ▼ puts the most urgent first (types bug, feature, improvement, chore; groups Z→A), ▲ the reverse,
  off returns the default order. One column sorts at a time; items without a value always come last.
- **Values**: tick the values to show, including **(blank)** for items without one. A row is shown when it has one
  of the ticked values of every filtered column. The Group menu scrolls and narrows as you type;
  the type menu shows each type with its icon.
- Changes apply at once; `Esc` or a click outside closes the menu.

The header shows the state, for example `Prio ▼•` (sorted, `•` filtered), and the list's frame names the filter,
for example `Filter: Priority High · Group TUI`. **✕ Reset filter**, at the right end of the tab row (above the tabs
when they leave no room, above the list on Global ideas), appears while the list has a filter and clears it; the sort
stays.

Each list keeps its own sort and filter; they are the same in every project and are saved in `config.toml`
(`sort_*` and `filter_*` in [`[tui]`](configuration.md)).

## Keys

The footer shows the most used keys; `?` lists all of them.

| Area | Key | Action |
|---|---|---|
| Navigation | `/` | Search everywhere, by words or an item ID; `Enter` opens the item |
| | `1`–`5` | Current, Backlog, Ideas, Done, Memory |
| | `Shift+Tab` | Next tab |
| | `Tab` | Next pane: sidebar, list, details, files |
| | `L` | Details right of or under the list (also the `⇵` in their frame) |
| | `[`, `]` | Narrow, widen the sidebar (or drag its right border) |
| | drag | A separator between panels: resize them |
| | click | Icon (type), Sev, Prio, or Group header: sort and filter by that column (see [Sorting and filtering](#sorting-and-filtering)) |
| | `f` | Done tab: all, done, or cancelled |
| | `?`, `q` | Help, quit |
| Items | `a`, `e` | Add, edit the fields and the body; `Ctrl+S` saves the form, **Open in Editor** edits the body in `$EDITOR` |
| | `E` | Shortcut: edit the body in `$EDITOR` |
| | `Enter`, `w` | Work on the item in a coding agent: a dialog shows the folder and where the agent opens and picks the agent (the last used is selected); `Enter` starts it, `Esc` cancels. See [Starting an agent on an item](agents.md#starting-an-agent-on-an-item) |
| | `s`, `b` | Start, defer |
| | `d` | Done, with an optional summary; closes linked open issues as completed unless you keep them. An item with attachments keeps them unless you tick **Delete its attachments**; plans always stay |
| | `x` | Cancel with a reason; closes linked open issues as not planned unless you keep them; attachments as for `d` |
| | `r` | Reopen |
| | `m`, `t`, `G`, `P` | Move to another project, idea → task, → global idea, promote an idea to a project |
| Memory | `a` | Add a memory: title, kind, priority, body |
| | `Enter`, `e`, `w` | Edit the memory in a form; **Open in Editor** edits the body in `$EDITOR` |
| | `E` | Edit the memory's body in `$EDITOR` |
| | `d` | Delete the memory (asks first) |
| | click | A relative link in a memory opens a file in the project's folder, else a plan of the task the memory came from |
| Files | `A` | Attach a file to the selected item: a copy goes to its folder; a taken name gets a number (`mockup-1.png`) unless you tick **Replace an attachment with the same name** |
| | `Enter` | In the files panel (`Tab` to it, or click it): view a plan or a Markdown file in the read-only viewer (`Esc` or `q` closes, `e` or `E` edits), open any other file in the system's app (also a double click) |
| | `E`, `m`, `x`, `c` | In the files panel: open the plan in `$EDITOR`, move the file to another open item of the project (of the global ideas there; a taken name gets a number), delete it (asks first), copy its path |
| Projects | `p` | Project menu: new, edit (name, slug, description), attach, detach, import a workspace, create a GitHub repository, status, delete (offers to archive first) |
| GitHub | `i` | Create an issue from the item (preview first), link an existing issue (see below), or open or unlink a linked issue or pull request |
| | `g` | Refresh issue and pull request states |

**Link an existing issue** lists the open issues of the item's repository (or of the project's only GitHub
repository; otherwise it asks for `owner/repo`), the 200 most recent, without those already linked to the item.
Issues that other items track are marked "tracked by T-…". Typing filters by number or title words; `Enter` links the
highlighted issue. Typing `#N`, `owner/repo#N`, or an issue URL links that issue instead, also a closed one or one of
another repository, after checking that it exists. Linking an issue that another item tracks works and shows a
warning. Unlinking asks first and never changes the issue on GitHub.

Issues and pull requests in the details pane (Links) open their GitHub page when clicked.
Plan names in the history are links: clicking one opens the plan in the same read-only viewer. Links in bodies,
`context.md`, and plans open in the viewer when they point to a local file (looked up next to the current document,
in the item's plans folder or, for `context.md`, the project's plans inbox, then in the folder the TUI started in);
`http(s)` and `mailto` links open in the browser; any other link shows a warning.

When `d` or `x` cannot reach GitHub, it asks whether to close the item without closing its linked issues; those
issues then go to the project's **Close dangling issues** task (see [GitHub](github.md#closing)).

GitHub calls run in the background. A form stays open until its command succeeds: if the command fails, the error
appears in the form and what you entered is kept, so you can fix it and submit again. Other errors appear as
notifications.

In the add and edit forms, **Severity** is enabled only when the type is **bug**; choosing another type clears it.

## Icons and colours

| Icon | Letter | Meaning |
|---|---|---|
| 💡 | `?` | idea (in the Ideas and Global ideas lists, the icon shows the idea's type instead) |
| 🪲 | `B` | bug |
| ✨ | `F` | feature |
| 📈 | `I` | improvement |
| 🔧 | `C` | chore |
| 📝 | `P` | plan (files panel) |
| 📎 | `A` | attachment (files panel) |

Severity Critical and High are shown in the theme's error colour (Critical in bold), priority High in bold warning
colour, Low values dimmed, and Medium plainly, so a colour always means something.

If your terminal font has no emoji, use letters instead:

```toml
# ~/.tasker/config.toml
[tui]
icons = false
```

## Theme

Change the colour theme from the command palette (`Ctrl+P`, "Theme"). The choice is saved as `theme` under `[tui]` in
`~/.tasker/config.toml` and used the next time.

## Editor

In the add and edit forms, the body is a text area: `Enter` starts a new line and `Ctrl+S` saves the form. Its
**Open in Editor** button puts the body into your editor and the result back into the form; nothing is saved until
you save the form.

`E` (also in the plan viewer) and that button use `$VISUAL`, then `$EDITOR`, then `vi`. Set `EDITOR` in the
environment the TUI starts in; for editors with a GUI, use their wait flag, for example `EDITOR="code --wait"`.
