import re
from urllib.parse import urlsplit

from tasker.core.errors import UsageError

_SCHEMES = ("ssh", "git", "http", "https", "git+ssh", "ssh+git")
_SCP_LIKE = re.compile(r"^(?:[^@/\s]+@)?(?P<host>[^:/\s]+):(?P<path>[^\s]+)$")
_SEGMENT = re.compile(r"^[^\s/]+$")


def _invalid(url: str) -> UsageError:
    return UsageError(
        f"Not a git remote URL: {url!r}",
        hint="Use a form like https://github.com/owner/repo or git@github.com:owner/repo.git.",
    )


def normalize(url: str) -> str:
    """Return `host/owner/repo` for a git remote URL (SSH, scp-like, HTTPS, git protocol)."""
    text = url.strip()
    if "://" in text:
        try:
            parts = urlsplit(text)
            host = parts.hostname
        except ValueError:
            raise _invalid(url) from None
        if parts.scheme.lower() not in _SCHEMES or not host:
            raise _invalid(url)
        path = parts.path
    else:
        match = _SCP_LIKE.match(text)
        if not match:
            raise _invalid(url)
        host, path = match.group("host"), match.group("path")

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
