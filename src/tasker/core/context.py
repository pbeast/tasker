import os
import sqlite3
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tasker.core import db
from tasker.core.config import Config, load_config, tasker_home
from tasker.core.errors import NotInitialized, UsageError


def utc_now() -> datetime:
    return datetime.now(UTC)


def format_timestamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Context:
    config: Config
    cwd: Path
    env: Mapping[str, str]
    clock: Callable[[], datetime] = utc_now
    github: Any = None
    after_write: list[Callable[["Context"], None]] = field(default_factory=list)
    wrote: bool = False
    notices: list[str] = field(default_factory=list)
    """What the command should tell the user besides its output, such as a data migration that ran."""
    upgrade_data: bool = True
    """Upgrade the data folder on the first connection when its format is old; `tasker doctor` turns it off."""
    _conn: sqlite3.Connection | None = None
    _migrating: bool = False

    @classmethod
    def create(cls, cwd: Path | None = None, env: Mapping[str, str] | None = None) -> "Context":
        env = dict(os.environ) if env is None else dict(env)
        config = load_config(tasker_home(env))
        return cls(config=config, cwd=(cwd or Path.cwd()).resolve(), env=env)

    @property
    def initialized(self) -> bool:
        return self.config.data_root is not None

    @property
    def data_root(self) -> Path:
        if self.config.data_root is None:
            raise NotInitialized()
        return self.config.data_root

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            if not self.initialized:
                raise NotInitialized()
            self._conn = db.connect(self.config.db_path)
            self._upgrade_data_root()
        return self._conn

    def _upgrade_data_root(self) -> None:
        """Bring the data root's files up to date with the database (once, on the first connection that needs it)."""
        if not self.upgrade_data or self._migrating or not self.data_root.is_dir():
            return
        from tasker.core import memory_seed, plans_migration  # they import this module

        self._migrating = True
        try:
            if plans_migration.needed(self):
                self.notices.extend(plans_migration.migrate(self))
            self.notices.extend(memory_seed.seed(self))
        finally:
            self._migrating = False

    def use_connection(self, conn: sqlite3.Connection) -> None:
        """Use a connection opened with other options (see `db.connect`)."""
        self.close()
        self._conn = conn

    @property
    def gh(self) -> Any:
        if self.github is None:
            from tasker.core.github import GhCli

            self.github = GhCli()
        return self.github

    def now(self) -> str:
        return format_timestamp(self.clock())

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        with db.transaction(self.conn) as conn:
            yield conn
        self.wrote = True

    def finish(self) -> None:
        if self.wrote:
            for hook in self.after_write:
                hook(self)
        self.close()

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def require(self, condition: bool, message: str) -> None:
        if not condition:
            raise UsageError(message)
