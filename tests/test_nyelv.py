from types import SimpleNamespace
import pytest


@pytest.mark.parametrize("code,label", [("en", "Settings"), ("de", "Einstellungen")])
def test_language(app, tmp_path, code, label):
    from kapocs import nyelv
    from PyQt6.QtCore import QSettings
    from PyQt6.QtWidgets import QPushButton
    settings = QSettings(str(tmp_path / "lang.ini"), QSettings.Format.IniFormat)
    settings.setValue(nyelv.KEY, code)
    nyelv.install(app, settings)
    choices = []
    home = SimpleNamespace(ctrl=SimpleNamespace(request_restart=lambda language: choices.append(language)))
    try:
        btn = nyelv.selector(home)
        assert btn.text().startswith(code.upper())
        assert btn.width() == 39
        btn.menu().actions()[0].trigger()
        assert choices == ["hu"]
        control = QPushButton("Beállítások")
        control.show()
        assert control.text() == label
        control.close()
    finally:
        app.removeEventFilter(app.ui_language)
        app.removeTranslator(app.qt_language)
        settings.setValue(nyelv.KEY, "hu")
        nyelv.install(app, settings)
