from typing import Any

from rich.text import Text
from textual.widgets import Tree
from textual.widgets.tree import TreeNode

from tasker.tui.widgets.resize import Divider, PanelResized, Resizable, panel_size, set_panel_size

View = tuple[str, str | None]
GLOBAL: View = ("global", None)
SECTIONS = (("active", "Active", True), ("paused", "Paused", True), ("archived", "Archived", False))


def _project_label(project: dict[str, Any]) -> Text:
    counts = project["counts"]
    return Text.assemble(project["name"], (f" {counts['current']}·{counts['backlog']}·{counts['ideas']}", "dim"))


class Sidebar(Resizable, Tree[View]):
    """Global ideas and projects by status, with counts of current tasks, backlog tasks, and open ideas."""

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__("Projects", id=id)
        self.show_root = False
        self.guide_depth = 2
        self.border_title = "Projects"
        self.border_subtitle = "cur·backlog·ideas"
        self._shape: tuple | None = None
        self._view_nodes: dict[View, TreeNode[View]] = {}

    def dividers(self) -> dict[str, Divider]:
        return {"right": Divider(self, "sidebar_width", 1)}

    def change_width(self, cells: int) -> None:
        before = panel_size(self, "sidebar_width")
        set_panel_size(self, "sidebar_width", before + cells)
        self.call_after_refresh(self._report_width, before)

    def _report_width(self, before: int) -> None:
        width = panel_size(self, "sidebar_width")
        if width != before:
            self.post_message(PanelResized("sidebar_width", width))

    def load(self, global_ideas: int, projects: list[dict[str, Any]], current: View) -> None:
        by_status = {status: [p for p in projects if p["status"] == status] for status, _, _ in SECTIONS}
        shape = tuple((status, tuple(p["slug"] for p in by_status[status])) for status, _, _ in SECTIONS)
        global_label = Text.assemble("Global ideas", (f" {global_ideas}", "dim"))
        if shape == self._shape:
            self._view_nodes[GLOBAL].set_label(global_label)
            for project in projects:
                self._view_nodes[("project", project["slug"])].set_label(_project_label(project))
            return
        self._shape = shape
        self.clear()
        self._view_nodes = {GLOBAL: self.root.add_leaf(global_label, GLOBAL)}
        for status, title, expanded in SECTIONS:
            if not by_status[status]:
                continue
            section = self.root.add(title, ("section", status), expand=expanded)
            for project in by_status[status]:
                view = ("project", project["slug"])
                self._view_nodes[view] = section.add_leaf(_project_label(project), view)
        self.root.expand()
        self.call_after_refresh(self.highlight, current)

    def highlight(self, view: View) -> None:
        node = self._view_nodes.get(view)
        if node is None:
            return
        if node.parent is not None and not node.parent.is_root:
            node.parent.expand()
        if self.cursor_node is not node:
            self.call_after_refresh(self.move_cursor, node)
