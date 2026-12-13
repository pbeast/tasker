import pytest

import tasker
from tasker.core import updates


@pytest.fixture
def newer_release(monkeypatch):
    monkeypatch.delenv("TASKER_NO_UPDATE_CHECK")
    monkeypatch.setattr(tasker, "__version__", "0.2.0")
    calls = []

    def fetch():
        calls.append(1)
        return "0.3.0"

    monkeypatch.setattr(updates, "fetch_latest_release", fetch)
    return calls


NOTICE = "notice: tasker 0.3.0 is available (you have 0.2.0). Tell the user; upgrade with: "


def test_notice_on_stderr_once_per_interval(run, newer_release):
    first = run("list", "-p", "alpha", "--json")
    assert first.stderr.startswith(NOTICE)
    first.json()  # stdout stays valid JSON
    assert NOTICE not in run("list", "-p", "alpha").stderr
    assert len(newer_release) == 1


def test_notice_after_failed_command(run, newer_release):
    assert NOTICE in run("show", "T-99", code=3).stderr


def test_context_reports_update(run, newer_release):
    data = run("context", "-p", "alpha", "--json").json()
    assert data["update"] == {
        "current": "0.2.0",
        "latest": "0.3.0",
        "command": updates.UPGRADE_COMMAND,
        "instructions": updates.INSTRUCTIONS,
    }
    assert NOTICE not in run("list", "-p", "alpha").stderr


def test_context_text_reports_update(run, newer_release):
    text = run("context", "-p", "alpha").stdout
    assert "## tasker update\n\ntasker 0.3.0 is available (you have 0.2.0)." in text


def test_context_offline_skips_check(run, newer_release):
    assert run("context", "-p", "alpha", "--offline", "--json").json()["update"] is None


def test_interval_zero_disables(run, newer_release, isolated_env):
    (isolated_env / ".tasker" / "config.toml").write_text(
        (isolated_env / ".tasker" / "config.toml").read_text() + "\n[updates]\ncheck_interval_minutes = 0\n"
    )
    assert NOTICE not in run("list", "-p", "alpha").stderr
    assert newer_release == []


def test_no_notice_when_up_to_date(run, newer_release, monkeypatch):
    monkeypatch.setattr(tasker, "__version__", "0.3.0")
    assert "notice:" not in run("list", "-p", "alpha").stderr
