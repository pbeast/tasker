"""Sorting and filtering of the item tables by Type, Severity, Priority, and Group.

Settings are strings in `config.toml` (`[tui]`): a sort is `"<column> asc|desc"`, a filter
`"<column>=<value>,<value>;<column>=…"` with `-` for an empty value. Unknown parts are ignored, so a hand-edited
or outdated value never breaks the TUI.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from rich.text import Text

from tasker.core.models import PRIORITIES, SEVERITIES, TYPES

NONE = ""
COLUMN_KEYS = ("type", "severity", "priority", "group")
NAMES = {"type": "Type", "severity": "Severity", "priority": "Priority", "group": "Group"}
BLANK = "(blank)"
RANKS: dict[str, tuple[str, ...]] = {"type": TYPES, "severity": SEVERITIES, "priority": PRIORITIES}
REQUIRED = ("type",)  # columns that always have a value, so "(blank)" is never offered or accepted

Filter = dict[str, frozenset[str]]


@dataclass(frozen=True)
class Sort:
    """`descending` puts the most urgent first for severity and priority, bugs first for types, and Z before A for
    groups."""

    key: str
    descending: bool

    @property
    def arrow(self) -> str:
        return "▼" if self.descending else "▲"


def _value(entry: dict[str, Any], key: str) -> str:
    return entry.get(key) or NONE


def _matches(value: str, accepted: frozenset[str], key: str) -> bool:
    if key == "group":
        return value.casefold() in {option.casefold() for option in accepted}
    return value in accepted


def apply(entries: list[dict[str, Any]], sort: Sort | None, flt: Filter) -> list[dict[str, Any]]:
    """The entries that pass every filtered column, in the sort's order; ties and no sort keep the given order."""
    kept = [entry for entry in entries if all(_matches(_value(entry, k), v, k) for k, v in flt.items())]
    if sort is None:
        return kept
    filled = [entry for entry in kept if _value(entry, sort.key)]
    empty = [entry for entry in kept if not _value(entry, sort.key)]
    if sort.key in RANKS:
        ranks = RANKS[sort.key]
        # Ranks list the most urgent first, so "descending" (most urgent first) is ascending rank.
        filled.sort(key=lambda entry: ranks.index(_value(entry, sort.key)), reverse=not sort.descending)
    else:
        filled.sort(key=lambda entry: _value(entry, sort.key).casefold(), reverse=sort.descending)
    return filled + empty


def parse_sort(text: str, keys: Sequence[str]) -> Sort | None:
    parts = text.split()
    if len(parts) != 2 or parts[0] not in keys or parts[1] not in ("asc", "desc"):
        return None
    return Sort(parts[0], parts[1] == "desc")


def format_sort(sort: Sort | None) -> str:
    return f"{sort.key} {'desc' if sort.descending else 'asc'}" if sort else ""


def _ordered(key: str, values: frozenset[str]) -> list[str]:
    """Values in rank order (groups alphabetically), the empty value last."""
    if key in RANKS:
        named = [value for value in RANKS[key] if value in values]
    else:
        named = sorted((value for value in values if value), key=str.casefold)
    return named + ([NONE] if NONE in values else [])


def parse_filter(text: str, keys: Sequence[str]) -> Filter:
    flt: Filter = {}
    for part in text.split(";"):
        key, sep, values = part.partition("=")
        key = key.strip()
        if not sep or key not in keys:
            continue
        accepted = set()
        for raw in values.split(","):
            value = raw.strip()
            value = NONE if value == "-" else value
            if key in RANKS and value != NONE and value not in RANKS[key]:
                continue
            if key in REQUIRED and value == NONE:
                continue
            if key not in RANKS and not raw.strip():
                continue
            accepted.add(value)
        if accepted:
            flt[key] = frozenset(accepted)
    return flt


def format_filter(flt: Filter) -> str:
    parts = []
    for key in COLUMN_KEYS:
        if flt.get(key):
            parts.append(f"{key}=" + ",".join(value or "-" for value in _ordered(key, flt[key])))
    return ";".join(parts)


def value_label(value: str) -> str:
    return BLANK if value == NONE else value


def filter_title(flt: Filter) -> str:
    parts = [
        f"{NAMES[key]} " + ", ".join(value_label(value) for value in _ordered(key, flt[key]))
        for key in COLUMN_KEYS
        if flt.get(key)
    ]
    return f"Filter: {' · '.join(parts)}" if parts else ""


def header_label(label: str, key: str, sort: Sort | None, flt: Filter, default_key: str | None) -> Text:
    """A clickable column's header: `▾` marks the menu; a chosen sort shows ▼/▲ instead, and with no sort chosen the
    column the default order follows (`default_key`, most urgent first) shows a dimmed ▼; `•` marks a filter. The icon
    column has no label, only the marks."""
    text = Text(f"{label} " if label else "")
    if sort is not None and sort.key == key:
        text.append(sort.arrow)
    elif sort is None and key == default_key:
        text.append("▼", style="dim")
    else:
        text.append("▾")
    if flt.get(key):
        text.append("•")
    return text
