import shutil
from pathlib import Path

import pytest


@pytest.fixture
def app_repo(make_git_repo) -> Path:
    return make_git_repo("app", remotes={"origin": "git@github.com:me/app.git"}).resolve()


@pytest.fixture
def central(initialized: Path) -> Path:
    return initialized.resolve() / "projects" / "app"


@pytest.fixture
def only_git_on_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "git").symlink_to(shutil.which("git"))
    monkeypatch.setenv("PATH", str(bin_dir))


@pytest.fixture(autouse=True)
def _github(logged_in_github: None) -> None:
    pass
