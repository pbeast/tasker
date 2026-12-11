from tasker import __version__


def test_help(cli):
    result = cli("--help")
    assert result.exit_code == 0
    assert "init" in result.stdout


def test_version(cli):
    result = cli("--version")
    assert result.stdout.strip() == f"tasker {__version__}"


def test_init_and_adopt(cli, data_root):
    first = cli("init", str(data_root), "--json")
    assert first.exit_code == 0
    assert first.json()["adopted"] is False
    second = cli("init", str(data_root))
    assert second.exit_code == 0
    assert "adopted" in second.stdout


def test_init_current_folder(cli, monkeypatch, data_root):
    data_root.mkdir()
    monkeypatch.chdir(data_root)
    result = cli("init", "--json")
    assert result.json()["data_root"] == str(data_root.resolve())


def test_init_non_empty_folder_without_tty(cli, data_root):
    (data_root / "notes").mkdir(parents=True)
    result = cli("init", str(data_root), "--json")
    assert result.exit_code == 2
    assert result.json()["error"]["code"] == "usage"
    assert cli("init", str(data_root), "--yes").exit_code == 0


def test_init_switch_error_is_usage(cli, tmp_path, data_root):
    cli("init", str(data_root))
    result = cli("init", str(tmp_path / "other"))
    assert result.exit_code == 2
    assert "--switch" in result.stderr
