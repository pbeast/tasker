import json
import subprocess
from pathlib import Path

import pytest

from tasker.core import github
from tasker.core.errors import ExternalError
from tasker.core.github import GhCli


class Runner:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.results: list[tuple[str, int, str]] = []

    def queue(self, stdout: str = "", returncode: int = 0, stderr: str = "") -> None:
        self.results.append((stdout, returncode, stderr))

    def __call__(self, args, **kwargs):
        self.calls.append(list(args))
        stdout, returncode, stderr = self.results.pop(0) if self.results else ("", 0, "")
        return subprocess.CompletedProcess(args, returncode, stdout, stderr)


@pytest.fixture
def runner(monkeypatch) -> Runner:
    fake = Runner()
    monkeypatch.setattr(github.subprocess, "run", fake)
    return fake


def query_of(call: list[str]) -> str:
    return next(arg for arg in call if arg.startswith("query="))


def test_issue_view(runner):
    runner.queue(
        json.dumps(
            {
                "number": 7,
                "title": "Crash",
                "body": None,
                "labels": [{"id": "x", "name": "bug"}, {"id": "y", "name": "ui"}],
                "state": "OPEN",
                "url": "https://github.com/acme/widget/issues/7",
            }
        )
    )
    issue = GhCli().issue_view("acme/widget", 7)
    assert runner.calls == [
        ["gh", "issue", "view", "7", "--repo", "acme/widget", "--json", "number,title,body,labels,state,url"]
    ]
    assert issue == {
        "number": 7,
        "title": "Crash",
        "body": "",
        "labels": ["bug", "ui"],
        "state": "OPEN",
        "url": "https://github.com/acme/widget/issues/7",
    }


def test_issue_create(runner):
    runner.queue("\nCreating issue in acme/widget\n\nhttps://github.com/acme/widget/issues/42\n")
    created = GhCli().issue_create("acme/widget", "Title", "Body", ["bug", "ui"])
    assert runner.calls == [
        [
            "gh",
            "issue",
            "create",
            "--repo",
            "acme/widget",
            "--title",
            "Title",
            "--body",
            "Body",
            "--label",
            "bug",
            "--label",
            "ui",
        ]
    ]
    assert created == {"number": 42, "url": "https://github.com/acme/widget/issues/42"}


def test_issue_create_unexpected_output(runner):
    runner.queue("done\n")
    with pytest.raises(ExternalError, match="Unexpected output"):
        GhCli().issue_create("acme/widget", "Title", "", [])


def test_issue_close(runner):
    GhCli().issue_close("acme/widget", 7, comment="Not needed")
    GhCli().issue_close("acme/widget", 8)
    assert runner.calls == [
        ["gh", "issue", "close", "7", "--repo", "acme/widget", "--reason", "not planned", "--comment", "Not needed"],
        ["gh", "issue", "close", "8", "--repo", "acme/widget", "--reason", "not planned"],
    ]


def test_failure_includes_stderr(runner):
    runner.queue("", 1, "GraphQL: Could not resolve to an issue (repository.issue)\n")
    with pytest.raises(ExternalError, match="Could not resolve to an issue") as error:
        GhCli().issue_view("acme/widget", 9)
    assert error.value.exit_code == 6


def test_invalid_json(runner):
    runner.queue("not json")
    with pytest.raises(ExternalError, match="Unexpected output"):
        GhCli().issue_view("acme/widget", 9)


def test_missing_gh(monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError("gh")

    monkeypatch.setattr(github.subprocess, "run", missing)
    with pytest.raises(ExternalError, match="not installed"):
        GhCli().issue_close("acme/widget", 1)
    assert GhCli().auth_status() == (False, "gh is not installed or not on PATH.")


def test_states_one_query_per_repository(runner):
    runner.queue(json.dumps({"data": {"repository": {"r0": {"state": "OPEN"}, "r1": {"state": "MERGED"}}}}))
    runner.queue(json.dumps({"data": {"repository": {"r0": {"state": "CLOSED"}}}}))
    states = GhCli().states(
        [("issue", "acme/widget", 1), ("pr", "acme/widget", 2), ("issue", "acme/widget", 1), ("issue", "acme/other", 3)]
    )
    assert states == {
        ("issue", "acme/widget", 1): "OPEN",
        ("pr", "acme/widget", 2): "MERGED",
        ("issue", "acme/other", 3): "CLOSED",
    }
    assert len(runner.calls) == 2
    first, second = runner.calls
    assert first[:3] == ["gh", "api", "graphql"]
    assert "-f" in first and "owner=acme" in first and "name=widget" in first and "name=other" in second
    assert "r0: issue(number: 1) { state }" in query_of(first)
    assert "r1: pullRequest(number: 2) { state }" in query_of(first)
    assert "repository(owner: $owner, name: $name)" in query_of(first)
    assert "r0: issue(number: 3) { state }" in query_of(second)


def test_states_unknown_numbers_are_missing(runner):
    payload = {
        "data": {"repository": {"r0": {"state": "OPEN"}, "r1": None}},
        "errors": [{"type": "NOT_FOUND", "path": ["repository", "r1"], "message": "Could not resolve"}],
    }
    runner.queue(json.dumps(payload), 1, "gh: Could not resolve")
    runner.queue(json.dumps({"data": {"repository": None}, "errors": [{"type": "NOT_FOUND"}]}), 1, "gh: no repo")
    states = GhCli().states([("issue", "acme/widget", 1), ("issue", "acme/widget", 99), ("pr", "acme/gone", 1)])
    assert states == {("issue", "acme/widget", 1): "OPEN"}


def test_states_other_errors_raise(runner):
    runner.queue("", 1, "HTTP 401: Bad credentials")
    with pytest.raises(ExternalError, match="Bad credentials"):
        GhCli().states([("issue", "acme/widget", 1)])
    runner.queue(json.dumps({"data": None, "errors": [{"type": "RATE_LIMITED", "message": "slow down"}]}), 1, "x")
    with pytest.raises(ExternalError):
        GhCli().states([("issue", "acme/widget", 1)])


def test_states_without_refs(runner):
    assert GhCli().states([]) == {}
    assert runner.calls == []


def test_repo_create_and_clone(runner, tmp_path: Path):
    runner.queue("https://github.com/acme/new\n")
    assert GhCli().repo_create("acme/new") == "https://github.com/acme/new"
    runner.queue("https://github.com/acme/open\n")
    GhCli().repo_create("acme/open", private=False)
    GhCli().repo_clone("acme/new", tmp_path / "new")
    assert runner.calls == [
        ["gh", "repo", "create", "acme/new", "--private"],
        ["gh", "repo", "create", "acme/open", "--public"],
        ["gh", "repo", "clone", "acme/new", str(tmp_path / "new")],
    ]


def test_auth_status(runner):
    runner.queue("github.com\n  ✓ Logged in to github.com account someone\n")
    assert GhCli().auth_status() == (True, "github.com\n  ✓ Logged in to github.com account someone")
    runner.queue("", 1, "You are not logged into any GitHub hosts.")
    assert GhCli().auth_status() == (False, "You are not logged into any GitHub hosts.")
    assert runner.calls[0] == ["gh", "auth", "status", "--hostname", "github.com"]


def test_issue_list(runner):
    runner.queue(
        json.dumps(
            [
                {
                    "number": 7,
                    "title": "Crash",
                    "labels": [{"id": "x", "name": "bug"}],
                    "url": "https://github.com/acme/widget/issues/7",
                },
                {"number": 5, "title": "Docs", "labels": None, "url": "https://github.com/acme/widget/issues/5"},
            ]
        )
    )
    found = GhCli().issue_list("acme/widget", limit=50)
    assert runner.calls == [
        [
            "gh",
            "issue",
            "list",
            "--repo",
            "acme/widget",
            "--state",
            "open",
            "--limit",
            "50",
            "--json",
            "number,title,labels,url",
        ]  # fmt: skip
    ]
    assert found == [
        {"number": 7, "title": "Crash", "labels": ["bug"], "url": "https://github.com/acme/widget/issues/7"},
        {"number": 5, "title": "Docs", "labels": [], "url": "https://github.com/acme/widget/issues/5"},
    ]
