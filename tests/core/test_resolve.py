import subprocess

import pytest

from tasker.core.errors import Ambiguous, NotFound
from tasker.core.projects import add_alias, attach_repository, create_project, record_path
from tasker.core.resolve import require_project, resolve_project, suggest_projects


def run_git(path, *args):
    return subprocess.run(["git", *args], cwd=path, check=True, capture_output=True, text=True).stdout.strip()


def known_paths(ctx):
    return {row["path"]: row["repository_id"] for row in ctx.conn.execute("SELECT * FROM repo_paths")}


def add_workspace(ctx, path, project):
    with ctx.write() as conn:
        conn.execute(
            "INSERT INTO workspaces (path, project_id, created_at) VALUES (?, ?, 'now')", (str(path), project.id)
        )


@pytest.fixture
def app_repo(make_git_repo):
    return make_git_repo("app", remotes={"origin": "git@github.com:me/app.git"})


def test_option_beats_env(ctx, app_repo):
    create_project(ctx, "one")
    create_project(ctx, "two")
    ctx.env = {"TASKER_PROJECT": "two"}
    ctx.cwd = app_repo
    resolution = resolve_project(ctx, "one")
    assert (resolution.project.slug, resolution.rule, resolution.detail) == ("one", "option", "--project one")
    with pytest.raises(NotFound):
        resolve_project(ctx, "missing")


def test_env_beats_workspace(ctx, tmp_path):
    create_project(ctx, "one")
    two = create_project(ctx, "two")
    workspace = tmp_path / "app.code-workspace"
    add_workspace(ctx, workspace, two)
    ctx.env = {"TASKER_PROJECT": "one"}
    resolution = resolve_project(ctx, workspace=workspace)
    assert (resolution.project.slug, resolution.rule) == ("one", "env")


def test_workspace_beats_remote(ctx, app_repo, tmp_path):
    attach_repository(ctx, create_project(ctx, "one"), path=app_repo)
    two = create_project(ctx, "two")
    workspace = tmp_path / "app.code-workspace"
    add_workspace(ctx, workspace.resolve(), two)
    ctx.cwd = tmp_path
    resolution = resolve_project(ctx, workspace="app.code-workspace")
    assert (resolution.project.slug, resolution.rule, resolution.detail) == (
        "two",
        "workspace",
        str(workspace.resolve()),
    )
    ctx.cwd = app_repo
    assert resolve_project(ctx, workspace=tmp_path / "unknown.code-workspace").rule == "remote"


def test_remote_match_records_path(ctx, app_repo):
    project = create_project(ctx, "app")
    repo = attach_repository(ctx, project, url="https://github.com/me/app")
    sub = app_repo / "src"
    sub.mkdir()
    ctx.cwd = sub.resolve()
    resolution = resolve_project(ctx)
    assert (resolution.project.slug, resolution.rule, resolution.repository.id) == ("app", "remote", repo.id)
    assert resolution.detail == "origin github.com/me/app"
    assert known_paths(ctx) == {str(app_repo.resolve()): repo.id}


def test_origin_before_other_remotes(ctx, make_git_repo):
    checkout = make_git_repo(
        "fork", remotes={"origin": "https://github.com/me/app", "upstream": "https://github.com/up/app"}
    )
    attach_repository(ctx, create_project(ctx, "upstream"), url="https://github.com/up/app")
    attach_repository(ctx, create_project(ctx, "fork"), url="https://github.com/me/app")
    ctx.cwd = checkout
    assert resolve_project(ctx).project.slug == "fork"


def test_other_remote_used_when_origin_unknown(ctx, make_git_repo):
    checkout = make_git_repo(
        "fork", remotes={"origin": "https://github.com/me/app", "upstream": "https://github.com/up/app"}
    )
    attach_repository(ctx, create_project(ctx, "upstream"), url="https://github.com/up/app")
    ctx.cwd = checkout
    resolution = resolve_project(ctx)
    assert (resolution.project.slug, resolution.detail) == ("upstream", "upstream github.com/up/app")


def test_alias_match(ctx, make_git_repo):
    project = create_project(ctx, "app")
    attach_repository(ctx, project, url="https://github.com/new-owner/app")
    add_alias(ctx, project, "app", "https://github.com/old-owner/app")
    ctx.cwd = make_git_repo("old", remotes={"origin": "git@github.com:old-owner/app.git"})
    resolution = resolve_project(ctx)
    assert (resolution.project.slug, resolution.rule) == ("app", "remote")


def test_ssh_host_alias_match(ctx, make_git_repo):
    attach_repository(ctx, create_project(ctx, "app"), url="https://github.com/me/app")
    ctx.cwd = make_git_repo("work", remotes={"origin": "git@gh-work:me/app.git"})
    resolution = resolve_project(ctx)
    assert (resolution.project.slug, resolution.detail) == ("app", "origin github.com/me/app")


def test_worktree_resolves(ctx, app_repo, tmp_path):
    attach_repository(ctx, create_project(ctx, "app"), path=app_repo)
    worktree = tmp_path / "app-feature"
    run_git(app_repo, "worktree", "add", "-q", "-b", "feature", str(worktree))
    ctx.cwd = worktree.resolve()
    assert resolve_project(ctx).project.slug == "app"
    assert str(worktree.resolve()) in known_paths(ctx)


def test_remote_beats_root_commit(ctx, app_repo, tmp_path):
    clone = tmp_path / "clone"
    run_git(tmp_path, "clone", "-q", str(app_repo), str(clone))
    run_git(clone, "remote", "remove", "origin")
    attach_repository(ctx, create_project(ctx, "local"), path=clone)
    attach_repository(ctx, create_project(ctx, "app"), url="https://github.com/me/app")
    ctx.cwd = app_repo
    assert (resolve_project(ctx).project.slug, resolve_project(ctx).rule) == ("app", "remote")


def test_root_commit_without_remotes(ctx, make_git_repo, tmp_path):
    origin = make_git_repo("app", remotes={"origin": "https://github.com/me/app"})
    repo = attach_repository(ctx, create_project(ctx, "app"), path=origin)
    clone = tmp_path / "clone"
    run_git(tmp_path, "clone", "-q", str(origin), str(clone))
    run_git(clone, "remote", "remove", "origin")
    ctx.cwd = clone.resolve()
    resolution = resolve_project(ctx)
    assert (resolution.project.slug, resolution.rule, resolution.repository.id) == ("app", "root_commit", repo.id)
    assert known_paths(ctx)[str(clone.resolve())] == repo.id


def test_root_commit_adopts_new_remote(ctx, make_git_repo):
    repo_path = make_git_repo("app")
    repo = attach_repository(ctx, create_project(ctx, "app"), path=repo_path)
    run_git(repo_path, "remote", "add", "origin", "https://github.com/me/app.git")
    ctx.cwd = repo_path
    resolution = resolve_project(ctx)
    assert (resolution.rule, resolution.repository.id) == ("root_commit", repo.id)
    assert resolution.repository.canonical_remote == "github.com/me/app"
    assert resolve_project(ctx).rule == "remote"


def test_root_commit_ignores_repositories_with_other_remote(ctx, make_git_repo, tmp_path):
    upstream = make_git_repo("app", remotes={"origin": "https://github.com/up/app"})
    attach_repository(ctx, create_project(ctx, "app"), path=upstream)
    fork = tmp_path / "fork"
    run_git(tmp_path, "clone", "-q", str(upstream), str(fork))
    run_git(fork, "remote", "set-url", "origin", "https://github.com/me/app")
    ctx.cwd = fork.resolve()
    assert resolve_project(ctx).rule == "none"


def test_root_commit_ambiguous(ctx, make_git_repo):
    repo_path = make_git_repo("app")
    attach_repository(ctx, create_project(ctx, "one"), path=repo_path)
    attach_repository(ctx, create_project(ctx, "two"), path=repo_path)
    ctx.cwd = repo_path
    with pytest.raises(Ambiguous) as error:
        resolve_project(ctx)
    assert {c["project"] for c in error.value.candidates} == {"one", "two"}


def test_root_commit_beats_known_path(ctx, make_git_repo):
    repo_path = make_git_repo("app")
    repo = attach_repository(ctx, create_project(ctx, "app"), path=repo_path)
    other = attach_repository(ctx, create_project(ctx, "other"), url="https://github.com/me/other")
    with ctx.write() as conn:
        conn.execute("UPDATE repo_paths SET repository_id = ?", (other.id,))
    ctx.cwd = repo_path
    resolution = resolve_project(ctx)
    assert (resolution.rule, resolution.repository.id) == ("root_commit", repo.id)


def test_known_path_from_subdirectory(ctx, tmp_path):
    project = create_project(ctx, "app")
    repo = attach_repository(ctx, project, url="https://github.com/me/app")
    folder = (tmp_path / "plain").resolve()
    record_path(ctx, repo.id, folder)
    nested = folder / "a" / "b"
    nested.mkdir(parents=True)
    ctx.cwd = nested
    resolution = resolve_project(ctx)
    assert (resolution.project.slug, resolution.rule, resolution.detail) == ("app", "path", str(folder))


def test_none_and_suggestions(ctx, make_git_repo):
    create_project(ctx, "tasker")
    create_project(ctx, "tasker-ui", name="Tasker UI")
    create_project(ctx, "billing")
    ctx.cwd = make_git_repo("checkout", remotes={"origin": "https://github.com/me/tasker.git"})
    resolution = resolve_project(ctx)
    assert (resolution.project, resolution.rule, resolution.detail) == (None, "none", str(ctx.cwd))
    assert [p.slug for p in suggest_projects(ctx)] == ["tasker", "tasker-ui"]
    with pytest.raises(NotFound):
        require_project(ctx)


def test_suggestions_by_folder_name(ctx, tmp_path):
    create_project(ctx, "billing")
    folder = tmp_path / "Billing-Service"
    folder.mkdir()
    ctx.cwd = folder
    assert [p.slug for p in suggest_projects(ctx)] == ["billing"]
