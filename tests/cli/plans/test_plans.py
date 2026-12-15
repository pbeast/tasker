from pathlib import Path


def add(run, *args):
    return run("add", *args, "--json").json()["id"]


def test_plan_new_list_path(run, initialized):
    item = add(run, "task", "Work", "-p", "alpha")
    folder = initialized / "items" / "T-1" / "plans"
    data = run("plan", "new", "Tasker design", "--item", item, "--json").json()
    assert data["item"] == "T-1" and data["name"].endswith("-tasker-design.md")
    assert data["path"] == str(folder / data["name"])
    text = run("plan", "new", "Second", "--item", item).stdout
    assert text.startswith(f"Created {folder}") and "Plan of T-1" in text

    listed = run("plan", "list", item, "--json").json()
    assert listed["folder"] == str(folder) and len(listed["plans"]) == 2
    assert run("plan", "list", item).stdout.startswith(f"# Plans of T-1 Work\n\n{folder}\n\n- ")
    assert run("plan", "path", item, data["name"]).stdout == f"{data['path']}\n"
    run("plan", "path", item, "nope.md", code=3)


def test_plan_link_from_the_inbox(run, alpha_plans, monkeypatch):
    item = add(run, "task", "Work", "-p", "alpha")
    (alpha_plans / "design.md").write_text("x")
    inbox = run("plan", "list", "-p", "alpha", "--json").json()
    assert inbox["files"] == [{"name": "design.md", "path": str(alpha_plans / "design.md")}]
    assert "Move each to its item" in run("plan", "list", "-p", "alpha").stdout
    text = run("plan", "link", item, "design.md").stdout
    assert text.startswith("Moved design.md to the plans of T-1: ")
    assert run("plan", "list", "-p", "alpha").stdout.endswith("(empty)\n")
    error = run("plan", "link", item, "design.md", "--json", code=3).json()["error"]
    assert str(alpha_plans) in error["hint"]


def test_plan_move_and_remove(run):
    first = add(run, "task", "One", "-p", "alpha")
    second = add(run, "task", "Two", "-p", "beta")
    name = run("plan", "new", "Design", "--item", first, "--json").json()["name"]
    moved = run("plan", "move", first, name, second, "--json").json()
    assert moved["item"] == "T-2"
    assert run("plan", "list", first, "--json").json()["plans"] == []
    assert run("plan", "remove", second, name).stdout == f"Removed plan {name} from T-2\n"
    run("plan", "remove", second, name, code=3)


def test_global_idea_plans(run):
    idea = add(run, "idea", "Research", "--global")
    run("plan", "new", "Notes", "--item", idea)
    assert len(run("plan", "list", idea, "--json").json()["plans"]) == 1
    run("plan", "link", idea, "x.md", code=2)


def test_show_and_context(run, alpha_plans):
    item = add(run, "task", "Work", "-p", "alpha")
    name = run("plan", "new", "Design", "--item", item, "--json").json()["name"]
    show = run("show", item, "--offline", "--json").json()
    assert [entry["name"] for entry in show["plans"]] == [name]
    assert f"## Plans\n\n- {name} (" in run("show", item, "--offline").stdout
    (alpha_plans / "stray.md").write_text("x")
    assert run("context", "-p", "alpha", "--json").json()["unlinked_plans"] == ["stray.md"]
    assert "## Plans in docs/plans that belong to no item\n\n- stray.md" in run("context", "-p", "alpha").stdout


def test_plans_stay_with_their_item(run, initialized):
    item = add(run, "idea", "Thing", "-p", "alpha")
    name = run("plan", "new", "Design", "--item", item, "--json").json()["name"]
    run("to-task", item, "-p", "alpha")
    run("move", item, "-p", "beta")
    run("to-idea", item, "--global")
    run("project", "new", "gamma", "--from-idea", item)
    assert (initialized / "items" / "T-1" / "plans" / name).is_file()


def test_closing_keeps_plans_and_handles_attachments(run, tmp_path: Path):
    item = add(run, "task", "Work", "-p", "alpha")
    run("plan", "new", "Design", "--item", item)
    (tmp_path / "work" / "shot.png").write_bytes(b"x")
    run("attachment", "add", item, "shot.png")
    text = run("done", item, "--keep-issues").stdout
    assert "Kept attachments: shot.png (pass --delete-attachments to delete them)" in text
    run("reopen", item)
    data = run("cancel", item, "--reason", "no", "--keep-issues", "--delete-attachments", "--json").json()
    assert data["attachments"] == {"deleted": ["shot.png"]}
    assert run("attachment", "list", item, "--json").json()["attachments"] == []
    assert len(run("plan", "list", item, "--json").json()["plans"]) == 1
