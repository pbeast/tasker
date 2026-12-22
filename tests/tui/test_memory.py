from textual.widgets import Input

from tasker.core import files, memories
from tasker.core.context import Context
from tasker.tui.screens.choice import ConfirmScreen
from tasker.tui.screens.form import FormScreen
from tasker.tui.screens.search import SearchScreen
from tasker.tui.widgets.memory_table import MemoryTable


def table(app) -> MemoryTable:
    return app.query_one("#table-memory", MemoryTable)


def test_memory_tab_lists_memories(run_app, ctx: Context, seeded, settle):
    memories.add_memory(ctx, seeded["alpha"], "Deploys need the VPN", kind="procedure", priority="Critical")
    memories.add_memory(ctx, seeded["alpha"], "Always rebase", kind="instruction", body="Never merge.")

    async def scenario(app, pilot):
        await pilot.press("5")
        await settle(pilot)
        assert table(app).keys() == ["M-2", "M-1"]
        assert app.focused is table(app)
        assert "# M-2 Always rebase" in app.query_one("#detail").source
        assert "Never merge." in app.query_one("#detail").source
        assert not app.query_one("#legacy-context").display

    run_app(scenario)


def test_memory_search_filters(run_app, ctx: Context, seeded, settle):
    memories.add_memory(ctx, seeded["alpha"], "Deploys need the VPN")
    memories.add_memory(ctx, seeded["alpha"], "Always rebase")

    async def scenario(app, pilot):
        await pilot.press("5")
        await settle(pilot)
        app.query_one("#memory-search", Input).value = "vpn"
        await settle(pilot)
        assert table(app).keys() == ["M-1"]
        app.query_one("#memory-search", Input).value = ""
        await settle(pilot)
        assert len(table(app).keys()) == 2

    run_app(scenario)


def test_add_memory_with_form(run_app, ctx: Context, seeded, submit_form, settle):
    async def scenario(app, pilot):
        await pilot.press("5")
        await settle(pilot)
        await pilot.press("a")
        await settle(pilot)
        assert isinstance(app.screen, FormScreen)
        await submit_form(pilot, title="Staging URL", kind="reference", priority="High", body="https://staging")
        memory = memories.get_memory(ctx, "M-1")
        assert (memory.title, memory.kind, memory.priority, memory.body) == (
            "Staging URL",
            "reference",
            "High",
            "https://staging",
        )
        assert memory.project_id == seeded["alpha"]
        assert table(app).selected_key == "M-1"
        assert "Saved M-1: Staging URL" in app.messages

    run_app(scenario)


def test_edit_memory_with_form(run_app, ctx: Context, seeded, submit_form, settle):
    memories.add_memory(ctx, seeded["alpha"], "Old title", priority="Low")

    async def scenario(app, pilot):
        await pilot.press("5")
        await settle(pilot)
        await pilot.press("enter")
        await settle(pilot)
        assert isinstance(app.screen, FormScreen)
        await submit_form(pilot, title="New title", priority=None)
        memory = memories.get_memory(ctx, "M-1")
        assert (memory.title, memory.priority) == ("New title", None)

    run_app(scenario)


def test_delete_memory_asks_first(run_app, ctx: Context, seeded, settle):
    memories.add_memory(ctx, seeded["alpha"], "Gone soon")

    async def scenario(app, pilot):
        await pilot.press("5")
        await settle(pilot)
        await pilot.press("d")
        await settle(pilot)
        assert isinstance(app.screen, ConfirmScreen)
        app.screen.dismiss(True)
        await settle(pilot)
        assert memories.list_memories(ctx, seeded["alpha"]) == []
        assert table(app).keys() == []

    run_app(scenario)


def test_unconverted_context_shown_in_banner(run_app, ctx: Context, seeded, settle):
    path = files.context_path(ctx.data_root, "alpha")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# Alpha\n\nDeployed on prod.\n", encoding="utf-8")
    memories.add_memory(ctx, seeded["alpha"], memories.CONVERT_TITLE, kind="instruction")

    async def scenario(app, pilot):
        await pilot.press("5")
        await settle(pilot)
        assert app.query_one("#legacy-context").display
        assert "Deployed on prod." in app._context_text
        assert "not converted yet" in app._context_text

    run_app(scenario)


def test_global_search_opens_memory(run_app, ctx: Context, seeded, settle):
    beta = memories.add_memory(ctx, 2, "Beta uses Postgres")

    async def scenario(app, pilot):
        await pilot.press("slash")
        await settle(pilot)
        assert isinstance(app.screen, SearchScreen)
        app.screen.query_one("#query", Input).value = "postgres"
        await settle(pilot)
        await pilot.press("enter")
        await settle(pilot)
        assert app.view == ("project", "beta")
        assert app.active_tab() == "memory"
        assert table(app).selected_key == beta.ref

    run_app(scenario)


def test_memory_keys_keep_item_actions_on_item_tabs(run_app, ctx: Context, seeded, settle):
    async def scenario(app, pilot):
        await pilot.press("a")
        await settle(pilot)
        assert isinstance(app.screen, FormScreen)
        assert "Add to alpha" in app.screen.title_text

    run_app(scenario)


def test_memory_search_field_takes_typing(run_app, ctx: Context, seeded, settle):
    memories.add_memory(ctx, seeded["alpha"], "Deploys need the VPN")

    async def scenario(app, pilot):
        await pilot.press("5")
        await settle(pilot)
        app.query_one("#memory-search", Input).focus()
        await pilot.press("a", "d")
        await settle(pilot)
        assert not isinstance(app.screen, (FormScreen, ConfirmScreen))
        assert app.query_one("#memory-search", Input).value == "ad"
        assert len(memories.list_memories(ctx, seeded["alpha"])) == 1

    run_app(scenario)


def footer_labels(app) -> dict[str, str]:
    return {
        key: active.binding.description
        for key, active in app.screen.active_bindings.items()
        if active.binding.show and active.enabled
    }


def test_footer_says_delete_on_memory_tab(run_app, settle):
    async def scenario(app, pilot):
        item_footer = {"w": "Work", "s": "Start", "d": "Done", "x": "Cancel"}
        assert item_footer.items() <= footer_labels(app).items()
        await pilot.press("5")
        await settle(pilot)
        labels = footer_labels(app)
        assert (labels["w"], labels["d"]) == ("Edit", "Delete")
        assert "s" not in labels and "x" not in labels
        await pilot.press("1")
        await settle(pilot)
        assert item_footer.items() <= footer_labels(app).items()

    run_app(scenario)


def test_memory_search_clears_on_project_switch(run_app, settle):
    async def scenario(app, pilot):
        await pilot.press("5")
        await settle(pilot)
        app.query_one("#memory-search", Input).value = "vpn"
        await settle(pilot)
        app.open_view(("project", "beta"))
        await settle(pilot)
        assert app.query_one("#memory-search", Input).value == ""
        app.query_one("#memory-search", Input).value = "rebase"
        app.open_view(("project", "beta"))
        await settle(pilot)
        assert app.query_one("#memory-search", Input).value == "rebase"

    run_app(scenario)


def click(app, href: str) -> None:
    from textual.widgets import Markdown

    from tasker.tui.links import TaskerMarkdown

    md = app.query_one("#detail").query_one(TaskerMarkdown)
    md.post_message(Markdown.LinkClicked(md, href))


def test_memory_link_resolves_in_the_project_folder(run_app, ctx: Context, seeded, settle):
    from tasker.core import plans
    from tasker.tui.screens.document import DocumentScreen

    folder = files.project_dir(ctx.data_root, "alpha")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "deploy.md").write_text("# Project runbook")
    plans.plans_dir(ctx, seeded["crash"]).mkdir(parents=True, exist_ok=True)
    (plans.plans_dir(ctx, seeded["crash"]) / "deploy.md").write_text("# Unrelated plan")
    memories.add_memory(ctx, seeded["alpha"], "Deploys", body="[runbook](deploy.md)")

    async def scenario(app, pilot):
        await settle(pilot)  # the Current tab selects T-1 (crash) first
        await pilot.press("5")
        await settle(pilot)
        click(app, "deploy.md")
        await settle(pilot)
        assert isinstance(app.screen, DocumentScreen)
        assert app.screen.path == folder / "deploy.md"

    run_app(scenario)


def test_memory_link_falls_back_to_its_source_task_plans(run_app, ctx: Context, seeded, settle):
    from tasker.core import plans
    from tasker.tui.screens.document import DocumentScreen

    plan = plans.plans_dir(ctx, seeded["docs"]) / "spec.md"
    plan.parent.mkdir(parents=True, exist_ok=True)
    plan.write_text("# Spec")
    memories.add_memory(ctx, seeded["alpha"], "Spec", body="[spec](spec.md)", item_id=seeded["docs"])

    async def scenario(app, pilot):
        await pilot.press("5")
        await settle(pilot)
        click(app, "spec.md")
        await settle(pilot)
        assert isinstance(app.screen, DocumentScreen)
        assert app.screen.path == plan

    run_app(scenario)


def test_item_keys_do_nothing_on_memory_tab(run_app, ctx: Context, seeded, settle):
    memories.add_memory(ctx, seeded["alpha"], "Stay")

    async def scenario(app, pilot):
        await pilot.press("5")
        await settle(pilot)
        await pilot.press("s", "x", "b", "r", "m")
        await settle(pilot)
        assert app.screen is app.screen_stack[0]
        assert app.warnings == []
        await pilot.press("w")
        await settle(pilot)
        assert isinstance(app.screen, FormScreen)

    run_app(scenario)
