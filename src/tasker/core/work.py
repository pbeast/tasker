"""Starting a coding agent on an item: the prompt, the folder, the harness, and the tab name, resolved up front."""

from dataclasses import dataclass
from pathlib import Path

from tasker.core import items
from tasker.core.config import save_config
from tasker.core.context import Context
from tasker.core.errors import UsageError
from tasker.core.models import Item
from tasker.core.session_name import project_slug, rename_terminal, session_name
from tasker.integrations.harnesses import Harness, get_harness, installed_harnesses


@dataclass(frozen=True)
class WorkLaunch:
    item: Item
    harness: Harness
    folder: Path
    name: str
    argv: list[str]


def _task_prompt(ref: str) -> str:
    return (
        f"Let's work on tasker task {ref}. Run `tasker show {ref}` and `tasker context`, and read the task's plans "
        f"(listed by `tasker show`). Run `tasker start {ref}` to mark it as being worked on. Read the code the task "
        "touches. Then tell me what you understood and what you found, ask me your questions, and agree on the "
        "design with me before changing any code."
    )


def _idea_prompt(ref: str, in_project: bool) -> str:
    load = f"Run `tasker show {ref}`" + (" and `tasker context`" if in_project else "")
    return (
        f"Let's discuss tasker idea {ref}. {load}. Discuss the idea with me: help me refine it, and research it "
        f"where that helps, writing the research into the idea's plans folder (`tasker plan new <title> --item "
        f"{ref}`). At the end, offer to turn it into a task (`tasker to-task`), into a project (`tasker project new "
        f"--from-idea`), or to cancel it (`tasker cancel`). Do not change any code."
    )


def work_prompt(item: Item) -> str:
    """The agent's first message: load the item and discuss it with the user before building anything."""
    if item.kind == "idea":
        return _idea_prompt(item.ref, item.project_id is not None)
    return _task_prompt(item.ref)


def _clones(ctx: Context, where: str, value: int) -> list[str]:
    rows = ctx.conn.execute(
        "SELECT rp.path FROM repo_paths rp JOIN repositories r ON r.id = rp.repository_id "
        f"WHERE {where} = ? ORDER BY rp.last_seen DESC, rp.path",
        (value,),
    )
    return [row["path"] for row in rows]


def work_folder(ctx: Context, item: Item) -> Path:
    """The item's repository clone, else a clone of the project, else a project workspace; the cwd for global ideas."""
    if item.project_id is None:
        return ctx.cwd
    candidates: list[str] = []
    if item.repository_id is not None:
        candidates += _clones(ctx, "r.id", item.repository_id)
    candidates += _clones(ctx, "r.project_id", item.project_id)
    candidates += [
        row["path"]
        for row in ctx.conn.execute(
            "SELECT path FROM workspaces WHERE project_id = ? ORDER BY path", (item.project_id,)
        )
    ]
    for candidate in candidates:
        if Path(candidate).is_dir():
            return Path(candidate)
    raise UsageError(
        f"No folder of {item.ref}'s project is known on this machine.",
        hint="Clone the project's repository and run `tasker project attach` in the clone.",
    )


def harness_choices(ctx: Context) -> tuple[list[Harness], str | None]:
    """The installed harnesses and the one to preselect: the configured one, else the last used, else the first."""
    installed = installed_harnesses(ctx.env)
    names = [harness.name for harness in installed]
    work = ctx.config.work
    selected = next((name for name in (work.harness, work.last_harness) if name in names), None)
    return installed, selected or (names[0] if names else None)


def choose_harness(ctx: Context, requested: str | None) -> Harness:
    """`requested`, else `[work] harness`, else the last used, else the only installed one."""
    installed = installed_harnesses(ctx.env)
    names = [harness.name for harness in installed]
    listed = ", ".join(names) or "none"
    work = ctx.config.work
    for name, origin in ((requested, "--harness"), (work.harness, "[work] harness")):
        if name is None:
            continue
        if get_harness(name) is None:
            raise UsageError(f"Unknown agent {name!r} ({origin}).", hint=f"Installed agents: {listed}.")
        if name not in names:
            raise UsageError(f"Agent {name!r} ({origin}) is not installed. Installed agents: {listed}.")
        return installed[names.index(name)]
    if work.last_harness in names:
        return installed[names.index(work.last_harness)]
    if len(installed) == 1:
        return installed[0]
    if not installed:
        raise UsageError("No coding agent is installed.", hint="Install Claude Code, Codex, Copilot CLI, or opencode.")
    raise UsageError(f"Several agents are installed: {listed}.", hint="Pick one with --harness.")


def prepare_work(ctx: Context, item_id: str, harness: str | None = None) -> WorkLaunch:
    item = items.get_item(ctx, item_id)
    if not item.is_open:
        raise UsageError(f"{item.ref} is {item.status}.", hint=f"Reopen it first: tasker reopen {item.ref}")
    folder = work_folder(ctx, item)
    chosen = choose_harness(ctx, harness)
    name = session_name(item, project_slug(ctx, item), ctx.config.session)
    return WorkLaunch(item, chosen, folder, name, chosen.prompt_args(work_prompt(item)))


def remember_harness(ctx: Context, name: str) -> None:
    """Save the harness as the last used one, so that it is preselected next time."""
    if ctx.config.work.last_harness == name:
        return
    ctx.config.work.last_harness = name
    save_config(ctx.config)


def name_tab_here(ctx: Context, launch: WorkLaunch) -> None:
    """Name the current tab after the item before the agent runs in it, unless `[session] rename = false`."""
    if ctx.config.session.rename:
        rename_terminal(ctx.env, launch.name)
