import sqlite3

from tasker.cli.common import context_setup
from tasker.core import backup, files


def project_slugs(path):
    conn = sqlite3.connect(path)
    try:
        return [row[0] for row in conn.execute("SELECT slug FROM projects ORDER BY slug")]
    finally:
        conn.close()


def test_backup_creates_snapshot(cli, initialized):
    result = cli("backup", "--json")
    assert result.exit_code == 0, result.stderr
    path = result.json()["snapshot"]
    assert path.startswith(str(files.backup_dir(initialized)))
    backup.check_snapshot(files.backup_dir(initialized) / path.rsplit("/", 1)[1])


def test_backup_list(cli, initialized):
    cli("backup")
    cli("backup")
    result = cli("backup", "list", "--json")
    assert result.exit_code == 0
    snapshots = result.json()["snapshots"]
    assert len(snapshots) == 2
    assert snapshots[0]["size"] > 0
    assert snapshots[0]["name"] in cli("backup", "list").stdout


def test_backup_requires_init(cli):
    result = cli("backup", "--json")
    assert result.exit_code == 2
    assert result.json()["error"]["code"] == "not_initialized"


def test_restore_by_name(cli, ctx, make_project):
    make_project("alpha")
    path = backup.snapshot(ctx)
    make_project("beta")
    ctx.close()
    result = cli("restore", path.name, "--yes", "--json")
    assert result.exit_code == 0, result.stderr
    assert project_slugs(ctx.config.db_path) == ["alpha"]
    assert project_slugs(result.json()["pre_restore"]) == ["alpha", "beta"]


def test_restore_needs_confirmation(cli, ctx, make_project):
    make_project("alpha")
    path = backup.snapshot(ctx)
    make_project("beta")
    ctx.close()
    result = cli("restore", str(path))
    assert result.exit_code == 2
    assert "--yes" in result.stderr
    assert project_slugs(ctx.config.db_path) == ["alpha", "beta"]


def test_restore_unknown_snapshot(cli, initialized):
    assert cli("restore", "tasker-missing.db", "--yes").exit_code == 3


def test_restore_rejects_invalid_file(cli, initialized, tmp_path):
    junk = tmp_path / "junk.db"
    junk.write_text("junk")
    assert cli("restore", str(junk), "--yes").exit_code == 2


def test_after_write_hook_snapshots(ctx, data_root):
    for setup in context_setup:
        setup(ctx)
    with ctx.write() as conn:
        conn.execute(
            "INSERT INTO projects (slug, name, created_at, updated_at) VALUES ('alpha', 'alpha', ?, ?)",
            (ctx.now(), ctx.now()),
        )
    ctx.finish()
    snapshots = backup.list_snapshots(data_root)
    assert len(snapshots) == 1
    assert project_slugs(snapshots[0].path) == ["alpha"]


def test_no_snapshot_without_write(ctx, data_root):
    for setup in context_setup:
        setup(ctx)
    ctx.conn.execute("SELECT 1")
    ctx.finish()
    assert backup.list_snapshots(data_root) == []
