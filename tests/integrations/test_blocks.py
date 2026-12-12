import pytest

from tasker.integrations.blocks import BEGIN, END, MalformedBlock, has_block, remove_block, upsert_block

CONTENT = "Use tasker."


def test_append_to_empty_text():
    assert upsert_block("", CONTENT) == f"{BEGIN}\n{CONTENT}\n{END}\n"


@pytest.mark.parametrize(
    ("text", "expected_separator"),
    [
        ("# Notes\n", "\n"),
        ("# Notes", "\n\n"),
        ("# Notes\n\n", ""),
    ],
)
def test_append_keeps_existing_text_as_prefix(text, expected_separator):
    result = upsert_block(text, CONTENT)
    assert result == f"{text}{expected_separator}{BEGIN}\n{CONTENT}\n{END}\n"


def test_append_uses_crlf_in_crlf_file():
    text = "# Notes\r\nline\r\n"
    result = upsert_block(text, CONTENT)
    assert result == f"{text}\r\n{BEGIN}\r\n{CONTENT}\r\n{END}\r\n"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("# Top\n\n", "\n# Bottom\n"),
        ("# Top\n\n", "\n# Bottom"),
        ("", ""),
        ("# Top\r\n\r\n", "\r\n# Bottom\r\n"),
        ("  indented\ttabs\n", "trailing spaces   \n\n\n"),
    ],
)
def test_update_preserves_outside_content(before, after):
    newline = "\r\n" if "\r\n" in before + after else "\n"
    text = f"{before}{BEGIN}{newline}old line 1{newline}old line 2{newline}{END}{newline}{after}"
    result = upsert_block(text, CONTENT)
    assert result == f"{before}{BEGIN}{newline}{CONTENT}{newline}{END}{newline}{after}"


def test_update_block_at_end_without_trailing_newline():
    text = f"# Top\n\n{BEGIN}\nold\n{END}"
    assert upsert_block(text, CONTENT) == f"# Top\n\n{BEGIN}\n{CONTENT}\n{END}"


def test_upsert_is_idempotent():
    for text in ("", "# Notes", "# Notes\n", "a\r\nb\r\n"):
        once = upsert_block(text, CONTENT)
        assert upsert_block(once, CONTENT) == once


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", ""),
        ("# Notes\n", "# Notes\n"),
        ("# Notes\r\nmore\r\n", "# Notes\r\nmore\r\n"),
        ("# Notes", "# Notes\n"),
    ],
)
def test_remove_after_append(text, expected):
    assert remove_block(upsert_block(text, CONTENT)) == expected


def test_remove_block_in_the_middle():
    text = f"# Top\n{BEGIN}\nx\n{END}\n# Bottom"
    assert remove_block(text) == "# Top\n# Bottom"


def test_remove_without_block_returns_text():
    assert remove_block("# Notes") == "# Notes"


def test_has_block():
    assert has_block(f"x\n{BEGIN}\n{END}\n")
    assert not has_block("x\n")


@pytest.mark.parametrize(
    "text",
    [
        f"{BEGIN}\nno end\n",
        f"{END}\n{BEGIN}\n",
        f"{BEGIN}\n{BEGIN}\n{END}\n",
        f"{BEGIN}\n{END}\n{END}\n",
        f"only end\n{END}\n",
    ],
)
def test_malformed_blocks(text):
    with pytest.raises(MalformedBlock):
        has_block(text)
    with pytest.raises(MalformedBlock):
        upsert_block(text, CONTENT)
    with pytest.raises(MalformedBlock):
        remove_block(text)
