from pathlib import Path

import pytest

from tasker.core import files, items, memories, plans, project_delete
from tasker.core.errors import NotFound
from tasker.core.links import link_clone
from tasker.core.project_delete import delete_project
from tasker.core.projects import (
    add_alias,
    attach_repository,
    create_project,
    get_project,
    get_project_by_id,
    rename_project,
    set_project_status,
)
from tasker.core.promotion import promote_idea
from tasker.core.search import search_items


def archived(ctx, slug):
    create_project(ctx, slug)
    return set_project_status(ctx, slug, "archived")


def count(ctx, sql, *params):
    return ctx.conn.execute(sql, params).fetchone()[0]


def test_delete_active_project(ctx, data_root):
    project = create_project(ctx, "app")
    items.create_item(ctx, "task", "Gone", project_id=project.id)
    result = delete_project(ctx, "app")
    assert result["project"]["status"] == "active"
    with pytest.raises(NotFound):
        get_project(ctx, "app")
    assert count(ctx, "SELECT count(*) FROM items") == 0
    assert not (data_root / "projects" / "app").exists()


def test_delete_removes_everything(ctx, data_root, make_git_repo):
    project = create_project(ctx, "app")
    items.create_item(ctx, "task", "Unique zebra task", project_id=project.id)
    items.create_item(ctx, "idea", "Some idea", project_id=project.id)
    folder = data_root / "projects" / "app"
    (folder / "plans" / "2026-01-01-thing.md").write_text("# Thing\n")
    (folder / "context.md").write_text("# App\n")
    clone = make_git_repo("app", remotes={"origin": "git@github.com:me/app.git"}).resolve()
    repo = attach_repository(ctx, project, path=clone)
    add_alias(ctx, project, repo.label, "git@gitlab.com:me/app.git")
    link_clone(ctx, project, clone)
    with ctx.write() as conn:
        conn.execute(
            "INSERT INTO workspaces (path, project_id, created_at) VALUES (?, ?, ?)",
            ("/w.code-workspace", project.id, ctx.now()),
        )
    set_project_status(ctx, "app", "archived")

    result = delete_project(ctx, "app")

    with pytest.raises(NotFound):
        get_project(ctx, "app")
    for table in ("items", "repositories", "repo_aliases", "repo_paths", "workspaces"):
        assert count(ctx, f"SELECT count(*) FROM {table}") == 0, table
    assert search_items(ctx, "zebra") == []
    assert not folder.exists()
    assert not (clone / "docs" / "plans").is_symlink()
    assert not (clone / ".tasker").is_symlink()
    assert result["summary"] == {
        "tasks": 1,
        "ideas": 1,
        "plans": 1,
        "attachments": 0,
        "repositories": 1,
        "memories": 0,
        "clones": [str(clone)],
    }
    assert result["project"]["slug"] == "app"
    assert result["unlinked"] == [{"path": str(clone), "links": ["docs/plans", ".tasker"]}]
    assert result["warnings"] == []
    assert Path(result["snapshot"]).is_file()


def test_delete_keeps_neighbours(ctx, data_root):
    app = create_project(ctx, "app")
    old = create_project(ctx, "app-old")
    source = items.create_item(ctx, "task", "Source", project_id=app.id)
    kept = items.create_item(ctx, "task", "Kept", project_id=old.id, discovered_from=source.id)
    idea = items.create_item(ctx, "idea", "Spin-off", project_id=app.id)
    spun = promote_idea(ctx, idea.id, "spun")
    global_idea = items.create_item(ctx, "idea", "Global")
    global_plans = data_root / "ideas" / f"T-{global_idea.id}" / "plans"
    global_plans.mkdir(parents=True)
    (global_plans / "notes.md").write_text("notes\n")
    (data_root / "projects" / "app-old" / "context.md").write_text("# Old\n")
    set_project_status(ctx, "app", "archived")

    delete_project(ctx, "app")

    assert items.get_item(ctx, kept.id).project_id == old.id
    assert count(ctx, "SELECT count(*) FROM links WHERE item_id = ?", kept.id) == 0
    assert get_project_by_id(ctx, spun.id).created_from_item is None
    assert items.get_item(ctx, global_idea.id).status == "open"
    assert (global_plans / "notes.md").is_file()
    assert (data_root / "projects" / "app-old" / "context.md").is_file()
    assert (data_root / "projects" / "spun").is_dir()


def test_delete_skips_missing_clone_and_foreign_links(ctx, make_git_repo, tmp_path):
    project = create_project(ctx, "app")
    other = create_project(ctx, "other")
    gone = make_git_repo("gone", remotes={"origin": "git@github.com:me/gone.git"}).resolve()
    attach_repository(ctx, project, path=gone)
    foreign = make_git_repo("foreign", remotes={"origin": "git@github.com:me/foreign.git"}).resolve()
    attach_repository(ctx, project, path=foreign)
    link_clone(ctx, other, foreign)
    for path in sorted(gone.rglob("*"), reverse=True):
        path.unlink() if path.is_file() or path.is_symlink() else path.rmdir()
    gone.rmdir()
    set_project_status(ctx, "app", "archived")

    result = delete_project(ctx, "app")

    assert result["unlinked"] == []
    assert (foreign / "docs" / "plans").is_symlink()
    assert (foreign / ".tasker").is_symlink()


def test_delete_aborts_when_snapshot_fails(ctx, data_root, monkeypatch):
    archived(ctx, "app")

    def fail(ctx):
        raise OSError("disk full")

    monkeypatch.setattr(project_delete.backup, "snapshot", fail)
    with pytest.raises(OSError):
        delete_project(ctx, "app")
    assert get_project(ctx, "app").status == "archived"
    assert (data_root / "projects" / "app").is_dir()


def test_delete_drops_plan_links_of_the_promoted_idea(ctx):
    idea = items.create_item(ctx, "idea", "Big idea")
    plans.new_plan(ctx, idea.id, "Research")
    promote_idea(ctx, idea.id, "spun")

    delete_project(ctx, "spun")

    assert [link for link in items.list_links(ctx, idea.id) if link.kind == "plan"] == []
    assert items.get_item(ctx, idea.id).status == "promoted"


def test_delete_removes_idea_folders_of_deleted_items(ctx, data_root):
    project = create_project(ctx, "app")
    task = items.create_item(ctx, "task", "Was an idea", project_id=project.id)
    leftover = files.idea_plans_dir(data_root, task.id)
    leftover.mkdir(parents=True)
    (leftover / "copy.md").write_text("copy\n")

    delete_project(ctx, "app")

    assert not files.idea_dir(data_root, task.id).exists()


def test_delete_removes_links_left_by_a_rename(ctx, make_git_repo):
    project = create_project(ctx, "old")
    clone = make_git_repo("app", remotes={"origin": "git@github.com:me/app.git"}).resolve()
    attach_repository(ctx, project, path=clone)
    link_clone(ctx, project, clone)
    rename_project(ctx, "old", "new")

    result = delete_project(ctx, "new")

    assert result["unlinked"] == [{"path": str(clone), "links": ["docs/plans", ".tasker"]}]
    assert not (clone / "docs" / "plans").is_symlink()
    assert not (clone / ".tasker").is_symlink()


def test_project_delete_removes_memories(ctx):
    project = create_project(ctx, "app")
    keep = create_project(ctx, "keep")
    memories.add_memory(ctx, project.id, "Gone")
    memories.add_memory(ctx, keep.id, "Stays")
    result = delete_project(ctx, "app")
    assert result["summary"]["memories"] == 1
    assert count(ctx, "SELECT count(*) FROM memories") == 1
    assert "1 memory(ies)" in project_delete.summary_markdown(result["summary"])
