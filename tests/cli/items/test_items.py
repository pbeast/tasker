import pytest

from tasker.core import items, memories


def add(run, *args, **kwargs):
    return run("add", *args, "--json", **kwargs).json()


def pending(ctx, project_id):
    return memories.add_memory(
        ctx, project_id, memories.CONVERT_TITLE, body="Convert it.", kind="instruction", priority="Critical"
    )


def test_add_task(run):
    result = run("add", "task", "Fix login", "-p", "alpha", "--type", "bug", "--severity", "high", "--group", "Server")
    assert "Created T-1: Fix login" in result.stdout
    assert "(task, backlog, project alpha)" in result.stdout
    data = run("show", "T-1", "--json").json()["item"]
    assert (data["type"], data["severity"], data["group"]) == ("bug", "High", "Server")


def test_add_json_shape(run):
    data = add(run, "task", "One", "-p", "alpha", "--priority", "High", "--repo", "widget", "--current")
    assert data["id"] == "T-1"
    assert (data["kind"], data["status"], data["project"], data["repository"]) == ("task", "current", "alpha", "widget")
    assert data["priority"] == "High"
    assert {"title", "body", "summary", "group", "created_at", "closed_at"} <= set(data)


def test_add_task_with_env_project(run, monkeypatch):
    monkeypatch.setenv("TASKER_PROJECT", "beta")
    assert add(run, "task", "One")["project"] == "beta"


def test_add_task_without_project(run):
    result = run("add", "task", "One", code=3)
    assert "--project" in result.stderr
    error = run("add", "task", "One", "--json", code=3).json()["error"]
    assert error["code"] == "not_found"
    assert "hint" in error


def test_add_unknown_project(run):
    error = run("add", "task", "One", "-p", "alpah", "--json", code=3).json()["error"]
    assert error["candidates"] == [{"project": "alpha"}]


def test_add_idea_project_resolution(run, monkeypatch):
    assert add(run, "idea", "Free")["project"] is None
    assert add(run, "idea", "Scoped", "-p", "alpha")["project"] == "alpha"
    monkeypatch.setenv("TASKER_PROJECT", "alpha")
    assert add(run, "idea", "Env")["project"] == "alpha"
    assert add(run, "idea", "Forced", "--global")["project"] is None


@pytest.mark.parametrize(
    "args",
    [
        ("task", "X", "--global"),
        ("idea", "X", "--global", "-p", "alpha"),
        ("idea", "X", "--current"),
        ("story", "X", "-p", "alpha"),
        ("task", "X", "-p", "alpha", "--severity", "High"),
        ("task", "X", "-p", "alpha", "--body", "a", "--body-file", "-"),
        ("task", "X", "-p", "alpha", "--body-file", "missing.md"),
        ("idea", "X", "--repo", "widget"),
        ("task", "X", "-p", "alpha", "--from", "abc"),
    ],
)
def test_add_usage_errors(run, args):
    assert run("add", *args, "--json", code=2).json()["error"]["code"] == "usage"


def test_add_unknown_repo(run):
    run("add", "task", "X", "-p", "alpha", "--repo", "gadget", code=3)


def test_add_body_from_stdin(run):
    data = add(run, "task", "Long", "-p", "alpha", "--body-file", "-", input="Line one\nLine `two`\n")
    assert data["body"] == "Line one\nLine `two`\n"


def test_add_body_from_file(run, tmp_path):
    path = tmp_path / "body.md"
    path.write_text("From file", encoding="utf-8")
    assert add(run, "task", "X", "-p", "alpha", "--body-file", str(path))["body"] == "From file"


def test_add_discovered_from(run):
    add(run, "task", "Parent", "-p", "alpha")
    add(run, "idea", "Child", "-p", "alpha", "--from", "T-1")
    show = run("show", "1", "--json").json()
    assert [entry["id"] for entry in show["discovered"]] == ["T-2"]
    run("add", "idea", "Orphan", "--from", "T-9", code=3)


def test_edit(run):
    add(run, "task", "Old", "-p", "alpha", "--group", "G")
    data = run(
        "edit",
        "T-1",
        "--title",
        "New",
        "--type",
        "bug",
        "--severity",
        "Low",
        "--group",
        "",
        "--repo",
        "widget",
        "--json",
    ).json()
    assert (data["title"], data["type"], data["severity"], data["group"], data["repository"]) == (
        "New",
        "bug",
        "Low",
        None,
        "widget",
    )
    data = run("edit", "1", "--no-repo", "--severity", "", "--body-file", "-", "--json", input="Body").json()
    assert (data["repository"], data["severity"], data["body"]) == (None, None, "Body")
    assert "Updated T-1: New" in run("edit", "1", "--priority", "low").stdout


def test_edit_errors(run):
    add(run, "task", "Old", "-p", "alpha")
    run("edit", "T-1", code=2)
    run("edit", "T-1", "--repo", "widget", "--no-repo", code=2)
    run("edit", "T-1", "--repo", "gadget", code=3)
    run("edit", "T-9", "--title", "x", code=3)
    run("edit", "X-1", "--title", "x", code=2)


def test_task_lifecycle(run):
    add(run, "task", "Work", "-p", "alpha")
    assert "Started T-1" in run("start", "T-1").stdout
    assert run("defer", "T-1", "--json").json()["status"] == "backlog"
    run("start", "1")
    done = run("done", "1", "--summary", "Shipped", "--json").json()
    assert (done["status"], done["summary"]) == ("done", "Shipped")
    assert done["closed_at"]
    assert "(task, backlog, project alpha)" in run("reopen", "1").stdout
    cancelled = run("cancel", "1", "--reason", "Obsolete", "--json").json()
    assert (cancelled["status"], cancelled["summary"]) == ("cancelled", "Obsolete")


def test_disallowed_transition_exit_code(run):
    add(run, "task", "Work", "-p", "alpha")
    error = run("defer", "T-1", "--json", code=5).json()["error"]
    assert error["code"] == "transition_not_allowed"
    assert "backlog" in error["message"]
    assert "status backlog" in run("reopen", "T-1", code=5).stderr


def test_cancel_requires_reason(run):
    add(run, "idea", "Thought")
    run("cancel", "T-1", code=2)
    run("cancel", "T-1", "--reason", " ", code=2)
    assert run("cancel", "T-1", "--reason", "No", "--json").json()["status"] == "cancelled"


def test_to_task_uses_explicit_project(run):
    add(run, "idea", "Thought", "-p", "alpha")
    data = run("to-task", "T-1", "-p", "beta", "--current", "--json").json()
    assert (data["kind"], data["status"], data["project"]) == ("task", "current", "beta")


def test_to_task_uses_idea_project(run, monkeypatch):
    monkeypatch.setenv("TASKER_PROJECT", "beta")
    add(run, "idea", "Thought", "-p", "alpha")
    assert run("to-task", "T-1", "--json").json()["project"] == "alpha"


def test_to_task_global_idea_uses_resolved_project(run, monkeypatch):
    add(run, "idea", "Thought")
    run("to-task", "T-1", "--json", code=2)
    monkeypatch.setenv("TASKER_PROJECT", "beta")
    data = run("to-task", "T-1", "--json").json()
    assert (data["status"], data["project"]) == ("backlog", "beta")


def test_to_idea(run):
    add(run, "task", "Work", "-p", "alpha", "--repo", "widget")
    data = run("to-idea", "T-1", "--json").json()
    assert (data["kind"], data["project"], data["repository"]) == ("idea", "alpha", "widget")
    run("to-idea", "T-1", code=5)
    run("to-task", "T-1", "--json")
    data = run("to-idea", "T-1", "--global", "--json").json()
    assert (data["project"], data["repository"]) == (None, None)


def test_project_idea_to_global(run):
    add(run, "idea", "Thought", "-p", "alpha", "--repo", "widget")
    error = run("to-idea", "T-1", "--json", code=5).json()["error"]
    assert "--global" in error["hint"]
    text = run("to-idea", "T-1", "--global").stdout
    assert "T-1 is now a global idea" in text
    assert "(idea, open, global)" in text
    run("to-idea", "T-1", "--global", code=5)


def test_move(run):
    add(run, "task", "Work", "-p", "alpha", "--repo", "widget")
    run("move", "T-1", code=2)
    run("move", "T-1", "-p", "beta", "--repo", "widget", code=3)
    data = run("move", "T-1", "-p", "beta", "--repo", "gadget", "--json").json()
    assert (data["project"], data["repository"]) == ("beta", "gadget")
    run("move", "T-1", "-p", "beta", code=2)
    assert "Moved T-1" in run("move", "T-1", "-p", "alpha").stdout


def test_link_and_unlink(run):
    add(run, "task", "Work", "-p", "alpha", "--repo", "widget")
    link = run("link", "T-1", "branch", "feature/x", "--json").json()
    assert (link["kind"], link["ref"], link["display"], link["item_id"]) == ("branch", "feature/x", "feature/x", "T-1")
    assert "url" not in link
    assert run("link", "1", "branch", "feature/x", "--json", code=2).json()["error"]["message"].startswith("T-1")
    run("link", "1", "url", "https://example.com/spec")
    assert "Unlinked T-1: branch feature/x" in run("unlink", "1", "branch", "feature/x").stdout
    run("unlink", "1", "branch", "feature/x", code=3)
    run("link", "1", "jira", "X-1", code=2)
    links = run("show", "1", "--json").json()["links"]
    assert [entry["display"] for entry in links] == ["https://example.com/spec"]


def test_unlink_issue_works_offline(run, ctx):
    add(run, "task", "Work", "-p", "alpha", "--repo", "widget")
    items.add_link(ctx, 1, "issue", "acme/widget#12")
    assert "Unlinked T-1: issue acme/widget#12" in run("unlink", "1", "issue", "#12").stdout


def test_list_default_and_filters(run, monkeypatch):
    add(run, "task", "Low", "-p", "alpha", "--priority", "Low", "--group", "Server")
    add(run, "task", "Current", "-p", "alpha", "--current")
    add(run, "idea", "Alpha idea", "-p", "alpha")
    add(run, "task", "Beta task", "-p", "beta")
    add(run, "idea", "Global idea")
    run("done", "T-1")

    monkeypatch.setenv("TASKER_PROJECT", "alpha")
    data = run("list", "--json").json()
    assert (data["scope"], data["project"]) == ("project", "alpha")
    assert [entry["id"] for entry in data["items"]] == ["T-2", "T-3"]
    assert [e["id"] for e in run("list", "task", "--json").json()["items"]] == ["T-2"]
    assert [e["id"] for e in run("list", "--status", "done", "--status", "current", "--json").json()["items"]] == [
        "T-2",
        "T-1",
    ]
    assert [e["id"] for e in run("list", "--status", "done", "--group", "server", "--json").json()["items"]] == ["T-1"]
    assert [e["id"] for e in run("list", "-p", "beta", "--json").json()["items"]] == ["T-4"]
    assert [e["id"] for e in run("list", "--global", "--json").json()["items"]] == ["T-5"]
    assert [e["id"] for e in run("list", "--all", "--json").json()["items"]] == ["T-2", "T-4", "T-3", "T-5"]
    text = run("list").stdout
    assert text.startswith("# Items of alpha")
    assert "| T-2 | task | current | Current |" in text
    assert "| beta |" in run("list", "--all").stdout


def test_list_without_project_shows_global_ideas(run):
    add(run, "idea", "Global idea")
    data = run("list", "--json").json()
    assert data["scope"] == "global"
    assert [entry["id"] for entry in data["items"]] == ["T-1"]
    assert "No project resolved" in data["note"]
    assert "No project resolved" in run("list").stdout


def test_list_errors(run):
    run("list", "--global", "--all", code=2)
    run("list", "-p", "alpha", "--global", code=2)
    run("list", "-p", "alpha", "--status", "closed", code=2)
    run("list", "epic", "-p", "alpha", code=2)
    assert "(none)" in run("list", "-p", "alpha").stdout


def test_search(run):
    add(run, "task", "Database migration", "-p", "alpha")
    add(run, "idea", "Database cache", "-p", "beta")
    add(run, "task", "Closed", "-p", "alpha")
    run("done", "T-3", "--summary", "Moved database files")
    data = run("search", "database", "--json").json()
    assert data["query"] == "database"
    assert [entry["id"] for entry in data["results"]] == ["T-2", "T-1", "T-3"]
    assert {"id", "kind", "status", "project", "title", "snippet"} <= set(data["results"][0])
    assert [e["id"] for e in run("search", "database", "-p", "alpha", "--json").json()["results"]] == ["T-1", "T-3"]
    assert [e["id"] for e in run("search", "database", "--kind", "idea", "--json").json()["results"]] == ["T-2"]
    text = run("search", "database").stdout
    assert "| T-2 | idea | open | beta | Database cache |" in text
    assert run("search", 'foo" OR bar*').stdout.strip() == "No matches."
    run("search", "  ", code=2)
    run("search", "database", "-p", "nope", code=3)


def test_show(run, data_root):
    add(run, "task", "Parent", "-p", "alpha", "--type", "bug", "--severity", "High", "--body", "The body")
    add(run, "task", "Child", "-p", "alpha", "--from", "T-1")
    run("link", "T-1", "plan", "parent.md", code=2)
    run("link", "T-1", "branch", "fix/parent")
    run("plan", "new", "Parent", "--item", "T-1")
    run("done", "T-1", "--summary", "All good")
    data = run("show", "T-1", "--json").json()
    assert set(data) == {"item", "project", "repository", "links", "discovered", "events", "plans", "attachments"}
    assert [event["action"] for event in data["events"]] == ["created", "linked", "plan added", "status"]
    text = run("show", "T-1").stdout
    assert text.startswith("# T-1 Parent")
    for fragment in (
        "Severity: High",
        "The body",
        "## Summary",
        "All good",
        "- branch fix/parent",
        "-parent.md (",
        "- T-2 Child",
    ):
        assert fragment in text
    assert len(data["plans"]) == 1 and data["plans"][0]["name"].endswith("-parent.md")
    child = run("show", "T-2").stdout
    assert "- discovered-from T-1 Parent" in child
    run("show", "T-9", code=3)


def test_context_markdown(run, ctx, monkeypatch, data_root):
    context_file = data_root / "projects" / "alpha" / "context.md"
    context_file.parent.mkdir(parents=True, exist_ok=True)
    context_file.write_text("Deployed on prod.\n", encoding="utf-8")
    pending(ctx, 1)
    add(
        run,
        "task",
        "Fix login",
        "-p",
        "alpha",
        "--type",
        "bug",
        "--severity",
        "High",
        "--priority",
        "High",
        "--group",
        "Server",
        "--current",
        "--repo",
        "widget",
    )
    items.add_link(ctx, 1, "issue", "acme/widget#7")
    add(run, "task", "Polish", "-p", "alpha", "--current")
    add(run, "task", "Later", "-p", "alpha", "--group", "Client")
    add(run, "idea", "Maybe", "-p", "alpha")
    monkeypatch.setenv("TASKER_PROJECT", "alpha")
    text = run("context").stdout
    assert text == (
        "# Alpha (alpha)\n\n"
        "## Memory\n\n"
        "### M-1 Ask the user whether to convert context.md into memories (instruction, Critical)\n\n"
        "Convert it.\n\n"
        "(`tasker memory show <id>` for one, `tasker memory search <text>` to search)\n\n"
        "## context.md (not converted yet)\n\n"
        "Deployed on prod.\n\n"
        "## Current\n\n"
        "### Server\n\n"
        "- T-1 Fix login [bug, sev High, prio High] — issue acme/widget#7\n\n"
        "### Other\n\n"
        "- T-2 Polish [feature, prio Medium]\n\n"
        "## Backlog\n\n"
        "| ID | Title | Type | Sev | Prio | Group |\n"
        "|---|---|---|---|---|---|\n"
        "| T-3 | Later | feature |  | Medium | Client |\n\n"
        "## Ideas: 1 open (`tasker list idea`)\n"
    )


def test_context_skips_title_of_context_file(run, ctx, data_root):
    pending(ctx, 1)
    context_file = data_root / "projects" / "alpha" / "context.md"
    context_file.parent.mkdir(parents=True, exist_ok=True)
    context_file.write_text("# Alpha\n\nDeployed on prod.\n\n# Second heading\n", encoding="utf-8")
    text = run("context", "-p", "alpha").stdout
    assert "## context.md (not converted yet)\n\nDeployed on prod.\n\n# Second heading\n\n## Current\n" in text
    assert run("context", "-p", "alpha", "--json").json()["context"].startswith("# Alpha\n")
    context_file.write_text("# Alpha\n", encoding="utf-8")
    assert "## context.md" not in run("context", "-p", "alpha").stdout


def test_context_empty_project(run):
    text = run("context", "-p", "beta").stdout
    assert text == (
        "# Beta (beta)\n\n## Memory\n\n(none yet: see `tasker instructions memory`)\n\n"
        "## Current\n\n(none)\n\n## Backlog\n\n(none)\n"
    )


def test_context_json(run):
    add(run, "task", "Now", "-p", "alpha", "--current")
    add(run, "task", "Next", "-p", "alpha")
    data = run("context", "-p", "alpha", "--json").json()
    assert set(data) == {
        "project",
        "context",
        "memory",
        "current",
        "backlog",
        "ideas_open",
        "unlinked_plans",
        "hints",
        "update",
    }
    assert data["current"][0]["group"] is None
    assert [entry["id"] for entry in data["current"][0]["items"]] == ["T-1"]
    assert [entry["id"] for entry in data["backlog"]] == ["T-2"]


def test_context_without_project(run):
    result = run("context", code=3)
    assert "--project" in result.stderr
    assert run("context", "--json", code=3).json()["error"]["code"] == "not_found"
