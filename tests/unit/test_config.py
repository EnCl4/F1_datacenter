"""Where the data folder comes from, and what happens with a setting that has the old name."""

from __future__ import annotations

from pathlib import Path

import pytest

from rdc.config import DEFAULT_DATA_DIR, ConfigError, load_paths, resolve_data_dir

NAMES = ("RDC_DATA_DIR", "RDC_ALLOW_SYNC_ROOT", "F1DC_DATA_DIR", "F1DC_ALLOW_SYNC_ROOT")


@pytest.fixture(autouse=True)
def no_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)


def test_without_a_setting_the_usual_folder_is_used() -> None:
    assert resolve_data_dir() == DEFAULT_DATA_DIR.resolve()


def test_the_new_setting_wins_over_the_old_one(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("F1DC_DATA_DIR", str(tmp_path / "old"))
    monkeypatch.setenv("RDC_DATA_DIR", str(tmp_path / "new"))
    assert resolve_data_dir() == (tmp_path / "new").resolve()


def test_a_folder_that_is_given_wins_over_every_setting(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("F1DC_DATA_DIR", str(tmp_path / "old"))
    assert resolve_data_dir(tmp_path / "given") == (tmp_path / "given").resolve()


def test_only_the_old_folder_setting_stops_the_app(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("F1DC_DATA_DIR", str(tmp_path / "old"))
    with pytest.raises(ConfigError, match="F1DC_DATA_DIR is now called RDC_DATA_DIR"):
        load_paths()
    assert not (tmp_path / "old").exists()


def test_only_the_old_permission_stops_the_app(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("F1DC_ALLOW_SYNC_ROOT", "1")
    with pytest.raises(ConfigError, match="F1DC_ALLOW_SYNC_ROOT is now called RDC_ALLOW_SYNC_ROOT"):
        load_paths(tmp_path / "data")
    assert not (tmp_path / "data").exists()


def test_the_old_permission_is_ignored_beside_the_new_one(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("F1DC_ALLOW_SYNC_ROOT", "0")
    monkeypatch.setenv("RDC_ALLOW_SYNC_ROOT", "1")
    assert resolve_data_dir(tmp_path / "OneDrive" / "data").name == "data"


def test_the_recorder_window_shows_the_message(monkeypatch, tmp_path: Path) -> None:
    """Its shortcut has no console: without a window, the click would do nothing."""
    from rdc.launcher import app

    shown: list[str] = []
    monkeypatch.setattr(app, "_show_error", shown.append)
    monkeypatch.setenv("F1DC_DATA_DIR", str(tmp_path / "old"))
    with pytest.raises(ConfigError):
        app.main()
    assert shown == ["F1DC_DATA_DIR is now called RDC_DATA_DIR. Rename it, then start again."]
