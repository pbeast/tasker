from pathlib import Path

import pytest


@pytest.fixture
def run(cli, initialized):
    assert cli("project", "new", "alpha").exit_code == 0

    def invoke(*args: str, code: int = 0):
        result = cli(*args)
        assert result.exit_code == code, result.stdout + result.stderr
        return result

    return invoke


@pytest.fixture
def item(run) -> str:
    return run("add", "task", "Work", "-p", "alpha", "--json").json()["id"]


@pytest.fixture
def mockup(tmp_path: Path) -> Path:
    path = tmp_path / "work" / "mockup.png"
    path.write_bytes(b"0123456789")
    return path


def test_add_list_path_remove(run, item, mockup, initialized):
    folder = initialized / "items" / "T-1"
    text = run("attachment", "add", item, "mockup.png").stdout
    assert text == f"Attached mockup.png to T-1: {folder / 'mockup.png'}\n"
    data = run("attachment", "add", item, str(mockup), "--name", "copy.png", "--json").json()
    assert (data["item"], data["name"], data["size"]) == ("T-1", "copy.png", 10)

    listed = run("attachment", "list", item, "--json").json()
    assert listed["item"] == "T-1"
    assert listed["folder"] == str(folder)
    assert [entry["name"] for entry in listed["attachments"]] == ["copy.png", "mockup.png"]
    text = run("attachment", "list", item).stdout
    assert text.startswith(f"# Attachments of T-1 Work\n\n{folder}\n\n")
    assert f"- copy.png (10 B) {folder / 'copy.png'}" in text

    assert run("attachment", "path", item, "copy.png").stdout == f"{folder / 'copy.png'}\n"
    assert run("attachment", "remove", item, "copy.png").stdout == "Removed copy.png from T-1\n"
    assert not (folder / "copy.png").exists()
    run("attachment", "path", item, "copy.png", code=3)


def test_list_empty(run, item):
    assert run("attachment", "list", item).stdout.endswith("(none)\n")


def test_taken_name_and_force(run, item, mockup):
    run("attachment", "add", item, "mockup.png")
    assert run("attachment", "add", item, "mockup.png", "--json").json()["name"] == "mockup-1.png"
    assert run("attachment", "add", item, "mockup.png", "--force", "--json").json()["name"] == "mockup.png"


def test_errors(run, item):
    run("attachment", "add", item, "missing.png", code=2)
    run("attachment", "add", "T-99", "missing.png", code=3)
    run("attachment", "remove", item, "missing.png", code=3)


def test_show_lists_attachments(run, item, mockup):
    run("attachment", "add", item, "mockup.png")
    data = run("show", item, "--offline", "--json").json()
    assert [entry["name"] for entry in data["attachments"]] == ["mockup.png"]
    text = run("show", item, "--offline").stdout
    assert "## Attachments\n\n- mockup.png (10 B)" in text
    assert "attachment added (name=mockup.png)" in text
