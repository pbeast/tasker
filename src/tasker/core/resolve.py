from dataclasses import dataclass
from pathlib import Path

from tasker.core.context import Context
from tasker.core.errors import NotFound
from tasker.core.models import Project, Repository
from tasker.core.projects import get_project


@dataclass
class Resolution:
    project: Project | None
    rule: str
    repository: Repository | None = None
    detail: str = ""

    def to_dict(self) -> dict:
        return {
            "project": self.project.slug if self.project else None,
            "rule": self.rule,
            "repository": self.repository.label if self.repository else None,
            "detail": self.detail,
        }


def resolve_project(ctx: Context, explicit: str | None = None, workspace: Path | None = None) -> Resolution:
    if explicit:
        return Resolution(get_project(ctx, explicit), "option", detail=f"--project {explicit}")
    env_value = ctx.env.get("TASKER_PROJECT")
    if env_value:
        return Resolution(get_project(ctx, env_value), "env", detail=f"TASKER_PROJECT={env_value}")
    return Resolution(None, "none", detail=str(ctx.cwd))


def require_project(ctx: Context, explicit: str | None = None, workspace: Path | None = None) -> Project:
    resolution = resolve_project(ctx, explicit, workspace)
    if resolution.project is None:
        raise NotFound(
            f"No project for {ctx.cwd}.",
            hint="Pass --project, attach this repository with `tasker project attach -p <slug>`, "
            "or create a project with `tasker project new <slug>`.",
        )
    return resolution.project
