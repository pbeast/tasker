import os
import subprocess

import pytest

from tasker.core.errors import UsageError
from tasker.core.links import check_clone, link_clone, link_project, relink_renamed, repair_clone, unlink_clone
from tasker.core.projects import attach_repository, create_project, record_path, rename_project


def run_git(path, *args):
    return subprocess.run(["git", *args], cwd=path, check=True, capture_output=True, text=True).stdout.strip()


def exclude_lines(repo):
    return (repo / ".git" / "info" / "exclude").read_text().splitlines()


def actions(report):
    return {link["link"]: link["action"] for link in report["links"]}


def test_fresh_clone(ctx, project, clone, central):
    report = link_clone(ctx, project, clone)
    assert report["path"] == str(clone)
    assert report["status"] == "linked"
    assert actions(report) == {"docs/plans": "created", ".tasker": "created"}
    assert (clone / "docs" / "plans").is_symlink()
    assert (clone / "docs" / "plans").resolve() == central / "plans"
    assert (clone / ".tasker").resolve() == central
    assert (central / "plans").is_dir()
    assert report["moved"] == []
    assert report["tracked"] == []
    assert report["note"] is None
    assert report["exclude_added"] == ["/docs/plans", "/.tasker"]
    assert exclude_lines(clone)[-2:] == ["/docs/plans", "/.tasker"]
    assert run_git(clone, "status", "--porcelain") == ""


def test_link_from_subdirectory(ctx, project, clone):
    (clone / "src").mkdir()
    assert link_clone(ctx, project, clone / "src")["path"] == str(clone)
    assert (clone / "docs" / "plans").is_symlink()


def test_rerun_is_idempotent(ctx, project, clone):
    link_clone(ctx, project, clone)
    report = link_clone(ctx, project, clone)
    assert actions(report) == {"docs/plans": "unchanged", ".tasker": "unchanged"}
    assert report["exclude_added"] == []
    assert exclude_lines(clone).count("/docs/plans") == 1
    assert exclude_lines(clone).count("/.tasker") == 1


def test_exclude_appended_after_line_without_newline(ctx, project, clone):
    (clone / ".git" / "info" / "exclude").write_text("*.log")
    link_clone(ctx, project, clone)
    assert exclude_lines(clone) == ["*.log", "/docs/plans", "/.tasker"]


def test_missing_info_folder_is_created(ctx, project, clone):
    exclude = clone / ".git" / "info" / "exclude"
    exclude.unlink()
    exclude.parent.rmdir()
    link_clone(ctx, project, clone)
    assert exclude_lines(clone) == ["/docs/plans", "/.tasker"]


def test_real_directory_is_migrated(ctx, project, clone, central):
    plans = clone / "docs" / "plans"
    (plans / "research").mkdir(parents=True)
    (plans / "executed").mkdir()
    (plans / "design.md").write_text("design")
    (plans / "research" / "notes.md").write_text("notes")
    (plans / "executed" / "old.md").write_text("old")
    (plans / ".DS_Store").write_text("")
    (central / "plans" / "executed").mkdir()
    (central / "plans" / "executed" / "older.md").write_text("older")
    report = link_clone(ctx, project, clone)
    assert actions(report) == {"docs/plans": "migrated", ".tasker": "created"}
    assert sorted(report["moved"]) == ["design.md", "executed/old.md", "research"]
    assert plans.is_symlink()
    assert (central / "plans" / "design.md").read_text() == "design"
    assert (central / "plans" / "research" / "notes.md").read_text() == "notes"
    assert sorted(path.name for path in (central / "plans" / "executed").iterdir()) == ["old.md", "older.md"]
    assert not (central / "plans" / ".DS_Store").exists()


def test_collision_aborts_before_moving(ctx, project, clone, central):
    plans = clone / "docs" / "plans"
    (plans / "executed").mkdir(parents=True)
    (plans / "design.md").write_text("repo")
    (plans / "other.md").write_text("other")
    (plans / "executed" / "done.md").write_text("repo")
    (central / "plans" / "design.md").write_text("central")
    (central / "plans" / "executed").mkdir()
    (central / "plans" / "executed" / "done.md").write_text("central")
    with pytest.raises(UsageError) as error:
        link_clone(ctx, project, clone)
    assert error.value.candidates == [{"file": "design.md"}, {"file": "executed/done.md"}]
    assert not plans.is_symlink()
    assert sorted(path.name for path in plans.iterdir()) == ["design.md", "executed", "other.md"]
    assert not (central / "plans" / "other.md").exists()
    assert (central / "plans" / "design.md").read_text() == "central"
    assert not (clone / ".tasker").exists()


def test_tracked_files_are_reported(ctx, project, clone, central):
    plans = clone / "docs" / "plans"
    plans.mkdir(parents=True)
    (plans / "tracked.md").write_text("tracked")
    run_git(clone, "add", "docs/plans/tracked.md")
    run_git(clone, "commit", "-q", "-m", "Add plan")
    report = link_clone(ctx, project, clone)
    assert report["tracked"] == ["docs/plans/tracked.md"]
    assert "git rm -r --cached docs/plans" in report["note"]
    assert (central / "plans" / "tracked.md").read_text() == "tracked"
    assert run_git(clone, "ls-files", "docs/plans") == "docs/plans/tracked.md"
    assert link_clone(ctx, project, clone)["tracked"] == ["docs/plans/tracked.md"]


def test_foreign_symlink_is_refused(ctx, project, clone, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (clone / "docs").mkdir()
    (clone / "docs" / "plans").symlink_to(elsewhere)
    with pytest.raises(UsageError) as error:
        link_clone(ctx, project, clone)
    assert str(elsewhere.resolve()) in error.value.message
    assert (clone / "docs" / "plans").resolve() == elsewhere.resolve()
    assert not (clone / ".tasker").exists()


@pytest.mark.parametrize("kind", ["file", "dir"])
def test_real_tasker_entry_is_refused(ctx, project, clone, kind):
    target = clone / ".tasker"
    if kind == "file":
        target.write_text("x")
    else:
        target.mkdir()
    with pytest.raises(UsageError):
        link_clone(ctx, project, clone)
    assert not (clone / "docs" / "plans").exists()
    assert not target.is_symlink()


def test_not_a_git_repository(ctx, project, tmp_path):
    with pytest.raises(UsageError):
        link_clone(ctx, project, tmp_path)


def test_worktree_uses_common_exclude(ctx, project, clone, central):
    worktree = clone.parent / "app-feature"
    run_git(clone, "worktree", "add", "-q", "-b", "feature", str(worktree))
    report = link_clone(ctx, project, worktree)
    assert report["path"] == str(worktree.resolve())
    assert (worktree / "docs" / "plans").resolve() == central / "plans"
    assert exclude_lines(clone)[-2:] == ["/docs/plans", "/.tasker"]
    assert run_git(worktree, "status", "--porcelain") == ""
    assert link_clone(ctx, project, clone)["exclude_added"] == []
    assert exclude_lines(clone).count("/docs/plans") == 1


def test_link_project_reports_missing_and_failing_paths(ctx, project, clone, make_git_repo, tmp_path):
    repository = attach_repository(ctx, project, path=clone)
    record_path(ctx, repository.id, tmp_path / "gone")
    second = make_git_repo("second", remotes={"origin": "git@github.com:me/second.git"}).resolve()
    attach_repository(ctx, project, path=second)
    (second / ".tasker").write_text("x")
    reports = {report["path"]: report for report in link_project(ctx, project)}
    assert reports[str(clone)]["status"] == "linked"
    assert reports[str(tmp_path / "gone")]["status"] == "skipped"
    assert reports[str(second)]["status"] == "error"
    assert ".tasker" in reports[str(second)]["reason"]


def test_relink_after_rename(ctx, project, clone, data_root, make_git_repo):
    link_clone(ctx, project, clone)
    unlinked = make_git_repo("unlinked", remotes={"origin": "git@github.com:me/unlinked.git"}).resolve()
    attach_repository(ctx, project, path=unlinked)
    renamed = rename_project(ctx, "app", "renamed")
    assert check_clone(ctx, renamed, clone)[0]["problem"] == "foreign"
    reports = relink_renamed(ctx, renamed, "app")
    assert reports == [{"path": str(clone), "relinked": ["docs/plans", ".tasker"]}]
    new_folder = data_root.resolve() / "projects" / "renamed"
    assert (clone / "docs" / "plans").resolve() == new_folder / "plans"
    assert (clone / ".tasker").resolve() == new_folder
    assert not (unlinked / "docs").exists()
    assert check_clone(ctx, renamed, clone) == []


def test_relink_leaves_foreign_links(ctx, project, clone, tmp_path):
    (clone / "docs").mkdir()
    (clone / "docs" / "plans").symlink_to(tmp_path)
    renamed = rename_project(ctx, "app", "renamed")
    assert relink_renamed(ctx, renamed, "app") == []
    assert os.readlink(clone / "docs" / "plans") == str(tmp_path)


def test_check_clone(ctx, project, clone):
    problems = check_clone(ctx, project, clone)
    assert [(problem.get("link"), problem["problem"], problem["fixable"]) for problem in problems] == [
        ("docs/plans", "missing", True),
        (".tasker", "missing", True),
        (None, "exclude", True),
        (None, "exclude", True),
    ]
    link_clone(ctx, project, clone)
    assert check_clone(ctx, project, clone) == []


def test_check_clone_unfixable(ctx, project, clone, tmp_path):
    (clone / "docs" / "plans").mkdir(parents=True)
    (clone / ".tasker").symlink_to(tmp_path)
    problems = {problem.get("link"): problem for problem in check_clone(ctx, project, clone)}
    assert problems["docs/plans"]["problem"] == "directory"
    assert problems[".tasker"]["problem"] == "foreign"
    assert not any(problem["fixable"] for problem in problems.values() if problem.get("link"))


def test_repair_never_migrates(ctx, project, clone):
    (clone / "docs" / "plans").mkdir(parents=True)
    (clone / "docs" / "plans" / "keep.md").write_text("keep")
    fixed = repair_clone(ctx, project, clone)
    assert fixed == [".tasker created", "exclude /docs/plans added", "exclude /.tasker added"]
    assert (clone / "docs" / "plans" / "keep.md").read_text() == "keep"
    assert [problem["problem"] for problem in check_clone(ctx, project, clone)] == ["directory"]


def test_other_project_links_independent(ctx, project, clone, make_git_repo, central):
    other = create_project(ctx, "other")
    repo = make_git_repo("tool", remotes={"origin": "git@github.com:me/tool.git"}).resolve()
    attach_repository(ctx, other, path=repo)
    link_clone(ctx, other, repo)
    assert (repo / "docs" / "plans").resolve() == central.parent / "other" / "plans"


def test_unlink_clone_removes_own_links(ctx, project, clone, central):
    link_clone(ctx, project, clone)
    assert unlink_clone(ctx, project, clone) == ["docs/plans", ".tasker"]
    assert not (clone / "docs" / "plans").is_symlink()
    assert not (clone / ".tasker").is_symlink()
    assert (clone / "README.md").exists()
    assert (central / "plans").is_dir()


def test_unlink_clone_keeps_foreign_and_real_dirs(ctx, project, clone):
    other = create_project(ctx, "other")
    link_clone(ctx, other, clone)
    (clone / ".tasker").unlink()
    (clone / ".tasker").mkdir()
    assert unlink_clone(ctx, project, clone) == []
    assert (clone / "docs" / "plans").is_symlink()
    assert (clone / ".tasker").is_dir()


def test_unlink_clone_missing_folder(ctx, project, tmp_path):
    assert unlink_clone(ctx, project, tmp_path / "gone") == []
