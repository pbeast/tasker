import json
import shutil


def test_attach_creates_links(cli, initialized, app_repo, central):
    cli("project", "new", "app")
    result = cli("project", "attach", str(app_repo), "-p", "app", "--json")
    assert result.exit_code == 0, result.stderr
    links = result.json()["links"]
    assert links["status"] == "linked"
    assert {link["action"] for link in links["links"]} == {"created"}
    assert (app_repo / "docs" / "plans").resolve() == central / "plans"
    assert (app_repo / ".tasker").resolve() == central
    text = cli("project", "attach", str(app_repo), "-p", "app")
    assert "docs/plans → " in text.stdout
    assert ": unchanged" in text.stdout


def test_attach_current_directory_creates_links(cli, initialized, app_repo, monkeypatch):
    cli("project", "new", "app")
    monkeypatch.chdir(app_repo)
    assert cli("project", "attach", "-p", "app", "--json").json()["links"]["path"] == str(app_repo)
    assert (app_repo / ".tasker").is_symlink()


def test_attach_no_link(cli, initialized, app_repo):
    cli("project", "new", "app")
    result = cli("project", "attach", str(app_repo), "-p", "app", "--no-link", "--json")
    assert result.exit_code == 0
    assert "links" not in result.json()
    assert not (app_repo / "docs").exists()
    url = cli("project", "attach", "https://github.com/me/other", "-p", "app", "--json")
    assert "links" not in url.json()


def test_attach_link_failure_keeps_attachment(cli, initialized, app_repo):
    cli("project", "new", "app")
    (app_repo / ".tasker").write_text("x")
    result = cli("project", "attach", str(app_repo), "-p", "app", "--json")
    assert result.exit_code == 0
    assert result.json()["links"]["status"] == "error"
    assert "links were not created" in result.stderr
    assert result.json()["paths"] == [str(app_repo)]


def test_rename_relinks(cli, initialized, app_repo):
    cli("project", "new", "app")
    cli("project", "attach", str(app_repo), "-p", "app")
    result = cli("project", "rename", "app", "web", "--json")
    assert result.exit_code == 0
    assert result.json()["relinked"] == [{"path": str(app_repo), "relinked": ["docs/plans", ".tasker"]}]
    web = initialized.resolve() / "projects" / "web"
    assert (app_repo / "docs" / "plans").resolve() == web / "plans"
    assert (app_repo / ".tasker").resolve() == web


def test_link_dirs(cli, initialized, app_repo, make_git_repo, central):
    cli("project", "new", "app")
    cli("project", "attach", str(app_repo), "-p", "app", "--no-link")
    (app_repo / "docs" / "plans").mkdir(parents=True)
    (app_repo / "docs" / "plans" / "design.md").write_text("design")
    result = cli("project", "link-dirs", "-p", "app", "--json")
    assert result.exit_code == 0
    data = result.json()
    assert data["project"] == "app"
    assert data["clones"][0]["moved"] == ["design.md"]
    assert (central / "plans" / "design.md").read_text() == "design"
    blocked = make_git_repo("blocked", remotes={"origin": "git@github.com:me/blocked.git"}).resolve()
    cli("project", "attach", str(blocked), "-p", "app", "--no-link")
    (blocked / ".tasker").mkdir()
    failing = cli("project", "link-dirs", "-p", "app")
    assert failing.exit_code == 1
    assert f"- {blocked}: error: " in failing.stdout


def test_link_dirs_without_clones(cli, initialized):
    cli("project", "new", "app")
    result = cli("project", "link-dirs", "-p", "app")
    assert result.exit_code == 0
    assert "None known" in result.stdout


def test_import_workspace_and_where(cli, initialized, app_repo, tmp_path, monkeypatch):
    cli("project", "new", "app")
    workspace = tmp_path / "repos" / "team.code-workspace"
    workspace.write_text('{\n  // team\n  "folders": [{"path": "app"}, {"path": "missing"},],\n}\n')
    result = cli("project", "import-workspace", str(workspace), "-p", "app", "--json")
    assert result.exit_code == 0, result.stderr
    data = result.json()
    assert [folder["status"] for folder in data["folders"]] == ["attached", "skipped"]
    assert (app_repo / ".tasker").is_symlink()
    text = cli("project", "import-workspace", str(workspace), "-p", "app", "--no-link")
    assert f"- {app_repo}: attached as app" in text.stdout
    assert "skipped: The folder does not exist." in text.stdout
    monkeypatch.chdir(tmp_path)
    where = cli("where", "--workspace", "repos/team.code-workspace", "--json")
    assert (where.json()["project"], where.json()["rule"]) == ("app", "workspace")
    assert cli("project", "show", "app", "--json").json()["workspaces"] == [str(workspace.resolve())]
    assert cli("project", "import-workspace", str(workspace)).exit_code == 0


def test_import_workspace_errors(cli, initialized, tmp_path):
    cli("project", "new", "app")
    assert cli("project", "import-workspace", str(tmp_path / "none.code-workspace"), "-p", "app").exit_code == 3
    empty = tmp_path / "empty.code-workspace"
    empty.write_text(json.dumps({"folders": []}))
    failed = cli("project", "import-workspace", str(empty), "--json")
    assert failed.exit_code == 2
    assert "-p" in failed.json()["error"]["hint"]


def test_doctor(cli, initialized, app_repo, only_git_on_path):
    cli("project", "new", "app")
    cli("project", "attach", str(app_repo), "-p", "app")
    cli("backup")
    result = cli("doctor", "--json")
    assert result.exit_code == 0, result.stdout
    data = result.json()
    assert set(data) == {"checks", "summary"}
    assert set(data["checks"][0]) == {"name", "status", "message", "hint"}
    assert data["summary"] == {"ok": len(data["checks"]), "warn": 0, "error": 0}
    text = cli("doctor")
    assert text.stdout.splitlines()[0].startswith("✓ database: ")
    assert text.stdout.splitlines()[-1] == "0 error(s), 0 warning(s)."


def test_doctor_fix_and_exit_codes(cli, initialized, app_repo, only_git_on_path):
    cli("project", "new", "app")
    cli("project", "attach", str(app_repo), "-p", "app", "--no-link")
    cli("backup")
    skipped = cli("doctor", "--fix")
    assert f"✓ clone {app_repo}: Links skipped (attached with --no-link)." in skipped.stdout
    assert not (app_repo / "docs").exists()
    cli("project", "attach", str(app_repo), "-p", "app")
    (app_repo / "docs" / "plans").unlink()
    warned = cli("doctor")
    assert warned.exit_code == 0
    assert f"! clone {app_repo}: " in warned.stdout
    assert "  Run `tasker doctor --fix`." in warned.stdout
    fixed = cli("doctor", "--fix", "--json")
    assert fixed.exit_code == 0
    assert fixed.json()["summary"]["warn"] == 0
    assert (app_repo / "docs" / "plans").is_symlink()
    (initialized / "tasker.toml").unlink()
    failed = cli("doctor")
    assert failed.exit_code == 1
    assert "✗ data root: " in failed.stdout


def test_doctor_fix_forgets_missing_paths_only_when_confirmed(cli, initialized, app_repo, only_git_on_path):
    cli("project", "new", "app")
    cli("project", "attach", str(app_repo), "-p", "app")
    shutil.rmtree(app_repo)
    kept = cli("doctor", "--fix")
    assert "re-run with --fix --yes" in kept.stdout
    assert f"clone {app_repo}" in kept.stdout
    forgotten = cli("doctor", "--fix", "--yes", "--json").json()
    assert forgotten["forgotten"] == {"clones": [str(app_repo)], "workspaces": []}
    assert all(check["name"] != f"clone {app_repo}" for check in forgotten["checks"])


def test_doctor_not_initialized(cli, only_git_on_path):
    result = cli("doctor", "--json")
    assert result.exit_code == 1
    assert result.json()["summary"]["error"] == 1
