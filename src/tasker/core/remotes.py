import re
import subprocess
from functools import lru_cache
from urllib.parse import urlsplit

from tasker.core.errors import UsageError

_SCHEMES = ("ssh", "git", "http", "https", "git+ssh", "ssh+git")
_SCP_LIKE = re.compile(r"^(?:[^@/\s]+@)?(?P<host>[^:/\s]+):(?P<path>[^\s]+)$")
_SEGMENT = re.compile(r"^[^\s/]+$")
_NORMALIZED = re.compile(r"^(?P<host>(?:[a-z0-9-]+\.)+[a-z]{2,})/(?P<path>[^\s]+)$", re.IGNORECASE)
_SSH_SCHEMES = ("ssh", "git+ssh", "ssh+git")
_KNOWN_HOSTS = ("github.com", "gitlab.com", "bitbucket.org")
_SSH_OVER_HTTPS_PORT = {
    "ssh.github.com": "github.com",
    "altssh.gitlab.com": "gitlab.com",
    "altssh.bitbucket.org": "bitbucket.org",
}


def _invalid(url: str) -> UsageError:
    return UsageError(
        f"Not a git remote URL: {url!r}",
        hint="Use a form like https://github.com/owner/repo, git@github.com:owner/repo.git, or github.com/owner/repo.",
    )


@lru_cache
def ssh_hostname(host: str) -> str:
    """The real host of an SSH host alias from the user's SSH config; the host itself when it isn't an alias."""
    if host.lower() in _KNOWN_HOSTS or host.startswith("-"):
        return host
    try:
        result = subprocess.run(
            ["ssh", "-G", "--", host], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=5
        )
    except (OSError, subprocess.SubprocessError):
        return host
    resolved = next((line.split(None, 1)[1] for line in result.stdout.splitlines() if line.startswith("hostname ")), "")
    resolved = resolved.strip().lower() if result.returncode == 0 else ""
    return _SSH_OVER_HTTPS_PORT.get(resolved, resolved) or host


def normalize(url: str) -> str:
    """Return `host/owner/repo` for a git remote URL (SSH, scp-like, HTTPS, git protocol) or for `host/owner/repo`.

    SSH host aliases are resolved to the real host, so that `git@work-github:owner/repo` matches
    `https://github.com/owner/repo`.
    """
    text = url.strip()
    if "://" in text:
        try:
            parts = urlsplit(text)
            host = parts.hostname
        except ValueError:
            raise _invalid(url) from None
        if parts.scheme.lower() not in _SCHEMES or not host:
            raise _invalid(url)
        if parts.scheme.lower() in _SSH_SCHEMES:
            host = ssh_hostname(host)
        path = parts.path
    elif normalized := _NORMALIZED.match(text):
        host, path = normalized.group("host"), normalized.group("path")
    else:
        match = _SCP_LIKE.match(text)
        if not match:
            raise _invalid(url)
        host, path = ssh_hostname(match.group("host")), match.group("path")

    path = path.strip("/")
    if path.lower().endswith(".git"):
        path = path[:-4].rstrip("/")
    segments = path.split("/")
    if len(segments) < 2 or not all(_SEGMENT.match(segment) for segment in segments):
        raise _invalid(url)
    return f"{host}/{path}".lower()


def github_repo(canonical: str) -> str | None:
    host, _, path = canonical.partition("/")
    if host != "github.com" or path.count("/") != 1:
        return None
    return path


def repo_name(canonical: str) -> str:
    return canonical.rstrip("/").rsplit("/", 1)[-1]
