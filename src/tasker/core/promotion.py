from collections.abc import Callable

from tasker.core.context import Context
from tasker.core.errors import TransitionNotAllowed
from tasker.core.items import get_item, promote
from tasker.core.models import Project
from tasker.core.projects import create_project, get_project_by_id, validate_slug


def promote_idea(
    ctx: Context,
    idea_id: int | str,
    slug: str,
    name: str | None = None,
    *,
    description: str | None = None,
    on_created: Callable[[Project], None] | None = None,
) -> Project:
    """Create a project from an open idea and mark the idea promoted; its files stay in its folder.

    `on_created` runs inside the same transaction, so that a failure there leaves nothing changed.
    """
    idea = get_item(ctx, idea_id)
    if idea.kind != "idea" or idea.status != "open":
        raise TransitionNotAllowed(
            f"Cannot promote {idea.ref} to a project: it is a {idea.kind} with status {idea.status}.",
            hint="Only open ideas can become projects.",
        )
    validate_slug(slug)
    with ctx.write():
        project = create_project(
            ctx,
            slug,
            name=name or idea.title,
            description=idea.body if description is None else description,
            created_from_item=idea.id,
        )
        promote(ctx, idea.id)
        if on_created is not None:
            on_created(project)
    return get_project_by_id(ctx, project.id)
