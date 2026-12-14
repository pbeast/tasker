from dataclasses import dataclass

from rich.cells import cell_len
from rich.text import Text

TITLE_MIN = 16
TITLE_SHARE = 0.4


@dataclass(frozen=True)
class Column:
    """A table column; `limit` caps its width, None makes it share the space left by the others."""

    label: str
    key: str
    limit: int | None = None
    shrink_to: int | None = None


def column_widths(
    columns: list[Column],
    rows: list[list[str]],
    available: int,
    padding: int,
    labels: list[str | Text] | None = None,
) -> list[int]:
    """Widths that fit `available` cells: capped columns get their content width; when that leaves flexible columns
    less than TITLE_SHARE of the space, the ones that allow it shrink down to `shrink_to`; flexible columns share
    what is left (at least TITLE_MIN). A capped column is never narrower than its header (`labels`, shown in place of
    the columns' own labels), so a sort arrow is never cut."""
    labels = [label.plain if isinstance(label, Text) else label for label in labels or [c.label for c in columns]]
    widths = []
    for index, column in enumerate(columns):
        content = max([cell_len(labels[index]), *(cell_len(row[index]) for row in rows)])
        if column.limit is not None:
            content = max(min(content, column.limit), cell_len(labels[index]))
        widths.append(content)
    if available <= 0:
        return widths
    flexible = [index for index, column in enumerate(columns) if column.limit is None]
    space = available - 2 * padding * len(columns)

    def fixed() -> int:
        return sum(width for index, width in enumerate(widths) if index not in flexible)

    wanted = max(TITLE_MIN, int(space * TITLE_SHARE)) if flexible else 0
    shrinkable = [index for index, column in enumerate(columns) if column.shrink_to is not None]
    while fixed() + wanted > space:
        candidates = [
            index for index in shrinkable if widths[index] > max(columns[index].shrink_to, cell_len(labels[index]))
        ]
        if not candidates:
            break
        widths[max(candidates, key=lambda index: widths[index])] -= 1
    if flexible:
        share = max(TITLE_MIN, (space - fixed()) // len(flexible))
        for index in flexible:
            widths[index] = share
    return widths


def fit(value: str, width: int, style: str = "") -> Text:
    text = Text(value, style=style, no_wrap=True, end="")
    if cell_len(value) > width:
        text.truncate(width, overflow="ellipsis")
    return text
