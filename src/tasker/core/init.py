import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from tasker.core import files
from tasker.core.backup import latest_snapshot
from tasker.core.config import save_config
from tasker.core.context import Context
from tasker.core.errors import UsageError

IGNORED_ENTRIES = {".DS_Store", "Icon\r", "desktop.ini"}


@dataclass
class FolderState:
    path: Path
    exists: bool
    has_marker: bool
    entries: list[str] = field(default_factory=list)

    @property
    def needs_confirmation(self) -> bool:
        return self.exists and not self.has_marker and bool(self.entries)


@dataclass
class InitResult:
    data_root: Path
    adopted: bool
    created: list[str] = field(default_factory=list)
    switched_from: Path | None = None
    database_existed: bool = True
    restore_candidate: Path | None = None

    def to_dict(self) -> dict:
        return {
            "data_root": str(self.data_root),
            "adopted": self.adopted,
            "created": self.created,
            "switched_from": str(self.switched_from) if self.switched_from else None,
            "restore_candidate": str(self.restore_candidate) if self.restore_candidate else None,
        }


def inspect_folder(path: Path) -> FolderState:
    path = path.expanduser()
    if not path.exists():
        return FolderState(path=path, exists=False, has_marker=False)
    if not path.is_dir():
        raise UsageError(f"Not a folder: {path}")
    entries = sorted(entry.name for entry in path.iterdir() if entry.name not in IGNORED_ENTRIES)
    return FolderState(path=path, exists=True, has_marker=files.marker_path(path).exists(), entries=entries)


def _read_format(root: Path) -> int:
    try:
        data = tomllib.loads(files.marker_path(root).read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise UsageError(f"Invalid {files.MARKER} in {root}: {error}") from error
    return int(data.get("format", 0))


def _database_is_empty(ctx: Context) -> bool:
    row = ctx.conn.execute("SELECT EXISTS (SELECT 1 FROM projects) OR EXISTS (SELECT 1 FROM items)").fetchone()
    return not row[0]


def init_data_root(ctx: Context, path: Path, *, switch: bool = False, confirmed: bool = False) -> InitResult:
    path = path.expanduser().resolve()
    configured = ctx.config.data_root
    switched_from = None
    if configured is not None and configured.expanduser().resolve() != path:
        if not switch:
            raise UsageError(
                f"Tasker already uses the data root {configured}.",
                hint="Run `tasker init --switch` to use another folder.",
            )
        switched_from = configured

    state = inspect_folder(path)
    if state.has_marker:
        version = _read_format(path)
        if version > files.FORMAT_VERSION:
            raise UsageError(
                f"{path} uses data format {version}; this tasker supports up to {files.FORMAT_VERSION}.",
                hint="Upgrade tasker.",
            )
    elif state.needs_confirmation and not confirmed:
        raise UsageError(
            f"{path} is not empty and is not a tasker data root.",
            hint="Run `tasker init --yes` to use it anyway.",
            candidates=[{"entry": name} for name in state.entries],
        )

    created = []
    for folder in (files.projects_dir(path), files.ideas_dir(path), files.backup_dir(path)):
        if not folder.exists():
            folder.mkdir(parents=True)
            created.append(str(folder.relative_to(path)) + "/")
    marker = files.marker_path(path)
    if not marker.exists():
        marker.write_text(f'format = {files.FORMAT_VERSION}\ncreated_at = "{ctx.now()}"\n', encoding="utf-8")
        created.append(files.MARKER)

    database_existed = ctx.config.db_path.exists()
    ctx.close()
    ctx.config.data_root = path
    save_config(ctx.config)
    ctx.conn  # noqa: B018 - creates and migrates the database

    restore_candidate = None
    if state.has_marker and (not database_existed or _database_is_empty(ctx)):
        latest = latest_snapshot(path)
        restore_candidate = latest.path if latest else None

    return InitResult(
        data_root=path,
        adopted=state.has_marker,
        created=created,
        switched_from=switched_from,
        database_existed=database_existed,
        restore_candidate=restore_candidate,
    )
