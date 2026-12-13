import subprocess
from pathlib import Path

from textual.app import SuspendNotSupported

from tasker.core.errors import TaskerError, UsageError
from tasker.core.work import WorkLaunch, harness_choices, name_tab_here, prepare_work, remember_harness
from tasker.integrations.terminals import detect_launcher, launcher_label, open_tab
from tasker.tui.screens.choice import ChoiceScreen


def home_relative(path: Path) -> str:
    try:
        return f"~/{path.relative_to(Path.home())}"
    except ValueError:
        return str(path)


class WorkActions:
    """Opening a coding agent on the selected item, after a dialog that confirms it and picks the agent."""

    def action_work(self) -> None:
        item = self.current_item()
        if item is None:
            return
        installed, selected = harness_choices(self.ctx)
        try:
            launch = prepare_work(self.ctx, item.ref, selected)
        except TaskerError as error:
            self.show_error(error)
            return
        launcher = detect_launcher(self.ctx.env)
        note = f"{item.title}\nIn {home_relative(launch.folder)} · opens in {launcher_label(launcher)}"
        options = [(harness.name, harness.display) for harness in installed]
        screen = ChoiceScreen(f"Work on {item.ref}", options, note, selected=launch.harness.name)
        self.push_screen(screen, lambda choice: choice and self._start_work(item.ref, choice, launcher))

    def _start_work(self, ref: str, harness: str, launcher: str) -> None:
        try:
            launch = prepare_work(self.ctx, ref, harness)
            remember_harness(self.ctx, launch.harness.name)
            if launcher == "here":
                self._run_here(launch)
            else:
                open_tab(launcher, launch, self.ctx.env)
                self.notify(f"Opened {ref} in {launcher_label(launcher)} with {launch.harness.display}", markup=False)
        except TaskerError as error:
            self.show_error(error)
        finally:
            self.reload()

    def _run_here(self, launch: WorkLaunch) -> None:
        name_tab_here(self.ctx, launch)
        try:
            with self.suspend():
                subprocess.run(launch.argv, cwd=launch.folder, check=False)
        except FileNotFoundError:
            raise UsageError(f"{launch.harness.display} ({launch.argv[0]!r}) was not found.") from None
        except SuspendNotSupported:
            raise UsageError("The agent cannot be started from this terminal.") from None
