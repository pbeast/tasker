import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tasker.core import updates
from tasker.core.updates import UpdateChecker, is_newer, parse_version

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


class FakeFetch:
    def __init__(self, result: str | None = "0.3.0") -> None:
        self.result = result
        self.calls = 0

    def __call__(self) -> str | None:
        self.calls += 1
        return self.result


def checker(home: Path, fetch: FakeFetch, *, now=NOW, current="0.2.0", interval=60, env=None) -> UpdateChecker:
    return UpdateChecker(
        home=home, interval_minutes=interval, current=current, env=env or {}, clock=lambda: now, fetch=fetch
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [("0.2.0", (0, 2, 0)), ("v1.10.3", (1, 10, 3)), ("1.2", None), ("0.2.0.dev1", None), ("", None)],
)
def test_parse_version(text, expected):
    assert parse_version(text) == expected


@pytest.mark.parametrize(
    ("latest", "current", "expected"),
    [
        ("0.3.0", "0.2.0", True),
        ("0.2.0", "0.2.0", False),
        ("0.1.9", "0.2.0", False),
        ("0.10.0", "0.9.0", True),
        ("garbage", "0.2.0", False),
        ("0.3.0", "0.0.0", False),
    ],
)
def test_is_newer(latest, current, expected):
    assert is_newer(latest, current) is expected


def test_check_fetches_once_per_interval(tmp_path):
    fetch = FakeFetch()
    info = checker(tmp_path, fetch).check()
    assert info is not None and info.latest == "0.3.0" and info.current == "0.2.0"
    assert "uv tool upgrade tasker" in info.command
    checker(tmp_path, fetch, now=NOW + timedelta(minutes=59)).check()
    assert fetch.calls == 1
    checker(tmp_path, fetch, now=NOW + timedelta(minutes=61)).check()
    assert fetch.calls == 2


def test_check_uses_cache_between_fetches(tmp_path):
    checker(tmp_path, FakeFetch("0.3.0")).check()
    info = checker(tmp_path, FakeFetch(None), now=NOW + timedelta(minutes=5)).check()
    assert info is not None and info.latest == "0.3.0"


def test_failed_fetch_keeps_previous_latest_and_waits(tmp_path):
    checker(tmp_path, FakeFetch("0.3.0")).check()
    failing = FakeFetch(None)
    later = NOW + timedelta(hours=2)
    info = checker(tmp_path, failing, now=later).check()
    assert info is not None and info.latest == "0.3.0"
    checker(tmp_path, failing, now=later + timedelta(minutes=1)).check()
    assert failing.calls == 1


def test_no_update_when_current_is_latest(tmp_path):
    assert checker(tmp_path, FakeFetch("0.2.0")).check() is None


def test_disabled_by_interval_zero_or_env(tmp_path):
    fetch = FakeFetch()
    assert checker(tmp_path, fetch, interval=0).check() is None
    assert checker(tmp_path, fetch, env={"TASKER_NO_UPDATE_CHECK": "1"}).check() is None
    assert fetch.calls == 0
    assert not (tmp_path / updates.CACHE_FILE).exists()


def test_force_fetches_inside_interval(tmp_path):
    fetch = FakeFetch()
    checker(tmp_path, fetch).check()
    checker(tmp_path, fetch).check(force=True)
    assert fetch.calls == 2


def test_corrupt_cache_is_ignored(tmp_path):
    (tmp_path / updates.CACHE_FILE).write_text("{not json", encoding="utf-8")
    assert checker(tmp_path, FakeFetch()).check() is not None


def test_notice_is_throttled(tmp_path):
    fetch = FakeFetch()
    first = checker(tmp_path, fetch).notice()
    assert first is not None
    assert first.startswith("notice: tasker 0.3.0 is available (you have 0.2.0). Tell the user;")
    assert checker(tmp_path, fetch, now=NOW + timedelta(minutes=30)).notice() is None
    assert checker(tmp_path, fetch, now=NOW + timedelta(minutes=61)).notice() is not None


def test_mark_notified_suppresses_notice(tmp_path):
    fetch = FakeFetch()
    checker(tmp_path, fetch).mark_notified()
    assert checker(tmp_path, fetch, now=NOW + timedelta(minutes=1)).notice() is None


def test_cache_file_content(tmp_path):
    checker(tmp_path, FakeFetch()).check()
    data = json.loads((tmp_path / updates.CACHE_FILE).read_text(encoding="utf-8"))
    assert data["latest"] == "0.3.0"
    assert data["checked_at"] == "2026-12-13T12:00:00Z"


def test_to_dict(tmp_path):
    info = checker(tmp_path, FakeFetch()).check()
    assert info.to_dict() == {
        "current": "0.2.0",
        "latest": "0.3.0",
        "command": updates.UPGRADE_COMMAND,
        "instructions": "Tell the user that a new tasker version is available; do not upgrade unless asked.",
    }


def test_config_updates_section(tmp_path):
    from tasker.core.config import Config, UpdatesSettings, load_config, save_config

    assert load_config(tmp_path).updates == UpdatesSettings(check_interval_minutes=60)
    config = Config(home=tmp_path)
    config.updates.check_interval_minutes = 0
    save_config(config)
    assert "[updates]\ncheck_interval_minutes = 0" in config.path.read_text(encoding="utf-8")
    assert load_config(tmp_path).updates.check_interval_minutes == 0
    config.updates.check_interval_minutes = 60
    save_config(config)
    assert "[updates]" not in config.path.read_text(encoding="utf-8")


def test_doctor_check_updates(ctx, monkeypatch):
    import tasker
    from tasker.core.doctor import check_updates

    assert check_updates(ctx, False) == []  # disabled by TASKER_NO_UPDATE_CHECK in tests
    ctx.env = {}
    monkeypatch.setattr(tasker, "__version__", "0.2.0")
    monkeypatch.setattr(updates, "fetch_latest_release", lambda: "0.3.0")
    [check] = check_updates(ctx, False)
    assert (check.status, check.message) == ("warn", "tasker 0.3.0 is available; this is 0.2.0.")
    assert check.hint == f"Run `{updates.UPGRADE_COMMAND}`."
    monkeypatch.setattr(updates, "fetch_latest_release", lambda: "0.2.0")
    [check] = check_updates(ctx, False)
    assert check.status == "ok"
