"""Cleanup must only ever remove what this launcher's install created."""

import pytest

from claude_portable import cleanup, paths


@pytest.fixture
def fake_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(paths, "home", lambda: home)
    monkeypatch.setenv("CLAUDE_PORTABLE_DATA_DIR", str(tmp_path / "data"))
    return home


def _simulate_install():
    p = paths.native_install_paths()
    p["local_bin"].mkdir(parents=True, exist_ok=True)
    p["binary"].write_text("bin")
    p["share"].mkdir(parents=True, exist_ok=True)
    (p["share"] / "versions").write_text("x")
    p["config_dir"].mkdir(exist_ok=True)
    p["config_file"].write_text("{}")
    return p


def test_no_record_means_nothing_removed(fake_home):
    p = _simulate_install()
    msgs = []
    cleanup.run_cleanup(cleanup.CleanupOptions(uninstall=True, remove_settings=True), None, msgs.append)
    assert p["binary"].exists() and p["share"].exists() and p["config_dir"].exists()


def test_uninstall_removes_only_launcher_created(fake_home):
    # User already had settings and another tool in ~/.local/bin before install.
    (fake_home / ".claude").mkdir()
    (fake_home / ".claude" / "keep.txt").write_text("user data")
    (fake_home / ".local" / "bin").mkdir(parents=True)
    (fake_home / ".local" / "bin" / "uv.exe").write_text("other tool")
    cleanup.InstallRecord.snapshot_before_install()
    p = _simulate_install()

    cleanup.run_cleanup(cleanup.CleanupOptions(uninstall=True, remove_settings=True), None, lambda m: None)

    assert not p["binary"].exists()
    assert not p["share"].exists()
    assert not p["config_file"].exists()  # created by install -> removed
    assert (fake_home / ".claude" / "keep.txt").exists()  # pre-existing -> kept
    assert (fake_home / ".local" / "bin" / "uv.exe").exists()  # unrelated -> kept


def test_snapshot_keeps_first_record(fake_home):
    first = cleanup.InstallRecord.snapshot_before_install()
    _simulate_install()
    second = cleanup.InstallRecord.snapshot_before_install()
    assert first.pre_existing == second.pre_existing
    assert second.pre_existing["binary"] is False


def test_launcher_data_keeps_record_while_files_remain(fake_home):
    cleanup.InstallRecord.snapshot_before_install()
    _simulate_install()
    (paths.app_data_dir() / paths.LOG_NAME).write_text("log")
    cleanup.remove_launcher_data(lambda m: None)
    folder = paths.app_data_dir(create=False)
    assert (folder / paths.RECORD_NAME).exists()
    assert not (folder / paths.LOG_NAME).exists()


def test_launcher_data_fully_removed_after_uninstall(fake_home):
    cleanup.InstallRecord.snapshot_before_install()
    _simulate_install()
    cleanup.run_cleanup(cleanup.CleanupOptions(uninstall=True, remove_settings=True,
                                               remove_launcher_data=True), None, lambda m: None)
    assert not paths.app_data_dir(create=False).exists()


def test_symlink_is_unlinked_not_followed(fake_home, tmp_path):
    target = tmp_path / "precious"
    target.mkdir()
    (target / "file.txt").write_text("keep")
    cleanup.InstallRecord.snapshot_before_install()
    share = paths.native_install_paths()["share"]
    share.parent.mkdir(parents=True)
    try:
        share.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks not permitted on this system")
    cleanup.run_cleanup(cleanup.CleanupOptions(uninstall=True), None, lambda m: None)
    assert (target / "file.txt").exists()
