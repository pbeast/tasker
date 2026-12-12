import json

import pytest

from tasker.core.errors import NotFound, UsageError
from tasker.core.projects import attach_repository, create_project
from tasker.core.resolve import resolve_project
from tasker.core.workspaces import import_workspace, parse_workspace, strip_jsonc


def write_workspace(path, folders, extra=""):
    entries = ",\n".join(json.dumps(folder) for folder in folders)
    path.write_text(f'{{\n  "folders": [\n{entries},\n  ],\n{extra}}}\n')
    return path


def workspace_rows(ctx):
    return [tuple(row) for row in ctx.conn.execute("SELECT path, project_id FROM workspaces")]


def test_strip_jsonc_keeps_strings():
    text = '{"a": "http://x/*y*/", /* block */ "b": "say \\"//hi\\"", // line\n "c": [1, 2,],}'
    assert json.loads(strip_jsonc(text)) == {"a": "http://x/*y*/", "b": 'say "//hi"', "c": [1, 2]}


def test_strip_jsonc_trailing_comma_before_comment():
    assert json.loads(strip_jsonc('{"a": [1, // one\n],\n}')) == {"a": [1]}


def test_parse_workspace(tmp_path):
    folder = tmp_path / "ws"
    folder.mkdir()
    file = folder / "team.code-workspace"
    file.write_text(
        """{
  // Folders of the team
  "folders": [
    {"path": "../app", "name": "App // main"},
    /* the docs */
    {"path": "docs"},
    {"path": "%s"},
    {"name": "no path"},
    {"uri": "vscode-remote://ssh/x"},
  ],
  "settings": {"files.exclude": {"**/*.pyc": true,},},
}
"""
        % (tmp_path / "abs")
    )
    assert parse_workspace(file) == [
        (tmp_path / "app").resolve(),
        (folder / "docs").resolve(),
        (tmp_path / "abs").resolve(),
    ]


def test_parse_workspace_errors(tmp_path):
    with pytest.raises(NotFound):
        parse_workspace(tmp_path / "missing.code-workspace")
    bad = tmp_path / "bad.code-workspace"
    bad.write_text("{folders: }")
    with pytest.raises(UsageError):
        parse_workspace(bad)
    empty = tmp_path / "empty.code-workspace"
    empty.write_text("{}")
    assert parse_workspace(empty) == []


@pytest.fixture
def mixed(ctx, make_git_repo, tmp_path):
    app = make_git_repo("app", remotes={"origin": "git@github.com:me/app.git"}).resolve()
    tool = make_git_repo("tool", remotes={"origin": "git@github.com:me/tool.git"}).resolve()
    notes = tmp_path / "repos" / "notes"
    notes.mkdir()
    other = create_project(ctx, "other")
    attach_repository(ctx, other, url="https://github.com/me/tool")
    file = write_workspace(
        tmp_path / "repos" / "team.code-workspace",
        [{"path": "notes"}, {"path": "app"}, {"path": "tool"}, {"path": "gone"}],
    )
    return {"app": app, "tool": tool, "notes": notes, "file": file, "other": other}


def test_import_mixed_folders(ctx, mixed, data_root):
    project = create_project(ctx, "app")
    result = import_workspace(ctx, mixed["file"], "app")
    assert result["workspace"] == str(mixed["file"].resolve())
    assert result["project"] == "app"
    folders = {folder["path"]: folder for folder in result["folders"]}
    assert folders[str(mixed["notes"])]["status"] == "skipped"
    assert folders[str(mixed["notes"])]["reason"] == "Not a git repository."
    assert folders[str(mixed["tool"])]["status"] == "skipped"
    assert folders[str(mixed["tool"])]["project"] == "other"
    assert "'other'" in folders[str(mixed["tool"])]["reason"]
    assert folders[str(mixed["app"].parent / "gone")]["status"] == "skipped"
    attached = folders[str(mixed["app"])]
    assert (attached["status"], attached["repository"]) == ("attached", "app")
    assert attached["links"]["status"] == "linked"
    assert (mixed["app"] / "docs" / "plans").resolve() == data_root.resolve() / "projects" / "app" / "plans"
    assert not (mixed["tool"] / "docs").exists()
    assert workspace_rows(ctx) == [(str(mixed["file"].resolve()), project.id)]
    resolution = resolve_project(ctx, workspace=mixed["file"])
    assert (resolution.project.slug, resolution.rule) == ("app", "workspace")


def test_import_is_idempotent(ctx, mixed):
    create_project(ctx, "app")
    first = import_workspace(ctx, mixed["file"], "app")
    second = import_workspace(ctx, mixed["file"], "app")
    assert [folder["status"] for folder in second["folders"]] == [folder["status"] for folder in first["folders"]]
    links = next(folder["links"] for folder in second["folders"] if folder["status"] == "attached")
    assert {link["action"] for link in links["links"]} == {"unchanged"}
    assert len(workspace_rows(ctx)) == 1
    assert len(ctx.conn.execute("SELECT * FROM repositories").fetchall()) == 2


def test_import_without_links(ctx, mixed):
    create_project(ctx, "app")
    result = import_workspace(ctx, mixed["file"], "app", link=False)
    attached = next(folder for folder in result["folders"] if folder["status"] == "attached")
    assert "links" not in attached
    assert not (mixed["app"] / "docs").exists()
    assert ctx.conn.execute("SELECT no_link FROM repo_paths WHERE path = ?", (str(mixed["app"]),)).fetchone()[0] == 1


def test_import_resolves_project_from_first_repository(ctx, mixed):
    project = create_project(ctx, "app")
    attach_repository(ctx, project, url="git@github.com:me/app.git")
    ctx.cwd = mixed["file"].parent
    result = import_workspace(ctx, "team.code-workspace")
    assert result["project"] == "app"
    assert workspace_rows(ctx) == [(str(mixed["file"].resolve()), project.id)]


def test_import_without_resolvable_project(ctx, mixed, tmp_path):
    create_project(ctx, "app")
    with pytest.raises(UsageError) as error:
        import_workspace(ctx, mixed["file"])
    assert "-p" in error.value.hint
    only_notes = write_workspace(tmp_path / "notes.code-workspace", [{"path": "repos/notes"}])
    with pytest.raises(UsageError):
        import_workspace(ctx, only_notes)
    assert workspace_rows(ctx) == []


def test_workspace_bound_to_other_project(ctx, mixed):
    create_project(ctx, "app")
    import_workspace(ctx, mixed["file"], "other")
    with pytest.raises(UsageError) as error:
        import_workspace(ctx, mixed["file"], "app")
    assert "'other'" in error.value.message
