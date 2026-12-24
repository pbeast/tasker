import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier

import pytest

from tasker.core import backup, files
from tasker.core.context import Context
from tasker.core.errors import NotFound, UsageError


def project_slugs(path):
    conn = sqlite3.connect(path)
    try:
        return [row[0] for row in conn.execute("SELECT slug FROM projects ORDER BY slug")]
    finally:
        conn.close()


def touch_snapshot(folder, moment):
    path = folder / f"tasker-{moment:%Y%m%dT%H%M%SZ}.db"
    path.write_bytes(b"")
    return path


def test_snapshot_creates_complete_copy(ctx, make_project, data_root):
    make_project("alpha")
    path = backup.snapshot(ctx)
    assert path == files.backup_dir(data_root) / "tasker-20261211T090000Z.db"
    assert project_slugs(path) == ["alpha"]
    backup.check_snapshot(path)
    assert [entry.name for entry in path.parent.iterdir()] == [path.name]
    assert list((ctx.config.home / "tmp").iterdir()) == []


def test_snapshot_in_same_second_gets_unique_name(ctx):
    first = backup.snapshot(ctx)
    second = backup.snapshot(ctx)
    assert first != second
    assert second.name == "tasker-20261211T090000Z-1.db"
    assert [item.path for item in backup.list_snapshots(ctx.data_root)] == [second, first]


def test_simultaneous_snapshots_are_all_kept_and_complete(ctx, clock, make_project, data_root):
    make_project("alpha")
    writers, rounds = 8, 4
    barrier = Barrier(writers)

    def write(_: int) -> list:
        context = Context.create()
        context.clock = clock
        try:
            paths = []
            for _ in range(rounds):
                barrier.wait(timeout=30)
                paths.append(backup.snapshot(context))
            return paths
        finally:
            context.close()

    with ThreadPoolExecutor(writers) as pool:
        paths = [path for result in pool.map(write, range(writers)) for path in result]

    assert len(set(paths)) == writers * rounds
    assert {item.path for item in backup.list_snapshots(data_root)} == set(paths)
    for path in paths:
        backup.check_snapshot(path)
        assert project_slugs(path) == ["alpha"]


def test_snapshot_without_database_does_nothing(ctx):
    ctx.close()
    for suffix in ("", "-wal", "-shm"):
        ctx.config.db_path.with_name(ctx.config.db_path.name + suffix).unlink(missing_ok=True)
    assert backup.snapshot(ctx) is None
    assert backup.list_snapshots(ctx.data_root) == []


def test_list_snapshots_ignores_other_files(ctx, data_root):
    folder = files.backup_dir(data_root)
    older = touch_snapshot(folder, datetime(2026, 12, 10, 8, 0, tzinfo=UTC))
    newer = touch_snapshot(folder, datetime(2026, 12, 11, 8, 0, tzinfo=UTC))
    (folder / ".tasker-20261211T085000Z.db.part").write_bytes(b"")
    (folder / "notes.txt").write_text("x")
    (folder / "tasker-latest.db").write_bytes(b"")
    assert [item.path for item in backup.list_snapshots(data_root)] == [newer, older]
    assert backup.latest_snapshot(data_root).path == newer


def test_maybe_snapshot_after_every_write_by_default(ctx):
    assert backup.maybe_snapshot(ctx) is not None
    assert backup.maybe_snapshot(ctx) is not None
    assert len(backup.list_snapshots(ctx.data_root)) == 2


def test_maybe_snapshot_respects_interval(ctx, clock):
    ctx.config.backup.interval_minutes = 60
    assert backup.maybe_snapshot(ctx) is not None
    clock.advance(minutes=59)
    assert backup.maybe_snapshot(ctx) is None
    clock.advance(minutes=1)
    assert backup.maybe_snapshot(ctx) is not None
    assert len(backup.list_snapshots(ctx.data_root)) == 2


def test_maybe_snapshot_failure_only_warns(ctx, monkeypatch, capsys):
    def fail(context):
        raise OSError("disk full")

    monkeypatch.setattr(backup, "snapshot", fail)
    assert backup.maybe_snapshot(ctx) is None
    err = capsys.readouterr().err
    assert "warning" in err
    assert "disk full" in err


def test_retention_keeps_recent_and_daily(ctx, data_root):
    ctx.config.backup.keep_recent = 3
    ctx.config.backup.keep_daily = 5
    folder = files.backup_dir(data_root)
    moments = {
        "recent1": datetime(2026, 12, 11, 8, 0, tzinfo=UTC),
        "recent2": datetime(2026, 12, 11, 7, 0, tzinfo=UTC),
        "recent3": datetime(2026, 12, 11, 6, 0, tzinfo=UTC),
        "today": datetime(2026, 12, 11, 5, 0, tzinfo=UTC),
        "today_older": datetime(2026, 12, 11, 4, 0, tzinfo=UTC),
        "yesterday": datetime(2026, 12, 10, 23, 0, tzinfo=UTC),
        "yesterday_older": datetime(2026, 12, 10, 10, 0, tzinfo=UTC),
        "four_days_ago": datetime(2026, 12, 7, 12, 0, tzinfo=UTC),
        "five_days_ago": datetime(2026, 12, 6, 12, 0, tzinfo=UTC),
        "ten_days_ago": datetime(2026, 12, 1, 12, 0, tzinfo=UTC),
    }
    paths = {label: touch_snapshot(folder, moment) for label, moment in moments.items()}
    deleted = backup.apply_retention(ctx)
    expected_deleted = {"today_older", "yesterday_older", "five_days_ago", "ten_days_ago"}
    assert set(deleted) == {paths[label] for label in expected_deleted}
    for label, path in paths.items():
        assert path.exists() == (label not in expected_deleted)


def test_retention_deletes_part_files_older_than_a_day(ctx):
    folder = files.backup_dir(ctx.data_root)
    folder.mkdir(parents=True, exist_ok=True)
    stale = folder / ".tasker-20261210T085959Z.db.part"
    stale_numbered = folder / ".tasker-20261201T000000Z-2.db.part"
    recent = folder / ".tasker-20261210T090000Z.db.part"
    foreign = folder / "notes.part"
    for path in (stale, stale_numbered, recent, foreign):
        path.write_bytes(b"")
    assert set(backup.apply_retention(ctx)) == {stale, stale_numbered}
    assert recent.exists() and foreign.exists()
    assert not stale.exists() and not stale_numbered.exists()


def test_snapshot_applies_retention(ctx, clock):
    ctx.config.backup.keep_recent = 2
    ctx.config.backup.keep_daily = 0
    for _ in range(4):
        backup.snapshot(ctx)
        clock.advance(minutes=1)
    assert [item.name for item in backup.list_snapshots(ctx.data_root)] == [
        "tasker-20261211T090300Z.db",
        "tasker-20261211T090200Z.db",
    ]


def test_restore_round_trip(ctx, make_project, clock):
    make_project("alpha")
    path = backup.snapshot(ctx)
    make_project("beta")
    clock.advance(minutes=5)
    result = backup.restore(ctx, path)
    assert [row[0] for row in ctx.conn.execute("SELECT slug FROM projects")] == ["alpha"]
    pre_restore = ctx.config.home / "pre-restore-20261211T090500Z.db"
    assert result == {
        "snapshot": str(path),
        "database": str(ctx.config.db_path),
        "pre_restore": str(pre_restore),
    }
    assert project_slugs(pre_restore) == ["alpha", "beta"]
    assert path.exists()


def test_restore_rejects_corrupt_file(ctx, make_project, tmp_path):
    make_project("alpha")
    corrupt = tmp_path / "corrupt.db"
    corrupt.write_bytes(b"not a database" * 100)
    with pytest.raises(UsageError):
        backup.restore(ctx, corrupt)
    assert [row[0] for row in ctx.conn.execute("SELECT slug FROM projects")] == ["alpha"]
    assert not list(ctx.config.home.glob("pre-restore-*"))


def test_restore_rejects_non_tasker_database(ctx, tmp_path):
    other = tmp_path / "other.db"
    conn = sqlite3.connect(other)
    conn.execute("CREATE TABLE notes (text TEXT)")
    conn.close()
    with pytest.raises(UsageError, match="not a tasker database"):
        backup.restore(ctx, other)


def test_resolve_snapshot_by_name_or_path(ctx, tmp_path):
    path = backup.snapshot(ctx)
    assert backup.resolve_snapshot(ctx, path.name) == path
    assert backup.resolve_snapshot(ctx, str(path)) == path.resolve()
    with pytest.raises(NotFound):
        backup.resolve_snapshot(ctx, "tasker-missing.db")
