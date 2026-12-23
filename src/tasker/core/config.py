import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


def tasker_home(env: dict[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    value = env.get("TASKER_HOME")
    return Path(value).expanduser() if value else Path.home() / ".tasker"


@dataclass
class BackupSettings:
    interval_minutes: int = 0
    keep_recent: int = 50
    keep_daily: int = 30


PANEL_SIZES = ("sidebar_width", "detail_width", "detail_height", "files_width", "files_height")
DETAIL_POSITIONS = ("right", "bottom")
TUI_TABLES = ("current", "backlog", "ideas", "global")  # tables with a saved sort and filter


@dataclass
class TuiSettings:
    icons: bool = True
    theme: str | None = None
    detail: str = "right"
    idea_detail: str = "right"
    sidebar_width: int | None = None
    detail_width: int | None = None
    detail_height: int | None = None
    files_width: int | None = None
    files_height: int | None = None
    sort_current: str = ""
    sort_backlog: str = ""
    sort_ideas: str = ""
    sort_global: str = ""
    filter_current: str = ""
    filter_backlog: str = ""
    filter_ideas: str = ""
    filter_global: str = ""


@dataclass
class SessionSettings:
    rename: bool = True
    name_format: str = "{ref} {title}"
    max_length: int = 30


@dataclass
class WorkSettings:
    harness: str | None = None
    last_harness: str | None = None


@dataclass
class UpdatesSettings:
    check_interval_minutes: int = 60


@dataclass
class Config:
    home: Path
    data_root: Path | None = None
    clone_dir: Path = field(default_factory=lambda: Path("~/Work").expanduser())
    backup: BackupSettings = field(default_factory=BackupSettings)
    tui: TuiSettings = field(default_factory=TuiSettings)
    session: SessionSettings = field(default_factory=SessionSettings)
    work: WorkSettings = field(default_factory=WorkSettings)
    updates: UpdatesSettings = field(default_factory=UpdatesSettings)

    @property
    def path(self) -> Path:
        return self.home / "config.toml"

    @property
    def db_path(self) -> Path:
        return self.home / "tasker.db"


def load_config(home: Path) -> Config:
    config = Config(home=home)
    path = config.path
    if not path.exists():
        return config
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    if data.get("data_root"):
        config.data_root = Path(data["data_root"]).expanduser()
    if data.get("clone_dir"):
        config.clone_dir = Path(data["clone_dir"]).expanduser()
    backup = data.get("backup", {})
    for name in ("interval_minutes", "keep_recent", "keep_daily"):
        if name in backup:
            setattr(config.backup, name, int(backup[name]))
    tui = data.get("tui", {})
    if "icons" in tui:
        config.tui.icons = bool(tui["icons"])
    if tui.get("theme"):
        config.tui.theme = str(tui["theme"])
    for name in ("detail", "idea_detail"):
        if tui.get(name) in DETAIL_POSITIONS:
            setattr(config.tui, name, tui[name])
    for name in PANEL_SIZES:
        if name in tui:
            setattr(config.tui, name, int(tui[name]))
    for kind in ("sort", "filter"):
        for table in TUI_TABLES:
            name = f"{kind}_{table}"
            if isinstance(tui.get(name), str):
                setattr(config.tui, name, tui[name])
    session = data.get("session", {})
    if "rename" in session:
        config.session.rename = bool(session["rename"])
    if session.get("name_format"):
        config.session.name_format = str(session["name_format"])
    if "max_length" in session:
        config.session.max_length = int(session["max_length"])
    work = data.get("work", {})
    for name in ("harness", "last_harness"):
        if work.get(name):
            setattr(config.work, name, str(work[name]))
    updates = data.get("updates", {})
    if "check_interval_minutes" in updates:
        config.updates.check_interval_minutes = max(0, int(updates["check_interval_minutes"]))
    return config


def _toml_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    text = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{text}"'


def _section(name: str, settings: object, defaults: object) -> list[str]:
    """Only values that differ from the defaults are written, so that changed defaults reach existing configs."""
    changed = [
        f"{key} = {_toml_value(value)}"
        for key, value in vars(settings).items()
        if value is not None and value != getattr(defaults, key)
    ]
    return ["", f"[{name}]", *changed] if changed else []


def save_config(config: Config) -> None:
    lines = []
    if config.data_root is not None:
        lines.append(f"data_root = {_toml_value(config.data_root)}")
    lines.append(f"clone_dir = {_toml_value(config.clone_dir)}")
    lines += _section("backup", config.backup, BackupSettings())
    lines += _section("tui", config.tui, TuiSettings())
    lines += _section("session", config.session, SessionSettings())
    lines += _section("work", config.work, WorkSettings())
    lines += _section("updates", config.updates, UpdatesSettings())
    config.home.mkdir(parents=True, exist_ok=True)
    tmp = config.path.with_suffix(".toml.tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tmp.replace(config.path)
