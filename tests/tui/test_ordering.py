from tasker.core.config import load_config, save_config
from tasker.core.context import Context
from tasker.tui.ordering import (
    COLUMN_KEYS,
    NONE,
    Sort,
    apply,
    filter_title,
    format_filter,
    parse_filter,
    parse_sort,
)


def rows(**columns):
    """Entries with the given column values, in order; ids count from 1."""
    length = len(next(iter(columns.values())))
    return [{"id": str(i + 1), **{key: values[i] for key, values in columns.items()}} for i in range(length)]


def ids(entries):
    return [entry["id"] for entry in entries]


def test_apply_sorts_priority_by_rank_with_empty_last():
    entries = rows(priority=["Low", None, "High", "Medium"])
    assert ids(apply(entries, Sort("priority", True), {})) == ["3", "4", "1", "2"]
    assert ids(apply(entries, Sort("priority", False), {})) == ["1", "4", "3", "2"]


def test_apply_sorts_severity_by_rank():
    entries = rows(severity=["Low", "Critical", None, "High"])
    assert ids(apply(entries, Sort("severity", True), {})) == ["2", "4", "1", "3"]


def test_apply_sort_is_stable():
    entries = rows(priority=["High", "Low", "High"])
    assert ids(apply(entries, Sort("priority", True), {})) == ["1", "3", "2"]
    assert ids(apply(entries, Sort("priority", False), {})) == ["2", "1", "3"]


def test_apply_sorts_group_case_insensitive():
    entries = rows(group=["tui", None, "Server"])
    assert ids(apply(entries, Sort("group", False), {})) == ["3", "1", "2"]
    assert ids(apply(entries, Sort("group", True), {})) == ["1", "3", "2"]


def test_apply_without_sort_keeps_order():
    entries = rows(priority=["Low", "High"])
    assert ids(apply(entries, None, {})) == ["1", "2"]


def test_apply_filters_any_within_and_across_columns():
    entries = rows(
        priority=["High", "High", "High", "High", "Low"],
        group=["TUI", "tui", None, "Server", "TUI"],
    )
    flt = {"priority": frozenset({"High"}), "group": frozenset({"TUI", NONE})}
    assert ids(apply(entries, None, flt)) == ["1", "2", "3"]


def test_filter_round_trip():
    text = format_filter(parse_filter("group=TUI,-;priority=Medium,High", COLUMN_KEYS))
    assert text == "priority=High,Medium;group=TUI,-"
    assert format_filter({}) == ""


def test_parse_filter_ignores_unknown_parts():
    parsed = parse_filter("severity=High;priority=Urgent,Low;colour=red;junk", ("priority", "group"))
    assert parsed == {"priority": frozenset({"Low"})}
    assert parse_filter("", COLUMN_KEYS) == {}
    assert parse_filter("priority=Urgent", COLUMN_KEYS) == {}


def test_type_filter_has_no_blank():
    assert parse_filter("type=-", COLUMN_KEYS) == {}
    assert parse_filter("type=chore,-,epic,bug", COLUMN_KEYS) == {"type": frozenset({"bug", "chore"})}


def test_parse_sort_ignores_unknown():
    assert parse_sort("title asc", COLUMN_KEYS) is None
    assert parse_sort("severity desc", ("priority", "group")) is None
    assert parse_sort("priority sideways", COLUMN_KEYS) is None
    assert parse_sort("", COLUMN_KEYS) is None
    assert parse_sort("priority asc", COLUMN_KEYS) == Sort("priority", False)
    assert parse_sort("group desc", COLUMN_KEYS) == Sort("group", True)


def test_format_sort():
    from tasker.tui.ordering import format_sort

    assert format_sort(Sort("priority", True)) == "priority desc"
    assert format_sort(Sort("group", False)) == "group asc"
    assert format_sort(None) == ""


def test_filter_title():
    flt = {"severity": frozenset({"High", "Critical"}), "group": frozenset({NONE, "TUI"})}
    assert filter_title(flt) == "Filter: Severity Critical, High · Group TUI, (blank)"
    assert filter_title({}) == ""


def test_sort_and_filter_settings_round_trip(ctx: Context):
    save_config(ctx.config)
    assert "[tui]" not in ctx.config.path.read_text()
    ctx.config.tui.sort_backlog = "priority desc"
    ctx.config.tui.filter_ideas = "group=TUI"
    save_config(ctx.config)
    text = ctx.config.path.read_text()
    assert 'sort_backlog = "priority desc"' in text
    assert 'filter_ideas = "group=TUI"' in text
    loaded = load_config(ctx.config.home).tui
    assert (loaded.sort_backlog, loaded.filter_ideas, loaded.sort_current) == ("priority desc", "group=TUI", "")


def test_header_label():
    from tasker.tui.ordering import header_label

    high = {"priority": frozenset({"High"})}
    # No sort chosen: every header shows the menu marker, the default order's column a dimmed arrow.
    assert header_label("Sev", "severity", None, {}, "priority").plain == "Sev ▾"
    default = header_label("Prio", "priority", None, {}, "priority")
    assert default.plain == "Prio ▼"
    assert any("dim" in str(span.style) for span in default.spans)
    assert header_label("Group", "group", None, {}, None).plain == "Group ▾"
    # A chosen sort replaces the default arrow and is not dimmed.
    sorted_prio = header_label("Prio", "priority", Sort("priority", True), high, "priority")
    assert sorted_prio.plain == "Prio ▼•"
    assert not any("dim" in str(span.style) for span in sorted_prio.spans)
    assert header_label("Prio", "priority", Sort("group", False), {}, "priority").plain == "Prio ▾"
    assert header_label("Group", "group", Sort("group", False), {}, "priority").plain == "Group ▲"
    assert header_label("Group", "group", None, {"group": frozenset({NONE})}, None).plain == "Group ▾•"
