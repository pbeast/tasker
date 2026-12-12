import pytest
import typer.testing

from tasker.core import backup
from tasker.core.context import Context
from tasker.core.init import init_data_root


@pytest.fixture
def snapshot_from_other_machine(tmp_path, data_root, monkeypatch, clock):
    monkeypatch.setenv("TASKER_HOME", str(tmp_path / "first-machine"))
    context = Context.create()
    context.clock = clock
    init_data_root(context, data_root)
    with context.write() as conn:
        conn.execute(
            "INSERT INTO projects (slug, name, created_at, updated_at) VALUES ('alpha', 'alpha', ?, ?)",
            (context.now(), context.now()),
        )
    older = backup.snapshot(context)
    clock.advance(hours=1)
    newest = backup.snapshot(context)
    context.close()
    monkeypatch.setenv("TASKER_HOME", str(tmp_path / "second-machine"))
    assert older != newest
    return newest


def project_slugs(context: Context) -> list[str]:
    return [row[0] for row in context.conn.execute("SELECT slug FROM projects")]


def test_adopting_root_without_local_database_offers_newest_snapshot(snapshot_from_other_machine, data_root):
    result = init_data_root(Context.create(), data_root)
    assert result.adopted
    assert not result.database_existed
    assert result.restore_candidate == snapshot_from_other_machine


def test_no_offer_when_local_database_has_data(snapshot_from_other_machine, data_root):
    context = Context.create()
    init_data_root(context, data_root)
    backup.restore(context, snapshot_from_other_machine)
    context.close()
    assert init_data_root(Context.create(), data_root).restore_candidate is None


def test_no_offer_without_snapshots(data_root):
    init_data_root(Context.create(), data_root)
    Context.create().config.db_path.unlink()
    assert init_data_root(Context.create(), data_root).restore_candidate is None


def test_init_restore_flag_without_candidate(cli, data_root):
    result = cli("init", str(data_root), "--restore")
    assert result.exit_code == 0, result.stderr
    assert "Nothing restored" in result.stdout


def test_init_restore_flag(cli, snapshot_from_other_machine, data_root):
    result = cli("init", str(data_root), "--restore", "--json")
    assert result.exit_code == 0, result.stderr
    data = result.json()
    assert data["restore_candidate"] == str(snapshot_from_other_machine)
    assert data["restored"]["snapshot"] == str(snapshot_from_other_machine)
    assert data["restored"]["pre_restore"]
    assert project_slugs(Context.create()) == ["alpha"]


def test_init_no_restore_flag(cli, snapshot_from_other_machine, data_root):
    result = cli("init", str(data_root), "--no-restore")
    assert result.exit_code == 0, result.stderr
    assert "Kept the new empty database" in result.stdout
    assert project_slugs(Context.create()) == []


def test_init_without_flag_prints_hint(cli, snapshot_from_other_machine, data_root):
    result = cli("init", str(data_root), "--json")
    assert result.exit_code == 0, result.stderr
    data = result.json()
    assert data["restored"] is None
    assert "--restore" in data["hint"]
    assert "--restore" in cli("init", str(data_root)).stdout
    assert cli("init", str(data_root), "--restore").exit_code == 0
    assert project_slugs(Context.create()) == ["alpha"]


def test_init_asks_when_interactive(cli, snapshot_from_other_machine, data_root, monkeypatch):
    monkeypatch.setattr(typer.testing._NamedTextIOWrapper, "isatty", lambda self: True)
    result = cli("init", str(data_root), input="y\n")
    assert result.exit_code == 0, result.stderr
    assert "Restored the database" in result.stdout
    assert project_slugs(Context.create()) == ["alpha"]
