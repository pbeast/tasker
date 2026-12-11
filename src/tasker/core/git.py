import subprocess
from pathlib import Path

from tasker.core.errors import ExternalError


def _git(path: Path, *args: str) -> str | None:
    try:
        result = subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True, check=False)
    except FileNotFoundError:
        raise ExternalError("git is not installed or not on PATH.") from None
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def toplevel(path: Path) -> Path | None:
    output = _git(path, "rev-parse", "--show-toplevel")
    return Path(output).resolve() if output else None


def git_common_dir(path: Path) -> Path | None:
    output = _git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return Path(output).resolve() if output else None


def remotes(path: Path) -> dict[str, str]:
    """Configured URLs by remote name, `origin` first, then alphabetical; empty outside a git repository.

    Reads the configuration rather than `git remote -v`, so `insteadOf` rewrites (often to SSH host aliases) do not
    change the identity of a repository.
    """
    output = _git(path, "config", "--local", "--get-regexp", r"^remote\..*\.url$")
    found: dict[str, str] = {}
    for line in (output or "").splitlines():
        key, _, url = line.partition(" ")
        name = key.removeprefix("remote.").removesuffix(".url")
        found.setdefault(name, url)
    return {name: found[name] for name in sorted(found, key=lambda name: (name != "origin", name))}


def tracked_files(path: Path, pathspec: str) -> list[str]:
    output = _git(path, "ls-files", "-z", "--", pathspec)
    return [name for name in (output or "").split("\0") if name]


def root_commit(path: Path) -> str | None:
    output = _git(path, "rev-list", "--max-parents=0", "HEAD")
    return min(output.split()) if output else None
