from pathlib import Path

import pytest

from tasker.core import files
from tasker.core.config import Config, load_config, save_config
from tasker.core.context import Context
from tasker.core.errors import NotInitialized, UsageError
from tasker.core.init import init_data_root


def test_config_writes_only_changed_settings(tmp_path):
    config = Config(home=tmp_path, data_root=Path("/data"))
    save_config(config)
    assert "[backup]" not in config.path.read_text()
    config.backup.interval_minutes = 15
    config.tui.theme = "nord"
    save_config(config)
    text = config.path.read_text()
    assert "interval_minutes = 15" in text and "keep_recent" not in text
    assert '[tui]\ntheme = "nord"' in text
    assert load_config(tmp_path).backup.keep_recent == 50


def test_config_round_trip(tmp_path):
    config = Config(home=tmp_path, data_root=Path('/data/with "quote"'))
    config.backup.keep_daily = 7
    save_config(config)
    loaded = load_config(tmp_path)
    assert loaded.data_root == Path('/data/with "quote"')
    assert loaded.backup.keep_daily == 7
    assert loaded.clone_dir == config.clone_dir


def test_work_settings_round_trip(tmp_path):
    config = Config(home=tmp_path)
    config.work.last_harness = "codex"
    save_config(config)
    text = (tmp_path / "config.toml").read_text()
    assert "[work]" in text
    assert 'last_harness = "codex"' in text
    assert not any(line.startswith("harness =") for line in text.splitlines())
    loaded = load_config(tmp_path)
    assert loaded.work.last_harness == "codex"
    assert loaded.work.harness is None


def test_uninitialized_context_refuses_database():
    context = Context.create()
    with pytest.raises(NotInitialized):
        context.conn  # noqa: B018


def test_init_new_folder(data_root):
    context = Context.create()
    result = init_data_root(context, data_root)
    assert not result.adopted
    assert set(result.created) == {"projects/", "ideas/", "backup/", "tasker.toml"}
    assert (data_root / "tasker.toml").read_text().startswith(f"format = {files.FORMAT_VERSION}")
    assert load_config(context.config.home).data_root == data_root.resolve()
    assert context.config.db_path.exists()


def test_init_adopts_existing_root(data_root):
    init_data_root(Context.create(), data_root)
    result = init_data_root(Context.create(), data_root)
    assert result.adopted
    assert result.created == []


def test_init_non_empty_folder_needs_confirmation(data_root):
    (data_root / "projects" / "tasker").mkdir(parents=True)
    with pytest.raises(UsageError) as error:
        init_data_root(Context.create(), data_root)
    assert error.value.candidates == [{"entry": "projects"}]
    result = init_data_root(Context.create(), data_root, confirmed=True)
    assert result.created == ["ideas/", "backup/", "tasker.toml"]


def test_init_refuses_switch_without_flag(tmp_path, data_root):
    init_data_root(Context.create(), data_root)
    other = tmp_path / "other"
    with pytest.raises(UsageError):
        init_data_root(Context.create(), other)
    result = init_data_root(Context.create(), other, switch=True)
    assert result.switched_from == data_root.resolve()


def test_init_rejects_newer_format(data_root):
    data_root.mkdir()
    (data_root / "tasker.toml").write_text("format = 99\n")
    with pytest.raises(UsageError):
        init_data_root(Context.create(), data_root)
