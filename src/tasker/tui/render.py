from typing import Any

from rich.text import Text

COLUMNS: dict[str, list[tuple[str, str]]] = {
    "current": [
        ("ID", "id"),
        ("Group", "group"),
        ("Title", "title"),
        ("Type", "type"),
        ("Sev", "severity"),
        ("Prio", "priority"),
        ("Repo", "repository"),
        ("Links", "links"),
    ],
    "backlog": [
        ("ID", "id"),
        ("Title", "title"),
        ("Type", "type"),
        ("Sev", "severity"),
        ("Prio", "priority"),
        ("Group", "group"),
        ("Repo", "repository"),
        ("Links", "links"),
    ],
    "ideas": [("ID", "id"), ("Title", "title"), ("Type", "type"), ("Prio", "priority"), ("Group", "group")],
    "done": [("ID", "id"), ("Status", "status"), ("Closed", "closed_at"), ("Title", "title"), ("Summary", "summary")],
    "global": [("ID", "id"), ("Title", "title"), ("Type", "type"), ("Prio", "priority"), ("Created", "created_at")],
}


def link_text(link: dict[str, Any]) -> str:
    state = f" ({link['state'].lower()})" if link.get("state") else ""
    return f"{link['kind']} {link['display']}{state}"


def cell(entry: dict[str, Any], key: str) -> Text:
    if key == "links":
        value = ", ".join(link_text(link) for link in entry.get("links", []) if link["kind"] in ("issue", "pr"))
    elif key in ("closed_at", "created_at"):
        value = (entry.get(key) or "")[:10]
    else:
        value = entry.get(key) or ""
    return Text(str(value).replace("\n", " "))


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
