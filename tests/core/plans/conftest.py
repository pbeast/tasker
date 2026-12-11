from collections.abc import Callable
from pathlib import Path

import pytest

from tasker.core import files, items, plans
from tasker.core.context import Context
from tasker.core.models import Item


@pytest.fixture
def alpha(make_project) -> int:
    return make_project("alpha", "Alpha")


@pytest.fixture
def beta(make_project) -> int:
    return make_project("beta", "Beta")


@pytest.fixture
def alpha_plans(data_root: Path) -> Path:
    return files.project_plans_dir(data_root, "alpha")


@pytest.fixture
def beta_plans(data_root: Path) -> Path:
    return files.project_plans_dir(data_root, "beta")


@pytest.fixture
def write_plan() -> Callable[..., Path]:
    def write(home: Path, name: str, executed: bool = False, text: str = "plan\n") -> Path:
        folder = files.executed_dir(home) if executed else home
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        path.write_text(text, encoding="utf-8")
        return path

    return write


@pytest.fixture
def link() -> Callable[..., None]:
    def add(ctx: Context, item: Item, *names: str) -> None:
        for name in names:
            items.add_link(ctx, item.id, "plan", name)

    return add


@pytest.fixture
def link_missing(write_plan) -> Callable[..., None]:
    def add(ctx: Context, item: Item, name: str) -> None:
        path = write_plan(plans.plans_home(ctx, item), name)
        items.add_link(ctx, item.id, "plan", name)
        path.unlink()

    return add
