import sqlite3

import pytest

from tasker.core import db
from tasker.core.errors import UsageError
from tasker.core.ids import format_item_id, parse_item_id


@pytest.mark.parametrize("value", ["T-12", "t-12", "12", " 12 ", 12])
def test_parse_item_id(value):
    assert parse_item_id(value) == 12


@pytest.mark.parametrize("value", ["", "T-", "T-0", "0", "X-1", "12a", -1])
def test_parse_item_id_rejects(value):
    with pytest.raises(UsageError):
        parse_item_id(value)


def test_format_item_id():
    assert format_item_id(7) == "T-7"


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "t.db")
    yield connection
    connection.close()


def add_project(conn, slug="p"):
    return conn.execute(
        "INSERT INTO projects (slug, name, created_at, updated_at) VALUES (?, ?, 'now', 'now')", (slug, slug)
    ).lastrowid


def add_repo(conn, project_id, remote):
    return conn.execute(
        "INSERT INTO repositories (project_id, canonical_remote, label, created_at) VALUES (?, ?, 'r', 'now')",
        (project_id, remote),
    ).lastrowid


def add_item(conn, **values):
    row = {"kind": "task", "status": "backlog", "title": "t", "created_at": "now", "updated_at": "now"} | values
    columns = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    return conn.execute(f"INSERT INTO items ({columns}) VALUES ({marks})", tuple(row.values())).lastrowid


def test_wal_and_version(conn):
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert db.schema_version(conn) == 4
    db.migrate(conn)
    assert db.schema_version(conn) == 4


def test_upgrade_keeps_known_paths(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    first = db._migrations()[:1]
    monkeypatch.setattr(db, "_migrations", lambda: first)
    old = db.connect(path)
    project = add_project(old)
    repository = add_repo(old, project, "github.com/me/app")
    old.execute("INSERT INTO repo_paths (path, repository_id, last_seen) VALUES ('/w/app', ?, 'now')", (repository,))
    old.close()
    monkeypatch.undo()
    upgraded = db.connect(path)
    assert db.schema_version(upgraded) == 4
    assert tuple(upgraded.execute("SELECT path, no_link FROM repo_paths").fetchone()) == ("/w/app", 0)
    upgraded.close()


@pytest.mark.parametrize(
    "values",
    [
        {"kind": "note"},
        {"status": "open"},
        {"kind": "idea", "status": "backlog"},
        {"type": "epic"},
        {"severity": "High"},
        {"type": "bug", "severity": "Huge"},
        {"priority": "Urgent"},
        {"title": "  "},
    ],
)
def test_item_checks(conn, values):
    project = add_project(conn)
    with pytest.raises(sqlite3.IntegrityError):
        add_item(conn, project_id=project, **values)


def test_task_requires_project(conn):
    with pytest.raises(sqlite3.IntegrityError):
        add_item(conn)
    assert add_item(conn, kind="idea", status="open")


def test_repository_must_belong_to_project(conn):
    first = add_project(conn, "a")
    second = add_project(conn, "b")
    repo = add_repo(conn, first, "github.com/o/a")
    with pytest.raises(sqlite3.IntegrityError):
        add_item(conn, project_id=second, repository_id=repo)
    item = add_item(conn, project_id=first, repository_id=repo)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE items SET project_id = ? WHERE id = ?", (second, item))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE repositories SET project_id = ? WHERE id = ?", (second, repo))


def test_global_idea_cannot_have_repository(conn):
    project = add_project(conn)
    repo = add_repo(conn, project, "github.com/o/a")
    with pytest.raises(sqlite3.IntegrityError):
        add_item(conn, kind="idea", status="open", repository_id=repo)


def test_link_checks(conn):
    project = add_project(conn)
    item = add_item(conn, project_id=project)
    insert = (
        "INSERT INTO links (item_id, kind, repo, number, ref, target_item_id, created_at) VALUES (?,?,?,?,?,?,'now')"
    )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(insert, (item, "issue", None, 1, None, None))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(insert, (item, "url", None, None, None, None))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(insert, (item, "discovered-from", None, None, None, None))
    conn.execute(insert, (item, "issue", "o/r", 1, None, None))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(insert, (item, "issue", "o/r", 1, None, None))


def test_fts_follows_items(conn):
    project = add_project(conn)
    item = add_item(conn, project_id=project, title="Retry the upload after a network error")
    search = "SELECT rowid FROM items_fts WHERE items_fts MATCH ?"
    assert conn.execute(search, ("upload",)).fetchall()[0][0] == item
    conn.execute("UPDATE items SET summary = 'reused BackoffPolicy' WHERE id = ?", (item,))
    assert conn.execute(search, ("BackoffPolicy",)).fetchall()[0][0] == item
    conn.execute("UPDATE items SET title = 'Other' WHERE id = ?", (item,))
    assert conn.execute(search, ("upload",)).fetchall() == []
    conn.execute("DELETE FROM items WHERE id = ?", (item,))
    assert conn.execute(search, ("Other",)).fetchall() == []


def test_transaction_rolls_back(conn):
    with pytest.raises(RuntimeError), db.transaction(conn):
        add_project(conn, "x")
        raise RuntimeError
    assert conn.execute("SELECT count(*) FROM projects").fetchone()[0] == 0
