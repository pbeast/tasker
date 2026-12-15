import json
from pathlib import Path

import pytest

from tasker.core import files, items, plans_migration
from tasker.core.projects import create_project
from tasker.core.promotion import promote_idea


def old_format(data_root: Path) -> None:
    marker = files.marker_path(data_root)
    marker.write_text(marker.read_text().replace(f"format = {files.FORMAT_VERSION}", "format = 1"))


def plan_link(ctx, item_id: int, name: str) -> None:
    with ctx.write() as conn:
        conn.execute(
            "INSERT INTO links (item_id, kind, ref, created_at) VALUES (?, 'plan', ?, ?)", (item_id, name, ctx.now())
        )


def write(path: Path, text: str = "plan\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def reconnect(ctx) -> list[str]:
    ctx.close()
    ctx.notices.clear()
    ctx.conn  # noqa: B018
    return list(ctx.notices)


def item_plans(data_root: Path, item_id: int) -> list[str]:
    folder = data_root / "items" / f"T-{item_id}" / "plans"
    return sorted(path.name for path in folder.iterdir()) if folder.is_dir() else []


def events(ctx, item_id, action):
    rows = ctx.conn.execute("SELECT data FROM events WHERE item_id = ? AND action = ?", (item_id, action))
    return [json.loads(row["data"]) for row in rows]


@pytest.fixture
def app(ctx):
    return create_project(ctx, "app")


def test_a_new_data_root_needs_nothing(ctx, data_root):
    assert plans_migration.data_root_format(data_root) == files.FORMAT_VERSION
    assert not plans_migration.needed(ctx)
    assert reconnect(ctx) == []


def test_linked_plans_move_to_their_items(ctx, data_root, app):
    task = items.create_item(ctx, "task", "Work", project_id=app.id)
    done = items.create_item(ctx, "task", "Old", project_id=app.id)
    inbox = files.project_plans_dir(data_root, "app")
    write(inbox / "design.md", "design")
    write(files.executed_dir(inbox) / "old.md", "old")
    plan_link(ctx, task.id, "design.md")
    plan_link(ctx, done.id, "old.md")
    old_format(data_root)

    notices = reconnect(ctx)

    assert item_plans(data_root, task.id) == ["design.md"]
    assert item_plans(data_root, done.id) == ["old.md"]
    assert (data_root / "items" / f"T-{task.id}" / "plans" / "design.md").read_text() == "design"
    assert not (inbox / "design.md").exists() and not files.executed_dir(inbox).exists()
    assert inbox.is_dir()
    assert ctx.conn.execute("SELECT count(*) FROM links WHERE kind = 'plan'").fetchone()[0] == 0
    assert events(ctx, task.id, "plan added") == [{"name": "design.md", "source": "migration"}]
    assert notices[0] == "Moved 2 plan(s) into item folders (items/T-<id>/plans/)."
    assert notices[-1].startswith("Database snapshot taken first: ")
    assert plans_migration.data_root_format(data_root) == files.FORMAT_VERSION
    assert reconnect(ctx) == []


def test_a_plan_linked_by_several_items_is_copied_to_each(ctx, data_root, app):
    first = items.create_item(ctx, "task", "One", project_id=app.id)
    second = items.create_item(ctx, "task", "Two", project_id=app.id)
    write(files.project_plans_dir(data_root, "app") / "shared.md")
    plan_link(ctx, first.id, "shared.md")
    plan_link(ctx, second.id, "shared.md")
    old_format(data_root)

    notices = reconnect(ctx)

    assert item_plans(data_root, first.id) == item_plans(data_root, second.id) == ["shared.md"]
    assert f"Copied shared.md to each item that linked it: {first.ref}, {second.ref}" in notices


def test_unlinked_project_plans_go_to_a_dangling_task(ctx, data_root, app):
    create_project(ctx, "quiet")
    inbox = files.project_plans_dir(data_root, "app")
    write(inbox / "stray.md")
    write(files.executed_dir(inbox) / "older.md")
    old_format(data_root)

    notices = reconnect(ctx)

    row = ctx.conn.execute("SELECT id FROM items WHERE title = ?", ("Handle dangling plans",)).fetchone()
    task = items.get_item(ctx, row["id"])
    assert (task.kind, task.status, task.type, task.priority) == ("task", "backlog", "chore", "Low")
    assert task.project_id == app.id
    assert item_plans(data_root, task.id) == ["older.md", "stray.md"]
    assert list(inbox.iterdir()) == []
    assert ctx.conn.execute("SELECT count(*) FROM items WHERE title = 'Handle dangling plans'").fetchone()[0] == 1
    assert any(line.startswith(f"Created {task.ref} 'Handle dangling plans' in app") for line in notices)


def test_global_idea_folders_move_to_their_ideas(ctx, data_root):
    idea = items.create_item(ctx, "idea", "Research")
    folder = files.idea_plans_dir(data_root, idea.id)
    write(folder / "linked.md")
    write(folder / "notes.md")
    write(files.executed_dir(folder) / "done.md")
    plan_link(ctx, idea.id, "linked.md")
    old_format(data_root)

    reconnect(ctx)

    assert item_plans(data_root, idea.id) == ["done.md", "linked.md", "notes.md"]
    assert not files.idea_dir(data_root, idea.id).exists()


def test_a_promoted_idea_keeps_its_plans(ctx, data_root):
    idea = items.create_item(ctx, "idea", "Big")
    project = promote_idea(ctx, idea.id, "big")
    write(files.project_plans_dir(data_root, project.slug) / "vision.md")
    plan_link(ctx, idea.id, "vision.md")
    old_format(data_root)

    reconnect(ctx)

    assert item_plans(data_root, idea.id) == ["vision.md"]


def test_links_to_missing_files_are_dropped(ctx, data_root, app):
    task = items.create_item(ctx, "task", "Work", project_id=app.id)
    plan_link(ctx, task.id, "gone.md")
    old_format(data_root)

    notices = reconnect(ctx)

    assert f"Dropped links to missing plans: {task.ref} gone.md" in notices
    assert ctx.conn.execute("SELECT count(*) FROM links").fetchone()[0] == 0


def test_a_restored_snapshot_with_plan_links_is_cleaned_up(ctx, data_root, app):
    task = items.create_item(ctx, "task", "Work", project_id=app.id)
    write(data_root / "items" / f"T-{task.id}" / "plans" / "design.md")
    write(files.project_plans_dir(data_root, "app") / "new-inbox-file.md")
    plan_link(ctx, task.id, "design.md")

    notices = reconnect(ctx)

    assert notices == []
    assert ctx.conn.execute("SELECT count(*) FROM links WHERE kind = 'plan'").fetchone()[0] == 0
    assert (files.project_plans_dir(data_root, "app") / "new-inbox-file.md").exists()
    assert events(ctx, task.id, "plan added") == []


def _restore_old_folder(data_root: Path, item_id: int) -> Path:
    """What restoring only the data folder from before the migration looks like: format 1, plans back in the inbox."""
    for path in (data_root / "items" / f"T-{item_id}" / "plans").iterdir():
        path.unlink()
    old_format(data_root)
    return write(files.project_plans_dir(data_root, "app") / "design.md", "design")


def test_a_data_folder_restored_without_the_database_is_left_alone(ctx, data_root, app):
    task = items.create_item(ctx, "task", "Work", project_id=app.id)
    write(files.project_plans_dir(data_root, "app") / "design.md", "design")
    plan_link(ctx, task.id, "design.md")
    old_format(data_root)
    reconnect(ctx)
    assert plans_migration.database_format(ctx) == files.FORMAT_VERSION
    restored = _restore_old_folder(data_root, task.id)

    assert reconnect(ctx) == [plans_migration.MISMATCH]

    assert restored.is_file()
    assert plans_migration.data_root_format(data_root) == 1
    titles = [row["title"] for row in ctx.conn.execute("SELECT title FROM items")]
    assert plans_migration.DANGLING_TITLE not in titles
    assert reconnect(ctx) == [plans_migration.MISMATCH]


def test_databases_migrated_before_the_format_was_recorded_count_their_migration_events(ctx, data_root, app):
    task = items.create_item(ctx, "task", "Work", project_id=app.id)
    write(files.project_plans_dir(data_root, "app") / "design.md", "design")
    plan_link(ctx, task.id, "design.md")
    old_format(data_root)
    reconnect(ctx)
    with ctx.write() as conn:
        conn.execute("DELETE FROM meta")
    _restore_old_folder(data_root, task.id)

    assert reconnect(ctx) == [plans_migration.MISMATCH]
