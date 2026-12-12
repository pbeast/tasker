from pathlib import Path

import pytest

from tasker.core import items, plans
from tasker.core.errors import NotFound, UsageError
from tasker.tui.links import LinkOwner, Target, parser, plan_href, read_document, resolve_href


def _link_tokens(text: str) -> list[str]:
    return [child.type for token in parser().parse(text) for child in token.children or []]


def test_parser_ignores_bare_file_names():
    assert "link_open" not in _link_tokens("ref=a.md www.x.com a@b.md")


def test_parser_keeps_explicit_urls():
    assert "link_open" in _link_tokens("see https://x.com/a")


def test_plan_href_quotes():
    assert plan_href("my plan (1).md") == "tasker-plan:my%20plan%20%281%29.md"


def test_url_targets(ctx, tmp_path: Path):
    for href in ("https://x.com", "http://x.com", "mailto:a@b.c"):
        assert resolve_href(ctx, href, LinkOwner(), tmp_path) == Target(url=href)


def test_plan_link_active_and_executed(ctx, seeded, tmp_path: Path):
    path = plans.new_plan(ctx, seeded["crash"], "My plan")
    owner = LinkOwner(item_id=seeded["crash"])
    assert resolve_href(ctx, plan_href(path.name), owner, tmp_path).path == path
    done = plans.done_plan(ctx, path.name, project="alpha")
    assert resolve_href(ctx, plan_href(path.name), owner, tmp_path).path == done


def test_plan_link_of_project(ctx, seeded, tmp_path: Path):
    path = plans.new_plan(ctx, seeded["crash"], "Spec")
    assert resolve_href(ctx, plan_href(path.name), LinkOwner(project="alpha"), tmp_path).path == path


def test_plan_link_of_global_idea(ctx, seeded, tmp_path: Path):
    path = plans.new_plan(ctx, seeded["idea"], "Notes")
    assert resolve_href(ctx, plan_href(path.name), LinkOwner(item_id=seeded["idea"]), tmp_path).path == path


def test_missing_plan(ctx, seeded, tmp_path: Path):
    with pytest.raises(NotFound):
        resolve_href(ctx, plan_href("gone.md"), LinkOwner(item_id=seeded["crash"]), tmp_path)


def test_relative_path_order(ctx, seeded, tmp_path: Path):
    base, cwd = tmp_path / "base", tmp_path / "cwd"
    base.mkdir()
    cwd.mkdir()
    (cwd / "a.md").write_text("cwd")
    (base / "a.md").write_text("base")
    owner = LinkOwner(item_id=seeded["crash"], base=base)
    assert resolve_href(ctx, "a.md", owner, cwd).path == base / "a.md"
    plan = plans.new_plan(ctx, seeded["crash"], "Spec")
    assert resolve_href(ctx, f"docs/plans/{plan.name}", owner, cwd).path == plan
    (cwd / "notes").mkdir()
    (cwd / "notes" / "b c.md").write_text("x")
    assert resolve_href(ctx, "notes/b c.md#part", owner, cwd).path == cwd / "notes" / "b c.md"
    assert resolve_href(ctx, f"file://{cwd / 'a.md'}", owner, cwd).path == cwd / "a.md"
    assert resolve_href(ctx, str(cwd / "a.md"), LinkOwner(), tmp_path).path == cwd / "a.md"


def test_unknown_scheme_and_missing_file(ctx, tmp_path: Path):
    with pytest.raises(UsageError):
        resolve_href(ctx, "ftp://x/a.md", LinkOwner(), tmp_path)
    with pytest.raises(NotFound):
        resolve_href(ctx, "nope.md", LinkOwner(), tmp_path)
    (tmp_path / "folder").mkdir()
    with pytest.raises(NotFound):
        resolve_href(ctx, "folder", LinkOwner(), tmp_path)


def test_read_document_limits(tmp_path: Path):
    big = tmp_path / "big.md"
    big.write_bytes(b"a" * 1_048_577)
    binary = tmp_path / "bin.md"
    binary.write_bytes(b"\xff\xfe\x00")
    for path in (big, binary):
        with pytest.raises(UsageError):
            read_document(path)
    ok = tmp_path / "ok.md"
    ok.write_text("# Hi")
    assert read_document(ok) == "# Hi"


def test_hrefs_arrive_decoded(ctx, seeded, tmp_path: Path):
    name = "2026-01-01-50%41 off.md"
    target = plans.new_plan(ctx, seeded["crash"], "Spec").rename(
        plans.plans_home(ctx, items.get_item(ctx, seeded["crash"])) / name
    )
    owner = LinkOwner(item_id=seeded["crash"])
    assert resolve_href(ctx, "tasker-plan:" + name, owner, tmp_path).path == target
