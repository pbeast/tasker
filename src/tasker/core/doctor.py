import os
import sqlite3
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import timedelta
from pathlib import Path

from tasker.core import files, memory_seed, plans_migration
from tasker.core.backup import latest_snapshot
from tasker.core.context import Context
from tasker.core.errors import TaskerError
from tasker.core.links import check_clone, repair_clone
from tasker.core.models import Project
from tasker.core.updates import UpdateChecker
from tasker.integrations.install import detect

SNAPSHOT_MAX_AGE = timedelta(days=7)
# st_flags bit of a file whose content is not on disk (macOS `SF_DATALESS`, exposed by `stat` only since 3.13).
SF_DATALESS = 0x40000000
ONLINE_ONLY_LIMIT = 10
KEEP_ON_DEVICE_HINT = 'In Finder, set the data root folder to "Always keep on this device".'


@dataclass
class Check:
    name: str
    status: str
    message: str
    hint: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def check_database(ctx: Context, fix: bool) -> list[Check]:
    try:
        result = [row[0] for row in ctx.conn.execute("PRAGMA integrity_check")]
    except sqlite3.DatabaseError as error:
        return [Check("database", "error", f"{ctx.config.db_path}: {error}", "Restore a snapshot: `tasker restore`.")]
    if result != ["ok"]:
        return [
            Check(
                "database",
                "error",
                "Integrity check failed: " + "; ".join(result[:5]),
                "Restore a snapshot: `tasker restore`.",
            )
        ]
    return [Check("database", "ok", f"{ctx.config.db_path} passed the integrity check.")]


def check_data_format(ctx: Context, fix: bool) -> list[Check]:
    if not ctx.data_root.is_dir() or not files.marker_path(ctx.data_root).is_file():
        return []
    if plans_migration.mismatched(ctx):
        return [
            Check(
                "data format",
                "error",
                "The data folder is older than the database",
                "Was one restored without the other? Restore both from the same time: the database with "
                "`tasker restore`, or the data folder to match it. Plans are not migrated until then.",
            )
        ]
    if plans_migration.needed(ctx):
        return [
            Check(
                "data format",
                "warn",
                "Data migration required",
                "Run `tasker doctor --migrate`; any other command that opens the data also does it.",
            )
        ]
    return [Check("data format", "ok", "Up to date")]


def check_data_root(ctx: Context, fix: bool) -> list[Check]:
    root = ctx.data_root
    if not root.is_dir():
        return [Check("data root", "error", f"{root} does not exist.", "Restore the folder or run `tasker init`.")]
    if not os.access(root, os.W_OK):
        return [Check("data root", "error", f"{root} is not writable.", "Fix the folder permissions.")]
    if not files.marker_path(root).is_file():
        return [Check("data root", "error", f"{root} has no {files.MARKER}.", f"Run `tasker init {root}`.")]
    return [Check("data root", "ok", f"{root} is writable and has {files.MARKER}.")]


def _projects(ctx: Context) -> list[Project]:
    return [Project.from_row(row) for row in ctx.conn.execute("SELECT * FROM projects ORDER BY slug")]


def check_project_folders(ctx: Context, fix: bool) -> list[Check]:
    checks = []
    for project in _projects(ctx):
        inbox = files.project_plans_dir(ctx.data_root, project.slug)
        if not inbox.is_dir():
            if fix and ctx.data_root.is_dir():
                inbox.mkdir(parents=True)
                checks.append(Check("project folders", "ok", f"Created {inbox}."))
            else:
                checks.append(Check("project folders", "warn", f"{inbox} is missing.", "Run `tasker doctor --fix`."))
            continue
        waiting = [path.name for path in inbox.iterdir() if path.is_file() and not path.name.startswith(".")]
        if waiting:
            checks.append(
                Check(
                    "project folders",
                    "warn",
                    f"{project.slug}: plans in docs/plans that belong to no item: {', '.join(sorted(waiting))}.",
                    "Move each to its item with `tasker plan link <id> <file>`, or delete it.",
                )
            )
    return checks or [Check("project folders", "ok", "Every project has its plans inbox, and the inboxes are empty.")]


def check_memory(ctx: Context, fix: bool) -> list[Check]:
    pending = memory_seed.unconverted(ctx)
    if not pending:
        return [Check("memory", "ok", "Every project's context.md is converted into memories.")]
    return [
        Check(
            "memory",
            "warn",
            "context.md not converted into memories yet: " + ", ".join(entry["project"] for entry in pending),
            "Ask an agent to convert it (`tasker instructions memory`); `tasker memory unconverted` lists them.",
        )
    ]


def _known_paths(ctx: Context) -> list[tuple[Path, str, Project, bool]]:
    rows = ctx.conn.execute(
        "SELECT rp.path, r.label, r.project_id, rp.no_link FROM repo_paths rp "
        "JOIN repositories r ON r.id = rp.repository_id ORDER BY rp.path"
    ).fetchall()
    projects = {project.id: project for project in _projects(ctx)}
    return [(Path(row["path"]), row["label"], projects[row["project_id"]], bool(row["no_link"])) for row in rows]


def check_clones(ctx: Context, fix: bool) -> list[Check]:
    checks = []
    for path, label, project, no_link in _known_paths(ctx):
        name = f"clone {path}"
        if not path.is_dir():
            checks.append(
                Check(
                    name,
                    "warn",
                    f"Known path of {project.slug}/{label} no longer exists.",
                    "Run `tasker doctor --fix` to forget it (it asks first).",
                )
            )
            continue
        if no_link:
            checks.append(Check(name, "ok", "Links skipped (attached with --no-link)."))
            continue
        problems = check_clone(ctx, project, path)
        fixed = []
        if fix and ctx.data_root.is_dir() and any(problem["fixable"] for problem in problems):
            fixed = repair_clone(ctx, project, path)
            problems = check_clone(ctx, project, path)
        if problems:
            hint = (
                "Run `tasker doctor --fix`."
                if all(problem["fixable"] for problem in problems)
                else f"Fix it by hand or run `tasker project link-dirs -p {project.slug}`."
            )
            checks.append(Check(name, "warn", " ".join(problem["message"] for problem in problems), hint))
        elif fixed:
            checks.append(Check(name, "ok", "Fixed: " + ", ".join(fixed) + "."))
        else:
            checks.append(Check(name, "ok", f"Links of {project.slug} are in place."))
    return checks


def _workspace_files(ctx: Context) -> list[Path]:
    return [Path(row["path"]) for row in ctx.conn.execute("SELECT path FROM workspaces ORDER BY path")]


def check_workspaces(ctx: Context, fix: bool) -> list[Check]:
    return [
        Check(
            f"workspace {path}",
            "warn",
            "The workspace file no longer exists.",
            "Run `tasker doctor --fix` to forget it (it asks first).",
        )
        for path in _workspace_files(ctx)
        if not path.is_file()
    ]


def missing_paths(ctx: Context) -> dict[str, list[str]]:
    """Recorded clone paths and workspace files that no longer exist, for example after moving to a new machine."""
    return {
        "clones": [str(path) for path, *_ in _known_paths(ctx) if not path.is_dir()],
        "workspaces": [str(path) for path in _workspace_files(ctx) if not path.is_file()],
    }


def forget_paths(ctx: Context, paths: dict[str, list[str]]) -> None:
    with ctx.write() as conn:
        conn.executemany("DELETE FROM repo_paths WHERE path = ?", [(path,) for path in paths["clones"]])
        conn.executemany("DELETE FROM workspaces WHERE path = ?", [(path,) for path in paths["workspaces"]])


def check_snapshots(ctx: Context, fix: bool) -> list[Check]:
    latest = latest_snapshot(ctx.data_root)
    if latest is None:
        return [Check("snapshots", "warn", "No database snapshots.", "Run `tasker backup`.")]
    age = ctx.clock() - latest.created_at
    if age > SNAPSHOT_MAX_AGE:
        return [
            Check(
                "snapshots",
                "warn",
                f"The newest snapshot {latest.name} is {age.days} days old.",
                "Run `tasker backup`.",
            )
        ]
    return [Check("snapshots", "ok", f"The newest snapshot is {latest.name}.")]


def check_integrations(ctx: Context, fix: bool) -> list[Check]:
    checks = []
    for status in detect():
        name = f"integration {status.name}"
        if not status.installed:
            if status.detected:
                checks.append(
                    Check(name, "warn", f"{status.display} is not set up.", f"Run `tasker install {status.name}`.")
                )
        elif status.skill == "copy" and status.installed_version != status.current_version:
            checks.append(
                Check(
                    name,
                    "warn",
                    f"The {status.display} skill is version {status.installed_version}; tasker is "
                    f"{status.current_version}.",
                    f"Run `tasker install {status.name}`.",
                )
            )
        elif status.skill == "link" and status.installed_version is None:
            checks.append(
                Check(
                    name,
                    "warn",
                    f"The {status.display} skill links to another tasker checkout.",
                    f"Run `tasker install {status.name} --link`.",
                )
            )
        elif status.hooks == "partial":
            checks.append(
                Check(
                    name,
                    "warn",
                    f"The {status.display} session naming hooks are incomplete or outdated.",
                    f"Run `tasker install {status.name}`.",
                )
            )
        else:
            checks.append(Check(name, "ok", f"{status.display} is set up."))
    return checks


def is_online_only(path: Path) -> bool:
    try:
        return bool(getattr(os.lstat(path), "st_flags", 0) & SF_DATALESS)
    except FileNotFoundError:
        return False


def _online_only(folder: Path) -> list[Path]:
    """Online-only entries under `folder`; online-only folders are not listed, which would download them."""
    found = []
    pending = [folder]
    while pending:
        current = pending.pop()
        for entry in sorted(current.iterdir()):
            if is_online_only(entry):
                found.append(entry)
            elif entry.is_dir() and not entry.is_symlink():
                pending.append(entry)
    return sorted(found)


def check_cloud_storage(ctx: Context, fix: bool) -> list[Check]:
    cloud = (Path.home() / "Library" / "CloudStorage").resolve()
    root = ctx.data_root.resolve()
    if not root.is_relative_to(cloud) or not files.projects_dir(root).is_dir():
        return []
    offline = _online_only(files.projects_dir(root))
    if offline:
        listed = ", ".join(str(path.relative_to(root)) for path in offline[:ONLINE_ONLY_LIMIT])
        more = f" and {len(offline) - ONLINE_ONLY_LIMIT} more" if len(offline) > ONLINE_ONLY_LIMIT else ""
        return [
            Check(
                "cloud storage", "warn", f"{len(offline)} item(s) are online-only: {listed}{more}.", KEEP_ON_DEVICE_HINT
            )
        ]
    return [Check("cloud storage", "ok", "Every file under projects/ is downloaded.", KEEP_ON_DEVICE_HINT)]


def _auth_status(ctx: Context) -> tuple[bool, str]:
    try:
        return ctx.gh.auth_status()
    except TaskerError as error:
        return False, error.message


def check_github(ctx: Context, fix: bool) -> list[Check]:
    ok, text = _auth_status(ctx)
    if not ok:
        detail = text.splitlines()[-1].strip() if text.strip() else "not logged in"
        return [
            Check(
                "github",
                "warn",
                f"gh is not ready: {detail}",
                "Install the GitHub CLI and run `gh auth login`; tasker needs it only for GitHub commands.",
            )
        ]
    account = next((line.strip(" ✓-") for line in text.splitlines() if "Logged in" in line), "gh is logged in")
    return [Check("github", "ok", account)]


def check_updates(ctx: Context, fix: bool) -> list[Check]:
    checker = UpdateChecker.for_context(ctx)
    if not checker.enabled:
        return []
    update = checker.check(force=True)
    if update is None:
        return [Check("updates", "ok", f"tasker {checker.current} is the latest version known.")]
    return [
        Check(
            "updates",
            "warn",
            f"tasker {update.latest} is available; this is {update.current}.",
            f"Run `{update.command}`.",
        )
    ]


CheckFunction = Callable[[Context, bool], list[Check]]
CHECKS: list[CheckFunction] = [
    check_database,
    check_data_root,
    check_data_format,
    check_project_folders,
    check_memory,
    check_clones,
    check_workspaces,
    check_snapshots,
    check_integrations,
    check_cloud_storage,
    check_github,
    check_updates,
]


def run_checks(ctx: Context, fix: bool = False) -> list[Check]:
    if not ctx.initialized:
        return [
            Check("data root", "error", "Tasker is not initialized.", "Run `tasker init` in the data root folder."),
            *check_integrations(ctx, fix),
        ]
    results = []
    for check in CHECKS:
        try:
            results.extend(check(ctx, fix))
        except Exception as error:
            name = check.__name__.removeprefix("check_").replace("_", " ")
            results.append(Check(name, "error", f"The check failed: {error}"))
    return results
