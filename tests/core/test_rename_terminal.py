import io
from pathlib import Path

import pytest

from tasker.core.session_name import rename_terminal


@pytest.fixture
def fake_bin(tmp_path: Path) -> Path:
    path = tmp_path / "fake-bin"
    path.mkdir()
    return path


@pytest.fixture
def log(tmp_path: Path) -> Path:
    return tmp_path / "calls.log"


def add_fake(bin_dir: Path, log: Path, name: str, exit_code: int = 0, stderr: str = "") -> None:
    script = bin_dir / name
    script.write_text(f'#!/bin/sh\necho "{name} $*" >> "{log}"\necho "{stderr}" >&2\nexit {exit_code}\n')
    script.chmod(0o755)


class FakeTty(io.StringIO):
    def close(self) -> None:
        """Keep the text readable after rename_terminal closes the stream."""


def no_tty():
    return None


def env_with(bin_dir: Path, **values: str) -> dict[str, str]:
    return {"PATH": f"{bin_dir}:/usr/bin:/bin", **values}


def test_rex_is_used_when_rex_block_is_set(fake_bin, log):
    add_fake(fake_bin, log, "rex")
    result = rename_terminal(env_with(fake_bin, REX_BLOCK="block:1"), "T-1 A", no_tty)
    assert result == {"via": "rex", "ok": True, "error": None}
    assert log.read_text() == "rex session rename T-1 A\n"


def test_cmux_comes_before_agterm(fake_bin, log):
    add_fake(fake_bin, log, "cmux")
    add_fake(fake_bin, log, "agtermctl")
    result = rename_terminal(env_with(fake_bin, CMUX_TAB_ID="t1", AGTERM_SESSION_ID="S1"), "T-1 A", no_tty)
    assert result["via"] == "cmux"
    assert log.read_text() == "cmux tab rename --name T-1 A\n"


def test_agterm_targets_its_session(fake_bin, log):
    add_fake(fake_bin, log, "agtermctl")
    result = rename_terminal(env_with(fake_bin, AGTERM_SESSION_ID="S1"), "T-1 A", no_tty)
    assert result["via"] == "agterm"
    assert log.read_text() == "agtermctl session rename T-1 A --target S1\n"


def test_missing_binary_falls_through_to_osc(fake_bin):
    tty = FakeTty()
    result = rename_terminal(env_with(fake_bin, REX_BLOCK="block:1"), "T-1 A", lambda: tty)
    assert result == {"via": "osc", "ok": True, "error": None}
    assert tty.getvalue() == "\x1b]2;T-1 A\x07"


def test_failing_command_reports_error(fake_bin, log):
    add_fake(fake_bin, log, "rex", exit_code=1, stderr="boom")
    result = rename_terminal(env_with(fake_bin, REX_BLOCK="block:1"), "T-1 A", no_tty)
    assert result["via"] == "rex"
    assert result["ok"] is False
    assert "boom" in result["error"]


def test_nothing_detected_returns_none(fake_bin):
    assert rename_terminal(env_with(fake_bin), "T-1 A", no_tty) is None
