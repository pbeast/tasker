from pathlib import Path

import pytest


@pytest.fixture
def run(cli, initialized):
    for slug, name in (("alpha", "Alpha"), ("beta", "Beta")):
        assert cli("project", "new", slug, "--name", name).exit_code == 0

    def invoke(*args: str, code: int = 0):
        result = cli(*args)
        assert result.exit_code == code, result.stdout + result.stderr
        return result

    return invoke


@pytest.fixture
def alpha_plans(initialized: Path) -> Path:
    return initialized / "projects" / "alpha" / "plans"


@pytest.fixture
def beta_plans(initialized: Path) -> Path:
    return initialized / "projects" / "beta" / "plans"
