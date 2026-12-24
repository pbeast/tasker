from typing import Any

from rich.text import Text
from textual.theme import Theme

from tasker.tui.links import plan_href
from tasker.tui.widgets.columns import Column

ID = Column("ID", "id", limit=7)
TITLE = Column("Title", "title")
ICON = Column("", "icon", limit=2)
TYPE = Column("", "type", limit=2)  # the same icons, in the lists that sort and filter by type
SEVERITY = Column("Sev", "severity", limit=4)
PRIORITY = Column("Prio", "priority", limit=4)
GROUP = Column("Group", "group", limit=18, shrink_to=6)
REPO = Column("Repo", "repository", limit=18, shrink_to=6)

COLUMNS: dict[str, list[Column]] = {
    "current": [TYPE, ID, TITLE, SEVERITY, PRIORITY, GROUP, REPO],
    "backlog": [TYPE, ID, TITLE, SEVERITY, PRIORITY, GROUP, REPO],
    "ideas": [ICON, ID, TITLE, PRIORITY, GROUP, REPO],
    "done": [
        ICON,
        ID,
        Column("Status", "status", limit=9),
        Column("Closed", "closed_at", limit=10),
        TITLE,
        Column("Summary", "summary", limit=40, shrink_to=10),
    ],
    "global": [ICON, ID, TITLE, PRIORITY, Column("Created", "created_at", limit=10)],
}
SHORT = {"Critical": "Crit", "Medium": "Med"}
IDEA_LAYOUTS = ("ideas", "global")
# Single-code-point emoji only: ones with a variation selector are drawn one or two cells wide depending on the
# terminal, which breaks column alignment.
ICONS = {"idea": "💡", "bug": "🪲", "feature": "✨", "improvement": "📈", "chore": "🔧"}
LETTERS = {"idea": "?", "bug": "B", "feature": "F", "improvement": "I", "chore": "C"}
FILE_ICONS = {"plan": "📝", "attachment": "📎"}
FILE_LETTERS = {"plan": "P", "attachment": "A"}


def value_style(key: str, value: str, theme: Theme) -> str:
    """Highlight severe and urgent values; Medium stays plain so that colour always means something."""
    error = theme.error or "red"
    warning = theme.warning or "yellow"
    if key == "severity":
        return {"Critical": f"bold {error}", "Crit": f"bold {error}", "High": error, "Low": "dim"}.get(value, "")
    if key == "priority":
        return {"High": f"bold {warning}", "Low": "dim"}.get(value, "")
    return ""


def link_text(link: dict[str, Any]) -> str:
    state = f" ({link['state'].lower()})" if link.get("state") else ""
    return f"{link['kind']} {link['display']}{state}"


def icon(entry: dict[str, Any], layout: str, icons: bool) -> str:
    """Ideas show 💡, except in the idea lists, where every row is an idea and the type tells them apart."""
    symbol = "idea" if entry["kind"] == "idea" and layout not in IDEA_LAYOUTS else entry["type"]
    return (ICONS if icons else LETTERS)[symbol]


def file_icon(kind: str, icons: bool) -> str:
    return (FILE_ICONS if icons else FILE_LETTERS)[kind]


def icon_legend() -> list[str]:
    items = [f"{ICONS[name]} {LETTERS[name]}  {name}" for name in ICONS]
    return items + [f"{FILE_ICONS[kind]} {FILE_LETTERS[kind]}  {kind} (files panel)" for kind in FILE_ICONS]


def cell(entry: dict[str, Any], key: str, layout: str = "", icons: bool = True) -> str:
    if key in ("icon", "type"):
        return icon(entry, layout, icons)
    value = entry.get(key) or ""
    if key in ("closed_at", "created_at"):
        value = value[:10]
    elif key in ("severity", "priority"):
        value = SHORT.get(value, value)
    return str(value).replace("\n", " ")


def escape_md(text: str) -> str:
    for char in "\\*_`<&":
        text = text.replace(char, "\\" + char)
    return text


def _plan_link(name: str) -> str:
    text = escape_md(name).replace("[", "\\[").replace("]", "\\]")
    return f"[{text}]({plan_href(name)})"


def _event_details(action: str, data: dict[str, Any]) -> str:
    """Event data; plan names link to the plan (the item's own: added, or moved here under `name`)."""
    plan_keys = {"ref"} if data.get("kind") == "plan" else set()
    if action == "plan added":
        plan_keys = {"name"}
    parts = []
    for key, value in data.items():
        shown = _plan_link(str(value)) if key in plan_keys else escape_md(str(value))
        parts.append(f"{key}={shown}")
    return ", ".join(parts)


def _facts(item: dict[str, Any]) -> list[tuple[str, str, str]]:
    facts = [("", "", item["kind"]), ("", "", item["status"]), ("", "", item["type"])]
    if item["severity"]:
        facts.append(("severity ", "severity", item["severity"]))
    facts.append(("priority ", "priority", item["priority"]))
    return facts


def detail_header(view: dict[str, Any], theme: Theme) -> Text:
    item = view["item"]
    text = Text(f"{item['id']} {item['title']}\n", style="bold")
    for index, (label, key, value) in enumerate(_facts(item)):
        if index:
            text.append(" · ")
        text.append(label)
        text.append(value, style=value_style(key, value, theme))
    return text


def detail_markdown(view: dict[str, Any], header: bool = True) -> str:
    item = view["item"]
    facts = [f"{label}{value}" for label, _, value in _facts(item)]
    place = [f"Project: {item['project'] or '(global)'}"]
    if item["repository"]:
        place.append(f"Repository: {item['repository']}")
    if item["group"]:
        place.append(f"Group: {escape_md(item['group'])}")
    lines = [f"# {item['id']} {escape_md(item['title'])}", "", " · ".join(facts), ""] if header else []
    lines.append(" · ".join(place))
    times = f"Created {item['created_at']} · Updated {item['updated_at']}"
    if item["closed_at"]:
        times += f" · Closed {item['closed_at']}"
    lines += ["", times]
    if item["summary"]:
        lines += ["", "## Summary", "", item["summary"]]
    links = view["links"]
    if links:
        lines += ["", "## Links", ""]
        for entry in links:
            title = f" {escape_md(entry['target_title'])}" if entry.get("target_title") else ""
            checked = f", checked {entry['state_fetched_at']}" if entry.get("state") else ""
            text = escape_md(link_text(entry))
            if entry.get("url"):
                state = f" ({entry['state'].lower()})" if entry.get("state") else ""
                text = f"[{escape_md(entry['kind'] + ' ' + entry['display'])}]({entry['url']}){state}"
            lines.append(f"- {text}{title}{checked}")
    if view["discovered"]:
        lines += ["", "## Discovered from this item", ""]
        lines += [f"- {e['id']} {escape_md(e['title'])} ({e['kind']}, {e['status']})" for e in view["discovered"]]
    if item["body"].strip():
        lines += ["", "## Body", "", item["body"].strip()]
    lines += ["", "## History", ""]
    for event in view["events"]:
        details = _event_details(event["action"], event["data"])
        lines.append(f"- {event['at']} {event['action']}" + (f" ({details})" if details else ""))
    return "\n".join(lines)


def draft_markdown(draft: dict[str, Any]) -> str:
    lines = [
        f"**Repository:** {draft['repo']}",
        "",
        f"**Title:** {escape_md(draft['title'])}",
        "",
        f"**Labels:** {', '.join(draft['labels']) or '(none)'}",
        "",
        "---",
        "",
        draft["body"] or "*(empty body)*",
    ]
    return "\n".join(lines)
