"""Render the TUI with demo data into docs/images: tui.svg (README) and tui-bottom.svg (details under the list).

Run: uv run python scripts/tui_screenshot.py
"""

import asyncio
import os
import tempfile
from pathlib import Path

from tasker.core import items, projects
from tasker.core.context import Context
from tasker.core.init import init_data_root
from tasker.tui.app import TaskerApp

IMAGES = Path(__file__).resolve().parent.parent / "docs" / "images"
OUTPUTS = {"right": IMAGES / "tui.svg", "bottom": IMAGES / "tui-bottom.svg"}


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
    items.create_item(ctx, "idea", "Gift wrapping as an add-on", project_id=shop.id)
    items.create_item(ctx, "idea", "A tool that tracks tasks across all my repositories")


async def render(ctx: Context, position: str) -> str:
    ctx.config.tui.detail = position
    app = TaskerApp(ctx, project="webshop")
    async with app.run_test(size=(150, 30)) as pilot:
        await pilot.pause()
        await pilot.press("2")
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
        svgs = {position: asyncio.run(render(ctx, position)) for position in OUTPUTS}
    IMAGES.mkdir(parents=True, exist_ok=True)
    for position, output in OUTPUTS.items():
        output.write_text(svgs[position], encoding="utf-8")
        print(f"Wrote {output}")


if __name__ == "__main__":
    main()
