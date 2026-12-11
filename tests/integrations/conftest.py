from collections.abc import Callable
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def bin_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "bin"
    path.mkdir()
    monkeypatch.setenv("PATH", str(path))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    return path


@pytest.fixture
def add_command(bin_dir: Path) -> Callable[[str], Path]:
    def add(name: str) -> Path:
        command = bin_dir / name
        command.write_text("#!/bin/sh\n")
        command.chmod(0o755)
        return command

    return add
