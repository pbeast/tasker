from pathlib import Path

import pytest
from textual.widgets import Markdown

from tasker.core import plans
from tasker.tui.links import LinkOwner, TaskerMarkdown, plan_href
from tasker.tui.screens.document import DocumentScreen
from tasker.tui.widgets.plans_table import PlansTable


def _text(app) -> str:
    return app.screen.query_one("#document-text", TaskerMarkdown).source


def test_enter_on_plan_opens_viewer(run_app, ctx, seeded):
    path = plans.new_plan(ctx, seeded["idea"], "Notes")
    path.write_text("# Notes\n\nHello viewer")

    async def scenario(app, pilot):
        app.query_one("#table-idea-plans", PlansTable).focus()
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, DocumentScreen)
        assert app.screen.path == path
        assert "Hello viewer" in _text(app)
        await pilot.press("q")
        await pilot.pause()
        assert not isinstance(app.screen, DocumentScreen)

    run_app(scenario, global_view=True)


def test_enter_on_project_plan_opens_viewer(run_app, ctx, seeded):
    path = plans.new_plan(ctx, seeded["crash"], "Spec")

    async def scenario(app, pilot):
        await pilot.press("6")
        app.query_one("#table-plans", PlansTable).focus()
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, DocumentScreen)
        assert app.screen.path == path
        assert app.screen.owner == LinkOwner(project="alpha", base=path.parent)

    run_app(scenario)


@pytest.mark.parametrize("key", ["E", "e"])
def test_viewer_escape_closes_and_e_edits(run_app, ctx, seeded, editor, without_terminal, key):
    path = plans.new_plan(ctx, seeded["crash"], "Spec")

    async def scenario(app, pilot):
        without_terminal(app)
        app.view_document(path, LinkOwner(project="alpha", base=path.parent))
        await pilot.pause()
        await pilot.press(key)
        await pilot.pause()
        assert "Edited by the editor" in _text(app)
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, DocumentScreen)

    run_app(scenario)


def test_viewer_title_marks_executed(run_app, ctx, seeded):
    path = plans.new_plan(ctx, seeded["crash"], "Old")
    done = plans.done_plan(ctx, path.name, project="alpha")

    async def scenario(app, pilot):
        app.view_document(done, LinkOwner(project="alpha"))
        await pilot.pause()
        assert str(app.screen.query_one("#document-title").render()) == f"{done.name} (executed)"

    run_app(scenario)


def test_viewer_refuses_binary(run_app, ctx, seeded):
    path = plans.new_plan(ctx, seeded["crash"], "Bin")
    path.write_bytes(b"\xff\xfe")

    async def scenario(app, pilot):
        app.view_document(path, LinkOwner(project="alpha"))
        await pilot.pause()
        assert not isinstance(app.screen, DocumentScreen)
        assert any("UTF-8" in message for message in app.messages)

    run_app(scenario)


def test_viewer_of_missing_file(run_app, tmp_path: Path):
    async def scenario(app, pilot):
        app.view_document(tmp_path / "gone.md", LinkOwner())
        await pilot.pause()
        assert not isinstance(app.screen, DocumentScreen)

    run_app(scenario)


def test_open_plan_link_opens_viewer(run_app, ctx, seeded):
    path = plans.new_plan(ctx, seeded["crash"], "Spec")

    async def scenario(app, pilot):
        app.open_link(plan_href(path.name), LinkOwner(item_id=seeded["crash"]))
        await pilot.pause()
        assert isinstance(app.screen, DocumentScreen)
        assert app.screen.path == path
        assert app.screen.owner == LinkOwner(item_id=seeded["crash"], base=path.parent)

    run_app(scenario)


def test_link_clicked_in_detail_routes_through_app(run_app, ctx, seeded, monkeypatch):
    opened: list[str] = []
    path = plans.new_plan(ctx, seeded["crash"], "Spec")

    async def scenario(app, pilot):
        monkeypatch.setattr(app, "open_url", opened.append)
        md = app.query_one("#detail").query_one(TaskerMarkdown)
        for href in ("https://example.com", plan_href("gone.md"), "ftp://x"):
            md.post_message(Markdown.LinkClicked(md, href))
            await pilot.pause()
        assert opened == ["https://example.com"]
        assert len(app.warnings) == 2
        assert any("gone.md" in warning for warning in app.warnings)
        md.post_message(Markdown.LinkClicked(md, plan_href(path.name)))
        await pilot.pause()
        assert isinstance(app.screen, DocumentScreen)
        assert app.screen.path == path

    run_app(scenario)


def test_link_in_context_uses_project_plans(run_app, ctx, seeded):
    path = plans.new_plan(ctx, seeded["crash"], "Spec")

    async def scenario(app, pilot):
        md = app.query_one("#context-text", TaskerMarkdown)
        md.post_message(Markdown.LinkClicked(md, path.name))
        await pilot.pause()
        assert isinstance(app.screen, DocumentScreen)
        assert app.screen.owner.project == "alpha"

    run_app(scenario)


def test_relative_link_inside_viewer_uses_its_folder(run_app, seeded, tmp_path: Path):
    (tmp_path / "a.md").write_text("[b](b.md)")
    (tmp_path / "b.md").write_text("Second")

    async def scenario(app, pilot):
        app.view_document(tmp_path / "a.md", LinkOwner(item_id=seeded["crash"], base=tmp_path))
        await pilot.pause()
        md = app.screen.query_one(TaskerMarkdown)
        md.post_message(Markdown.LinkClicked(md, "b.md"))
        await pilot.pause()
        assert app.screen.path == tmp_path / "b.md"
        assert "Second" in _text(app)

    run_app(scenario)


def test_all_tui_markdown_is_tasker_markdown(run_app):
    async def scenario(app, pilot):
        assert all(isinstance(md, TaskerMarkdown) for md in app.query(Markdown))

    run_app(scenario)


def test_viewer_edit_of_moved_file_warns(run_app, ctx, seeded, editor, without_terminal):
    path = plans.new_plan(ctx, seeded["crash"], "Spec")

    async def scenario(app, pilot):
        without_terminal(app)
        app.view_document(path, LinkOwner(project="alpha", base=path.parent))
        await pilot.pause()
        plans.done_plan(ctx, path.name, project="alpha")
        await pilot.press("E")
        await pilot.pause()
        assert not path.exists()
        assert not editor.exists()
        assert any("no longer exists" in warning for warning in app.warnings)

    run_app(scenario)


def test_plan_name_with_percent_opens_through_click(run_app, ctx, seeded):
    path = plans.new_plan(ctx, seeded["crash"], "Spec")
    odd = path.with_name("2026-01-01-50%41 off.md")
    path.rename(odd)

    async def scenario(app, pilot):
        md = app.query_one("#detail").query_one(TaskerMarkdown)
        md.post_message(Markdown.LinkClicked(md, plan_href(odd.name)))
        await pilot.pause()
        assert isinstance(app.screen, DocumentScreen)
        assert app.screen.path == odd

    run_app(scenario)


def test_anchor_link_scrolls_without_warning(run_app, tmp_path: Path, monkeypatch):
    doc = tmp_path / "a.md"
    doc.write_text("# Top\n\n[down](#section)\n\n" + "text\n\n" * 80 + "## Section\n\nend\n")
    opened: list[str] = []

    async def scenario(app, pilot):
        monkeypatch.setattr(app, "open_url", opened.append)
        app.view_document(doc, LinkOwner(base=tmp_path))
        await pilot.pause()
        md = app.screen.query_one(TaskerMarkdown)
        jumps: list[str] = []
        monkeypatch.setattr(md, "goto_anchor", lambda anchor: jumps.append(anchor) or True)
        md.post_message(Markdown.LinkClicked(md, "#section"))
        await pilot.pause()
        assert jumps == ["section"]
        assert app.warnings == [] and opened == []
        assert app.screen.path == doc

    run_app(scenario)


def test_document_is_read_once(run_app, ctx, seeded, monkeypatch):
    import tasker.tui.plan_actions as plan_actions
    import tasker.tui.screens.document as document

    path = plans.new_plan(ctx, seeded["crash"], "Spec")
    reads: list[Path] = []
    real = document.read_document

    def counting(target: Path) -> str:
        reads.append(target)
        return real(target)

    monkeypatch.setattr(plan_actions, "read_document", counting)
    monkeypatch.setattr(document, "read_document", counting)

    async def scenario(app, pilot):
        app.view_document(path, LinkOwner(project="alpha"))
        await pilot.pause()
        assert isinstance(app.screen, DocumentScreen)
        assert reads == [path]

    run_app(scenario)


def test_link_back_to_open_document_does_not_stack(run_app, seeded, tmp_path: Path):
    (tmp_path / "a.md").write_text("[b](b.md)")
    (tmp_path / "b.md").write_text("[a](a.md)")

    def viewers(app) -> list[Path]:
        return [screen.path for screen in app.screen_stack if isinstance(screen, DocumentScreen)]

    async def scenario(app, pilot):
        app.view_document(tmp_path / "a.md", LinkOwner(item_id=seeded["crash"], base=tmp_path))
        await pilot.pause()
        for href in ("b.md", "a.md", "b.md", "a.md"):
            md = app.screen.query_one(TaskerMarkdown)
            md.post_message(Markdown.LinkClicked(md, href))
            await pilot.pause()
        assert viewers(app) == [tmp_path / "a.md"]
        md = app.screen.query_one(TaskerMarkdown)
        md.post_message(Markdown.LinkClicked(md, "b.md"))
        await pilot.pause()
        assert viewers(app) == [tmp_path / "a.md", tmp_path / "b.md"]

    run_app(scenario)


def test_missing_plan_warning_has_hint(run_app, seeded):
    async def scenario(app, pilot):
        app.open_link(plan_href("gone.md"), LinkOwner(item_id=seeded["crash"]))
        await pilot.pause()
        assert any("gone.md" in w and "tasker plan list" in w for w in app.warnings)

    run_app(scenario)
