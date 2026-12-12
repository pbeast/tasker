def add(run, *args):
    return run("add", *args, "--json").json()["id"]


def test_plan_new_link_unlink(run, alpha_plans):
    item = add(run, "task", "Work", "-p", "alpha")
    data = run("plan", "new", "Tasker design", "--item", item, "--json").json()
    assert data["item"] == "T-1"
    assert data["name"].endswith("-tasker-design.md")
    assert data["path"] == str(alpha_plans / data["name"])
    text = run("plan", "new", "Second", "--item", item).stdout
    assert text.startswith("Created ") and "Linked to T-1" in text

    (alpha_plans / "other.md").write_text("x")
    linked = run("plan", "link", item, str(alpha_plans / "other.md"), "--json").json()
    assert (linked["kind"], linked["ref"], linked["state"]) == ("plan", "other.md", "active")
    assert linked["path"] == str(alpha_plans / "other.md")
    error = run("plan", "link", item, "nope.md", "--json", code=3).json()["error"]
    assert str(alpha_plans) in error["hint"]
    assert run("plan", "link", item, "other.md", code=2)
    assert "Unlinked T-1: plan other.md" in run("plan", "unlink", item, "other.md").stdout
    run("plan", "unlink", item, "other.md", code=3)


def test_plan_list_done_and_path(run, alpha_plans, monkeypatch):
    item = add(run, "task", "Work", "-p", "alpha")
    (alpha_plans / "a.md").write_text("x")
    (alpha_plans / "free.md").write_text("x")
    run("plan", "link", item, "a.md")
    (alpha_plans / "gone.md").write_text("x")
    run("link", item, "plan", "gone.md")
    (alpha_plans / "gone.md").unlink()

    data = run("plan", "list", "-p", "alpha", "--json").json()
    assert set(data) == {"project", "idea", "home", "active", "executed", "dangling"}
    assert [(e["name"], e["items"], e["unlinked"]) for e in data["active"]] == [
        ("a.md", ["T-1"], False),
        ("free.md", [], True),
    ]
    assert data["dangling"] == [{"item": "T-1", "name": "gone.md"}]
    text = run("plan", "list", "-p", "alpha").stdout
    assert "- a.md (T-1)" in text and "- free.md (unlinked)" in text and "gone.md (linked by T-1)" in text

    done = run("plan", "done", "a.md", "--item", item, "--json").json()
    assert done == {"name": "a.md", "path": str(alpha_plans / "executed" / "a.md")}
    run("plan", "done", "a.md", "-p", "alpha", code=3)
    monkeypatch.setenv("TASKER_PROJECT", "alpha")
    assert run("plan", "path", "a.md").stdout.strip() == str(alpha_plans / "executed" / "a.md")
    assert run("plan", "path", "free.md", "--json").json()["state"] == "active"
    run("plan", "path", "zzz.md", code=3)
    run("plan", "done", "free.md")
    assert run("plan", "list", "--json").json()["active"] == []


def test_plan_list_of_global_idea(run, initialized):
    idea = add(run, "idea", "Free", "--global")
    run("plan", "new", "Research", "--item", idea)
    data = run("plan", "list", "--idea", idea, "--json").json()
    assert (data["project"], data["idea"]) == (None, "T-1")
    assert data["home"] == str(initialized / "ideas" / "T-1" / "plans")
    assert data["active"][0]["items"] == ["T-1"]


def test_plan_list_without_project(run):
    assert run("plan", "list", "--json", code=3).json()["error"]["code"] == "not_found"


def test_show_includes_plan_state(run, alpha_plans):
    item = add(run, "task", "Work", "-p", "alpha")
    (alpha_plans / "a.md").write_text("x")
    run("plan", "link", item, "a.md")
    run("plan", "done", "a.md", "-p", "alpha")
    data = run("show", item, "--json").json()
    assert data["plans"][0]["state"] == "executed"
    assert data["plans"][0]["path"] == str(alpha_plans / "executed" / "a.md")
    assert "- plan a.md (executed)\n" in run("show", item).stdout


def test_show_prints_missing_plan_state_once(run, alpha_plans):
    item = add(run, "task", "Work", "-p", "alpha")
    (alpha_plans / "gone.md").write_text("x")
    run("plan", "link", item, "gone.md")
    (alpha_plans / "gone.md").unlink()
    assert "- plan gone.md (missing)\n" in run("show", item).stdout


def test_move_with_shared_plans(run, alpha_plans, beta_plans):
    first = add(run, "task", "First", "-p", "alpha")
    second = add(run, "task", "Second", "-p", "alpha")
    (alpha_plans / "shared.md").write_text("x")
    run("plan", "link", first, "shared.md")
    run("plan", "link", second, "shared.md")

    error = run("move", first, "-p", "beta", "--json", code=4).json()["error"]
    assert error["code"] == "ambiguous"
    assert {"plan": "shared.md", "also_linked_by": "T-2"} in error["candidates"]
    assert "--plans" in error["hint"]
    stderr = run("move", first, "-p", "beta", code=4).stderr
    assert "shared.md" in stderr and "--plans" in stderr
    run("move", first, "-p", "beta", "--plans", "bogus", code=2)

    data = run("move", first, "-p", "beta", "--plans", "move", "--json").json()
    assert data["project"] == "beta"
    assert data["plans"]["moved"] == ["shared.md"]
    assert data["plans"]["unlinked"] == [{"item": "T-2", "name": "shared.md"}]
    assert (beta_plans / "shared.md").is_file()


def test_to_idea_and_to_task_move_plans(run, alpha_plans, initialized):
    item = add(run, "task", "Work", "-p", "alpha")
    (alpha_plans / "a.md").write_text("x")
    run("plan", "link", item, "a.md")
    text = run("to-idea", item, "--global").stdout
    assert f"Moved plans to {initialized / 'ideas' / 'T-1' / 'plans'}: a.md" in text
    data = run("to-task", item, "-p", "alpha", "--plans", "copy", "--json").json()
    assert data["plans"]["moved"] == ["a.md"]
    assert (alpha_plans / "a.md").is_file()
    assert not (initialized / "ideas" / "T-1").exists()


def test_project_new_from_idea(run, initialized):
    idea = add(run, "idea", "Big thing", "--global", "--body", "Why")
    run("plan", "new", "Research", "--item", idea)
    data = run("project", "new", "big", "--from-idea", idea, "--json").json()
    assert data["project"]["created_from_item"] == "T-1"
    assert (data["project"]["name"], data["project"]["description"]) == ("Big thing", "Why")
    assert len(data["plans"]["moved"]) == 1
    assert (initialized / "projects" / "big" / "plans" / data["plans"]["moved"][0]).is_file()
    assert run("show", idea, "--json").json()["item"]["status"] == "promoted"
    assert run("plan", "list", "-p", "big", "--json").json()["active"][0]["items"] == ["T-1"]
    run("project", "new", "again", "--from-idea", idea, code=5)
    run("project", "new", "plain", "--plans", "move", code=2)


def test_project_new_from_idea_with_name_and_repo(run):
    idea = add(run, "idea", "Thing", "-p", "alpha")
    data = run(
        "project",
        "new",
        "thing",
        "--from-idea",
        idea,
        "--name",
        "Thing!",
        "--repo",
        "git@github.com:me/thing",
        "--json",
    ).json()
    assert data["project"]["name"] == "Thing!"
    assert data["repositories"][0]["canonical_remote"] == "github.com/me/thing"
    text = run("project", "new", "other", "--from-idea", add(run, "idea", "Other", "--global")).stdout
    assert "Promoted T-2 to this project." in text


def test_project_new_from_idea_with_bad_repo_changes_nothing(run):
    idea = add(run, "idea", "Thing", "--global")
    run("project", "new", "thing", "--from-idea", idea, "--repo", "not a url", code=2)
    assert run("show", idea, "--json").json()["item"]["status"] == "open"
    run("project", "show", "thing", code=3)


def test_context_path(run, initialized):
    data = run("context", "-p", "alpha", "--path", "--json").json()
    path = initialized / "projects" / "alpha" / "context.md"
    assert data == {"project": "alpha", "path": str(path)}
    assert path.read_text(encoding="utf-8") == "# Alpha\n\n"
    assert run("context", "-p", "alpha", "--path").stdout.strip() == str(path)
    run("context", "--path", code=3)


def test_context_lists_active_plans(run, alpha_plans):
    (alpha_plans / "a.md").write_text("x")
    assert run("context", "-p", "alpha", "--json").json()["plans"] == ["a.md"]
    assert "## Active plans\n\n- a.md" in run("context", "-p", "alpha").stdout


def new_plan(run, item):
    return run("plan", "new", "Design", "--item", item, "--json").json()["name"]


def test_done_reports_executed_plans(run, alpha_plans):
    item = add(run, "task", "Work", "-p", "alpha")
    name = new_plan(run, item)
    text = run("done", item).stdout
    assert f"Plans moved to executed/: {name}" in text
    assert (alpha_plans / "executed" / name).is_file()
    other = add(run, "task", "Other", "-p", "alpha")
    other_name = run("plan", "new", "Other design", "--item", other, "--json").json()["name"]
    data = run("done", other, "--json").json()
    assert data["plans"]["executed"] == [other_name]


def test_cancel_reports_kept_plan(run, alpha_plans):
    first = add(run, "task", "First", "-p", "alpha")
    second = add(run, "task", "Second", "-p", "alpha")
    name = new_plan(run, first)
    run("plan", "link", second, name)
    text = run("cancel", first, "--reason", "dropped").stdout
    assert f"Kept active: {name} (also linked to {second})" in text
    assert (alpha_plans / name).is_file()


def test_reopen_says_plans_stay_executed(run, alpha_plans):
    item = add(run, "task", "Work", "-p", "alpha")
    name = new_plan(run, item)
    run("done", item)
    text = run("reopen", item).stdout
    assert f"Plans stay in executed/: {name}" in text


def test_done_prints_plan_warnings_after_the_item(run, alpha_plans, monkeypatch):
    item = add(run, "task", "Work", "-p", "alpha")
    name = new_plan(run, item)
    (alpha_plans / "executed").mkdir(exist_ok=True)
    (alpha_plans / "executed" / name).write_text("older\n")
    calls = []
    monkeypatch.setattr("tasker.cli.commands.items.emit", lambda data, text, as_json: calls.append("emit"))
    monkeypatch.setattr("tasker.cli.commands.plans.warn", lambda message: calls.append("warn"))
    run("done", item)
    assert calls == ["emit", "warn"]


def test_reopen_json_lists_executed_plans(run, alpha_plans):
    item = add(run, "task", "Work", "-p", "alpha")
    name = new_plan(run, item)
    run("done", item)
    assert run("reopen", item, "--json").json()["executed_plans"] == [name]
