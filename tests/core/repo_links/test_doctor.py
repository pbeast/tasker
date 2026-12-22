import shutil

import pytest

from tasker.core import doctor
from tasker.core.backup import snapshot
from tasker.core.context import Context
from tasker.core.doctor import CHECKS, Check, run_checks
from tasker.core.errors import ExternalError
from tasker.core.init import init_data_root
from tasker.core.links import link_clone, link_project, set_no_link
from tasker.integrations.install import install


@pytest.fixture(autouse=True)
def _path(only_git_on_path):
    pass


@pytest.fixture
def healthy(ctx, project, clone):
    link_clone(ctx, project, clone)
    snapshot(ctx)
    return ctx


def by_name(checks):
    return {check.name: check for check in checks}


def statuses(checks):
    return {check.name: check.status for check in checks}


def test_healthy_setup(healthy, clone):
    checks = run_checks(healthy)
    assert statuses(checks) == {
        "database": "ok",
        "data root": "ok",
        "data format": "ok",
        "project folders": "ok",
        "memory": "ok",
        f"clone {clone}": "ok",
        "snapshots": "ok",
        "github": "ok",
    }
    assert all(isinstance(check, Check) for check in checks)


def test_not_initialized(isolated_env):
    checks = run_checks(Context.create())
    assert [(check.name, check.status) for check in checks] == [("data root", "error")]


def test_corrupt_database(healthy):
    healthy.close()
    healthy.config.db_path.write_bytes(b"not a database" * 100)
    for suffix in ("-wal", "-shm"):
        healthy.config.db_path.with_name(healthy.config.db_path.name + suffix).unlink(missing_ok=True)
    checks = by_name(run_checks(healthy))
    assert checks["database"].status == "error"
    assert checks["data root"].status == "ok"


def test_data_root_missing(healthy, data_root):
    shutil.rmtree(data_root)
    checks = by_name(run_checks(healthy, fix=True))
    assert checks["data root"].status == "error"
    assert checks["project folders"].status == "warn"
    assert not data_root.exists()


def test_data_root_without_marker(healthy, data_root):
    (data_root / "tasker.toml").unlink()
    assert by_name(run_checks(healthy))["data root"].status == "error"


def test_project_folder_missing_and_fixed(healthy, central):
    shutil.rmtree(central / "plans")
    assert by_name(run_checks(healthy))["project folders"].status == "warn"
    fixed = by_name(run_checks(healthy, fix=True))["project folders"]
    assert fixed.status == "ok"
    assert "Created" in fixed.message
    assert (central / "plans").is_dir()
    assert by_name(run_checks(healthy))["project folders"].message == (
        "Every project has its plans inbox, and the inboxes are empty."
    )
    (central / "plans" / "stray.md").write_text("x")
    check = by_name(run_checks(healthy))["project folders"]
    assert check.status == "warn" and "stray.md" in check.message and "tasker plan link" in check.hint


def test_stale_path(healthy, clone):
    shutil.rmtree(clone)
    check = by_name(run_checks(healthy, fix=True))[f"clone {clone}"]
    assert check.status == "warn"
    assert "no longer exists" in check.message
    assert "tasker doctor --fix" in check.hint


def test_missing_paths_are_listed_and_forgotten(healthy, clone, tmp_path):
    workspace = tmp_path / "shop.code-workspace"
    with healthy.write() as conn:
        conn.execute("INSERT INTO workspaces (path, project_id, created_at) VALUES (?, 1, 'now')", (str(workspace),))
    shutil.rmtree(clone)
    missing = doctor.missing_paths(healthy)
    assert missing == {"clones": [str(clone)], "workspaces": [str(workspace)]}
    assert by_name(run_checks(healthy))[f"workspace {workspace}"].status == "warn"
    doctor.forget_paths(healthy, missing)
    assert doctor.missing_paths(healthy) == {"clones": [], "workspaces": []}
    assert f"clone {clone}" not in by_name(run_checks(healthy))


def test_clone_without_links_by_choice(ctx, project, clone):
    set_no_link(ctx, clone, True)
    check = by_name(run_checks(ctx, fix=True))[f"clone {clone}"]
    assert (check.status, check.message) == ("ok", "Links skipped (attached with --no-link).")
    assert not (clone / "docs").exists()
    link_project(ctx, project)
    assert by_name(run_checks(ctx))[f"clone {clone}"].message == "Links of app are in place."
    shutil.rmtree(clone / "docs")
    assert by_name(run_checks(ctx))[f"clone {clone}"].status == "warn"


def test_clone_without_links_by_choice_still_reported_when_gone(ctx, clone):
    set_no_link(ctx, clone, True)
    shutil.rmtree(clone)
    assert by_name(run_checks(ctx))[f"clone {clone}"].status == "warn"
    assert doctor.missing_paths(ctx)["clones"] == [str(clone)]


def test_missing_links_and_excludes_fixed(healthy, clone):
    (clone / "docs" / "plans").unlink()
    (clone / ".git" / "info" / "exclude").write_text("")
    check = by_name(run_checks(healthy))[f"clone {clone}"]
    assert check.status == "warn"
    assert "docs/plans link is missing" in check.message
    assert "/.tasker" in check.message
    assert check.hint == "Run `tasker doctor --fix`."
    fixed = by_name(run_checks(healthy, fix=True))[f"clone {clone}"]
    assert fixed.status == "ok"
    assert fixed.message.startswith("Fixed: docs/plans created")
    assert (clone / "docs" / "plans").is_symlink()
    assert (clone / ".git" / "info" / "exclude").read_text() == "/docs/plans\n/.tasker\n"
    assert by_name(run_checks(healthy))[f"clone {clone}"].status == "ok"


def test_fix_does_not_migrate_real_directory(healthy, clone):
    plans = clone / "docs" / "plans"
    plans.unlink()
    plans.mkdir()
    (plans / "keep.md").write_text("keep")
    check = by_name(run_checks(healthy, fix=True))[f"clone {clone}"]
    assert check.status == "warn"
    assert "real directory" in check.message
    assert "link-dirs" in check.hint
    assert (plans / "keep.md").read_text() == "keep"


def test_foreign_link_not_replaced(healthy, clone, tmp_path):
    (clone / ".tasker").unlink()
    (clone / ".tasker").symlink_to(tmp_path)
    assert by_name(run_checks(healthy, fix=True))[f"clone {clone}"].status == "warn"
    assert (clone / ".tasker").resolve() == tmp_path.resolve()


def test_snapshots(ctx, healthy, clock):
    assert by_name(run_checks(healthy))["snapshots"].status == "ok"
    clock.advance(days=8)
    check = by_name(run_checks(healthy))["snapshots"]
    assert check.status == "warn"
    assert "8 days" in check.message


def test_no_snapshots(ctx, project):
    check = by_name(run_checks(ctx))["snapshots"]
    assert (check.status, check.hint) == ("warn", "Run `tasker backup`.")


def test_integrations(healthy, isolated_env):
    (isolated_env / ".claude").mkdir()
    (isolated_env / ".codex").mkdir()
    install(["codex"], confirm=lambda question: True)
    checks = by_name(run_checks(healthy))
    assert checks["integration claude"].status == "warn"
    assert checks["integration claude"].hint == "Run `tasker install claude`."
    assert checks["integration codex"].status == "ok"
    assert "integration copilot" not in checks
    skill = isolated_env / ".agents" / "skills" / "tasker" / "SKILL.md"
    skill.write_text(skill.read_text().replace('tasker-version: "', 'tasker-version: "0.0.1-'))
    outdated = by_name(run_checks(healthy))["integration codex"]
    assert outdated.status == "warn"
    assert "0.0.1-" in outdated.message


def test_integration_linked_to_another_checkout(healthy, isolated_env, tmp_path):
    skill = isolated_env / ".claude" / "skills" / "tasker"
    skill.parent.mkdir(parents=True)
    skill.symlink_to(tmp_path / "old" / "tasker" / "skill")
    check = by_name(run_checks(healthy))["integration claude"]
    assert (check.status, check.hint) == ("warn", "Run `tasker install claude --link`.")


@pytest.fixture
def cloud_ctx(ctx, isolated_env, project):
    root = isolated_env / "Library" / "CloudStorage" / "OneDrive-Test" / "tasker"
    init_data_root(ctx, root, switch=True)
    (root / "projects" / "app" / "plans").mkdir(parents=True)
    (root / "projects" / "app" / "plans" / "design.md").write_text("design")
    (root / "projects" / "app" / "plans" / "remote.md").write_text("remote")
    return ctx


def test_cloud_storage_all_downloaded(cloud_ctx):
    check = by_name(run_checks(cloud_ctx))["cloud storage"]
    assert check.status == "ok"
    assert "Always keep on this device" in check.hint


def test_cloud_storage_online_only(cloud_ctx, monkeypatch):
    monkeypatch.setattr(doctor, "is_online_only", lambda path: path.name == "remote.md")
    check = by_name(run_checks(cloud_ctx))["cloud storage"]
    assert check.status == "warn"
    assert check.message == "1 item(s) are online-only: projects/app/plans/remote.md."


def test_cloud_storage_not_checked_elsewhere(healthy):
    assert "cloud storage" not in by_name(run_checks(healthy))


def test_is_online_only_on_regular_file(tmp_path):
    file = tmp_path / "file"
    file.write_text("x")
    assert doctor.is_online_only(file) is False


def test_failing_check_is_reported(healthy, monkeypatch):
    def broken(ctx, fix):
        raise RuntimeError("boom")

    monkeypatch.setattr(doctor, "CHECKS", [*CHECKS, broken])
    assert by_name(run_checks(healthy))["broken"].message == "The check failed: boom"


def test_github_logged_in(healthy):
    assert by_name(run_checks(healthy))["github"].message == "Logged in to github.com account tester (keyring)"


class NotLoggedIn:
    def auth_status(self):
        return False, "You are not logged into any GitHub hosts. To log in, run: gh auth login"


def test_github_not_ready(healthy):
    healthy.github = NotLoggedIn()
    check = by_name(run_checks(healthy))["github"]
    assert (check.status, check.message) == (
        "warn",
        "gh is not ready: You are not logged into any GitHub hosts. To log in, run: gh auth login",
    )


class Broken:
    def auth_status(self):
        raise ExternalError("gh crashed")


def test_github_adapter_failure_is_a_warning(healthy):
    healthy.github = Broken()
    check = by_name(run_checks(healthy))["github"]
    assert (check.status, check.message) == ("warn", "gh is not ready: gh crashed")


def test_integration_with_partial_hooks_warns(healthy, isolated_env):
    install(["claude"], confirm=lambda question: True)
    assert by_name(run_checks(healthy))["integration claude"].status == "ok"
    settings = isolated_env / ".claude" / "settings.json"
    settings.write_text(settings.read_text().replace('"resume|fork"', '"resume"'))
    check = by_name(run_checks(healthy))["integration claude"]
    assert (check.status, check.hint) == ("warn", "Run `tasker install claude`.")


def test_integration_without_hooks_is_ok(healthy, isolated_env):
    install(["claude"], hooks=False, confirm=lambda question: True)
    assert by_name(run_checks(healthy))["integration claude"].status == "ok"
