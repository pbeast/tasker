from pathlib import Path

from tasker.core import plans
from tasker.core.views import show_view
from tasker.tui.links import parser, plan_href
from tasker.tui.render import _plan_link, detail_markdown, escape_md


def test_plan_links_in_history(ctx, seeded):
    entry = plans.new_plan(ctx, seeded["crash"], "My plan")
    name = entry["name"].replace("my-plan", "my_plan *x* (1)")
    Path(entry["path"]).rename(Path(entry["path"]).with_name(name))
    plans.remove_plan(ctx, seeded["crash"], name)
    inbox = plans.inbox_dir(ctx, "alpha")
    inbox.mkdir(parents=True, exist_ok=True)
    (inbox / name).write_text("x")
    plans.link_plan(ctx, seeded["crash"], name)
    text = detail_markdown(show_view(ctx, seeded["crash"], offline=True))
    assert f"plan added (name=[{escape_md(name)}]({plan_href(name)}), source=inbox)" in text
    assert "## Plans" not in text


def test_other_history_lines_unchanged(ctx, seeded):
    text = detail_markdown(show_view(ctx, seeded["crash"], offline=True))
    assert "created (kind=task, status=current)" in text


def _inline_text(markdown: str) -> str:
    tokens = [child for token in parser().parse(markdown) for child in token.children or []]
    return "".join(child.content for child in tokens if child.type == "text")


def test_plan_link_text_shows_html_like_names(ctx, seeded):
    for name in ("x<y>.md", "a&amp;b.md", "a [b] c.md"):
        assert _inline_text(_plan_link(name)) == name


def test_md_escapes_html_like_text():
    assert _inline_text(escape_md("a <b> &amp; c")) == "a <b> &amp; c"
