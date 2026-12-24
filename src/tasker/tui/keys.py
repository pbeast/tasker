from dataclasses import dataclass

from rich.text import Text
from textual.binding import Binding

from tasker.tui.render import icon_legend

TABS = ("current", "backlog", "ideas", "done", "memory")
AREAS = ("Navigation", "Items", "Memory", "Files", "Projects", "GitHub")


@dataclass(frozen=True)
class Key:
    area: str
    key: str
    label: str
    help: str
    action: str | None = None
    footer: bool = False
    display: str | None = None
    priority: bool = False


KEYS = (
    Key(
        "Navigation",
        "slash",
        "Search",
        "Search everywhere, by words or an item ID; Enter opens the item",
        "search",
        True,
        "/",
    ),
    *(
        Key("Navigation", str(number), tab.capitalize(), f"{tab.capitalize()} tab", f"tab('{tab}')")
        for number, tab in enumerate(TABS, 1)
    ),
    Key("Navigation", "shift+tab", "Next tab", "Next tab, wrapping around", "next_tab", False, "Shift+Tab", True),
    Key("Navigation", "tab", "Next pane", "Next pane: sidebar, list, details"),
    Key("Navigation", "enter", "Open", "Sidebar: open the project or global ideas and focus the list"),
    Key("Navigation", "L", "Layout", "Details right of or under the list; also the ⇵ in their frame", "toggle_layout"),
    Key("Navigation", "left_square_bracket", "Narrower", "Narrow the sidebar", "resize_sidebar(-2)", display="["),
    Key(
        "Navigation",
        "right_square_bracket",
        "Wider",
        "Widen the sidebar",
        "resize_sidebar(2)",
        display="]",
    ),
    Key("Navigation", "drag", "Resize", "A separator between panels: resize them"),
    Key(
        "Navigation", "click", "Sort, filter", "Icon (type), Sev, Prio, or Group header: sort and filter by that column"
    ),
    Key("Navigation", "f", "Filter", "Done tab: show all, done, or cancelled"),
    Key("Navigation", "question_mark", "Help", "This help", "help", True, "?"),
    Key("Navigation", "q", "Quit", "Quit", "quit", True),
    Key("Items", "a", "Add", "Add a task or an idea, with an optional body", "add", True),
    Key("Items", "w", "Work", "Work on the item in a coding agent; Enter on an item does the same", "work", True),
    Key("Items", "e", "Edit", "Edit fields and body (Ctrl+S saves; Open in Editor uses $EDITOR)", "edit"),
    Key("Items", "E", "$EDITOR", "Shortcut: edit the body in $EDITOR", "edit_text"),
    Key("Items", "s", "Start", "Start: backlog → current", "start", True),
    Key("Items", "b", "Defer", "Defer: current → backlog", "defer"),
    Key("Items", "d", "Done", "Done, with an optional summary", "done", True),
    Key("Items", "x", "Cancel", "Cancel with a reason; closes linked open issues", "cancel", True),
    Key("Items", "r", "Reopen", "Reopen a done or cancelled item", "reopen"),
    Key("Items", "m", "Move", "Move to another project", "move"),
    Key("Items", "t", "To task", "Idea → task", "to_task"),
    Key("Items", "G", "Global", "Task or open project idea → global idea", "to_global"),
    Key("Items", "P", "Promote", "Promote an idea to a project", "promote"),
    Key("Memory", "a", "Add", "Memory tab: add a memory"),
    Key("Memory", "enter", "Edit", "Memory tab: edit the memory (also e; Open in Editor uses $EDITOR)"),
    Key("Memory", "w", "Edit", "Memory tab: edit the memory", "edit_memory", True),
    Key("Memory", "E", "$EDITOR", "Memory tab: edit the body in $EDITOR"),
    Key("Memory", "d", "Delete", "Memory tab: delete the memory (asks first)", "delete_memory", True),
    Key("Memory", "type", "Search", "Memory tab: type in the search field above the list to narrow it"),
    Key("Files", "A", "Attach", "Attach a file to the selected item (a copy goes to its folder)", "attach"),
    Key(
        "Files",
        "enter",
        "Open",
        "Files panel: view a plan or Markdown file (Esc closes, e or E edits), open others in the system's app "
        "(also a double click)",
    ),
    Key("Files", "E", "$EDITOR", "Files panel: open the plan in $EDITOR"),
    Key("Files", "m", "Move", "Files panel: move the file to another open item"),
    Key("Files", "x", "Delete", "Files panel: delete the file (asks first; cannot be undone)"),
    Key("Files", "c", "Copy path", "Files panel: copy the file's path"),
    Key("Projects", "p", "Project", "Project menu: new, edit, attach, detach, workspace, status", "project_menu", True),
    Key("GitHub", "i", "Issues", "Create an issue, link an existing one, or open or unlink a linked one", "issue"),
    Key("GitHub", "g", "Refresh", "Refresh issue and PR states of the visible list", "refresh_github"),
)


FOOTER_ORDER = ("slash", "a", "w", "s", "d", "x", "p", "question_mark", "q")


def bindings() -> list[Binding]:
    """App bindings; the footer shows the most used keys in FOOTER_ORDER, `?` lists all of them."""
    keys = sorted(
        (key for key in KEYS if key.action is not None),
        key=lambda key: FOOTER_ORDER.index(key.key) if key.footer else len(FOOTER_ORDER),
    )
    return [
        Binding(key.key, key.action, key.label, show=key.footer, key_display=key.display, priority=key.priority)
        for key in keys
    ]


def help_text() -> Text:
    text = Text()
    for area in AREAS:
        text.append(f"{area}\n", style="bold underline")
        for key in KEYS:
            if key.area == area:
                text.append(f"  {key.display or key.key:<10}", style="bold")
                text.append(f"{key.help}\n")
        text.append("\n")
    text.append("Icons\n", style="bold underline")
    for line in icon_legend():
        text.append(f"  {line}\n")
    text.rstrip()
    return text
