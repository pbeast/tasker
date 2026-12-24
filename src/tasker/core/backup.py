import os
import re
import shutil
import sqlite3
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tasker.core import db, files
from tasker.core.config import BackupSettings
from tasker.core.context import Context, format_timestamp
from tasker.core.errors import NotFound, NotInitialized, UsageError

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None

SNAPSHOT_PATTERN = re.compile(r"^tasker-(\d{8}T\d{6}Z)(?:-(\d+))?\.db$")
PART_PATTERN = re.compile(r"^\.tasker-(\d{8}T\d{6}Z)(?:-\d+)?\.db\.part$")
PART_MAX_AGE = timedelta(days=1)
STAMP_FORMAT = "%Y%m%dT%H%M%SZ"
LOCK_FILE = "snapshot.lock"


@dataclass
class Snapshot:
    path: Path
    created_at: datetime
    sequence: int = 0

    @property
    def name(self) -> str:
        return self.path.name

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "path": str(self.path),
            "created_at": format_timestamp(self.created_at),
            "size": self.path.stat().st_size,
        }


def _stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime(STAMP_FORMAT)


def _parse(path: Path) -> Snapshot | None:
    match = SNAPSHOT_PATTERN.match(path.name)
    if not match or not path.is_file():
        return None
    created_at = datetime.strptime(match.group(1), STAMP_FORMAT).replace(tzinfo=UTC)
    return Snapshot(path=path, created_at=created_at, sequence=int(match.group(2) or 0))


def list_snapshots(data_root: Path) -> list[Snapshot]:
    folder = files.backup_dir(data_root)
    if not folder.is_dir():
        return []
    found = [parsed for entry in folder.iterdir() if (parsed := _parse(entry))]
    return sorted(found, key=lambda item: (item.created_at, item.sequence), reverse=True)


def latest_snapshot(data_root: Path) -> Snapshot | None:
    snapshots = list_snapshots(data_root)
    return snapshots[0] if snapshots else None


def _unique_path(folder: Path, prefix: str, stamp: str) -> Path:
    candidate = folder / f"{prefix}-{stamp}.db"
    sequence = 0
    while candidate.exists():
        sequence += 1
        candidate = folder / f"{prefix}-{stamp}-{sequence}.db"
    return candidate


@contextmanager
def _snapshot_lock(folder: Path) -> Iterator[None]:
    """One snapshot at a time: `_unique_path` finds a free name but doesn't reserve it for this process."""
    with (folder / LOCK_FILE).open("w") as lock:
        if fcntl is not None:
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def snapshot(ctx: Context) -> Path | None:
    folder = files.backup_dir(ctx.data_root)
    if not ctx.config.db_path.exists():
        return None
    folder.mkdir(parents=True, exist_ok=True)
    tmp_dir = ctx.config.home / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    with _snapshot_lock(ctx.config.home):
        stamp = _stamp(ctx.clock())
        target = _unique_path(folder, "tasker", stamp)
        vacuumed = _unique_path(tmp_dir, "snapshot", stamp)
        part = folder / f".{target.name}.part"
        try:
            ctx.conn.execute("VACUUM INTO ?", (str(vacuumed),))
            shutil.copyfile(vacuumed, part)
            os.replace(part, target)
        finally:
            vacuumed.unlink(missing_ok=True)
            part.unlink(missing_ok=True)
        apply_retention(ctx)
    return target


def maybe_snapshot(ctx: Context) -> Path | None:
    try:
        latest = latest_snapshot(ctx.data_root)
        interval = timedelta(minutes=ctx.config.backup.interval_minutes)
        if latest is not None and ctx.clock() - latest.created_at < interval:
            return None
        return snapshot(ctx)
    except Exception as error:
        print(f"warning: database snapshot failed: {error}", file=sys.stderr)
        return None


def select_expired(snapshots: list[Snapshot], now: datetime, settings: BackupSettings) -> list[Snapshot]:
    """Return the snapshots that retention deletes; `snapshots` must be ordered newest first."""
    remaining = snapshots[settings.keep_recent :]
    today = now.astimezone(UTC).date()
    daily_window = {today - timedelta(days=offset) for offset in range(settings.keep_daily)}
    kept_days = set()
    expired = []
    for candidate in remaining:
        day = candidate.created_at.date()
        if day in daily_window and day not in kept_days:
            kept_days.add(day)
        else:
            expired.append(candidate)
    return expired


def _stale_parts(folder: Path, now: datetime) -> list[Path]:
    """Copies left behind by a crash before their rename; younger ones may belong to a snapshot in progress."""
    stale = []
    for entry in folder.iterdir():
        match = PART_PATTERN.match(entry.name)
        if match and now - datetime.strptime(match.group(1), STAMP_FORMAT).replace(tzinfo=UTC) > PART_MAX_AGE:
            stale.append(entry)
    return stale


def apply_retention(ctx: Context) -> list[Path]:
    expired = [old.path for old in select_expired(list_snapshots(ctx.data_root), ctx.clock(), ctx.config.backup)]
    folder = files.backup_dir(ctx.data_root)
    if folder.is_dir():
        expired += _stale_parts(folder, ctx.clock())
    for path in expired:
        path.unlink(missing_ok=True)
    return expired


def resolve_snapshot(ctx: Context, reference: str) -> Path:
    path = Path(reference).expanduser()
    if path.is_file():
        return path.resolve()
    in_backup = files.backup_dir(ctx.data_root) / reference
    if in_backup.is_file():
        return in_backup
    raise NotFound(f"Snapshot not found: {reference}", hint="Run `tasker backup list` to see the snapshots.")


def check_snapshot(path: Path) -> None:
    latest_version = max(number for number, _ in db._migrations())
    try:
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            integrity = [row[0] for row in conn.execute("PRAGMA integrity_check")]
            has_items = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'items'").fetchone()
            version = db.schema_version(conn)
        finally:
            conn.close()
    except sqlite3.DatabaseError as error:
        raise UsageError(f"{path} is not a valid SQLite database: {error}") from error
    if integrity != ["ok"]:
        raise UsageError(f"{path} failed the integrity check: {'; '.join(integrity[:5])}")
    if not has_items:
        raise UsageError(f"{path} is not a tasker database.")
    if version > latest_version:
        raise UsageError(f"{path} uses database version {version}; this tasker supports up to {latest_version}.")


def restore(ctx: Context, snapshot_path: Path) -> dict:
    if not ctx.initialized:
        raise NotInitialized()
    check_snapshot(snapshot_path)
    live = ctx.config.db_path
    had_database = live.exists()
    if had_database:
        busy = ctx.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
        if busy:
            raise UsageError("The database is in use by another tasker process.", hint="Close it and try again.")
    ctx.close()
    pre_restore = None
    if had_database:
        pre_restore = _unique_path(ctx.config.home, "pre-restore", _stamp(ctx.clock()))
        shutil.copyfile(live, pre_restore)
    live.parent.mkdir(parents=True, exist_ok=True)
    incoming = live.with_name(f".{live.name}.restore")
    shutil.copyfile(snapshot_path, incoming)
    os.replace(incoming, live)
    for suffix in ("-wal", "-shm"):
        live.with_name(live.name + suffix).unlink(missing_ok=True)
    ctx.conn  # noqa: B018 - reconnects and migrates the restored database
    return {
        "snapshot": str(snapshot_path),
        "database": str(live),
        "pre_restore": str(pre_restore) if pre_restore else None,
    }
