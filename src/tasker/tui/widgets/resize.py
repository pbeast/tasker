from dataclasses import dataclass

from textual import events
from textual.message import Message
from textual.widget import Widget


@dataclass(frozen=True)
class Limits:
    """How far a panel can be resized, in cells, and in percent of its parent so that its neighbour keeps room."""

    low: int
    percent: int
    high: int | None = None


# By the name of the `[tui]` setting that keeps the size; the last part of the name is the dimension.
LIMITS = {
    "sidebar_width": Limits(16, 50, 60),
    "detail_width": Limits(30, 65),
    "detail_height": Limits(8, 80),
    "files_width": Limits(24, 70),
    "files_height": Limits(4, 70),
}


@dataclass(frozen=True)
class Divider:
    """A border that resizes `panel` when dragged; `grows` is the direction (1: right or down) that enlarges it."""

    panel: Widget
    setting: str
    grows: int

    @property
    def horizontal(self) -> bool:
        return self.setting.endswith("_width")


def panel_size(panel: Widget, setting: str) -> int:
    return panel.outer_size.width if setting.endswith("_width") else panel.outer_size.height


def set_panel_size(panel: Widget, setting: str, size: int | None) -> None:
    """Give the panel a size in cells, within the limits; None returns it to the size in the stylesheet."""
    dimension = setting.rpartition("_")[2]
    values: tuple[object, object, object] = (None, None, None)
    if size is not None:
        limits = LIMITS[setting]
        size = max(size, limits.low)
        values = (size if limits.high is None else min(size, limits.high), limits.low, f"{limits.percent}%")
    for rule, value in zip((dimension, f"min_{dimension}", f"max_{dimension}"), values, strict=True):
        setattr(panel.styles, rule, value)


class PanelResized(Message):
    """The user changed the size of a panel."""

    def __init__(self, setting: str, size: int) -> None:
        super().__init__()
        self.setting = setting
        self.size = size


class Resizable:
    """A mixin for widgets whose borders resize panels when dragged. Put it before the widget class.

    It is not a `Widget` itself: Textual takes component styles from the first widget base only.

    While the mouse is on such a border, or drags it, the widget has the class `-resize-<edge>`.
    """

    marked_edge: str | None = None
    _drag: tuple[Divider, int, int] | None = None  # the divider, and the pointer and the size at the start
    _dragged = False

    def dividers(self) -> dict[str, Divider]:
        """The draggable borders, by edge: top, right, bottom, or left."""
        raise NotImplementedError

    def _edge_at(self, x: int, y: int) -> str | None:
        region = self.region
        if not region.contains(x, y) or "@click" in self.screen.get_style_at(x, y).meta:
            return None
        on = {
            "top": y == region.y,
            "right": x == region.right - 1,
            "bottom": y == region.bottom - 1,
            "left": x == region.x,
        }
        return next((edge for edge in self.dividers() if on[edge]), None)

    def _mark_edge(self, edge: str | None) -> None:
        if edge == self.marked_edge:
            return
        self.marked_edge = edge
        for name in ("top", "right", "bottom", "left"):
            self.set_class(name == edge, f"-resize-{name}")
        self.styles.pointer = "default" if edge is None else "ew-resize" if edge in ("left", "right") else "ns-resize"

    @property
    def allow_select(self) -> bool:
        """Dragging a border must not select text."""
        return super().allow_select and self._edge_at(*self.app.mouse_position) is None

    def focus_on_click(self) -> bool:
        """Dragging a border leaves the focus where it is."""
        return super().focus_on_click() and self._edge_at(*self.app.mouse_position) is None

    def on_mouse_down(self, event: events.MouseDown) -> None:
        self._dragged = False
        edge = self._edge_at(*event.screen_offset) if event.button == 1 else None
        if edge is None:
            return
        event.stop()
        event.prevent_default()
        divider = self.dividers()[edge]
        pointer = event.screen_offset.x if divider.horizontal else event.screen_offset.y
        self._drag = (divider, pointer, panel_size(divider.panel, divider.setting))
        self._dragged = True
        self._mark_edge(edge)
        self.capture_mouse()

    def on_mouse_move(self, event: events.MouseMove) -> None:
        if self._drag is None:
            self._mark_edge(self._edge_at(*event.screen_offset))
            return
        event.stop()
        event.prevent_default()
        divider, start, size = self._drag
        pointer = event.screen_offset.x if divider.horizontal else event.screen_offset.y
        set_panel_size(divider.panel, divider.setting, size + (pointer - start) * divider.grows)

    def on_mouse_up(self, event: events.MouseUp) -> None:
        if self._drag is not None:
            event.stop()
            event.prevent_default()
            self.release_mouse()

    def on_mouse_release(self, event: events.MouseRelease) -> None:
        """The drag ended: the button went up, or something else took the mouse."""
        if self._drag is not None:
            divider, _, size = self._drag
            self._drag = None
            self._mark_edge(None)
            self.call_after_refresh(self._report, divider, size)

    def _report(self, divider: Divider, before: int) -> None:
        size = panel_size(divider.panel, divider.setting)
        if size != before:
            self.post_message(PanelResized(divider.setting, size))

    def on_leave(self, event: events.Leave) -> None:
        if self._drag is None:
            self._mark_edge(None)

    def on_click(self, event: events.Click) -> None:
        if self._dragged:  # releasing the border over a row must not select the row
            self._dragged = False
            event.stop()
            event.prevent_default()
