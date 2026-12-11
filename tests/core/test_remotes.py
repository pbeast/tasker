import pytest

from tasker.core.errors import UsageError
from tasker.core.remotes import github_repo, normalize, repo_name


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("git@github.com:Owner/Repo.git", "github.com/owner/repo"),
        ("git@github.com:owner/repo", "github.com/owner/repo"),
        ("github.com:owner/repo.git", "github.com/owner/repo"),
        ("ssh://git@github.com/owner/repo.git", "github.com/owner/repo"),
        ("ssh://git@github.com:2222/owner/repo", "github.com/owner/repo"),
        ("git+ssh://git@github.com/owner/repo.git", "github.com/owner/repo"),
        ("https://github.com/owner/repo.git", "github.com/owner/repo"),
        ("https://github.com/owner/repo", "github.com/owner/repo"),
        ("https://github.com/owner/repo/", "github.com/owner/repo"),
        ("https://github.com/owner/repo.git/", "github.com/owner/repo"),
        ("https://user@github.com/owner/repo.git", "github.com/owner/repo"),
        ("https://user:token@GitHub.com/Owner/Repo.git", "github.com/owner/repo"),
        ("https://github.com:443/owner/repo", "github.com/owner/repo"),
        ("http://git.example.com/owner/repo", "git.example.com/owner/repo"),
        ("git://git.example.com/owner/repo.git", "git.example.com/owner/repo"),
        ("https://gitlab.com/group/sub/repo.git", "gitlab.com/group/sub/repo"),
        ("git@gitlab.com:group/sub/repo.git", "gitlab.com/group/sub/repo"),
        ("  git@github.com:owner/repo.git\n", "github.com/owner/repo"),
    ],
)
def test_normalize(url, expected):
    assert normalize(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "",
        "repo",
        "../other/repo",
        "/srv/git/repo.git",
        "file:///srv/git/repo.git",
        "https://github.com/owner",
        "https://github.com/",
        "git@github.com:repo.git",
        "ftp://example.com/owner/repo",
        "github.com/owner/repo",
    ],
)
def test_normalize_rejects(url):
    with pytest.raises(UsageError):
        normalize(url)


def test_github_repo():
    assert github_repo("github.com/owner/repo") == "owner/repo"
    assert github_repo("gitlab.com/owner/repo") is None
    assert github_repo("github.com/a/b/c") is None


def test_repo_name():
    assert repo_name("github.com/owner/repo") == "repo"
    assert repo_name("gitlab.com/group/sub/tool") == "tool"
