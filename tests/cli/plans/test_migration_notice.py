from tasker.core import files


def test_the_first_command_after_upgrading_moves_plans(run, initialized, alpha_plans):
    item = run("add", "task", "Work", "-p", "alpha", "--json").json()["id"]
    (alpha_plans / "stray.md").write_text("x")
    marker = files.marker_path(initialized)
    marker.write_text(marker.read_text().replace(f"format = {files.FORMAT_VERSION}", "format = 1"))
    result = run("show", item)
    assert "notice: Moved 1 plan(s) into item folders" in result.stderr
    assert "notice: Created T-2 'Handle dangling plans' in alpha for plans no item linked: stray.md" in result.stderr
    assert "notice:" not in run("show", item).stderr


def _downgrade(root) -> None:
    marker = files.marker_path(root)
    marker.write_text(marker.read_text().replace(f"format = {files.FORMAT_VERSION}", "format = 1"))


def test_doctor_migrate_reports_the_upgrade_in_its_output(cli, run, initialized, alpha_plans):
    run("add", "task", "Work", "-p", "alpha")
    (alpha_plans / "stray.md").write_text("x")
    _downgrade(initialized)
    data = cli("doctor", "--migrate", "--json").json()
    assert data["migration"][0].startswith("Moved 1 plan(s) into item folders")
    assert "checks" in data


def test_doctor_migrate_with_nothing_to_move(cli, initialized):
    _downgrade(initialized)
    result = cli("doctor", "--migrate")
    assert result.stdout.splitlines()[0] == f"Data folder upgraded to format {files.FORMAT_VERSION}; nothing to move."
    assert "notice:" not in result.stderr


def test_doctor_migrate_when_up_to_date(cli, initialized):
    result = cli("doctor", "--migrate")
    assert result.stdout.splitlines()[0] == f"Data folder is up to date (format {files.FORMAT_VERSION})."
    assert cli("doctor", "--migrate", "--json").json()["migration"] == []


def test_doctor_without_migrate_only_warns(cli, run, initialized, alpha_plans):
    run("add", "task", "Work", "-p", "alpha")
    (alpha_plans / "stray.md").write_text("x")
    _downgrade(initialized)
    result = cli("doctor", "--json")
    check = next(check for check in result.json()["checks"] if check["name"] == "data format")
    assert check["status"] == "warn"
    assert check["message"] == "Data migration required"
    assert "notice:" not in result.stderr
    assert (alpha_plans / "stray.md").is_file()
    assert "format = 1" in files.marker_path(initialized).read_text()
    cli("doctor", "--migrate")
    check = next(check for check in cli("doctor", "--json").json()["checks"] if check["name"] == "data format")
    assert check["status"] == "ok"


def test_doctor_reports_a_data_folder_older_than_the_database(cli, run, initialized, alpha_plans):
    run("add", "task", "Work", "-p", "alpha")
    (alpha_plans / "stray.md").write_text("x")
    _downgrade(initialized)
    cli("doctor", "--migrate")
    _downgrade(initialized)
    (alpha_plans / "stray.md").write_text("x")

    data = cli("doctor", "--json").json()
    check = next(check for check in data["checks"] if check["name"] == "data format")
    assert (check["status"], check["message"]) == ("error", "The data folder is older than the database")
    result = cli("doctor", "--migrate")
    assert result.stdout.startswith("Data folder not upgraded: The data folder is older than the database")
    assert (alpha_plans / "stray.md").is_file()
    assert "notice: The data folder is older than the database" in run("list").stderr
