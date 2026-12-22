"""Render the TUI with demo data into docs/images: tui.svg (README), tui-bottom.svg (details under the list), and
tui-memory.svg (the Memory tab).

Run: uv run python scripts/tui_screenshot.py
"""

import asyncio
import os
import tempfile
from pathlib import Path

from tasker.core import items, memories, projects
from tasker.core.context import Context
from tasker.core.init import init_data_root
from tasker.tui.app import TaskerApp

IMAGES = Path(__file__).resolve().parent.parent / "docs" / "images"
# Output file: (where Details sits, the tab key to press).
OUTPUTS = {
    IMAGES / "tui.svg": ("right", "2"),
    IMAGES / "tui-bottom.svg": ("bottom", "2"),
    IMAGES / "tui-memory.svg": ("right", "5"),
}


def seed(ctx: Context) -> None:
    shop = projects.create_project(ctx, "webshop", "Web shop", "Storefront, checkout, and the order service.")
    projects.attach_repository(ctx, shop, url="https://github.com/example/storefront")
    projects.attach_repository(ctx, shop, url="https://github.com/example/orders")
    projects.create_project(ctx, "docs-site", "Docs site")

    def task(title: str, **fields) -> None:
        items.create_item(ctx, "task", title, project_id=shop.id, **fields)

    task(
        "Checkout fails when the cart has a gift card",
        type="bug",
        severity="Critical",
        priority="High",
        group="Checkout",
        repository_id=1,
        status="current",
    )
    task("Add Apple Pay to the payment step", priority="High", group="Checkout", repository_id=1, status="current")
    task(
        "Order emails are sent twice after a retry",
        type="bug",
        severity="High",
        priority="High",
        group="Orders",
        repository_id=2,
        body="After a payment-provider timeout, the retried order step sends the confirmation email again. "
        "Make the email step idempotent: key it by order ID and skip it when it already ran.",
    )
    task("Paginate the order history page", type="improvement", group="Orders", repository_id=2)
    task("Upgrade the web framework to the next major version", type="chore", priority="High", group="Platform")
    task("Product images load slowly on mobile", type="bug", severity="Medium", group="Storefront", repository_id=1)
    task("Remove the unused feature flags", type="chore", priority="Low", group="Platform")
    task(
        "Search suggestions for misspelled products",
        type="improvement",
        priority="Low",
        group="Storefront",
        repository_id=1,
    )

    def memory(title: str, **fields) -> None:
        memories.add_memory(ctx, shop.id, title, **fields)

    memory("Never push to master; every change goes through a pull request", kind="instruction", priority="Critical")
    memory(
        "Payment tests need the sandbox keys",
        kind="procedure",
        priority="High",
        body="Load the keys before running the payment tests:\n\n```sh\nsource scripts/sandbox-keys.sh\n"
        "make test-payments\n```\n\nWithout them the provider rejects every request and the tests time out.",
    )
    memory("Staging is on staging.example.com", kind="fact", priority="Medium")
    memory("Gift cards are charged before the card", kind="decision", body="The provider cannot split a refund.")
    memory("Orders older than 2019 have no currency", kind="exception", priority="Low")
    memory("Payment provider API docs", kind="reference", body="https://docs.example.com/payments")
    items.create_item(ctx, "idea", "Gift wrapping as an add-on", project_id=shop.id)
    items.create_item(ctx, "idea", "A tool that tracks tasks across all my repositories")


async def render(ctx: Context, position: str, tab: str) -> str:
    ctx.config.tui.detail = position
    app = TaskerApp(ctx, project="webshop")
    async with app.run_test(size=(150, 30)) as pilot:
        await pilot.pause()
        await pilot.press(tab)
        await pilot.pause()
        if tab == "5" and app.memory_table().select_key("M-2"):  # a memory with a body, for Details
            app.update_detail()
            await pilot.pause()
        return app.export_screenshot(title="tasker tui")


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        os.environ["TASKER_HOME"] = str(root / "home")
        ctx = Context.create(cwd=root)
        init_data_root(ctx, root / "data")
        ctx.config.tui.icons = True
        seed(ctx)
        svgs = {output: asyncio.run(render(ctx, *view)) for output, view in OUTPUTS.items()}
    IMAGES.mkdir(parents=True, exist_ok=True)
    for output, svg in svgs.items():
        output.write_text(svg, encoding="utf-8")
        print(f"Wrote {output}")


if __name__ == "__main__":
    main()
