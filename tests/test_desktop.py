"""A telepített asztali indító és a korábbi elrendezések átvétele."""

from types import SimpleNamespace

import pytest

from kapocs import kezdolap, kezdolap_racs
from kapocs.desktop import configure_desktop_cards, desktop_arguments, saved_desktop_area
from kapocs.desktop.szabad_racs import DesktopDashboard
from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QLabel


@pytest.mark.parametrize("area", ["teljes", "bal", "jobb", "alul", "szabad"])
def test_desktop_arguments_preserve_other_arguments(area):
    assert desktop_arguments([f"--desktop={area}", "--hidden"]) == (area, ["--hidden"])
    assert desktop_arguments(["--desktop"]) == ("szabad", [])
    assert desktop_arguments(["--window", "--hidden"]) == (None, ["--hidden"])
    assert desktop_arguments(["--send-nearby", "test"]) == (None, ["--send-nearby", "test"])


def test_invalid_desktop_area():
    with pytest.raises(ValueError):
        desktop_arguments(["--desktop=unknown"])


def test_desktop_layout_migrates_width_but_preserves_position(app, tmp_path, monkeypatch):
    old_values = (kezdolap.COLS, kezdolap_racs.COLS, kezdolap_racs.SIZES, kezdolap_racs.SNAP)
    settings = QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat)
    settings.setValue("home/layout", '{"order":["mem"],"span":{"mem":3},"height":{"mem":148}}')
    settings.setValue("home/desktop_card_positions", '{"mem":[84,100]}')
    monkeypatch.setattr("PyQt6.QtCore.QSettings", lambda *_: settings)
    dashboard = DesktopDashboard(settings, {"mem": (QLabel("Memória"), "Memória")}, {"mem": 3})
    try:
        configure_desktop_cards(SimpleNamespace(dash=dashboard, home_scroll=None), 3440)
        assert kezdolap_racs.COLS == 48
        assert dashboard.positions["mem"] == (84, 100)
        assert dashboard.layout_data["span"]["mem"] == 12
        assert dashboard.height_of("mem") == 148
        assert settings.value("home/layout_columns", type=int) == 48
    finally:
        kezdolap.COLS, kezdolap_racs.COLS, kezdolap_racs.SIZES, kezdolap_racs.SNAP = old_values


def test_update_check_runs_every_ten_minutes(shared_ctrl):
    assert shared_ctrl.peek_timer.interval() == 10 * 60 * 1000


def test_saved_desktop_area_preferred_over_full(monkeypatch, tmp_path):
    def profile(_program, name):
        return QSettings(str(tmp_path / (name + ".ini")), QSettings.Format.IniFormat)

    monkeypatch.setattr("PyQt6.QtCore.QSettings", profile)
    assert saved_desktop_area() is None
    profile("kapocs", "kapocs-desktop-preview").setValue("home/layout", '{"order":["mem"]}')
    assert saved_desktop_area() == "teljes"
    profile("kapocs", "kapocs-desktop-preview-szabad").setValue("home/desktop_card_positions", '{"mem":[84,100]}')
    assert saved_desktop_area() == "szabad"


@pytest.mark.parametrize("width,height,free_position", [(3440, 1440, True), (1920, 1080, False)])
def test_initial_desktop_layout_preserves_existing_edits(app, tmp_path, monkeypatch, width, height, free_position):
    original_globals = kezdolap.COLS, kezdolap_racs.COLS, kezdolap_racs.SIZES, kezdolap_racs.SNAP
    settings = QSettings(str(tmp_path / "new-desktop.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr("PyQt6.QtCore.QSettings", lambda *_: settings)
    keys = ("weather", "calendar", "mem", "disk:/", "disk:/demo/a")

    def page():
        cards = {key: (QLabel(key), key) for key in keys}
        dash = DesktopDashboard(settings, cards, dict.fromkeys(keys, 3))
        return SimpleNamespace(dash=dash, home_scroll=None)

    try:
        initial = page()
        configure_desktop_cards(initial, width, "szabad", height)
        assert initial.dash.layout_data["order"][:2] == ["weather", "calendar"]
        assert initial.dash.height_of("disk:/") == 162
        assert initial.dash.height_of("disk:/demo/a") == 148
        if free_position:
            assert initial.dash.positions["calendar"] == (633, 4)
            assert initial.dash.positions["disk:/demo/a"] == (1266, 180)
        else:
            assert initial.dash.positions == {}

        settings.setValue("home/desktop_card_positions", '{"calendar":[88,77]}')
        settings.sync()
        reopened = page()
        configure_desktop_cards(reopened, width, "szabad", height)
        assert reopened.dash.positions == {"calendar": (88, 77)}
    finally:
        kezdolap.COLS, kezdolap_racs.COLS, kezdolap_racs.SIZES, kezdolap_racs.SNAP = original_globals
