"""A webkártya üvege a valódi asztali felépítésben. Külön folyamatban fut (test_webuveg.py), mert a főablak osztályait
az asztali mód lecseréli."""
import os
from pathlib import Path

import pytest
from PyQt6.QtCore import QPoint, QUrl
from PyQt6.QtGui import QColor, QGuiApplication, QImage, QPainter
from PyQt6.QtTest import QTest

from test_webuveg import HTML, _wait, look


def test_asztali_mod(app, tmp_path, monkeypatch):
    from kapocs import ablak
    from kapocs.common import APP_ID, QSettings
    from kapocs.desktop import apply_desktop_widgets
    from kapocs.desktop.programablak import QUICK_WIDTH_KEY
    wall = QImage(1920, 1080, QImage.Format.Format_RGB32)
    wall.fill(QColor("#2a8090"))                                                # közepes: a Kapocs itt sötét betűs
    p = QPainter(wall)
    for n in range(500):
        p.fillRect((n * 997) % 1920, (n * 613) % 1080, 3, 2, QColor("#ffffff"))
    p.end()
    assert wall.save(str(tmp_path / "asztal.png"))
    monkeypatch.setattr(ablak, "kde_wallpaper", lambda: str(tmp_path / "asztal.png"))
    st = QSettings(APP_ID, APP_ID)
    for key, value in {"look/mode": "light", "glass/clear": 90, "glass/desktop_prism": True, "opt/glass": True,
                       "glass/mode": "wallpaper", "security/scan_usb": False, "opt/show_nearby": False}.items():
        st.setValue(key, value)
    apply_desktop_widgets("szabad")
    from kapocs.main import Controller
    monkeypatch.setattr(Controller, "_notify", lambda *a, **k: None)
    monkeypatch.setattr("kapocs.kezdolap.peripheral_batteries", lambda: [])     # a valódi egeret ne kérdezze
    monkeypatch.setattr(QGuiApplication, "platformName", staticmethod(lambda: "wayland"))
    st.setValue(QUICK_WIDTH_KEY, 53)                                            # a kártya az oldal mellett, nem külön lapon
    ctrl = Controller(app, "szabad", Path(tmp_path), lambda *a: True)
    window = ctrl.window
    window.resize(app.primaryScreen().size())
    ctrl.show_window(window.home_index)
    window.resize(app.primaryScreen().size())
    window.apply_glass()
    try:
        card = window.home_page.add_webcard("http://localhost:9/uveg", "Üveg")
        window.open_folder(str(tmp_path), "Próba")
        assert _wait(app, lambda: window.web_panel.isVisible() and window.web_panel.card is card)
        assert window.central.transparent_home                                  # az élő gépen is ez a helyzet
        done = []
        card.view.page().loadFinished.connect(done.append)
        QTest.qWait(300)
        done.clear()
        card.view.page().setHtml(HTML, QUrl("https://example.org/"))
        assert _wait(app, lambda: done)
        card.glass_btn.click()
        assert _wait(app, lambda: card.glass.path and look(app, card.view)[4])
        QTest.qWait(900)
        image = card.glass.picture()
        if os.environ.get("KAPOCS_KEPEK"):
            shown = wall.scaled(window.size())
            p = QPainter(shown)
            p.drawPixmap(0, 0, window.grab())
            p.end()
            shown.save(os.path.join(os.environ["KAPOCS_KEPEK"], "B3_web_asztali.png"))
        middle = QColor(card.glass.look[1])
        assert card.glass.look[2] and middle.lightness() < 110                  # nem fehéredik ki
        assert middle.blue() > middle.red() + 40 and middle.green() > 60, middle.name()          # az asztal színe, nem fekete
        points = [image.pixelColor(x, y).lightness() for y in range(0, image.height(), 2) for x in range(0, image.width(), 2)]
        assert max(points) - sorted(points)[len(points) // 2] > 60              # a háttérkép részletei is látszanak
        spot = card.tabs.mapTo(window, QPoint(0, 0))
        assert image.size() == card.tabs.size() and spot.x() > window.width() // 4
    finally:
        window.home_page.remove_webcard(card.data["id"])
        window.hide()
        ctrl.shutdown()
