import re

from tasker.core.errors import UsageError

_ITEM_ID = re.compile(r"^(?:[Tt]-)?([1-9][0-9]*)$")


def parse_item_id(value: str | int) -> int:
    if isinstance(value, int):
        if value < 1:
            raise UsageError(f"Invalid item ID: {value}")
        return value
    match = _ITEM_ID.match(value.strip())
    if not match:
        raise UsageError(f"Invalid item ID: {value!r}", hint="Use T-12 or 12.")
    return int(match.group(1))


def format_item_id(item_id: int) -> str:
    return f"T-{item_id}"
