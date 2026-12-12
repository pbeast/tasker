import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from tasker.core.context import Context
from tasker.core.models import Project
from tasker.core.projects import attach_repository, create_project


@pytest.fixture
def project(ctx: Context) -> Project:
    return create_project(ctx, "app")


@pytest.fixture
def clone(ctx: Context, project: Project, make_git_repo: Callable[..., Path]) -> Path:
    path = make_git_repo("app", remotes={"origin": "git@github.com:me/app.git"}).resolve()
    attach_repository(ctx, project, path=path)
    return path


@pytest.fixture
def central(data_root: Path) -> Path:
    return data_root.resolve() / "projects" / "app"


@pytest.fixture
def only_git_on_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "git").symlink_to(shutil.which("git"))
    monkeypatch.setenv("PATH", str(bin_dir))


@pytest.fixture(autouse=True)
def _github(logged_in_github: None) -> None:
    pass
