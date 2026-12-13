import subprocess
from collections.abc import Callable, Iterable
from pathlib import Path

import pytest

from tasker.cli import common
from tasker.core.context import Context
from tasker.core.errors import ExternalError


class FakeGitHub:
    def __init__(self) -> None:
        self.issues: dict[tuple[str, int], dict] = {}
        self.prs: dict[tuple[str, int], str] = {}
        self.calls: list[tuple] = []
        self.fail: set = set()
        self.next_number = 100
        self.created_repos: list[tuple[str, bool]] = []

    def add_issue(self, repo: str, number: int, title: str = "Issue", body: str = "", labels=(), state="OPEN"):
        self.issues[(repo, number)] = {
            "number": number,
            "title": title,
            "body": body,
            "labels": list(labels),
            "state": state,
            "url": f"https://github.com/{repo}/issues/{number}",
        }

    def add_pr(self, repo: str, number: int, state: str = "OPEN") -> None:
        self.prs[(repo, number)] = state

    def names(self) -> list[str]:
        return [call[0] for call in self.calls]

    def _call(self, name: str, *args) -> None:
        self.calls.append((name, *args))
        if any(key in (name, (name, *args[:2])) for key in self.fail):
            raise ExternalError(f"gh {name} failed")

    def issue_view(self, repo: str, number: int) -> dict:
        self._call("issue_view", repo, number)
        if (repo, number) not in self.issues:
            raise ExternalError(f"Could not resolve {repo}#{number}")
        return dict(self.issues[(repo, number)])

    def issue_list(self, repo: str, limit: int = 200) -> list[dict]:
        self._call("issue_list", repo, limit)
        found = [
            {key: issue[key] for key in ("number", "title", "labels", "url")}
            for (issue_repo, _), issue in self.issues.items()
            if issue_repo == repo and issue["state"] == "OPEN"
        ]
        return sorted(found, key=lambda issue: -issue["number"])[:limit]

    def issue_create(self, repo: str, title: str, body: str, labels: Iterable[str]) -> dict:
        self._call("issue_create", repo, title, body, list(labels))
        number = self.next_number
        self.next_number += 1
        self.add_issue(repo, number, title, body, labels)
        return {"number": number, "url": f"https://github.com/{repo}/issues/{number}"}

    def issue_close(self, repo: str, number: int, reason: str = "not planned", comment: str | None = None) -> None:
        self._call("issue_close", repo, number, reason, comment)
        self.issues[(repo, number)]["state"] = "CLOSED"

    def states(self, refs) -> dict:
        refs = list(refs)
        self._call("states", refs)
        found = {}
        for kind, repo, number in refs:
            if kind == "issue" and (repo, number) in self.issues:
                found[(kind, repo, number)] = self.issues[(repo, number)]["state"]
            elif kind == "pr" and (repo, number) in self.prs:
                found[(kind, repo, number)] = self.prs[(repo, number)]
        return found

    def repo_create(self, full_name: str, private: bool = True) -> str:
        self._call("repo_create", full_name, private)
        self.created_repos.append((full_name, private))
        return f"https://github.com/{full_name}"

    def repo_clone(self, full_name: str, dest: Path) -> None:
        self._call("repo_clone", full_name, dest)
        Path(dest).mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q", str(dest)], check=True)
        subprocess.run(
            ["git", "-C", str(dest), "remote", "add", "origin", f"https://github.com/{full_name}.git"], check=True
        )

    def auth_status(self) -> tuple[bool, str]:
        self._call("auth_status")
        return True, "Logged in to github.com"


@pytest.fixture
def fake_gh(ctx: Context) -> FakeGitHub:
    fake = FakeGitHub()
    ctx.github = fake

    def install(context: Context) -> None:
        context.github = fake

    common.context_setup.append(install)
    yield fake
    common.context_setup.remove(install)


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


@pytest.fixture
def widget(alpha, make_repo) -> int:
    return make_repo(alpha, "widget", "github.com/acme/widget")
