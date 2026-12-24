"""A csomagolási effekt két kapcsolója és az áthelyezéssel egyező ablak."""
from types import SimpleNamespace

from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QPushButton, QSlider, QVBoxLayout, QWidget

from kapocs.atvitel import ProbaPanel
from kapocs.beallitasok import SettingsDialog
from kapocs.uveglap import tint


class Controls(QWidget):
    _archive_controls = SettingsDialog._archive_controls
    _save_archive_controls = SettingsDialog._save_archive_controls
    _try_archive = SettingsDialog._try_archive
    _start_demo = SettingsDialog._start_demo
    _end_demo = SettingsDialog._end_demo
    _sync_pack = SettingsDialog._sync_pack

    def __init__(self, ctrl):
        super().__init__()
        self.ctrl = ctrl
        self._demo_saved = self._demo_panel = self._demo_effect = None
        self.copy_try, self.move_try, self.break_try = QPushButton(), QPushButton(), QPushButton()
        self.ink = dict(text="#ffffff", icon="#ffffff")
        self.own_tint = tint()[0]
        self.tint_strength, self.pane_clear = QSlider(), QSlider()
        self._archive_controls(QVBoxLayout(self))


def test_archive_settings(app, tmp_path):
    st = QSettings(str(tmp_path / "test.ini"), QSettings.Format.IniFormat)
    ctrl = SimpleNamespace(settings=st, opt=lambda key, default: st.value("opt/" + key, default, type=bool))
    form = Controls(ctrl)
    for key in ("pack_glass", "unpack_glass"):
        for name, check in form.archive_checks.items():
            check.setChecked(name != key)
        form._save_archive_controls()
        form = Controls(ctrl)
        assert all(check.isChecked() == (name != key) for name, check in form.archive_checks.items())
    form.show()
    reference = ProbaPanel(form, True)
    size = reference.size()
    reference.hide()
    for unpack, button in enumerate(form.archive_tries):
        button.click()
        panel = form._demo_panel
        assert panel.isVisible() and panel.size() == size
        assert panel.glass.unpack == bool(unpack)
        assert not form.move_try.isEnabled()
        panel._feeder.stop()
        for pct in (25, 50, 75, 99):
            panel.progress(pct)
            for _ in range(120):
                panel.glass.step(.02)
            assert len(panel.glass.arrived()) == pct
            assert not panel.grab().isNull()
        panel.advance()
        for _ in range(140):
            panel.glass.step(.02)
        assert panel.glass.shine == 1 and len(panel.glass.arrived()) == 100
        panel.cancel_btn.click()
        assert form._demo_panel is None and form.move_try.isEnabled()
    form.close()
