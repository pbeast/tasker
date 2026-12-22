import pytest

from tasker.core import items, memories
from tasker.core.errors import NotFound, UsageError
from tasker.core.ids import parse_memory_id
from tasker.core.projects import create_project


@pytest.fixture
def project(ctx):
    return create_project(ctx, "app", "App")


def test_add_and_get(ctx, project):
    memory = memories.add_memory(ctx, project.id, "Deploys need the VPN", body="Connect first.")
    assert memory.ref == "M-1"
    assert memory.kind == "fact"
    assert memory.priority is None
    assert memories.get_memory(ctx, "M-1") == memory
    assert memories.get_memory(ctx, 1) == memory


def test_get_unknown_memory(ctx, project):
    with pytest.raises(NotFound) as error:
        memories.get_memory(ctx, "M-9")
    assert "tasker memory search" in error.value.hint


def test_add_rejects_blank_title(ctx, project):
    with pytest.raises(UsageError):
        memories.add_memory(ctx, project.id, "   ")


def test_add_rejects_unknown_kind(ctx, project):
    with pytest.raises(UsageError):
        memories.add_memory(ctx, project.id, "Thing", kind="rumour")


def test_priority_normalized(ctx, project):
    memory = memories.add_memory(ctx, project.id, "Thing", kind="Procedure", priority="high")
    assert (memory.kind, memory.priority) == ("procedure", "High")


def test_edit_clears_priority(ctx, project):
    memories.add_memory(ctx, project.id, "Thing", priority="Critical")
    assert memories.edit_memory(ctx, "M-1", priority=None).priority is None


def test_edit_keeps_unset_fields(ctx, project, clock):
    memories.add_memory(ctx, project.id, "Thing", body="Body", kind="decision", priority="Low")
    clock.advance(minutes=1)
    edited = memories.edit_memory(ctx, "M-1", title="New title")
    assert (edited.title, edited.body, edited.kind, edited.priority) == ("New title", "Body", "decision", "Low")
    assert edited.updated_at > edited.created_at


def test_delete_all_or_nothing(ctx, project):
    memories.add_memory(ctx, project.id, "One")
    memories.add_memory(ctx, project.id, "Two")
    with pytest.raises(NotFound):
        memories.delete_memories(ctx, ["M-1", "M-9"])
    assert len(memories.list_memories(ctx, project.id)) == 2
    deleted = memories.delete_memories(ctx, ["M-1", "2"])
    assert [memory.ref for memory in deleted] == ["M-1", "M-2"]
    assert memories.list_memories(ctx, project.id) == []


def test_list_order(ctx, project, clock):
    memories.add_memory(ctx, project.id, "Old fact")
    clock.advance(minutes=1)
    memories.add_memory(ctx, project.id, "New fact")
    memories.add_memory(ctx, project.id, "Rule", kind="instruction")
    assert [m.title for m in memories.list_memories(ctx, project.id)] == ["Rule", "New fact", "Old fact"]


def test_search_finds_body_words_and_prefix(ctx, project):
    memories.add_memory(ctx, project.id, "Deploys", body="Deploying to staging needs the VPN")
    found = memories.search_memories(ctx, "stag")
    assert [memory.ref for memory, _ in found] == ["M-1"]
    assert "**" in found[0][1]


def test_search_by_id(ctx, project):
    memories.add_memory(ctx, project.id, "Deploys")
    assert [memory.ref for memory, _ in memories.search_memories(ctx, "M-1")] == ["M-1"]


def test_search_with_fts_syntax(ctx, project):
    memories.add_memory(ctx, project.id, "Deploys")
    assert memories.search_memories(ctx, '"VPN-x (*') == []


def test_search_scoped_to_project(ctx, project):
    other = create_project(ctx, "other")
    memories.add_memory(ctx, project.id, "Shared word")
    memories.add_memory(ctx, other.id, "Shared word")
    assert [m.project_id for m, _ in memories.search_memories(ctx, "shared", project_id=other.id)] == [other.id]
    assert len(memories.search_memories(ctx, "shared")) == 2


def test_search_follows_edits_and_deletes(ctx, project):
    memories.add_memory(ctx, project.id, "Apple")
    memories.edit_memory(ctx, "M-1", title="Banana")
    assert memories.search_memories(ctx, "apple") == []
    assert len(memories.search_memories(ctx, "banana")) == 1
    memories.delete_memories(ctx, ["M-1"])
    assert memories.search_memories(ctx, "banana") == []


def test_parse_memory_id_rejects_item_ids():
    assert parse_memory_id("m-12") == 12
    assert parse_memory_id(" 12 ") == 12
    with pytest.raises(UsageError) as error:
        parse_memory_id("T-12")
    assert error.value.hint == "Use `tasker show T-12` for the task."


def test_from_item_recorded(ctx, project):
    items.create_item(ctx, "task", "Source", project_id=project.id)
    memory = memories.add_memory(ctx, project.id, "Learned", item_id="T-1")
    assert memory.to_dict("app")["item"] == "T-1"
    assert memory.to_dict("app")["id"] == "M-1"
    assert memory.to_dict("app")["project"] == "app"


def test_from_unknown_item(ctx, project):
    with pytest.raises(NotFound):
        memories.add_memory(ctx, project.id, "Learned", item_id="T-7")
