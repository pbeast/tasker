from tasker.core import doctor, files, memories, memory_seed
from tasker.core.context import Context
from tasker.core.projects import create_project


def write_context(ctx, slug, text):
    path = files.context_path(ctx.data_root, slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def forget_seeding(ctx):
    with ctx.write() as conn:
        conn.execute("DELETE FROM meta WHERE key = 'memory_seeded'")


def test_seed_adds_instruction_to_projects_with_context(ctx):
    project = create_project(ctx, "app", "App")
    path = write_context(ctx, "app", "# App\n\nDeployed on prod.\n")
    forget_seeding(ctx)
    notices = memory_seed.seed(ctx)
    assert notices == ["Added a memory to 1 project(s) asking to convert context.md into memories."]
    [memory] = memories.list_memories(ctx, project.id)
    assert (memory.title, memory.kind, memory.priority) == (memory_seed.CONVERT_TITLE, "instruction", "Critical")
    assert str(path) in memory.body
    assert "this project only, or all projects" in memory.body


def test_seed_skips_title_only_and_missing_files(ctx):
    titled = create_project(ctx, "titled", "Titled")
    bare = create_project(ctx, "bare")
    write_context(ctx, "titled", "# Titled\n\n")
    forget_seeding(ctx)
    assert memory_seed.seed(ctx) == []
    assert memories.list_memories(ctx, titled.id) == memories.list_memories(ctx, bare.id) == []


def test_seed_runs_once(ctx):
    project = create_project(ctx, "app")
    forget_seeding(ctx)
    assert memory_seed.seed(ctx) == []
    write_context(ctx, "app", "Later\n")
    assert memory_seed.seed(ctx) == []
    assert memories.list_memories(ctx, project.id) == []


def test_seed_is_idempotent(ctx):
    project = create_project(ctx, "app")
    write_context(ctx, "app", "Old\n")
    forget_seeding(ctx)
    memory_seed.seed(ctx)
    forget_seeding(ctx)
    assert memory_seed.seed(ctx) == []
    assert len(memories.list_memories(ctx, project.id)) == 1


def test_unconverted_lists_projects_and_memory_ids(ctx):
    create_project(ctx, "app")
    create_project(ctx, "done")
    path = write_context(ctx, "app", "Old\n")
    forget_seeding(ctx)
    memory_seed.seed(ctx)
    assert memory_seed.unconverted(ctx) == [{"project": "app", "path": str(path), "memory": "M-1"}]
    path.unlink()
    assert memory_seed.unconverted(ctx) == []


def test_first_connection_seeds(ctx):
    project = create_project(ctx, "app")
    write_context(ctx, "app", "Old\n")
    forget_seeding(ctx)
    fresh = Context.create()
    try:
        assert [m.title for m in memories.list_memories(fresh, project.id)] == [memory_seed.CONVERT_TITLE]
        assert "Added a memory to 1 project(s) asking to convert context.md into memories." in fresh.notices
    finally:
        fresh.close()


def test_doctor_reports_unconverted_context(ctx):
    create_project(ctx, "app")
    write_context(ctx, "app", "Old\n")
    forget_seeding(ctx)
    memory_seed.seed(ctx)
    [check] = doctor.check_memory(ctx, fix=False)
    assert (check.status, check.name) == ("warn", "memory")
    assert "app" in check.message
    assert doctor.check_memory.__name__ in {c.__name__ for c in doctor.CHECKS}


def test_unreadable_context_does_not_break_commands(ctx):
    project = create_project(ctx, "app")
    path = files.context_path(ctx.data_root, "app")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"# App\n\nbad \xff byte\n")
    (ctx.data_root / "projects" / "app" / "plans").mkdir(exist_ok=True)
    forget_seeding(ctx)
    memory_seed.seed(ctx)
    assert "bad" in memories.legacy_context(ctx, project)
    path.unlink()
    path.mkdir()
    assert memories.legacy_context(ctx, project) is None


def test_declined_conversion_counts_as_converted(ctx):
    project = create_project(ctx, "app")
    write_context(ctx, "app", "Old\n")
    forget_seeding(ctx)
    memory_seed.seed(ctx)
    assert memories.legacy_context(ctx, project) == "Old"
    memories.delete_memories(ctx, ["M-1"])
    assert memories.legacy_context(ctx, project) is None
    assert memory_seed.unconverted(ctx) == []
    assert doctor.check_memory(ctx, fix=False)[0].status == "ok"
