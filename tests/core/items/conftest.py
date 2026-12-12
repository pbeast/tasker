from collections.abc import Callable

import pytest

from tasker.core.context import Context


@pytest.fixture
def make_repo(ctx: Context) -> Callable[..., int]:
    def make(project_id: int, label: str, remote: str | None = None) -> int:
        with ctx.write() as conn:
            cursor = conn.execute(
                "INSERT INTO repositories (project_id, canonical_remote, label, created_at) VALUES (?, ?, ?, ?)",
                (project_id, remote, label, ctx.now()),
            )
        return cursor.lastrowid

    return make


@pytest.fixture
def alpha(make_project) -> int:
    return make_project("alpha", "Alpha")


@pytest.fixture
def beta(make_project) -> int:
    return make_project("beta", "Beta")
