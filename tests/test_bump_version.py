import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "bump_version.py"
_spec = importlib.util.spec_from_file_location("bump_version", SCRIPT)
bump_version = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bump_version)

PYPROJECT = '[project]\nname = "tasker"\nversion = "0.1.0"\n\n[tool.ruff]\ntarget-version = "py312"\n'


@pytest.mark.parametrize(("kind", "expected"), [("major", "1.0.0"), ("minor", "0.2.0"), ("patch", "0.1.1")])
def test_bump(kind, expected):
    assert bump_version.bump("0.1.0", kind) == expected


def test_bump_resets_lower_parts():
    assert bump_version.bump("1.4.7", "minor") == "1.5.0"
    assert bump_version.bump("1.4.7", "major") == "2.0.0"


@pytest.mark.parametrize(
    ("text", "expected"),
    [('["minor", "bug"]', ["minor", "bug"]), ("[]", []), ("minor, docs", ["minor", "docs"]), ("", [])],
)
def test_parse_labels(text, expected):
    assert bump_version.parse_labels(text) == expected


def test_target():
    assert bump_version.target(["minor", "docs"], "0.1.0") == "0.2.0"
    assert bump_version.target(["docs"], "0.1.0") is None
    assert bump_version.target(["minor", "patch"], "0.1.0") is None


def test_read_and_write_version():
    assert bump_version.read_version(PYPROJECT) == "0.1.0"
    updated = bump_version.with_version(PYPROJECT, "0.2.0")
    assert bump_version.read_version(updated) == "0.2.0"
    assert 'target-version = "py312"' in updated


def test_real_pyproject_is_readable():
    assert bump_version.read_version(bump_version.PYPROJECT.read_text(encoding="utf-8"))


def test_check():
    assert bump_version.check(["minor"], "0.1.0", "0.2.0") is None
    assert "Add one of the labels" in bump_version.check([], "0.1.0", "0.1.0")
    assert "only one" in bump_version.check(["minor", "patch"], "0.1.0", "0.2.0")
    message = bump_version.check(["patch"], "0.1.0", "0.2.0")
    assert "needs 0.1.1" in message and "set 0.1.1" in message


@pytest.mark.parametrize(
    ("labels", "current", "files", "state"),
    [
        ([], "0.1.0", ["src/tasker/cli/app.py"], "pending"),
        (["patch"], "0.1.0", ["src/tasker/cli/app.py"], "pending"),
        (["patch"], "0.1.1", ["src/tasker/cli/app.py", "pyproject.toml"], "success"),
        (["patch", "minor"], "0.1.1", ["pyproject.toml"], "pending"),
        ([], "0.1.0", ["README.md", "docs/images/tui.svg", ".github/CODEOWNERS"], "success"),
        ([], "0.1.0", ["docs/tui.md", "src/docs/tui.md"], "pending"),
        ([], "0.1.0", [], "pending"),
    ],
)
def test_status(labels, current, files, state):
    assert bump_version.status(labels, "0.1.0", current, files)["state"] == state


def test_status_description_fits_github():
    status = bump_version.status(["patch"], "100.100.100", "100.100.100", ["src/x.py"])
    assert len(status["description"]) <= 140
