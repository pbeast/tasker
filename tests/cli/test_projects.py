import subprocess

import pytest


def run_git(path, *args):
    return subprocess.run(["git", *args], cwd=path, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def app_repo(make_git_repo):
    return make_git_repo("app", remotes={"origin": "git@github.com:me/app.git"})


def test_where_in_unknown_folder(cli, initialized):
    cli("project", "new", "work")
    result = cli("where", "--json")
    assert result.exit_code == 0
    data = result.json()
    assert data["project"] is None
    assert data["rule"] == "none"
    assert data["suggestions"] == ["work"]
    text = cli("where")
    assert text.exit_code == 0
    assert "tasker project attach -p <slug>" in text.stdout
    assert "tasker project new <slug>" in text.stdout


def test_where_resolved(cli, initialized, app_repo, monkeypatch):
    cli("project", "new", "app", "--repo", "https://github.com/me/app")
    monkeypatch.chdir(app_repo)
    result = cli("where", "--json")
    assert result.json() == {
        "project": "app",
        "rule": "remote",
        "repository": "app",
        "detail": "origin github.com/me/app",
    }
    assert "Rule: remote" in cli("where").stdout


def test_where_not_initialized(cli):
    assert cli("where").exit_code == 2


def test_project_new(cli, initialized):
    result = cli(
        "project", "new", "app", "--name", "App", "--description", "Desc", "--repo", "git@github.com:me/app", "--json"
    )
    assert result.exit_code == 0
    data = result.json()
    assert data["project"]["slug"] == "app"
    assert data["project"]["name"] == "App"
    assert data["repositories"][0]["canonical_remote"] == "github.com/me/app"
    assert data["counts"] == {"current": 0, "backlog": 0, "ideas": 0}
    assert (initialized / "projects" / "app" / "plans").is_dir()
    duplicate = cli("project", "new", "app", "--json")
    assert duplicate.exit_code == 2
    assert duplicate.json()["error"]["code"] == "usage"
    assert cli("project", "new", "Bad Slug").exit_code == 2


def test_project_new_with_taken_repo_creates_nothing(cli, initialized):
    cli("project", "new", "one", "--repo", "https://github.com/me/app")
    assert cli("project", "new", "two", "--repo", "https://github.com/me/app").exit_code == 2
    assert [p["slug"] for p in cli("project", "list", "--json").json()["projects"]] == ["one"]


def test_project_list(cli, initialized):
    cli("project", "new", "app")
    cli("project", "new", "old")
    cli("project", "archive", "old")
    result = cli("project", "list", "--json")
    assert result.exit_code == 0
    projects = result.json()["projects"]
    assert [p["slug"] for p in projects] == ["app"]
    assert projects[0]["counts"] == {"current": 0, "backlog": 0, "ideas": 0}
    assert [p["slug"] for p in cli("project", "list", "--all", "--json").json()["projects"]] == ["app", "old"]
    assert "old" in cli("project", "list", "--all").stdout


def test_project_show(cli, initialized, app_repo, monkeypatch):
    cli("project", "new", "app")
    monkeypatch.chdir(app_repo)
    assert cli("project", "attach", "-p", "app").exit_code == 0
    result = cli("project", "show", "--json")
    assert result.exit_code == 0
    data = result.json()
    assert set(data) == {"project", "repositories", "workspaces", "counts"}
    repo = data["repositories"][0]
    assert set(repo) == {
        "id",
        "project_id",
        "canonical_remote",
        "root_commit",
        "label",
        "created_at",
        "aliases",
        "paths",
    }
    assert repo["paths"] == [str(app_repo.resolve())]
    assert cli("project", "show", "app").exit_code == 0
    assert cli("project", "show", "missing", "--json").exit_code == 3


def test_project_show_unresolved(cli, initialized):
    result = cli("project", "show", "--json")
    assert result.exit_code == 3
    assert result.json()["error"]["code"] == "not_found"


def test_project_edit(cli, initialized):
    cli("project", "new", "app")
    result = cli("project", "edit", "app", "--name", "App", "--description", "Desc", "--json")
    assert result.exit_code == 0
    assert (result.json()["name"], result.json()["description"]) == ("App", "Desc")
    assert cli("project", "edit", "app").exit_code == 2


@pytest.mark.parametrize(("command", "status"), [("archive", "archived"), ("pause", "paused"), ("activate", "active")])
def test_project_status_commands(cli, initialized, command, status):
    cli("project", "new", "app")
    cli("project", "pause", "app")
    result = cli("project", command, "app", "--json")
    assert result.exit_code == 0
    assert result.json()["status"] == status
    assert cli("project", command, "missing").exit_code == 3


def test_project_rename(cli, initialized):
    cli("project", "new", "old")
    result = cli("project", "rename", "old", "new", "--json")
    assert result.exit_code == 0
    assert result.json()["slug"] == "new"
    assert (initialized / "projects" / "new").is_dir()
    assert cli("project", "rename", "new", "Bad Slug").exit_code == 2


def test_project_attach_path_and_url(cli, initialized, app_repo, monkeypatch, tmp_path):
    cli("project", "new", "app")
    result = cli("project", "attach", str(app_repo), "-p", "app", "--label", "main", "--json")
    assert result.exit_code == 0
    data = result.json()
    assert (data["label"], data["canonical_remote"]) == ("main", "github.com/me/app")
    assert data["paths"] == [str(app_repo.resolve())]
    url = cli("project", "attach", "git@github.com:me/docs.git", "-p", "app", "--json")
    assert url.json()["canonical_remote"] == "github.com/me/docs"
    https = cli("project", "attach", "https://gitlab.com/me/tool", "-p", "app", "--json")
    assert https.json()["label"] == "tool"
    monkeypatch.chdir(tmp_path)
    relative = cli("project", "attach", "repos/app", "-p", "app", "--json")
    assert relative.json()["id"] == data["id"]


def test_project_attach_current_directory_uses_resolved_project(cli, initialized, app_repo, monkeypatch):
    cli("project", "new", "app", "--repo", "https://github.com/me/app")
    monkeypatch.chdir(app_repo)
    result = cli("project", "attach", "--json")
    assert result.exit_code == 0
    assert result.json()["paths"] == [str(app_repo.resolve())]


def test_project_attach_errors(cli, initialized, app_repo, monkeypatch, tmp_path):
    cli("project", "new", "one", "--repo", "https://github.com/me/app")
    cli("project", "new", "two")
    other = cli("project", "attach", str(app_repo), "-p", "two", "--json")
    assert other.exit_code == 2
    assert "one" in other.json()["error"]["message"]
    monkeypatch.chdir(tmp_path)
    assert cli("project", "attach", "--json").exit_code == 3
    assert cli("project", "attach", "-p", "two").exit_code == 2


def test_project_detach(cli, initialized):
    cli("project", "new", "app", "--repo", "https://github.com/me/app")
    result = cli("project", "detach", "app", "-p", "app", "--json")
    assert result.exit_code == 0
    assert result.json()["canonical_remote"] == "github.com/me/app"
    assert cli("project", "show", "app", "--json").json()["repositories"] == []
    assert cli("project", "detach", "app", "-p", "app").exit_code == 3


def test_project_alias(cli, initialized, make_git_repo, monkeypatch):
    cli("project", "new", "app", "--repo", "https://github.com/me/app")
    result = cli("project", "alias", "app", "https://github.com/old/app.git", "-p", "app", "--json")
    assert result.exit_code == 0
    assert result.json()["aliases"] == ["github.com/old/app"]
    monkeypatch.chdir(make_git_repo("old", remotes={"origin": "git@github.com:old/app.git"}))
    assert cli("where", "--json").json()["project"] == "app"
    assert cli("project", "alias", "app", "not-a-remote", "-p", "app").exit_code == 2
    bare = cli("project", "alias", "app", "github.com/Older/App", "-p", "app", "--json")
    assert bare.json()["aliases"] == ["github.com/old/app", "github.com/older/app"]


def test_project_delete_active_with_yes(cli, initialized):
    cli("project", "new", "app")
    result = cli("project", "delete", "app", "--yes", "--json")
    assert result.exit_code == 0, result.stderr
    assert cli("project", "show", "app").exit_code != 0


def fake_answers(monkeypatch, *answers):
    questions = []
    replies = iter(answers)

    def answer(question, yes):
        questions.append(question)
        return next(replies)

    monkeypatch.setattr("tasker.cli.commands.projects.confirm", answer)
    monkeypatch.setattr("tasker.cli.commands.projects.interactive", lambda: True)
    return questions


def test_project_delete_offers_archive_first(cli, initialized, monkeypatch):
    cli("project", "new", "app")
    questions = fake_answers(monkeypatch, True)
    result = cli("project", "delete", "app")
    assert result.exit_code == 0, result.stderr
    assert questions == ["Project app is active. Archive it instead of deleting it?"]
    assert "archived" in result.stdout
    assert cli("project", "show", "app", "--json").json()["project"]["status"] == "archived"


def test_project_delete_declined_archive_then_deletes(cli, initialized, monkeypatch):
    cli("project", "new", "app")
    questions = fake_answers(monkeypatch, False, True)
    result = cli("project", "delete", "app")
    assert result.exit_code == 0, result.stderr
    assert len(questions) == 2
    assert cli("project", "show", "app").exit_code != 0


def test_project_delete_archived_asks_once(cli, initialized, monkeypatch):
    cli("project", "new", "app")
    cli("project", "archive", "app")
    questions = fake_answers(monkeypatch, True)
    assert cli("project", "delete", "app").exit_code == 0
    assert questions == ["Delete project app and all of its data?"]


def test_project_delete(cli, initialized):
    cli("project", "new", "app")
    cli("project", "archive", "app")
    result = cli("project", "delete", "app", "--yes", "--json")
    assert result.exit_code == 0, result.stderr
    data = result.json()
    assert data["project"]["slug"] == "app"
    assert data["snapshot"]
    assert cli("project", "show", "app").exit_code != 0
    assert not (initialized / "projects" / "app").exists()


def test_project_delete_text_output(cli, initialized):
    cli("project", "new", "app")
    cli("project", "archive", "app")
    result = cli("project", "delete", "app", "--yes")
    assert result.exit_code == 0, result.stderr
    assert "Deleted project app: 0 task(s), 0 idea(s), 0 plan(s), 0 attachment(s), 0 repository(ies)." in result.stdout
    assert "snapshot" in result.stdout.lower()


def test_project_delete_needs_confirmation(cli, initialized):
    cli("project", "new", "app")
    cli("project", "archive", "app")
    result = cli("project", "delete", "app")
    assert result.exit_code != 0
    assert "--yes" in result.stderr
    assert cli("project", "show", "app").exit_code == 0


def test_project_delete_active_non_interactive_asks_to_confirm_the_delete(cli, initialized):
    cli("project", "new", "app")
    result = cli("project", "delete", "app")
    assert result.exit_code == 2
    assert "Delete project app and all of its data? Confirmation needed." in result.stderr
    assert "Archive it instead" not in result.stderr
    assert cli("project", "show", "app").exit_code == 0


def test_project_delete_json_shows_summary_before_asking(cli, initialized):
    cli("project", "new", "app")
    cli("project", "archive", "app")
    result = cli("project", "delete", "app", "--json")
    assert result.exit_code == 2
    assert "Project app will be deleted with:" in result.stderr
    assert "0 task(s) and 0 idea(s)" in result.stderr
    assert result.json()["error"]
