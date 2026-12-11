import subprocess
from pathlib import Path

import pytest

from tasker.core import files
from tasker.core.errors import Ambiguous, NotFound, UsageError
from tasker.core.projects import (
    add_alias,
    attach_repository,
    create_project,
    detach_repository,
    edit_project,
    find_repository,
    get_project,
    list_projects,
    project_details,
    record_path,
    rename_project,
    set_project_status,
)


def run_git(path, *args):
    return subprocess.run(["git", *args], cwd=path, check=True, capture_output=True, text=True).stdout.strip()


def add_item(ctx, project_id, repository_id=None, kind="task", status="backlog"):
    with ctx.write() as conn:
        return conn.execute(
            "INSERT INTO items (kind, project_id, repository_id, status, title, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 't', 'now', 'now')",
            (kind, project_id, repository_id, status),
        ).lastrowid


def paths_of(ctx, repository_id):
    rows = ctx.conn.execute("SELECT path FROM repo_paths WHERE repository_id = ?", (repository_id,))
    return [row["path"] for row in rows]


def test_create_project(ctx, data_root):
    project = create_project(ctx, "tasker", name="Tasker", description="Tasks")
    assert (project.slug, project.name, project.description, project.status) == ("tasker", "Tasker", "Tasks", "active")
    assert project.created_at == "2026-12-11T09:00:00Z"
    assert (data_root / "projects" / "tasker" / "plans" / "executed").is_dir()
    assert create_project(ctx, "other").name == "other"


def test_create_duplicate_project(ctx):
    create_project(ctx, "tasker")
    with pytest.raises(UsageError):
        create_project(ctx, "tasker")


@pytest.mark.parametrize("slug", ["", "Tasker", "-tasker", "tas ker", "tas_ker", "a" * 41])
def test_create_project_bad_slug(ctx, slug):
    with pytest.raises(UsageError):
        create_project(ctx, slug)


def test_create_project_adopts_folder(ctx, data_root):
    plans = files.project_plans_dir(data_root, "tasker")
    plans.mkdir(parents=True)
    (plans / "design.md").write_text("# Design\n")
    create_project(ctx, "tasker")
    assert (plans / "design.md").read_text() == "# Design\n"
    assert (plans / "executed").is_dir()


def test_list_projects_counts(ctx):
    tasker = create_project(ctx, "tasker")
    create_project(ctx, "old")
    set_project_status(ctx, "old", "archived")
    add_item(ctx, tasker.id, status="current")
    add_item(ctx, tasker.id, status="backlog")
    add_item(ctx, tasker.id, status="backlog")
    add_item(ctx, tasker.id, status="done")
    add_item(ctx, tasker.id, kind="idea", status="open")
    projects = list_projects(ctx)
    assert [p["slug"] for p in projects] == ["tasker"]
    assert projects[0]["counts"] == {"current": 1, "backlog": 2, "ideas": 1}
    assert [p["slug"] for p in list_projects(ctx, include_archived=True)] == ["old", "tasker"]


def test_edit_project(ctx, clock):
    create_project(ctx, "tasker")
    clock.advance(minutes=1)
    project = edit_project(ctx, "tasker", description="New")
    assert (project.name, project.description, project.updated_at) == ("tasker", "New", "2026-12-11T09:01:00Z")
    assert edit_project(ctx, "tasker", name="Tasker").description == "New"
    with pytest.raises(UsageError):
        edit_project(ctx, "tasker")


def test_set_project_status(ctx):
    create_project(ctx, "tasker")
    assert set_project_status(ctx, "tasker", "paused").status == "paused"
    with pytest.raises(UsageError):
        set_project_status(ctx, "tasker", "done")
    with pytest.raises(NotFound):
        set_project_status(ctx, "missing", "paused")


def test_rename_project_moves_folder(ctx, data_root):
    create_project(ctx, "old")
    project = rename_project(ctx, "old", "new")
    assert project.slug == "new"
    assert not (data_root / "projects" / "old").exists()
    assert (data_root / "projects" / "new" / "plans" / "executed").is_dir()
    with pytest.raises(NotFound):
        get_project(ctx, "old")


def test_rename_project_refuses_existing_target(ctx, data_root):
    create_project(ctx, "old")
    create_project(ctx, "taken")
    with pytest.raises(UsageError):
        rename_project(ctx, "old", "taken")
    (data_root / "projects" / "stray").mkdir()
    with pytest.raises(UsageError):
        rename_project(ctx, "old", "stray")
    with pytest.raises(UsageError):
        rename_project(ctx, "old", "Bad Slug")
    assert get_project(ctx, "old").slug == "old"
    assert (data_root / "projects" / "old").is_dir()


def test_attach_by_path(ctx, make_git_repo):
    repo_path = make_git_repo(
        "app", remotes={"upstream": "https://github.com/up/app", "origin": "git@github.com:Me/App.git"}
    )
    project = create_project(ctx, "app")
    repo = attach_repository(ctx, project, path=repo_path / "")
    assert repo.canonical_remote == "github.com/me/app"
    assert repo.root_commit == run_git(repo_path, "rev-parse", "HEAD")
    assert repo.label == "app"
    assert paths_of(ctx, repo.id) == [str(repo_path.resolve())]
    assert find_repository(ctx, remote="github.com/up/app") is None


def test_attach_by_path_without_origin_uses_first_remote(ctx, make_git_repo):
    repo_path = make_git_repo("app", remotes={"zeta": "https://github.com/z/app", "alpha": "https://github.com/a/app"})
    repo = attach_repository(ctx, create_project(ctx, "app"), path=repo_path)
    assert repo.canonical_remote == "github.com/a/app"


def test_attach_from_subdirectory_records_toplevel(ctx, make_git_repo):
    repo_path = make_git_repo("app", remotes={"origin": "https://github.com/me/app"})
    (repo_path / "src").mkdir()
    repo = attach_repository(ctx, create_project(ctx, "app"), path=repo_path / "src")
    assert paths_of(ctx, repo.id) == [str(repo_path.resolve())]


def test_attach_not_a_repository(ctx, tmp_path):
    with pytest.raises(UsageError):
        attach_repository(ctx, create_project(ctx, "app"), path=tmp_path)


def test_attach_empty_repository_without_remote(ctx, make_git_repo):
    repo_path = make_git_repo("app", commit=False)
    with pytest.raises(UsageError):
        attach_repository(ctx, create_project(ctx, "app"), path=repo_path)


def test_attach_by_url(ctx):
    project = create_project(ctx, "app")
    repo = attach_repository(ctx, project, url="https://github.com/me/tool.git", label="cli")
    assert (repo.canonical_remote, repo.root_commit, repo.label) == ("github.com/me/tool", None, "cli")
    assert paths_of(ctx, repo.id) == []
    assert attach_repository(ctx, project, url="git@github.com:me/tool.git").id == repo.id
    with pytest.raises(UsageError):
        attach_repository(ctx, project, url="not a url")


def test_attach_default_label_is_unique(ctx):
    project = create_project(ctx, "app")
    first = attach_repository(ctx, project, url="https://github.com/a/tool")
    second = attach_repository(ctx, project, url="https://github.com/b/tool")
    third = attach_repository(ctx, project, url="https://gitlab.com/c/tool")
    assert [first.label, second.label, third.label] == ["tool", "tool-2", "tool-3"]
    with pytest.raises(UsageError):
        attach_repository(ctx, project, url="https://github.com/d/other", label="TOOL")


def test_reattach_same_project_records_path(ctx, make_git_repo, tmp_path):
    project = create_project(ctx, "app")
    repo = attach_repository(ctx, project, url="https://github.com/me/app")
    clone = make_git_repo("clone", remotes={"origin": "git@github.com:me/app.git"})
    assert attach_repository(ctx, project, path=clone).id == repo.id
    assert paths_of(ctx, repo.id) == [str(clone.resolve())]


def test_attach_to_second_project_fails(ctx, make_git_repo):
    first = create_project(ctx, "first")
    second = create_project(ctx, "second")
    attach_repository(ctx, first, url="https://github.com/me/app")
    clone = make_git_repo("app", remotes={"origin": "https://github.com/me/app"})
    with pytest.raises(UsageError, match="first"):
        attach_repository(ctx, second, path=clone)
    with pytest.raises(UsageError, match="first"):
        attach_repository(ctx, second, url="git@github.com:me/app.git")


def test_remote_less_repository_gets_remote_later(ctx, make_git_repo):
    project = create_project(ctx, "app")
    repo_path = make_git_repo("app")
    repo = attach_repository(ctx, project, path=repo_path)
    assert (repo.canonical_remote, repo.label) == (None, "app")
    assert attach_repository(ctx, project, path=repo_path).id == repo.id
    run_git(repo_path, "remote", "add", "origin", "https://github.com/me/app.git")
    updated = attach_repository(ctx, project, path=repo_path)
    assert (updated.id, updated.canonical_remote) == (repo.id, "github.com/me/app")


def test_remote_less_clone_matches_repository_with_remote(ctx, make_git_repo, tmp_path):
    project = create_project(ctx, "app")
    origin = make_git_repo("app", remotes={"origin": "https://github.com/me/app"})
    repo = attach_repository(ctx, project, path=origin)
    clone = tmp_path / "clone"
    run_git(tmp_path, "clone", "-q", str(origin), str(clone))
    run_git(clone, "remote", "remove", "origin")
    assert attach_repository(ctx, project, path=clone).id == repo.id
    assert sorted(paths_of(ctx, repo.id)) == sorted([str(origin.resolve()), str(clone.resolve())])


def test_same_root_in_other_project_is_separate(ctx, make_git_repo):
    repo_path = make_git_repo("app")
    first = attach_repository(ctx, create_project(ctx, "first"), path=repo_path)
    second = attach_repository(ctx, create_project(ctx, "second"), path=repo_path)
    assert first.id != second.id
    with pytest.raises(Ambiguous):
        find_repository(ctx, root_commit=first.root_commit)


def test_aliases(ctx):
    project = create_project(ctx, "app")
    other = create_project(ctx, "other")
    repo = attach_repository(ctx, project, url="https://github.com/me/app")
    taken = attach_repository(ctx, other, url="https://github.com/me/taken")
    add_alias(ctx, project, "app", "git@github.com:old-owner/old-name.git")
    add_alias(ctx, project, "app", "https://github.com/old-owner/old-name")
    assert find_repository(ctx, remote="github.com/old-owner/old-name").id == repo.id
    with pytest.raises(UsageError):
        add_alias(ctx, project, "app", "https://github.com/me/taken")
    with pytest.raises(UsageError):
        attach_repository(ctx, other, url="https://github.com/old-owner/old-name")
    with pytest.raises(NotFound):
        add_alias(ctx, project, "missing", "https://github.com/me/x")
    assert project_details(ctx, project)["repositories"][0]["aliases"] == ["github.com/old-owner/old-name"]
    assert taken.project_id == other.id


def test_detach_clears_items(ctx, make_git_repo):
    project = create_project(ctx, "app")
    repo_path = make_git_repo("app", remotes={"origin": "https://github.com/me/app"})
    repo = attach_repository(ctx, project, path=repo_path)
    add_alias(ctx, project, "app", "https://github.com/me/old")
    item_id = add_item(ctx, project.id, repository_id=repo.id)
    detached = detach_repository(ctx, project, "me/app")
    assert detached.id == repo.id
    row = ctx.conn.execute("SELECT project_id, repository_id FROM items WHERE id = ?", (item_id,)).fetchone()
    assert (row["project_id"], row["repository_id"]) == (project.id, None)
    assert ctx.conn.execute("SELECT count(*) FROM repo_aliases").fetchone()[0] == 0
    assert ctx.conn.execute("SELECT count(*) FROM repo_paths").fetchone()[0] == 0
    assert find_repository(ctx, remote="github.com/me/app") is None


def test_record_path_refreshes_daily(ctx, clock, tmp_path):
    project = create_project(ctx, "app")
    repo = attach_repository(ctx, project, url="https://github.com/me/app")
    record_path(ctx, repo.id, tmp_path)
    ctx.wrote = False
    clock.advance(hours=23)
    record_path(ctx, repo.id, tmp_path)
    assert ctx.wrote is False
    clock.advance(hours=2)
    record_path(ctx, repo.id, tmp_path)
    assert ctx.wrote is True
    row = ctx.conn.execute("SELECT last_seen FROM repo_paths").fetchone()
    assert row["last_seen"] == "2026-12-12T10:00:00Z"


def test_find_repository_by_path(ctx, tmp_path):
    project = create_project(ctx, "app")
    outer = attach_repository(ctx, project, url="https://github.com/me/outer")
    inner = attach_repository(ctx, project, url="https://github.com/me/inner")
    record_path(ctx, outer.id, tmp_path / "outer")
    record_path(ctx, inner.id, tmp_path / "outer" / "inner")
    assert find_repository(ctx, path=tmp_path / "outer" / "inner" / "src").id == inner.id
    assert find_repository(ctx, path=tmp_path / "outer" / "src").id == outer.id
    assert find_repository(ctx, path=tmp_path / "elsewhere") is None


def test_project_details(ctx, make_git_repo):
    project = create_project(ctx, "app", name="App")
    repo_path = make_git_repo("app", remotes={"origin": "https://github.com/me/app"})
    repo = attach_repository(ctx, project, path=repo_path)
    with ctx.write() as conn:
        conn.execute(
            "INSERT INTO workspaces (path, project_id, created_at) VALUES ('/w/app.code-workspace', ?, 'now')",
            (project.id,),
        )
    add_item(ctx, project.id, status="current")
    details = project_details(ctx, project)
    assert details["project"]["slug"] == "app"
    assert details["repositories"] == [repo.to_dict() | {"aliases": [], "paths": [str(Path(repo_path).resolve())]}]
    assert details["workspaces"] == ["/w/app.code-workspace"]
    assert details["counts"] == {"current": 1, "backlog": 0, "ideas": 0}
