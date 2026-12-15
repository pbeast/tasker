import json
from pathlib import Path

import pytest

from tasker.core import attachments, files, items
from tasker.core.errors import NotFound, UsageError
from tasker.core.project_delete import delete_project, deletion_summary
from tasker.core.projects import create_project, get_project


@pytest.fixture
def task(ctx):
    project = create_project(ctx, "app")
    return items.create_item(ctx, "task", "Thing", project_id=project.id)


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "outside" / "mockup.png"
    path.parent.mkdir()
    path.write_bytes(b"png-bytes")
    return path


def events(ctx, item_id, action):
    rows = ctx.conn.execute("SELECT data FROM events WHERE item_id = ? AND action = ?", (item_id, action))
    return [json.loads(row["data"]) for row in rows]


def test_item_dir_is_at_the_data_root(ctx, data_root, task):
    assert attachments.item_dir(ctx, task.id) == data_root / "items" / f"T-{task.id}"
    assert files.item_dir(data_root, task.id) == data_root / "items" / f"T-{task.id}"


def test_add_copies_the_file_and_records_an_event(ctx, data_root, task, source):
    entry = attachments.add_attachment(ctx, task.ref, str(source))
    target = data_root / "items" / f"T-{task.id}" / "mockup.png"
    assert target.read_bytes() == b"png-bytes"
    assert source.exists()
    assert entry["name"] == "mockup.png"
    assert entry["path"] == str(target)
    assert entry["size"] == len(b"png-bytes")
    assert entry["item"] == task.ref
    assert events(ctx, task.id, "attachment added") == [{"name": "mockup.png"}]


def test_add_resolves_relative_paths_against_the_working_folder(ctx, task, tmp_path, monkeypatch):
    (tmp_path / "work" / "notes.txt").write_text("hello")
    ctx.cwd = tmp_path / "work"
    entry = attachments.add_attachment(ctx, task.id, "notes.txt")
    assert Path(entry["path"]).read_text() == "hello"


def test_add_with_a_name(ctx, task, source):
    entry = attachments.add_attachment(ctx, task.id, str(source), name="screen.png")
    assert Path(entry["path"]).name == "screen.png"
    assert events(ctx, task.id, "attachment added") == [{"name": "screen.png"}]


def test_add_numbers_a_taken_name(ctx, task, source, tmp_path):
    attachments.add_attachment(ctx, task.id, str(source))
    other = tmp_path / "mockup.png"
    other.write_bytes(b"new")
    first = attachments.add_attachment(ctx, task.id, str(other))
    second = attachments.add_attachment(ctx, task.id, str(other))
    assert (first["name"], second["name"]) == ("mockup-1.png", "mockup-2.png")
    assert Path(first["path"]).read_bytes() == b"new"
    assert (attachments.item_dir(ctx, task.id) / "mockup.png").read_bytes() == b"png-bytes"
    assert events(ctx, task.id, "attachment added")[-1] == {"name": "mockup-2.png"}


def test_add_numbers_a_taken_name_without_extension(ctx, task, tmp_path):
    readme = tmp_path / "README"
    readme.write_text("x")
    attachments.add_attachment(ctx, task.id, str(readme))
    assert attachments.add_attachment(ctx, task.id, str(readme))["name"] == "README-1"


def test_add_numbers_a_taken_explicit_name(ctx, task, source):
    attachments.add_attachment(ctx, task.id, str(source), name="screen.png")
    assert attachments.add_attachment(ctx, task.id, str(source), name="screen.png")["name"] == "screen-1.png"


def test_add_skips_numbers_in_use(ctx, task, source):
    attachments.add_attachment(ctx, task.id, str(source))
    attachments.add_attachment(ctx, task.id, str(source), name="mockup-1.png")
    assert attachments.add_attachment(ctx, task.id, str(source))["name"] == "mockup-2.png"


def test_force_replaces_a_taken_name(ctx, task, source, tmp_path):
    attachments.add_attachment(ctx, task.id, str(source))
    other = tmp_path / "mockup.png"
    other.write_bytes(b"new")
    entry = attachments.add_attachment(ctx, task.id, str(other), force=True)
    assert entry["name"] == "mockup.png"
    assert Path(entry["path"]).read_bytes() == b"new"
    assert events(ctx, task.id, "attachment added")[-1] == {"name": "mockup.png", "replaced": True}


def test_add_works_for_ideas_and_closed_items(ctx, task, source):
    idea = items.create_item(ctx, "idea", "Global", project_id=None)
    items.done(ctx, task.id)
    assert attachments.add_attachment(ctx, idea.id, str(source))["item"] == idea.ref
    assert attachments.add_attachment(ctx, task.id, str(source))["item"] == task.ref


@pytest.mark.parametrize("problem", ["missing", "folder"])
def test_add_needs_a_file(ctx, task, tmp_path, problem):
    path = tmp_path / "thing"
    if problem == "folder":
        path.mkdir()
    with pytest.raises(UsageError):
        attachments.add_attachment(ctx, task.id, str(path))
    assert not attachments.item_dir(ctx, task.id).exists()


@pytest.mark.parametrize("name", ["", ".", "..", "a/b", ".hidden", "plans", "sub\\dir"])
def test_add_rejects_bad_names(ctx, task, source, name):
    with pytest.raises(UsageError):
        attachments.add_attachment(ctx, task.id, str(source), name=name)


def test_add_refuses_the_attachment_itself(ctx, task, source):
    entry = attachments.add_attachment(ctx, task.id, str(source))
    with pytest.raises(UsageError, match="already"):
        attachments.add_attachment(ctx, task.id, entry["path"], force=True)
    assert Path(entry["path"]).read_bytes() == b"png-bytes"


def test_add_unknown_item(ctx, source):
    with pytest.raises(NotFound):
        attachments.add_attachment(ctx, "T-999", str(source))


def test_list_skips_folders_and_hidden_files(ctx, task, source, tmp_path):
    attachments.add_attachment(ctx, task.id, str(source))
    other = tmp_path / "a-notes.txt"
    other.write_text("x")
    attachments.add_attachment(ctx, task.id, str(other))
    folder = attachments.item_dir(ctx, task.id)
    (folder / "plans").mkdir()
    (folder / ".DS_Store").write_text("")
    listed = attachments.list_attachments(ctx, task.id)
    assert [entry["name"] for entry in listed] == ["a-notes.txt", "mockup.png"]
    assert listed[1]["modified"].endswith("Z")


def test_list_of_an_item_without_attachments(ctx, task):
    assert attachments.list_attachments(ctx, task.id) == []


def test_remove_deletes_the_file_and_records_an_event(ctx, task, source):
    entry = attachments.add_attachment(ctx, task.id, str(source))
    removed = attachments.remove_attachment(ctx, task.id, "mockup.png")
    assert removed["name"] == "mockup.png"
    assert not Path(entry["path"]).exists()
    assert events(ctx, task.id, "attachment removed") == [{"name": "mockup.png"}]


def test_remove_missing(ctx, task):
    with pytest.raises(NotFound, match="No attachment"):
        attachments.remove_attachment(ctx, task.id, "nope.png")
    assert events(ctx, task.id, "attachment removed") == []


def test_path(ctx, task, source):
    entry = attachments.add_attachment(ctx, task.id, str(source))
    assert attachments.attachment_path(ctx, task.id, "mockup.png") == Path(entry["path"])
    with pytest.raises(NotFound):
        attachments.attachment_path(ctx, task.id, "other.png")


def test_attachments_stay_when_the_item_moves(ctx, task, source):
    other = create_project(ctx, "other")
    attachments.add_attachment(ctx, task.id, str(source))
    items.move(ctx, task.id, other.id)
    assert [entry["name"] for entry in attachments.list_attachments(ctx, task.id)] == ["mockup.png"]


def test_project_delete_removes_item_folders(ctx, data_root, task, source):
    other = create_project(ctx, "other")
    keep = items.create_item(ctx, "task", "Keep", project_id=other.id)
    attachments.add_attachment(ctx, task.id, str(source))
    attachments.add_attachment(ctx, keep.id, str(source))
    assert deletion_summary(ctx, get_project(ctx, "app"))["attachments"] == 1
    delete_project(ctx, "app")
    assert not files.item_dir(data_root, task.id).exists()
    assert files.item_dir(data_root, keep.id).exists()


def test_move_to_another_item(ctx, task, source):
    other = items.create_item(ctx, "idea", "Elsewhere", project_id=None)
    attachments.add_attachment(ctx, task.id, str(source))
    attachments.add_attachment(ctx, other.id, str(source))
    moved = attachments.move_attachment(ctx, task.ref, "mockup.png", other.ref)
    assert (moved["item"], moved["name"]) == (other.ref, "mockup-1.png")
    assert Path(moved["path"]).read_bytes() == b"png-bytes"
    assert attachments.list_attachments(ctx, task.id) == []
    assert events(ctx, task.id, "attachment moved") == [{"name": "mockup.png", "to": other.ref, "as": "mockup-1.png"}]
    assert events(ctx, other.id, "attachment moved") == [
        {"name": "mockup-1.png", "from": task.ref, "was": "mockup.png"}
    ]


def test_move_errors(ctx, task, source):
    attachments.add_attachment(ctx, task.id, str(source))
    with pytest.raises(UsageError, match="already on"):
        attachments.move_attachment(ctx, task.id, "mockup.png", task.id)
    with pytest.raises(NotFound):
        attachments.move_attachment(ctx, task.id, "mockup.png", "T-999")
    other = items.create_item(ctx, "idea", "Elsewhere", project_id=None)
    with pytest.raises(NotFound):
        attachments.move_attachment(ctx, task.id, "other.png", other.id)
