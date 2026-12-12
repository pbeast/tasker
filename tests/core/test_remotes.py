import pytest

from tasker.core.errors import UsageError
from tasker.core.remotes import github_repo, normalize, repo_name, ssh_hostname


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
        ("git@gh-work:owner/repo.git", "github.com/owner/repo"),
        ("ssh://git@gh-work/owner/repo.git", "github.com/owner/repo"),
        ("ssh://git@gh443:443/owner/repo.git", "github.com/owner/repo"),
        ("git@broken:owner/repo.git", "broken/owner/repo"),
        ("https://gh-work/owner/repo", "gh-work/owner/repo"),
        ("github.com/Owner/Repo", "github.com/owner/repo"),
        ("github.com/owner/repo.git", "github.com/owner/repo"),
        ("git.example.com/group/sub/repo", "git.example.com/group/sub/repo"),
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
        "github.com/owner",
        "localhost/owner/repo",
        "../owner/repo",
        "./github.com/owner/repo",
    ],
)
def test_normalize_rejects(url):
    with pytest.raises(UsageError):
        normalize(url)


def test_ssh_hostname_without_ssh(monkeypatch):
    monkeypatch.setenv("PATH", "/nonexistent")
    assert ssh_hostname("gh-work") == "gh-work"


def test_ssh_hostname_skips_known_hosts_and_options(tmp_path, monkeypatch):
    ssh = tmp_path / "bin" / "ssh"
    ssh.parent.mkdir()
    ssh.write_text("#!/bin/sh\necho hostname elsewhere.example.com\n")
    ssh.chmod(0o755)
    monkeypatch.setenv("PATH", str(ssh.parent))
    assert ssh_hostname("GitHub.com") == "GitHub.com"
    assert ssh_hostname("-oProxyCommand=x") == "-oProxyCommand=x"
    assert ssh_hostname("git.example.com") == "elsewhere.example.com"


def test_github_repo():
    assert github_repo("github.com/owner/repo") == "owner/repo"
    assert github_repo("gitlab.com/owner/repo") is None
    assert github_repo("github.com/a/b/c") is None


def test_repo_name():
    assert repo_name("github.com/owner/repo") == "repo"
    assert repo_name("gitlab.com/group/sub/tool") == "tool"
