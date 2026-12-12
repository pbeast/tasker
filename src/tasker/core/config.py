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
    interval_minutes: int = 60
    keep_recent: int = 24
    keep_daily: int = 30


@dataclass
class TuiSettings:
    icons: bool = True
    theme: str | None = None


@dataclass
class Config:
    home: Path
    data_root: Path | None = None
    clone_dir: Path = field(default_factory=lambda: Path("~/Work").expanduser())
    backup: BackupSettings = field(default_factory=BackupSettings)
    tui: TuiSettings = field(default_factory=TuiSettings)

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
    return config


def _toml_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    text = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{text}"'


def save_config(config: Config) -> None:
    lines = []
    if config.data_root is not None:
        lines.append(f"data_root = {_toml_value(config.data_root)}")
    lines.append(f"clone_dir = {_toml_value(config.clone_dir)}")
    lines.append("")
    lines.append("[backup]")
    lines.append(f"interval_minutes = {_toml_value(config.backup.interval_minutes)}")
    lines.append(f"keep_recent = {_toml_value(config.backup.keep_recent)}")
    lines.append(f"keep_daily = {_toml_value(config.backup.keep_daily)}")
    lines.append("")
    lines.append("[tui]")
    lines.append(f"icons = {_toml_value(config.tui.icons)}")
    if config.tui.theme:
        lines.append(f"theme = {_toml_value(config.tui.theme)}")
    config.home.mkdir(parents=True, exist_ok=True)
    tmp = config.path.with_suffix(".toml.tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tmp.replace(config.path)
