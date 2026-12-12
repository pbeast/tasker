from typing import Any

from tasker.tui.widgets.columns import Column

ID = Column("ID", "id", limit=7)
TITLE = Column("Title", "title")
TYPE = Column("Type", "type", limit=5)
SEVERITY = Column("Sev", "severity", limit=4)
PRIORITY = Column("Prio", "priority", limit=4)
GROUP = Column("Group", "group", limit=18, shrink_to=6)
REPO = Column("Repo", "repository", limit=18, shrink_to=6)

COLUMNS: dict[str, list[Column]] = {
    "current": [ID, TITLE, TYPE, SEVERITY, PRIORITY, GROUP, REPO],
    "backlog": [ID, TITLE, TYPE, SEVERITY, PRIORITY, GROUP, REPO],
    "ideas": [ID, TITLE, TYPE, PRIORITY, GROUP, REPO],
    "done": [
        ID,
        Column("Status", "status", limit=9),
        Column("Closed", "closed_at", limit=10),
        TITLE,
        Column("Summary", "summary", limit=40, shrink_to=10),
    ],
    "global": [ID, TITLE, TYPE, PRIORITY, Column("Created", "created_at", limit=10)],
}
SHORT = {"feature": "feat", "improvement": "impr", "Critical": "Crit", "Medium": "Med"}


def link_text(link: dict[str, Any]) -> str:
    state = f" ({link['state'].lower()})" if link.get("state") else ""
    return f"{link['kind']} {link['display']}{state}"


def cell(entry: dict[str, Any], key: str) -> str:
    value = entry.get(key) or ""
    if key in ("closed_at", "created_at"):
        value = value[:10]
    elif key in ("type", "severity", "priority"):
        value = SHORT.get(value, value)
    return str(value).replace("\n", " ")


def _md(text: str) -> str:
    return text.replace("\\", "\\\\").replace("*", "\\*").replace("_", "\\_").replace("`", "\\`")


def detail_markdown(view: dict[str, Any]) -> str:
    item = view["item"]
    facts = [item["kind"], item["status"], item["type"]]
    if item["severity"]:
        facts.append(f"severity {item['severity']}")
    facts.append(f"priority {item['priority']}")
    place = [f"Project: {item['project'] or '(global)'}"]
    if item["repository"]:
        place.append(f"Repository: {item['repository']}")
    if item["group"]:
        place.append(f"Group: {_md(item['group'])}")
    lines = [f"# {item['id']} {_md(item['title'])}", "", " · ".join(facts), "", " · ".join(place)]
    times = f"Created {item['created_at']} · Updated {item['updated_at']}"
    if item["closed_at"]:
        times += f" · Closed {item['closed_at']}"
    lines += ["", times]
    if item["summary"]:
        lines += ["", "## Summary", "", item["summary"]]
    links = [entry for entry in view["links"] if entry["kind"] != "plan"]
    if links:
        lines += ["", "## Links", ""]
        for entry in links:
            title = f" {_md(entry['target_title'])}" if entry.get("target_title") else ""
            checked = f", checked {entry['state_fetched_at']}" if entry.get("state") else ""
            lines.append(f"- {_md(link_text(entry))}{title}{checked}")
    if view["plans"]:
        lines += ["", "## Plans", ""]
        lines += [f"- {_md(entry['display'])} ({entry['state']})" for entry in view["plans"]]
    if view["discovered"]:
        lines += ["", "## Discovered from this item", ""]
        lines += [f"- {e['id']} {_md(e['title'])} ({e['kind']}, {e['status']})" for e in view["discovered"]]
    if item["body"].strip():
        lines += ["", "## Body", "", item["body"].strip()]
    lines += ["", "## History", ""]
    for event in view["events"]:
        details = ", ".join(f"{key}={value}" for key, value in event["data"].items())
        lines.append(f"- {event['at']} {event['action']}" + (f" ({_md(details)})" if details else ""))
    return "\n".join(lines)


def draft_markdown(draft: dict[str, Any]) -> str:
    lines = [
        f"**Repository:** {draft['repo']}",
        "",
        f"**Title:** {_md(draft['title'])}",
        "",
        f"**Labels:** {', '.join(draft['labels']) or '(none)'}",
        "",
        "---",
        "",
        draft["body"] or "*(empty body)*",
    ]
    return "\n".join(lines)
