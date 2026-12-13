import json
import re
import subprocess
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Protocol

from tasker.core.errors import ExternalError

StateRef = tuple[str, str, int]

_GRAPHQL_FIELDS = {"issue": "issue", "pr": "pullRequest"}
_ISSUE_URL = re.compile(r"/issues/(\d+)$")


class GitHub(Protocol):
    def issue_view(self, repo: str, number: int) -> dict[str, Any]: ...

    def issue_list(self, repo: str, limit: int = 200) -> list[dict[str, Any]]: ...

    def issue_create(self, repo: str, title: str, body: str, labels: Iterable[str]) -> dict[str, Any]: ...

    def issue_close(self, repo: str, number: int, reason: str = "not planned", comment: str | None = None) -> None: ...

    def states(self, refs: Iterable[StateRef]) -> dict[StateRef, str]: ...

    def repo_create(self, full_name: str, private: bool = True) -> str: ...

    def repo_clone(self, full_name: str, dest: Path) -> None: ...

    def auth_status(self) -> tuple[bool, str]: ...


def _failure(args: tuple[str, ...], result: subprocess.CompletedProcess[str]) -> ExternalError:
    message = (result.stderr or result.stdout).strip() or f"exit code {result.returncode}"
    return ExternalError(f"`gh {' '.join(args[:2])}` failed: {message}")


def _parse_json(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise ExternalError(f"Unexpected output from gh: {text.strip()[:200]!r}") from None


class GhCli:
    def __init__(self, executable: str = "gh") -> None:
        self.executable = executable

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        try:
            return subprocess.run(
                [self.executable, *args], capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL
            )
        except FileNotFoundError:
            raise ExternalError(
                "gh is not installed or not on PATH.",
                hint="Install GitHub CLI (https://cli.github.com) and run `gh auth login`.",
            ) from None

    def _gh(self, *args: str) -> str:
        result = self._run(*args)
        if result.returncode != 0:
            raise _failure(args, result)
        return result.stdout

    def issue_view(self, repo: str, number: int) -> dict[str, Any]:
        output = self._gh("issue", "view", str(number), "--repo", repo, "--json", "number,title,body,labels,state,url")
        data = _parse_json(output)
        return {
            "number": data["number"],
            "title": data["title"],
            "body": data.get("body") or "",
            "labels": [label["name"] for label in data.get("labels") or []],
            "state": data["state"],
            "url": data["url"],
        }

    def issue_list(self, repo: str, limit: int = 200) -> list[dict[str, Any]]:
        """Open issues of `repo`, most recent first."""
        output = self._gh(
            "issue",
            "list",
            "--repo",
            repo,
            "--state",
            "open",
            "--limit",
            str(limit),
            "--json",
            "number,title,labels,url",
        )
        return [
            {
                "number": entry["number"],
                "title": entry["title"],
                "labels": [label["name"] for label in entry.get("labels") or []],
                "url": entry["url"],
            }
            for entry in _parse_json(output)
        ]

    def issue_create(self, repo: str, title: str, body: str, labels: Iterable[str]) -> dict[str, Any]:
        args = ["issue", "create", "--repo", repo, "--title", title, "--body", body]
        for label in labels:
            args += ["--label", label]
        lines = self._gh(*args).strip().splitlines()
        url = lines[-1].strip() if lines else ""
        match = _ISSUE_URL.search(url)
        if not match:
            raise ExternalError(f"Unexpected output from `gh issue create`: {url!r}")
        return {"number": int(match.group(1)), "url": url}

    def issue_close(self, repo: str, number: int, reason: str = "not planned", comment: str | None = None) -> None:
        args = ["issue", "close", str(number), "--repo", repo, "--reason", reason]
        if comment:
            args += ["--comment", comment]
        self._gh(*args)

    def _graphql(self, query: str, **variables: str) -> dict[str, Any]:
        args = ["api", "graphql", "-f", f"query={query}"]
        for name, value in variables.items():
            args += ["-f", f"{name}={value}"]
        result = self._run(*args)
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError:
            payload = None
        if result.returncode == 0 and isinstance(payload, dict):
            return payload.get("data") or {}
        # gh exits non-zero on partial errors; unknown numbers and repositories still return the other fields.
        if (
            isinstance(payload, dict)
            and "data" in payload
            and all(error.get("type") == "NOT_FOUND" for error in payload.get("errors") or [])
        ):
            return payload["data"] or {}
        raise _failure(tuple(args), result)

    def states(self, refs: Iterable[StateRef]) -> dict[StateRef, str]:
        by_repo: dict[str, list[tuple[str, int]]] = {}
        for kind, repo, number in refs:
            entries = by_repo.setdefault(repo, [])
            if (kind, number) not in entries:
                entries.append((kind, number))
        found: dict[StateRef, str] = {}
        for repo, entries in by_repo.items():
            owner, name = repo.split("/", 1)
            fields = " ".join(
                f"r{index}: {_GRAPHQL_FIELDS[kind]}(number: {int(number)}) {{ state }}"
                for index, (kind, number) in enumerate(entries)
            )
            query = (
                f"query($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {fields} }} }}"
            )
            repository = self._graphql(query, owner=owner, name=name).get("repository") or {}
            for index, (kind, number) in enumerate(entries):
                node = repository.get(f"r{index}")
                if node and node.get("state"):
                    found[(kind, repo, number)] = node["state"]
        return found

    def repo_create(self, full_name: str, private: bool = True) -> str:
        output = self._gh("repo", "create", full_name, "--private" if private else "--public").strip()
        lines = output.splitlines()
        return lines[-1].strip() if lines else f"https://github.com/{full_name}"

    def repo_clone(self, full_name: str, dest: Path) -> None:
        self._gh("repo", "clone", full_name, str(dest))

    def auth_status(self) -> tuple[bool, str]:
        try:
            result = self._run("auth", "status", "--hostname", "github.com")
        except ExternalError as error:
            return False, error.message
        return result.returncode == 0, (result.stdout + result.stderr).strip()
