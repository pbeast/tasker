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
def projects(make_project, make_repo) -> dict[str, int]:
    alpha = make_project("alpha", "Alpha")
    beta = make_project("beta", "Beta")
    make_repo(alpha, "widget", "github.com/acme/widget")
    make_repo(beta, "gadget", "github.com/acme/gadget")
    return {"alpha": alpha, "beta": beta}


@pytest.fixture
def run(cli, projects):
    def invoke(*args: str, input: str | None = None, code: int = 0):
        result = cli(*args, input=input)
        assert result.exit_code == code, result.stdout + result.stderr
        return result

    return invoke
