from tasker.core import memories


def add(run, *args, **kwargs):
    return run("memory", "add", *args, "--json", **kwargs).json()


def test_add_show_edit_delete_round_trip(run):
    result = run("memory", "add", "Deploys need the VPN", "-p", "alpha", "--kind", "procedure", "--body", "Connect.")
    assert "Saved M-1: Deploys need the VPN" in result.stdout
    shown = run("memory", "show", "M-1").stdout
    assert "# M-1 Deploys need the VPN" in shown
    assert "procedure" in shown and "alpha" in shown and "Connect." in shown
    edited = run("memory", "edit", "M-1", "--title", "Staging needs the VPN", "--priority", "high").stdout
    assert "Updated M-1: Staging needs the VPN" in edited
    data = run("memory", "show", "1", "--json").json()["memories"][0]
    assert (data["title"], data["priority"], data["kind"]) == ("Staging needs the VPN", "High", "procedure")
    assert "Deleted M-1: Staging needs the VPN" in run("memory", "delete", "M-1", "--yes").stdout
    assert run("memory", "list", "-p", "alpha", "--json").json()["memories"] == []


def test_add_json_shape(run):
    data = add(run, "One", "-p", "alpha", "--from", "T-1", code=3)
    assert data["error"]["code"] == "not_found"
    run("add", "task", "Source", "-p", "alpha")
    data = add(run, "One", "-p", "alpha", "--from", "T-1")
    assert data["id"] == "M-1"
    assert (data["project"], data["item"], data["kind"], data["priority"]) == ("alpha", "T-1", "fact", None)


def test_add_reads_body_file_from_stdin(run):
    data = add(run, "Piped", "-p", "alpha", "--body-file", "-", input="From stdin\n")
    assert data["body"] == "From stdin\n"


def test_add_uses_current_project(run, monkeypatch):
    monkeypatch.setenv("TASKER_PROJECT", "beta")
    assert add(run, "Here")["project"] == "beta"


def test_edit_priority_none_clears(run):
    add(run, "One", "-p", "alpha", "--priority", "Critical")
    data = run("memory", "edit", "M-1", "--priority", "none", "--json").json()
    assert data["priority"] is None


def test_invalid_memory_id_is_a_usage_error(run):
    result = run("memory", "show", "X-1", code=2)
    assert "Use M-12 or 12." in result.stderr


def test_delete_without_yes_is_refused_non_interactively(run):
    add(run, "One", "-p", "alpha")
    result = run("memory", "delete", "M-1", code=2)
    assert "--yes" in result.stderr
    assert len(run("memory", "list", "-p", "alpha", "--json").json()["memories"]) == 1


def test_list_table_and_full(run):
    add(run, "Rule one", "-p", "alpha", "--kind", "instruction", "--body", "Always rebase.")
    add(run, "A fact", "-p", "alpha", "--priority", "Low")
    table = run("memory", "list", "-p", "alpha").stdout
    assert "| ID | Kind | Prio | Title | Updated |" in table
    assert table.index("Rule one") < table.index("A fact")
    assert "Always rebase." not in table
    assert "Always rebase." in run("memory", "list", "-p", "alpha", "--full").stdout


def test_list_empty(run):
    assert "(none)" in run("memory", "list", "-p", "alpha").stdout


def test_search_json_has_snippets(run):
    add(run, "Deploys", "-p", "alpha", "--body", "Staging needs the VPN")
    data = run("memory", "search", "vpn", "-p", "alpha", "--json").json()
    assert data["memories"][0]["id"] == "M-1"
    assert "**VPN**" in data["memories"][0]["snippet"]


def test_memory_search_all_projects(run):
    add(run, "Shared", "-p", "alpha")
    add(run, "Shared", "-p", "beta")
    assert len(run("memory", "search", "shared", "-p", "alpha", "--json").json()["memories"]) == 1
    data = run("memory", "search", "shared", "--all", "--json").json()["memories"]
    assert {entry["project"] for entry in data} == {"alpha", "beta"}
    assert "No matches." in run("memory", "search", "nothing", "--all").stdout


def test_tasker_search_includes_memories(run):
    add(run, "Deploys need the VPN", "-p", "alpha")
    data = run("search", "vpn", "--json").json()
    assert data["results"] == []
    assert data["memories"][0]["id"] == "M-1"
    text = run("search", "vpn").stdout
    assert "## Memories" in text and "M-1" in text


def write_context(data_root, slug, text):
    path = data_root / "projects" / slug / "context.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_context_loads_critical_and_high_in_full(run):
    add(run, "A high fact", "-p", "alpha", "--priority", "High", "--body", "High body.")
    add(run, "A critical fact", "-p", "alpha", "--priority", "Critical", "--body", "Critical body.")
    add(run, "A critical rule", "-p", "alpha", "--priority", "Critical", "--kind", "instruction")
    add(run, "A low fact", "-p", "alpha", "--priority", "Low", "--body", "Low body.")
    text = run("context", "-p", "alpha").stdout
    assert text.startswith("# Alpha (alpha)\n\n## Memory\n\n### M-3 A critical rule (instruction, Critical)\n")
    assert text.index("M-3 A critical rule") < text.index("M-2 A critical fact") < text.index("M-1 A high fact")
    assert "Critical body." in text and "High body." in text
    assert "Low body." not in text
    assert "### Index\n\n- M-4 fact: A low fact\n" in text
    data = run("context", "-p", "alpha", "--json").json()["memory"]
    assert [entry["id"] for entry in data["always"]] == ["M-3", "M-2", "M-1"]
    assert [entry["id"] for entry in data["index"]] == ["M-4"]
    assert (data["total"], data["optimize"]) == (4, False)


def test_context_index_capped_at_60(run, ctx, clock):
    for number in range(61):
        clock.advance(minutes=1)
        memories.add_memory(ctx, 1, f"Fact {number}")
    text = run("context", "-p", "alpha").stdout
    assert "Fact 60" in text and "Fact 1\n" in text
    assert "- M-1 fact: Fact 0\n" not in text
    assert "(60 of 61 memories;" in text


def test_context_suggests_optimization_above_50(run, ctx):
    for number in range(50):
        memories.add_memory(ctx, 1, f"Fact {number}")
    assert "Suggest optimizing" not in run("context", "-p", "alpha").stdout
    memories.add_memory(ctx, 1, "One more")
    text = run("context", "-p", "alpha").stdout
    assert "Suggest optimizing this project's memory to the user: it has 51 memories" in text
    assert run("context", "-p", "alpha", "--json").json()["memory"]["optimize"] is True


def test_context_json_before_conversion(run, data_root):
    path = write_context(data_root, "alpha", "# Alpha\n\nDeployed on prod.\n")
    add(run, memories.CONVERT_TITLE, "-p", "alpha", "--kind", "instruction")
    data = run("context", "-p", "alpha", "--json").json()
    assert data["context"] == "# Alpha\n\nDeployed on prod.\n"
    assert data["context_path"] == str(path)
    assert [entry["id"] for entry in data["memories"]] == ["M-1"]
    text = run("context", "-p", "alpha").stdout
    assert "## context.md (not converted yet)\n\nDeployed on prod.\n" in text


def test_context_json_after_conversion(run):
    add(run, "A fact", "-p", "alpha", "--body", "Body")
    data = run("context", "-p", "alpha", "--json").json()
    assert [entry["id"] for entry in data["context"]] == ["M-1"]
    assert data["context"][0]["body"] == "Body"
    assert "context_path" not in data and "memories" not in data


def test_title_only_context_md_counts_as_converted(run, data_root):
    write_context(data_root, "alpha", "# Alpha\n\n")
    add(run, memories.CONVERT_TITLE, "-p", "alpha", "--kind", "instruction")
    data = run("context", "-p", "alpha", "--json").json()
    assert [entry["id"] for entry in data["context"]] == ["M-1"]
    assert "## context.md" not in run("context", "-p", "alpha").stdout


def test_declined_conversion_switches_json(run, data_root):
    write_context(data_root, "alpha", "Kept\n")
    data = run("context", "-p", "alpha", "--json").json()
    assert data["context"] == [] and "context_path" not in data
    assert "Kept" not in run("context", "-p", "alpha").stdout


def test_context_without_memories(run):
    text = run("context", "-p", "alpha").stdout
    assert "## Memory\n\n(none yet: see `tasker instructions memory`)\n" in text


def test_context_path_without_file_is_not_found(run, data_root):
    result = run("context", "-p", "alpha", "--path", code=3)
    assert "its context is in tasker memory" in result.stderr
    assert not (data_root / "projects" / "alpha" / "context.md").exists()
    path = write_context(data_root, "alpha", "Old\n")
    assert run("context", "-p", "alpha", "--path").stdout.strip() == str(path)


def test_unconverted_command(run, data_root):
    assert "Every project's context.md is converted." in run("memory", "unconverted").stdout
    path = write_context(data_root, "beta", "Old\n")
    add(run, memories.CONVERT_TITLE, "-p", "beta", "--kind", "instruction")
    text = run("memory", "unconverted").stdout
    assert "| beta |" in text and str(path) in text
    assert run("memory", "unconverted", "--json").json()["projects"] == [
        {"project": "beta", "path": str(path), "memory": "M-1"}
    ]


def test_edit_without_changes_is_refused(run):
    add(run, "Keep me", "-p", "alpha")
    result = run("memory", "edit", "M-1", code=2)
    assert "Nothing to change" in result.stderr
    assert "Updated" not in result.stdout


def test_task_id_points_to_tasker_show(run):
    for args in (("show", "T-12"), ("edit", "T-12", "--title", "x"), ("delete", "T-12", "--yes")):
        result = run("memory", *args, code=2)
        assert "T-12 is a task ID" in result.stderr
        assert "tasker show T-12" in result.stderr
