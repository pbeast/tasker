import pytest


@pytest.fixture
def run(cli, fake_gh, widget, make_project):
    make_project("beta", "Beta")

    def invoke(*args: str, input: str | None = None, code: int = 0):
        result = cli(*args, input=input)
        assert result.exit_code == code, result.stdout + result.stderr
        return result

    return invoke


def test_add_from_issue(run, fake_gh):
    fake_gh.add_issue("acme/widget", 132, "Crash", "Details", labels=["bug"])
    result = run("add", "task", "--from-issue", "acme/widget#132", "--severity", "High", "--current")
    assert "Created T-1: Crash" in result.stdout
    assert "(task, current, project alpha)" in result.stdout
    data = run("show", "T-1", "--json", "--offline").json()
    assert (data["item"]["type"], data["item"]["severity"], data["repository"]) == ("bug", "High", "widget")
    assert data["item"]["body"] == "Issue: https://github.com/acme/widget/issues/132\n\nDetails"
    assert [link["display"] for link in data["links"]] == ["acme/widget#132"]


def test_add_from_issue_json(run, fake_gh):
    fake_gh.add_issue("acme/gizmo", 1, "Gizmo")
    data = run("add", "task", "--from-issue", "acme/gizmo#1", "-p", "beta", "--priority", "Low", "--json").json()
    assert (data["id"], data["title"], data["project"], data["repository"], data["priority"]) == (
        "T-1",
        "Gizmo",
        "beta",
        "gizmo",
        "Low",
    )


def test_add_from_issue_errors(run, fake_gh):
    error = run("add", "task", "--from-issue", "acme/gizmo#1", "--json", code=3).json()["error"]
    assert error["code"] == "not_found"
    assert "-p" in error["hint"]
    assert "-p <project>" in run("add", "task", "--from-issue", "acme/gizmo#1", code=3).stderr
    run("add", "task", "Title", "--from-issue", "acme/widget#1", code=2)
    run("add", "idea", "--from-issue", "acme/widget#1", code=2)
    assert (
        "--body, --repo"
        in run("add", "task", "--from-issue", "acme/widget#1", "--body", "x", "--repo", "widget", code=2).stderr
    )
    assert "Missing the title" in run("add", "task", "-p", "alpha", code=2).stderr
    assert fake_gh.calls == []
    assert run("add", "task", "--from-issue", "acme/widget#404", "--json", code=6).json()["error"]["code"] == "external"


def test_add_from_issue_already_tracked(run, fake_gh):
    fake_gh.add_issue("acme/widget", 7)
    run("add", "task", "--from-issue", "acme/widget#7")
    error = run("add", "task", "--from-issue", "https://github.com/acme/widget/issues/7", "--json", code=2).json()
    assert error["error"]["message"] == "acme/widget#7 is already tracked as T-1."
    assert error["error"]["candidates"] == [{"item": "T-1", "title": "Issue", "status": "backlog"}]


def test_issue_create_dry_run(run, fake_gh):
    run("add", "task", "Fix login", "-p", "alpha", "--body", "Line one\nLine two")
    result = run("issue", "create", "T-1", "--label", "bug", "--label", "ui", "--dry-run")
    assert result.stdout == "Repository: acme/widget\nTitle: Fix login\nLabels: bug, ui\nBody:\n\nLine one\nLine two\n"
    data = run("issue", "create", "T-1", "--repo", "acme/other", "--dry-run", "--json").json()
    assert data == {
        "item": "T-1",
        "repo": "acme/other",
        "title": "Fix login",
        "body": "Line one\nLine two",
        "labels": [],
        "dry_run": True,
    }
    run("add", "task", "Empty", "-p", "alpha")
    assert run("issue", "create", "T-2", "--dry-run").stdout.endswith("Labels: (none)\nBody: (empty)\n")
    assert fake_gh.calls == []


def test_issue_create_needs_confirmation(run, fake_gh):
    run("add", "task", "Fix login", "-p", "alpha")
    result = run("issue", "create", "T-1", code=2)
    assert result.stdout.startswith("Repository: acme/widget\nTitle: Fix login")
    assert "Create this issue in acme/widget? Confirmation needed." in result.stderr
    assert fake_gh.calls == []


def test_issue_create(run, fake_gh):
    run("add", "task", "Fix login", "-p", "alpha")
    result = run("issue", "create", "T-1", "--yes", "--label", "bug")
    assert result.stdout.endswith(
        "Created acme/widget#100 and linked it to T-1: https://github.com/acme/widget/issues/100\n"
    )
    assert fake_gh.calls == [("issue_create", "acme/widget", "Fix login", "", ["bug"])]
    run("add", "task", "Second", "-p", "alpha")
    data = run("issue", "create", "T-2", "--yes", "--json").json()
    assert (data["item_id"], data["kind"], data["display"], data["state"], data["url"]) == (
        "T-2",
        "issue",
        "acme/widget#101",
        "OPEN",
        "https://github.com/acme/widget/issues/101",
    )


def test_issue_create_target_errors(run):
    run("add", "idea", "Global")
    assert "global idea" in run("issue", "create", "T-1", "--dry-run", code=2).stderr
    run("issue", "create", "T-9", "--dry-run", code=3)


@pytest.fixture
def linked(run, fake_gh):
    run("add", "task", "Linked", "-p", "alpha", "--repo", "widget", "--current")
    for number, state in ((1, "OPEN"), (2, "CLOSED")):
        fake_gh.add_issue("acme/widget", number, state=state)
        run("link", "T-1", "issue", f"#{number}")


def test_cancel_needs_confirmation_for_open_issues(run, fake_gh, linked):
    result = run("cancel", "T-1", "--reason", "Dropped", code=2)
    assert "Cancel T-1 and close acme/widget#1 as not planned? Confirmation needed." in result.stderr
    assert fake_gh.issues[("acme/widget", 1)]["state"] == "OPEN"
    assert run("show", "T-1", "--json", "--offline").json()["item"]["status"] == "current"


def test_cancel_closes_issues(run, fake_gh, linked):
    result = run("cancel", "T-1", "--reason", "Dropped", "--yes")
    assert result.stdout == (
        "Cancelled T-1: Linked\n(task, cancelled, project alpha)\nSummary: Dropped\n"
        "Closed as not planned: acme/widget#1\n"
    )
    assert fake_gh.issues[("acme/widget", 1)]["state"] == "CLOSED"
    assert ("issue_close", "acme/widget", 1, "not planned", "Dropped") in fake_gh.calls


def test_cancel_json(run, fake_gh, linked):
    data = run("cancel", "T-1", "--reason", "Dropped", "--yes", "--json").json()
    assert (data["id"], data["status"], data["closed_issues"]) == ("T-1", "cancelled", ["acme/widget#1"])


def test_cancel_keep_issues(run, fake_gh, linked):
    data = run("cancel", "T-1", "--reason", "Dropped", "--keep-issues", "--json").json()
    assert (data["status"], data["closed_issues"]) == ("cancelled", [])
    assert fake_gh.calls == []


def test_cancel_without_open_issues_needs_no_confirmation(run, fake_gh, linked):
    fake_gh.issues[("acme/widget", 1)]["state"] = "CLOSED"
    data = run("cancel", "T-1", "--reason", "Dropped", "--json").json()
    assert (data["status"], data["closed_issues"]) == ("cancelled", [])


def test_cancel_errors(run, fake_gh, linked):
    run("cancel", "T-1", "--reason", " ", code=2)
    run("done", "T-1")
    run("cancel", "T-1", "--reason", "x", "--yes", code=5)
    assert fake_gh.calls == []
    run("reopen", "T-1")
    fake_gh.fail.add("issue_close")
    assert run("cancel", "T-1", "--reason", "x", "--yes", "--json", code=6).json()["error"]["code"] == "external"
    assert run("show", "T-1", "--json", "--offline").json()["item"]["status"] == "backlog"


def test_show_states(run, fake_gh, linked):
    text = run("show", "T-1").stdout
    assert "- issue acme/widget#1 (open)\n- issue acme/widget#2 (closed)" in text
    fake_gh.calls.clear()
    run("show", "T-1", "--offline")
    assert fake_gh.calls == []


def test_show_warning(run, fake_gh, linked):
    fake_gh.fail.add("states")
    result = run("show", "T-1")
    assert "warning: Could not refresh GitHub states: gh states failed" in result.stderr
    assert "- issue acme/widget#1\n" in result.stdout
    assert run("show", "T-1", "--json").json()["warnings"] == ["Could not refresh GitHub states: gh states failed"]


def test_context_hints(run, fake_gh, linked):
    fake_gh.issues[("acme/widget", 1)]["state"] = "CLOSED"
    text = run("context", "-p", "alpha").stdout
    assert "- T-1 Linked [feature, prio Medium] — issue acme/widget#1 (closed), issue acme/widget#2 (closed)" in text
    assert text.endswith("## Hints\n\n- T-1: acme/widget#1, acme/widget#2 closed — mark done?\n")
    data = run("context", "-p", "alpha", "--json").json()
    assert data["hints"] == [{"item": "T-1", "message": "T-1: acme/widget#1, acme/widget#2 closed — mark done?"}]


def test_context_offline(run, fake_gh, linked):
    text = run("context", "-p", "alpha", "--offline").stdout
    assert "— issue acme/widget#1, issue acme/widget#2\n" in text
    assert "## Hints" not in text
    assert fake_gh.calls == []


def test_project_create_repo(run, fake_gh):
    result = run("project", "create-repo", "acme/fresh", "-p", "beta")
    assert result.stdout == (
        "Created https://github.com/acme/fresh (private).\nAttached to beta:\n- fresh (github.com/acme/fresh)\n"
    )
    assert fake_gh.created_repos == [("acme/fresh", True)]


def test_project_create_repo_clone_dir(run, fake_gh, tmp_path):
    target = tmp_path / "work" / "clones" / "open"
    data = run("project", "create-repo", "acme/open", "-p", "alpha", "--public", "--clone-dir", "clones/open", "--json")
    data = data.json()
    assert (data["url"], data["private"], data["clone_path"]) == ("https://github.com/acme/open", False, str(target))
    assert data["repository"]["canonical_remote"] == "github.com/acme/open"
    assert data["repository"]["paths"] == [str(target.resolve())]
    assert fake_gh.calls[-1] == ("repo_clone", "acme/open", target)


def test_project_create_repo_default_clone_dir(run, fake_gh, ctx):
    data = run("project", "create-repo", "acme/Fresh", "-p", "alpha", "--clone", "--json").json()
    assert data["clone_path"] == str((ctx.config.clone_dir / "Fresh").resolve())


def test_project_create_repo_errors(run, fake_gh):
    run("project", "create-repo", "fresh", "-p", "alpha", code=2)
    fake_gh.fail.add("repo_create")
    assert (
        run("project", "create-repo", "acme/x", "-p", "alpha", "--json", code=6).json()["error"]["code"] == "external"
    )


def test_project_new_from_idea_with_new_repository(run, fake_gh, ctx):
    idea = run("add", "idea", "Tasks management system", "--global", "--json").json()["id"]
    data = run(
        "project", "new", "tasker", "--from-idea", idea, "--create-repo", "acme/tasker", "--clone", "--json"
    ).json()
    clone = (ctx.config.clone_dir / "tasker").resolve()
    assert data["project"]["created_from_item"] == idea
    assert data["created_repository"]["url"] == "https://github.com/acme/tasker"
    assert data["created_repository"]["links"]["status"] == "linked"
    assert (clone / "docs" / "plans").is_symlink()
    assert run("show", idea, "--json", "--offline").json()["item"]["status"] == "promoted"


def test_project_new_keeps_project_when_repository_fails(run, fake_gh):
    fake_gh.fail.add("repo_create")
    data = run("project", "new", "gamma", "--create-repo", "acme/gamma", "--json", code=6).json()
    assert data["repository_error"]["code"] == "external"
    assert run("project", "show", "gamma", "--json").json()["project"]["slug"] == "gamma"


@pytest.mark.parametrize(
    "args",
    [
        ("--repo", "https://github.com/acme/x", "--create-repo", "acme/x"),
        ("--clone",),
        ("--create-repo", "not-a-full-name"),
    ],
)
def test_project_new_repository_option_errors(run, fake_gh, args):
    run("project", "new", "delta", *args, code=2)
    assert fake_gh.created_repos == []


def test_add_from_issue_discovered_from(run, fake_gh):
    run("add", "task", "Parent", "-p", "alpha")
    fake_gh.add_issue("acme/widget", 9, "Found while working")
    run("add", "task", "--from-issue", "acme/widget#9", "--from", "T-1")
    assert [item["id"] for item in run("show", "T-1", "--json", "--offline").json()["discovered"]] == ["T-2"]
