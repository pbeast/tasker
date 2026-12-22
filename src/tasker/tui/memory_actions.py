from functools import partial
from typing import Any

from textual.widgets import Input

from tasker.core import files, memories
from tasker.core.errors import TaskerError
from tasker.core.models import MEMORY_KINDS, MEMORY_PRIORITIES, Memory, Project
from tasker.core.projects import get_project_by_id
from tasker.core.views import memory_dicts
from tasker.tui.editor import edit_text
from tasker.tui.links import LinkOwner
from tasker.tui.screens.choice import ConfirmScreen
from tasker.tui.screens.form import Field, FormScreen
from tasker.tui.widgets.memory_table import MemoryTable

MEMORY_TAB = "memory"


def memory_markdown(entry: dict[str, Any]) -> str:
    facts = [entry["kind"]]
    if entry["priority"]:
        facts.append(f"priority {entry['priority']}")
    if entry["item"]:
        facts.append(f"from {entry['item']}")
    facts.append(f"updated {entry['updated_at']}")
    lines = [f"# {entry['id']} {entry['title']}", "", " · ".join(facts)]
    if entry["body"].strip():
        lines.extend(["", entry["body"].strip()])
    return "\n".join(lines)


def _fields(memory: Memory | None) -> list[Field]:
    return [
        Field("title", "Title", value=memory.title if memory else "", required=True),
        Field("kind", "Kind", "select", memory.kind if memory else "fact", [(k, k) for k in MEMORY_KINDS], True),
        Field(
            "priority",
            "Priority (Critical and High load every session)",
            "select",
            memory and memory.priority,
            [(p, p) for p in MEMORY_PRIORITIES],
        ),
        Field("body", "Body", "textarea", memory.body if memory else ""),
    ]


class MemoryActions:
    """The Memory tab of TaskerApp: search, add, edit (in a form or $EDITOR), and delete memories.

    On that tab, the item keys act on memories: `a` adds, `e`, `w`, and Enter edit, `d` deletes.
    """

    def on_memory_tab(self) -> bool:
        return self.active_tab() == MEMORY_TAB

    def memory_table(self) -> MemoryTable:
        return self.query_one("#table-memory", MemoryTable)

    def load_memories(self, project: Project) -> None:
        text = self.query_one("#memory-search", Input).value.strip()
        try:
            found = (
                [memory for memory, _ in memories.search_memories(self.ctx, text, project_id=project.id)]
                if text
                else memories.list_memories(self.ctx, project.id)
            )
        except TaskerError:
            found = []
        self.memory_table().load(memory_dicts(self.ctx, found))

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id != "memory-search":
            return
        event.stop()
        project = self.current_project()
        if project is not None:
            self.load_memories(project)
            self.update_detail()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "memory-search":
            event.stop()
            self.memory_table().focus()

    def show_memory_detail(self) -> None:
        entry = self.memory_table().selected_memory
        pane = self.detail_pane()
        if entry is not None:
            # Relative links: the project's folder first, then the plans of the task the memory came from.
            base = files.project_dir(self.ctx.data_root, entry["project"])
            pane.link_owner = LinkOwner(item_id=entry["item"], project=entry["project"], base=base)
        pane.show(memory_markdown(entry) if entry else "*No memory selected.*")
        self.load_files(None)

    def current_memory(self) -> Memory | None:
        entry = self.memory_table().selected_memory
        if entry is None:
            self.notify("Select a memory first.", severity="warning")
            return None
        try:
            return memories.get_memory(self.ctx, entry["id"])
        except TaskerError as error:
            self.show_error(error)
            return None

    def report_memory(self, verb: str):
        def report(memory: Memory) -> None:
            self.notify(f"{verb} {memory.ref}: {memory.title}", markup=False)

        return report

    def jump_to_memory(self, ref: str) -> None:
        memory = memories.get_memory(self.ctx, ref)
        slug = get_project_by_id(self.ctx, memory.project_id).slug
        self.query_one("#memory-search", Input).value = ""
        self.open_view(("project", slug), tab=MEMORY_TAB)
        if self.memory_table().select_key(memory.ref):
            self.update_detail()
        self.memory_table().focus()

    def action_add(self) -> None:
        project = self.current_project()
        if not self.on_memory_tab() or project is None:
            super().action_add()
            return
        submit = partial(self._save_memory, project, None)
        form = FormScreen(
            f"Add a memory to {project.slug}", _fields(None), submit="Add", env=self.ctx.env, on_submit=submit
        )
        self.push_screen(form)

    def action_edit(self) -> None:
        if not self.on_memory_tab():
            super().action_edit()
            return
        memory = self.current_memory()
        if memory is None:
            return
        project = self.current_project()
        submit = partial(self._save_memory, project, memory)
        self.push_screen(
            FormScreen(f"Edit {memory.ref}", _fields(memory), submit="Save", env=self.ctx.env, on_submit=submit)
        )

    def _save_memory(self, project: Project, memory: Memory | None, values: dict[str, Any], form: FormScreen) -> None:
        fields = {"body": values["body"], "kind": values["kind"], "priority": values["priority"]}

        def save() -> Memory:
            if memory is None:
                return memories.add_memory(self.ctx, project.id, values["title"], **fields)
            return memories.edit_memory(self.ctx, memory.id, title=values["title"], **fields)

        def saved(result: Memory) -> None:
            self.report_memory("Saved" if memory is None else "Updated")(result)
            self.after_write()
            self.reload()
            if self.memory_table().select_key(result.ref):
                self.update_detail()

        self.perform(save, saved, form=form)

    def action_work(self) -> None:
        if self.on_memory_tab():
            self.action_edit()
        else:
            super().action_work()

    def action_delete_memory(self) -> None:
        memory = self.current_memory()
        if memory is None:
            return
        screen = ConfirmScreen(f"Delete {memory.ref}?", memory.title, "Delete", destructive=True)

        def answer(confirmed: bool | None) -> None:
            if confirmed:
                self.perform(
                    lambda: memories.delete_memories(self.ctx, [memory.id]),
                    lambda _: self.report_memory("Deleted")(memory),
                )

        self.push_screen(screen, answer)

    def edit_memory_body(self) -> None:
        memory = self.current_memory()
        if memory is None:
            return

        def edit() -> Memory | None:
            body = edit_text(self, self.ctx.env, memory.body, prefix=f"tasker-{memory.ref}-")
            return memories.edit_memory(self.ctx, memory.id, body=body) if body != memory.body else None

        self.perform(edit, lambda updated: updated and self.report_memory("Updated the body of")(updated))
