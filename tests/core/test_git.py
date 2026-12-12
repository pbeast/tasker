import shutil
import subprocess

import pytest

from tasker.core import git
from tasker.core.errors import ExternalError


def run_git(path, *args):
    return subprocess.run(["git", *args], cwd=path, check=True, capture_output=True, text=True).stdout.strip()


def test_toplevel_from_subdirectory(make_git_repo):
    repo = make_git_repo("app")
    sub = repo / "src" / "pkg"
    sub.mkdir(parents=True)
    assert git.toplevel(sub) == repo.resolve()


def test_outside_repository(tmp_path):
    folder = tmp_path / "plain"
    folder.mkdir()
    assert git.toplevel(folder) is None
    assert git.git_common_dir(folder) is None
    assert git.remotes(folder) == {}
    assert git.root_commit(folder) is None


def test_missing_path(tmp_path):
    assert git.toplevel(tmp_path / "missing") is None


def test_remotes_origin_first(make_git_repo):
    repo = make_git_repo(
        "app",
        remotes={
            "upstream": "https://github.com/up/app.git",
            "origin": "git@github.com:me/app.git",
            "backup": "https://example.com/me/app",
        },
    )
    assert list(git.remotes(repo).items()) == [
        ("origin", "git@github.com:me/app.git"),
        ("backup", "https://example.com/me/app"),
        ("upstream", "https://github.com/up/app.git"),
    ]


def test_remotes_ignore_instead_of_rewrites(make_git_repo):
    repo = make_git_repo("app", remotes={"origin": "git@github.com:me/app.git"})
    run_git(repo, "config", "url.git@work.github.com:.insteadOf", "git@github.com:")
    assert git.remotes(repo) == {"origin": "git@github.com:me/app.git"}


def test_root_commit(make_git_repo):
    repo = make_git_repo("app")
    assert git.root_commit(repo) == run_git(repo, "rev-list", "--max-parents=0", "HEAD")


def test_root_commit_picks_lexicographically_first(make_git_repo):
    repo = make_git_repo("app")
    run_git(repo, "checkout", "-q", "--orphan", "other")
    (repo / "other.txt").write_text("other\n")
    run_git(repo, "add", "other.txt")
    run_git(repo, "commit", "-q", "-m", "Other root")
    other_root = run_git(repo, "rev-parse", "HEAD")
    run_git(repo, "checkout", "-q", "main")
    main_root = run_git(repo, "rev-parse", "HEAD")
    run_git(repo, "merge", "-q", "--allow-unrelated-histories", "-m", "Merge", "other")
    assert git.root_commit(repo) == min(main_root, other_root)


def test_repository_without_commits(make_git_repo):
    repo = make_git_repo("empty", commit=False)
    assert git.toplevel(repo) == repo.resolve()
    assert git.root_commit(repo) is None


def test_worktree_shares_common_dir(make_git_repo, tmp_path):
    repo = make_git_repo("app", remotes={"origin": "https://github.com/me/app"})
    worktree = tmp_path / "app-feature"
    run_git(repo, "worktree", "add", "-q", "-b", "feature", str(worktree))
    assert git.toplevel(worktree) == worktree.resolve()
    assert git.git_common_dir(worktree) == git.git_common_dir(repo) == (repo / ".git").resolve()
    assert git.remotes(worktree) == git.remotes(repo)
    assert git.root_commit(worktree) == git.root_commit(repo)


def test_missing_git_raises(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert shutil.which("git") is None
    with pytest.raises(ExternalError):
        git.toplevel(tmp_path)
