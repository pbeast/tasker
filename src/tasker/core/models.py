import json
import sqlite3
from dataclasses import asdict, dataclass, field
from typing import Any, Self

from tasker.core.ids import format_item_id, format_memory_id

KINDS = ("task", "idea")
TASK_STATUSES = ("backlog", "current", "done", "cancelled")
IDEA_STATUSES = ("open", "promoted", "cancelled")
OPEN_STATUSES = ("backlog", "current", "open")
CLOSED_STATUSES = ("done", "cancelled", "promoted")
TYPES = ("bug", "feature", "improvement", "chore")
SEVERITIES = ("Critical", "High", "Medium", "Low")
PRIORITIES = ("High", "Medium", "Low")
PROJECT_STATUSES = ("active", "paused", "archived")
LINK_KINDS = ("issue", "pr", "branch", "url", "discovered-from")
MEMORY_KINDS = ("instruction", "fact", "procedure", "exception", "decision", "reference", "status")
MEMORY_PRIORITIES = SEVERITIES

PRIORITY_RANK = {p: i for i, p in enumerate(PRIORITIES)}
SEVERITY_RANK = {s: i for i, s in enumerate(SEVERITIES)}


def _row_dict(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row)


@dataclass
class Project:
    id: int
    slug: str
    name: str
    description: str
    status: str
    created_from_item: int | None
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Self:
        return cls(**_row_dict(row))

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        if self.created_from_item is not None:
            data["created_from_item"] = format_item_id(self.created_from_item)
        return data


@dataclass
class Repository:
    id: int
    project_id: int
    canonical_remote: str | None
    root_commit: str | None
    label: str
    created_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Self:
        return cls(**_row_dict(row))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Item:
    id: int
    kind: str
    project_id: int | None
    repository_id: int | None
    status: str
    type: str
    severity: str | None
    priority: str
    group_name: str | None
    title: str
    body: str
    summary: str | None
    created_at: str
    updated_at: str
    closed_at: str | None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Self:
        return cls(**_row_dict(row))

    @property
    def ref(self) -> str:
        return format_item_id(self.id)

    @property
    def is_open(self) -> bool:
        return self.status in OPEN_STATUSES

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["id"] = self.ref
        data["group"] = data.pop("group_name")
        return data


@dataclass
class Link:
    id: int
    item_id: int
    kind: str
    repo: str | None
    number: int | None
    ref: str | None
    target_item_id: int | None
    state: str | None
    state_fetched_at: str | None
    created_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Self:
        return cls(**_row_dict(row))

    @property
    def display(self) -> str:
        if self.kind in ("issue", "pr"):
            return f"{self.repo}#{self.number}"
        if self.kind == "discovered-from" and self.target_item_id is not None:
            return format_item_id(self.target_item_id)
        return self.ref or ""

    @property
    def url(self) -> str | None:
        """The GitHub page of an issue or pull request link."""
        if self.kind not in ("issue", "pr"):
            return None
        return f"https://github.com/{self.repo}/{'issues' if self.kind == 'issue' else 'pull'}/{self.number}"

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["item_id"] = format_item_id(self.item_id)
        if self.target_item_id is not None:
            data["target_item_id"] = format_item_id(self.target_item_id)
        data["display"] = self.display
        if self.url is not None:
            data["url"] = self.url
        return data


@dataclass
class Event:
    id: int
    item_id: int
    at: str
    action: str
    data: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Self:
        values = _row_dict(row)
        values["data"] = json.loads(values["data"] or "{}")
        return cls(**values)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["item_id"] = format_item_id(self.item_id)
        return data


@dataclass
class Memory:
    id: int
    project_id: int
    title: str
    body: str
    kind: str
    priority: str | None
    item_id: int | None
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Self:
        return cls(**_row_dict(row))

    @property
    def ref(self) -> str:
        return format_memory_id(self.id)

    def to_dict(self, slug: str | None = None) -> dict[str, Any]:
        data = asdict(self)
        data["id"] = self.ref
        data["project"] = slug
        data["item"] = format_item_id(self.item_id) if self.item_id is not None else None
        del data["item_id"]
        return data
