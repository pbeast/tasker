"""Checks GitHub for a newer tasker release, at most once per configured interval."""

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import tasker

CACHE_FILE = "update-check.json"
DISABLE_ENV = "TASKER_NO_UPDATE_CHECK"
LATEST_RELEASE_URL = "https://api.github.com/repos/pbeast/tasker/releases/latest"
FETCH_TIMEOUT = 1.5
UPGRADE_COMMAND = "uv tool upgrade tasker && tasker install"
INSTRUCTIONS = "Tell the user that a new tasker version is available; do not upgrade unless asked."
_VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
_TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def parse_version(text: str) -> tuple[int, int, int] | None:
    match = _VERSION.match(text.strip())
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


def is_newer(latest: str, current: str) -> bool:
    """False for anything that is not a plain X.Y.Z, and for an unknown current version (0.0.0)."""
    latest_version, current_version = parse_version(latest), parse_version(current)
    if latest_version is None or current_version is None or current_version == (0, 0, 0):
        return False
    return latest_version > current_version


def fetch_latest_release() -> str | None:
    """The tag of the latest GitHub release without its `v`, or None on any failure."""
    import urllib.request  # loads ssl and http.client; only needed when a check is due

    request = urllib.request.Request(
        LATEST_RELEASE_URL, headers={"Accept": "application/vnd.github+json", "User-Agent": "tasker-update-check"}
    )
    try:
        with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT) as response:
            tag = json.loads(response.read().decode("utf-8")).get("tag_name")
    except Exception:
        return None
    if not isinstance(tag, str) or parse_version(tag) is None:
        return None
    return tag.removeprefix("v")


@dataclass
class UpdateInfo:
    current: str
    latest: str

    @property
    def command(self) -> str:
        return UPGRADE_COMMAND

    @property
    def notice(self) -> str:
        return (
            f"notice: tasker {self.latest} is available (you have {self.current}). "
            f"Tell the user; upgrade with: {self.command}"
        )

    def to_dict(self) -> dict[str, str]:
        return {"current": self.current, "latest": self.latest, "command": self.command, "instructions": INSTRUCTIONS}


def _parse_time(value: Any) -> datetime | None:
    try:
        return datetime.strptime(value, _TIME_FORMAT).replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


@dataclass
class UpdateChecker:
    home: Path
    interval_minutes: int
    current: str
    env: Mapping[str, str]
    clock: Callable[[], datetime]
    fetch: Callable[[], str | None] | None = None

    @classmethod
    def for_context(cls, ctx: Any) -> "UpdateChecker":
        return cls(
            home=ctx.config.home,
            interval_minutes=ctx.config.updates.check_interval_minutes,
            current=tasker.__version__,
            env=ctx.env,
            clock=ctx.clock,
        )

    @property
    def enabled(self) -> bool:
        return self.interval_minutes > 0 and not self.env.get(DISABLE_ENV)

    @property
    def _path(self) -> Path:
        return self.home / CACHE_FILE

    @property
    def _interval(self) -> timedelta:
        return timedelta(minutes=self.interval_minutes)

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save(self, data: dict[str, Any]) -> None:
        try:
            self.home.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            tmp.replace(self._path)
        except OSError:
            pass

    def _due(self, value: Any) -> bool:
        moment = _parse_time(value)
        return moment is None or self.clock() - moment >= self._interval

    def _now(self) -> str:
        return self.clock().astimezone(UTC).strftime(_TIME_FORMAT)

    def check(self, force: bool = False) -> UpdateInfo | None:
        """A newer release, if one is known. Fetches when forced or when the interval has passed since the last try."""
        if not self.enabled:
            return None
        data = self._load()
        if force or self._due(data.get("checked_at")):
            latest = (self.fetch or fetch_latest_release)()
            data["checked_at"] = self._now()
            if latest is not None:
                data["latest"] = latest
            self._save(data)
        latest = data.get("latest")
        if isinstance(latest, str) and is_newer(latest, self.current):
            return UpdateInfo(current=self.current, latest=latest)
        return None

    def notice(self) -> str | None:
        """The notice line, at most once per interval; records that it was shown."""
        info = self.check()
        if info is None or not self._due(self._load().get("notified_at")):
            return None
        self.mark_notified()
        return info.notice

    def mark_notified(self) -> None:
        if not self.enabled:
            return
        data = self._load()
        data["notified_at"] = self._now()
        self._save(data)
