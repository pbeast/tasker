from tasker.core import plans
from tasker.core.views import show_view
from tasker.tui.links import plan_href
from tasker.tui.render import _md, detail_markdown


def test_plan_links_in_detail(ctx, seeded):
    path = plans.new_plan(ctx, seeded["crash"], "My plan")
    name = path.name.replace("my-plan", "my_plan *x* (1)")
    path.rename(path.with_name(name))
    plans.unlink_plan(ctx, seeded["crash"], path.name)
    plans.link_plan(ctx, seeded["crash"], name)
    text = detail_markdown(show_view(ctx, seeded["crash"], offline=True))
    assert f"- [{_md(name)}]({plan_href(name)}) (active)" in text
    assert f"ref=[{_md(name)}]({plan_href(name)})" in text
    assert "kind=plan" in text


def test_other_history_lines_unchanged(ctx, seeded):
    text = detail_markdown(show_view(ctx, seeded["crash"], offline=True))
    assert "created (kind=task, status=current)" in text
