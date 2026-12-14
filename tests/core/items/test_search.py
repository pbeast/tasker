import pytest

from tasker.core import items
from tasker.core.errors import UsageError
from tasker.core.search import fts_query, search_items


def ids(results):
    return [item.id for item, _ in results]


def test_fts_query_quotes_terms():
    assert fts_query('foo" OR bar*') == '"foo""" "OR" "bar*"*'


def test_search_empty_text(ctx):
    with pytest.raises(UsageError):
        search_items(ctx, "   ")


@pytest.mark.parametrize("text", ['foo" OR bar*', "NEAR(a b)", "title:x", "(", "-", '"', "AND", "^x"])
def test_search_never_raises_on_fts_syntax(ctx, alpha, text):
    items.create_item(ctx, "task", "foo bar", project_id=alpha)
    search_items(ctx, text)


def test_search_title_body_summary(ctx, alpha):
    title = items.create_item(ctx, "task", "Database migration", project_id=alpha)
    body = items.create_item(ctx, "task", "Other", project_id=alpha, body="Needs a database index")
    summary = items.create_item(ctx, "task", "Third", project_id=alpha)
    items.done(ctx, summary.id, summary="Rewrote the database layer")
    assert sorted(ids(search_items(ctx, "database"))) == [title.id, body.id, summary.id]
    results = search_items(ctx, "rewrote")
    assert ids(results) == [summary.id]
    assert "**Rewrote**" in results[0][1]


def test_search_terms_are_anded_with_prefix_on_last(ctx, alpha):
    both = items.create_item(ctx, "task", "Login timeout", project_id=alpha)
    items.create_item(ctx, "task", "Login page", project_id=alpha)
    assert ids(search_items(ctx, "login time")) == [both.id]
    assert ids(search_items(ctx, "timeout log")) == [both.id]


def test_search_orders_open_items_first(ctx, alpha):
    closed = items.create_item(ctx, "task", "cache cache cache", project_id=alpha)
    items.done(ctx, closed.id)
    opened = items.create_item(ctx, "task", "cache invalidation in a long title", project_id=alpha)
    assert ids(search_items(ctx, "cache")) == [opened.id, closed.id]
    assert ids(search_items(ctx, "cache", include_closed=False)) == [opened.id]


def test_search_ranks_by_relevance(ctx, alpha):
    weak = items.create_item(ctx, "task", "cache plus many other unrelated words here", project_id=alpha)
    strong = items.create_item(ctx, "task", "cache cache", project_id=alpha)
    assert ids(search_items(ctx, "cache")) == [strong.id, weak.id]


def test_search_filters(ctx, alpha, beta):
    task = items.create_item(ctx, "task", "Shared word", project_id=alpha)
    idea = items.create_item(ctx, "idea", "Shared word", project_id=alpha)
    other = items.create_item(ctx, "task", "Shared word", project_id=beta)
    assert sorted(ids(search_items(ctx, "shared", kind="task"))) == [task.id, other.id]
    assert sorted(ids(search_items(ctx, "shared", project_id=alpha))) == [task.id, idea.id]
    assert len(search_items(ctx, "shared", limit=1)) == 1


def test_search_sees_edits(ctx, alpha):
    item = items.create_item(ctx, "task", "Old title", project_id=alpha)
    items.edit_item(ctx, item.id, title="Fresh title")
    assert search_items(ctx, "old") == []
    assert ids(search_items(ctx, "fresh")) == [item.id]


@pytest.mark.parametrize("form", ["T-{}", "t-{}", "{}", " T-{} "])
def test_search_by_id_puts_that_item_first(ctx, alpha, form):
    mention = items.create_item(ctx, "task", "Mentions the target", project_id=alpha)
    target = items.create_item(ctx, "task", "Target", project_id=alpha)
    items.edit_item(ctx, mention.id, body=f"See T-{target.id} and {target.id}")
    results = search_items(ctx, form.format(target.id))
    assert ids(results) == [target.id, mention.id]
    assert results[0][1] == ""


def test_search_by_id_respects_filters(ctx, alpha, beta):
    idea = items.create_item(ctx, "idea", "An idea", project_id=alpha)
    closed = items.create_item(ctx, "task", "Closed", project_id=alpha)
    items.done(ctx, closed.id)
    other = items.create_item(ctx, "task", "Elsewhere", project_id=beta)
    assert search_items(ctx, f"T-{idea.id}", kind="task") == []
    assert search_items(ctx, f"T-{closed.id}", include_closed=False) == []
    assert ids(search_items(ctx, f"T-{closed.id}")) == [closed.id]
    assert search_items(ctx, f"T-{other.id}", project_id=alpha) == []


def test_search_by_id_counts_against_limit(ctx, alpha):
    target = items.create_item(ctx, "task", "Target", project_id=alpha)
    items.create_item(ctx, "task", f"About T-{target.id}", project_id=alpha)
    assert ids(search_items(ctx, f"T-{target.id}", limit=1)) == [target.id]


def test_search_by_unknown_id_falls_back_to_text(ctx, alpha):
    mention = items.create_item(ctx, "task", "Release 999 notes", project_id=alpha)
    assert ids(search_items(ctx, "999")) == [mention.id]
