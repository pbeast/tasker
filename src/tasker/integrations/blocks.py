BEGIN = "<!-- tasker:begin -->"
END = "<!-- tasker:end -->"


class MalformedBlock(ValueError):
    pass


def _span(lines: list[str]) -> tuple[int, int] | None:
    begins = [index for index, line in enumerate(lines) if line.strip() == BEGIN]
    ends = [index for index, line in enumerate(lines) if line.strip() == END]
    if not begins and not ends:
        return None
    if len(begins) != 1 or len(ends) != 1 or ends[0] < begins[0]:
        raise MalformedBlock(f"expected one `{BEGIN}` line followed by one `{END}` line")
    return begins[0], ends[0]


def _newline(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def render_block(content: str, newline: str = "\n") -> str:
    return newline.join([BEGIN, *content.strip("\r\n").splitlines(), END])


def has_block(text: str) -> bool:
    return _span(text.splitlines(keepends=True)) is not None


def upsert_block(text: str, content: str) -> str:
    newline = _newline(text)
    block = render_block(content, newline)
    lines = text.splitlines(keepends=True)
    span = _span(lines)
    if span is None:
        if not text:
            return block + newline
        if not text.endswith(("\n", "\r")):
            separator = newline * 2
        elif lines[-1].strip():
            separator = newline
        else:
            separator = ""
        return text + separator + block + newline
    start, end = span
    end_line = lines[end]
    terminator = end_line[len(end_line.rstrip("\r\n")) :]
    return "".join(lines[:start]) + block + terminator + "".join(lines[end + 1 :])


def remove_block(text: str) -> str:
    lines = text.splitlines(keepends=True)
    span = _span(lines)
    if span is None:
        return text
    start, end = span
    before, after = lines[:start], lines[end + 1 :]
    # Drop the blank separator line that upsert_block adds before a block appended at the end.
    if not after and before and not before[-1].strip():
        before = before[:-1]
    return "".join(before + after)
