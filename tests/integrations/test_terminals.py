import json
from pathlib import Path

import pytest

from tasker.core.errors import ExternalError
from tasker.core.work import WorkLaunch
from tasker.integrations.harnesses import get_harness
from tasker.integrations.terminals import detect_launcher, launcher_label, open_tab, tab_command


def tool(bin_dir: Path, name: str, script: str) -> None:
    path = bin_dir / name
    path.write_text("#!/bin/sh\n" + script)
    path.chmod(0o755)


@pytest.fixture
def bin_dir(tmp_path: Path) -> Path:
    path = tmp_path / "bin"
    path.mkdir()
    return path


def launch(prompt: str = "hi there", harness: str = "claude") -> WorkLaunch:
    chosen = get_harness(harness)
    argv = chosen.prompt_args(prompt)
    return WorkLaunch(item=None, harness=chosen, folder=Path("/work/x"), name="T-1 Fix", argv=argv)


def test_detect_order(bin_dir):
    tool(bin_dir, "rex", "")
    tool(bin_dir, "cmux", "")
    both = {"PATH": str(bin_dir), "REX_BLOCK": "b", "CMUX_TAB_ID": "t"}
    assert detect_launcher(both) == "rex"
    assert detect_launcher({"PATH": str(bin_dir), "CMUX_TAB_ID": "t"}) == "cmux"
    assert detect_launcher({"PATH": str(bin_dir)}) == "here"


def test_cmux_tui_terminal_is_detected(bin_dir):
    tool(bin_dir, "cmux", "")
    assert detect_launcher({"PATH": str(bin_dir), "CMUX_TUI_TERMINAL_ID": "term"}) == "cmux"


def test_rex_env_without_cli_runs_here(bin_dir):
    assert detect_launcher({"PATH": str(bin_dir), "REX_BLOCK": "b"}) == "here"


def test_labels():
    assert launcher_label("rex") == "a new Rex tab"
    assert launcher_label("cmux") == "a new cmux tab"
    assert launcher_label("here") == "this terminal"


def test_rex_command():
    work = launch()
    assert tab_command("rex", work, {}) == ["rex", "window", "new", "T-1 Fix", "-c", "/work/x", "--", *work.argv]


def test_rex_argv_keeps_prompt_as_one_element():
    prompt = 'a "b" $c\nd'
    assert tab_command("rex", launch(prompt), {})[-1] == prompt


def test_cmux_command(bin_dir):
    identify = json.dumps({"caller": {"found": True, "pane": "pane_7"}})
    tool(bin_dir, "cmux", f"echo '{identify}'\n")
    work = launch(harness="copilot")
    assert tab_command("cmux", work, {"PATH": str(bin_dir)}) == [
        "cmux", "agent", "start", "T-1 Fix", "--cwd", "/work/x", "--harness", "copilot", "--cmd", "copilot",
        "--pane", "pane_7", "--focus", "--no-wait", "--", "-i", "hi there",
    ]  # fmt: skip


def test_cmux_without_pane_splits(bin_dir):
    tool(bin_dir, "cmux", 'echo \'{"caller": {"found": false}}\'\n')
    assert "--pane" not in tab_command("cmux", launch(), {"PATH": str(bin_dir)})


def test_open_tab_runs_the_command(bin_dir, tmp_path):
    log = tmp_path / "argv"
    tool(bin_dir, "rex", f'for a in "$@"; do printf "%s\\n" "$a" >> "{log}"; done\n')
    open_tab("rex", launch(), {"PATH": str(bin_dir)})
    assert log.read_text().splitlines()[:3] == ["window", "new", "T-1 Fix"]


def test_open_tab_failure_raises(bin_dir):
    tool(bin_dir, "rex", "echo boom >&2\nexit 1\n")
    with pytest.raises(ExternalError) as error:
        open_tab("rex", launch(), {"PATH": str(bin_dir)})
    assert "boom" in error.value.message


def test_cmux_pane_must_be_a_string(bin_dir):
    tool(bin_dir, "cmux", 'echo \'{"caller": {"found": true, "pane": {"id": 7}}}\'\n')
    assert "--pane" not in tab_command("cmux", launch(), {"PATH": str(bin_dir)})
