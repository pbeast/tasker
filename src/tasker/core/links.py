import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from tasker.core import files, git
from tasker.core.context import Context
from tasker.core.errors import TaskerError, UsageError
from tasker.core.init import IGNORED_ENTRIES
from tasker.core.models import Project

PLANS_LINK = "docs/plans"
PROJECT_LINK = ".tasker"
EXCLUDE_ENTRIES = ("/docs/plans", "/.tasker")
FIXABLE = ("missing", "stale")


@dataclass
class LinkState:
    name: str
    path: Path
    target: Path
    state: str
    current: Path | None = None

    def describe(self) -> str:
        if self.state == "missing":
            return f"{self.name} link is missing."
        if self.state in ("foreign", "stale"):
            return f"{self.name} points to {self.current} instead of {self.target}."
        if self.state == "directory":
            return f"{self.name} is a real directory, not a link to {self.target}."
        if self.state == "file":
            return f"{self.name} is a file, not a link to {self.target}."
        return f"{self.name} links to {self.target}."


def _toplevel(path: Path) -> Path:
    top = git.toplevel(Path(path))
    if top is None:
        raise UsageError(f"{path} is not inside a git repository.")
    return top


def _link_target(link: Path) -> Path:
    return (link.parent / os.readlink(link)).resolve()


def _targets(ctx: Context, slug: str) -> dict[str, Path]:
    return {
        PLANS_LINK: files.project_plans_dir(ctx.data_root, slug),
        PROJECT_LINK: files.project_dir(ctx.data_root, slug),
    }


def inspect_links(ctx: Context, project: Project, top: Path, previous_slug: str | None = None) -> list[LinkState]:
    previous = _targets(ctx, previous_slug) if previous_slug else {}
    states = []
    for name, target in _targets(ctx, project.slug).items():
        path = top / name
        current = None
        if path.is_symlink():
            current = _link_target(path)
            if current == target.resolve():
                state = "ok"
            elif name in previous and current == previous[name].resolve():
                state = "stale"
            else:
                state = "foreign"
        elif path.is_dir():
            state = "directory"
        elif path.exists():
            state = "file"
        else:
            state = "missing"
        states.append(LinkState(name, path, target, state, current))
    return states


def _exclude_file(top: Path) -> Path:
    common = git.git_common_dir(top)
    if common is None:
        raise UsageError(f"{top} is not inside a git repository.")
    return common / "info" / "exclude"


def _missing_excludes(exclude: Path) -> list[str]:
    present = (
        {line.strip() for line in exclude.read_text(encoding="utf-8").splitlines()} if exclude.is_file() else set()
    )
    return [entry for entry in EXCLUDE_ENTRIES if entry not in present]


def _add_excludes(top: Path) -> list[str]:
    exclude = _exclude_file(top)
    missing = _missing_excludes(exclude)
    if missing:
        exclude.parent.mkdir(parents=True, exist_ok=True)
        text = exclude.read_text(encoding="utf-8") if exclude.is_file() else ""
        if text and not text.endswith("\n"):
            text += "\n"
        exclude.write_text(text + "".join(f"{entry}\n" for entry in missing), encoding="utf-8")
    return missing


def _ensure_central(ctx: Context, project: Project) -> None:
    if not ctx.data_root.is_dir():
        raise UsageError(f"The data root {ctx.data_root} does not exist.", hint="Run `tasker doctor`.")
    files.executed_dir(files.project_plans_dir(ctx.data_root, project.slug)).mkdir(parents=True, exist_ok=True)


def _plan_moves(source: Path, target: Path, root: Path, moves: list[tuple[Path, Path]], collisions: list[str]) -> None:
    """Merge `source` into `target`: folders present on both sides are merged, any other existing name collides."""
    for entry in sorted(source.iterdir()):
        if entry.name in IGNORED_ENTRIES:
            continue
        destination = target / entry.name
        if entry.is_dir() and not entry.is_symlink() and destination.is_dir() and not destination.is_symlink():
            _plan_moves(entry, destination, root, moves, collisions)
        elif destination.exists() or destination.is_symlink():
            collisions.append(entry.relative_to(root).as_posix())
        else:
            moves.append((entry, destination))


def _migrate(source: Path, target: Path) -> list[str]:
    moves: list[tuple[Path, Path]] = []
    collisions: list[str] = []
    _plan_moves(source, target, source, moves, collisions)
    if collisions:
        raise UsageError(
            f"Cannot move {source} into {target}: {len(collisions)} name(s) already exist there.",
            hint="Rename or remove the colliding files, then run the command again.",
            candidates=[{"file": name} for name in collisions],
        )
    moved = []
    for entry, destination in moves:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(entry, destination)
        moved.append(entry.relative_to(source).as_posix())
    shutil.rmtree(source)
    return moved


def _make_link(state: LinkState) -> str:
    if state.state == "ok":
        return "unchanged"
    if state.state == "stale":
        state.path.unlink()
        action = "relinked"
    else:
        action = "migrated" if state.state == "directory" else "created"
    state.path.parent.mkdir(parents=True, exist_ok=True)
    state.path.symlink_to(state.target, target_is_directory=True)
    return action


def _tracked_note(top: Path) -> str:
    return (
        f"These files stay in git's index of {top}; run `git rm -r --cached {PLANS_LINK}` there to stop tracking "
        "them. Their content is in the central plans folder."
    )


def link_clone(ctx: Context, project: Project, clone_path: Path) -> dict:
    top = _toplevel(clone_path)
    states = inspect_links(ctx, project, top)
    for state in states:
        if state.state in ("foreign", "file") or (state.state == "directory" and state.name != PLANS_LINK):
            raise UsageError(f"{state.path}: {state.describe()}", hint="Move or remove it, then run the command again.")
    _ensure_central(ctx, project)
    tracked = git.tracked_files(top, PLANS_LINK)
    moved = []
    for state in states:
        if state.state == "directory":
            moved = _migrate(state.path, state.target)
    links = [{"link": state.name, "target": str(state.target), "action": _make_link(state)} for state in states]
    set_no_link(ctx, top, False)
    return {
        "path": str(top),
        "status": "linked",
        "links": links,
        "moved": moved,
        "tracked": tracked,
        "note": _tracked_note(top) if tracked else None,
        "exclude_added": _add_excludes(top),
    }


def set_no_link(ctx: Context, clone_path: Path, no_link: bool) -> None:
    """Remember whether the user chose a clone without links, so that doctor neither warns about nor creates them."""
    key = str(Path(clone_path).resolve())
    row = ctx.conn.execute("SELECT no_link FROM repo_paths WHERE path = ?", (key,)).fetchone()
    if row is None or bool(row["no_link"]) == no_link:
        return
    with ctx.write() as conn:
        conn.execute("UPDATE repo_paths SET no_link = ? WHERE path = ?", (int(no_link), key))


def project_paths(ctx: Context, project: Project) -> list[Path]:
    rows = ctx.conn.execute(
        "SELECT rp.path FROM repo_paths rp JOIN repositories r ON r.id = rp.repository_id "
        "WHERE r.project_id = ? ORDER BY rp.path",
        (project.id,),
    )
    return [Path(row["path"]) for row in rows]


def link_project(ctx: Context, project: Project) -> list[dict]:
    reports = []
    for path in project_paths(ctx, project):
        if not path.is_dir():
            reports.append({"path": str(path), "status": "skipped", "reason": "The folder does not exist."})
            continue
        try:
            reports.append(link_clone(ctx, project, path))
        except TaskerError as error:
            reports.append({"path": str(path), "status": "error", "reason": error.message, "hint": error.hint})
    return reports


def relink_renamed(ctx: Context, project: Project, previous_slug: str) -> list[dict]:
    """Point the links that still lead to the folder of `previous_slug` at the project's folder."""
    reports = []
    for path in project_paths(ctx, project):
        top = git.toplevel(path)
        if top is None:
            continue
        relinked = []
        for state in inspect_links(ctx, project, top, previous_slug):
            if state.state == "stale":
                _make_link(state)
                relinked.append(state.name)
        if relinked:
            reports.append({"path": str(top), "relinked": relinked})
    return reports


def unlink_clone(ctx: Context, project: Project, clone_path: Path) -> list[str]:
    """Remove the links of a clone that point to the project's folders, or into a project folder that no longer exists
    (left by a rename); return the names removed."""
    if not Path(clone_path).is_dir():
        return []
    top = git.toplevel(Path(clone_path))
    if top is None:
        return []
    projects_root = files.projects_dir(ctx.data_root).resolve()
    removed = []
    for state in inspect_links(ctx, project, top):
        left_by_rename = (
            state.state == "foreign" and state.current.is_relative_to(projects_root) and not state.current.exists()
        )
        if state.state == "ok" or left_by_rename:
            state.path.unlink()
            removed.append(state.name)
    return removed


def check_clone(ctx: Context, project: Project, clone_path: Path) -> list[dict]:
    top = git.toplevel(Path(clone_path))
    if top is None:
        return [{"path": str(clone_path), "problem": "not_git", "message": "Not a git repository.", "fixable": False}]
    problems = [
        {
            "path": str(top),
            "link": state.name,
            "problem": state.state,
            "message": state.describe(),
            "fixable": state.state in FIXABLE,
        }
        for state in inspect_links(ctx, project, top)
        if state.state != "ok"
    ]
    exclude = _exclude_file(top)
    for entry in _missing_excludes(exclude):
        problems.append(
            {"path": str(top), "problem": "exclude", "message": f"{exclude} lacks {entry}.", "fixable": True}
        )
    return problems


def repair_clone(ctx: Context, project: Project, clone_path: Path) -> list[str]:
    """Create missing links and exclude entries; never migrates directories or replaces foreign links."""
    top = _toplevel(clone_path)
    _ensure_central(ctx, project)
    fixed = [
        f"{state.name} {_make_link(state)}" for state in inspect_links(ctx, project, top) if state.state in FIXABLE
    ]
    fixed += [f"exclude {entry} added" for entry in _add_excludes(top)]
    return fixed
