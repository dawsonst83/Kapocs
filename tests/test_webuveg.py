"""A webkártya üveg háttere: kapcsolható, olvasható marad, és kikapcsolva a lap eredeti színei jönnek vissza."""
import json
import os
import time

import pytest
from PyQt6.QtCore import QSettings, QUrl
from PyQt6.QtGui import QColor, QImage, QLinearGradient, QPainter
from PyQt6.QtWebEngineCore import QWebEngineSettings
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from kapocs import webuveg
from kapocs.kezdolap_web import WebCard, _clean, new_webcard

HTML = """<html><head><style>body{margin:0;background:#fff;color:#202124;font:16px sans-serif}
#sav{position:fixed;left:0;top:0;width:58px;height:100vh;background:#f8f9fa} #fo{margin-left:90px;min-height:100vh;background:#fff}
#gomb{background:#1a73e8;color:#fff;width:120px;height:36px} #mezo{width:300px;height:40px;border:1px solid #ccc;border-radius:20px}
</style></head><body><div id="sav"></div><div id="fo"><h1>Webkártya</h1><p id="p">Szöveg a weblapon</p><a href="#">Egy hivatkozás</a>
<div id="mezo"></div><div id="gomb">Keresés</div></div></body></html>"""
DARK = QWebEngineSettings.WebAttribute.ForceDarkMode


class Backdrop(QWidget):
    colors = ("#17566a", "#2a7f90")

    def paintEvent(self, _event):
        p = QPainter(self)
        sky = QLinearGradient(0, 0, self.width(), self.height())
        for at, color in enumerate(self.colors):
            sky.setColorAt(at, QColor(color))
        p.fillRect(self.rect(), sky)
        p.end()


def _wait(app, cond, secs=12):
    end = time.monotonic() + secs
    while not cond() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    return cond()


@pytest.fixture
def card(app, tmp_path, monkeypatch):
    monkeypatch.setattr(webuveg, "on_dark", lambda: True)
    settings = QSettings(str(tmp_path / "web.ini"), QSettings.Format.IniFormat)
    window = Backdrop()
    card = WebCard(new_webcard("https://example.org", "Próba"), settings=settings)
    card.loaded = True                                                          # a hálózathoz nem nyúl
    QVBoxLayout(window).addWidget(card)
    card.setMinimumHeight(0)
    card.setMaximumHeight(16777215)
    window.resize(900, 640)
    window.show()
    card.saved = []
    card.changed.connect(card.saved.append)
    fill(app, card.view)
    yield card
    card.shutdown()
    window.close()
    window.deleteLater()


def fill(app, view):
    done = []
    view.page().loadFinished.connect(done.append)
    view.page().setHtml(HTML, QUrl("https://example.org/"))
    assert _wait(app, lambda: done)


def look(app, view):
    got = []
    view.page().runJavaScript("""JSON.stringify([...['body', '#fo', '#sav', '#gomb'].map(
        q => getComputedStyle(document.querySelector(q)).backgroundColor),
        (() => { const c = document.querySelector('canvas[data-kapocs-hatter]');
                 return c ? Array.from(c.getContext('2d').getImageData(c.width >> 1, c.height >> 1, 1, 1).data) : null; })()])""",
                              got.append)
    assert _wait(app, lambda: got)
    return json.loads(got[0])


CLEAR = "rgba(0, 0, 0, 0)"


def shot(card, name):
    if os.environ.get("KAPOCS_KEPEK"):
        card.window().grab().save(os.path.join(os.environ["KAPOCS_KEPEK"], name + ".png"))


def test_be_es_kikapcsolas(app, card):
    head = card.lay.itemAt(0).layout()
    assert head.indexOf(card.glass_btn) == head.indexOf(card.menu_btn) - 1 and card.glass_btn.isVisible()
    before, view = look(app, card.view), card.view
    assert before[0] == "rgb(255, 255, 255)" and before[4] is None and not card.glass_btn.isChecked()
    card.glass_btn.click()
    assert card.saved[-1]["glass"] is True
    assert _wait(app, lambda: look(app, view)[4])
    body, main, side, button, wall = look(app, view)
    assert body == main == side == CLEAR and button == "rgb(26, 115, 232)"      # a gombok színesek maradnak
    assert webuveg._gray(QColor(*wall)) <= webuveg.DARK_MOST + 3 and wall[2] > wall[0]          # sötét, kékes üveg
    assert view.page().settings().testAttribute(DARK)
    end = time.monotonic() + 1
    _wait(app, lambda: time.monotonic() > end)
    shot(card, "B1_web_uveg")
    fill(app, view)                                                             # új betöltés után is
    assert _wait(app, lambda: look(app, view)[4] and look(app, view)[1] == CLEAR)
    other = card._new_tab()                                                     # új lapon is
    fill(app, other)
    assert _wait(app, lambda: look(app, other)[4] and look(app, other)[1] == CLEAR)
    card.glass_btn.click()
    assert card.saved[-1]["glass"] is False
    for page in (other, view):                                                  # a háttérben lévő lap előhozáskor áll vissza
        card.tabs.setCurrentWidget(page)
        assert _wait(app, lambda: look(app, page) == before), (page is view, look(app, page))
        assert not page.page().settings().testAttribute(DARK) and not page.page().scripts().find(webuveg.SCRIPT_NAME)
    shot(card, "B2_web_eredeti")


def test_hatterlap_elohozaskor_is_uveges_lesz(app, card):
    first, second = card.view, card._new_tab()
    fill(app, second)
    end = time.monotonic() + .5
    _wait(app, lambda: time.monotonic() > end)                                  # az első közben befagyhat
    card.glass_btn.click()
    card.tabs.setCurrentWidget(first)
    assert _wait(app, lambda: look(app, first)[4] and look(app, first)[1] == CLEAR)


def test_a_foablak_kartyaja(shared_ctrl, app):
    """A valódi Kezdőlapon is van kapcsoló, a téma váltását követi, és a mentett kártyában megmarad."""
    from kapocs.kezdolap_web import load_webcards
    home, window = shared_ctrl.window.home_page, shared_ctrl.window
    card = home.add_webcard("http://localhost:9/uveg", "Üveg")
    try:
        app.processEvents()
        card.glass_btn.click()
        saved = {d["id"]: d for d in load_webcards(shared_ctrl.settings)}
        assert saved[card.data["id"]]["glass"] is True
        assert _wait(app, lambda: card.glass.look is not None) if card.tabs.isVisible() else True
        window.apply_glass()
        assert card.glass.settle.isActive()
    finally:
        home.remove_webcard(card.data["id"])
        app.processEvents()


def test_a_hatter_a_kartya_moge_igazodik(app, card):
    card.glass_btn.click()
    first = card.glass.look
    assert first is not None
    card.window().colors = ("#802020", "#a03030")
    card.window().resize(1000, 700)
    assert _wait(app, lambda: card.glass.look != first)
    red = QColor(card.glass.look[1])
    assert red.red() > red.blue()                                               # az látszik, ami mögötte van


@pytest.mark.parametrize("color", ("#ffffff", "#000000", "#7fb0c0", "#d02020"))
@pytest.mark.parametrize("dark", (True, False))
def test_minden_hatteren_olvashato(color, dark):
    def light(c):
        parts = [v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4 for v in (c.redF(), c.greenF(), c.blueF())]
        return .2126 * parts[0] + .7152 * parts[1] + .0722 * parts[2]
    image = QImage(60, 40, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    ground = light(webuveg.tint(image, dark).pixelColor(30, 20))
    ink = light(QColor("#e8eaed" if dark else "#202124"))
    assert (max(ground, ink) + .05) / (min(ground, ink) + .05) >= 4.5


def test_kevesebb_fedes_nyer():
    def need(color):
        image = QImage(60, 40, QImage.Format.Format_RGB32)
        image.fill(QColor(color))
        return webuveg.cover(image)
    assert need("#103040")[0] == 0 < need("#103040")[1]                         # sötét képre nem kell szinte semmi
    assert need("#f4f8fa")[1] == 0 < need("#f4f8fa")[0]
    assert need("#408f9e")[0] < need("#408f9e")[1] / 1.5


def test_asztali_felepitesben(tmp_path):
    """Az asztali mód főablaka átlátszóra törli a területét: a háttérkép ettől nem lehet fekete."""
    import subprocess
    import sys
    from pathlib import Path
    (tmp_path / ".config/autostart").mkdir(parents=True)
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/webuveg_scenario.py"],
                          cwd=Path(__file__).resolve().parents[1], env=dict(os.environ, HOME=str(tmp_path)),
                          capture_output=True, text=True, timeout=60)
    assert "1 passed" in done.stdout, done.stdout[-1500:]


def test_mentes():
    data = new_webcard("https://example.org")
    assert data["glass"] is False and _clean(dict(data, glass=True))["glass"] is True
    assert _clean({k: v for k, v in data.items() if k != "glass"})["glass"] is False                # a régi kártyák maradnak


def test_asztali_modban_a_hatterkep_latszik(app, card, tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr("kapocs.ablak.kde_wallpaper", lambda: str(tmp_path / "asztal.png"))
    wall = QImage(1600, 900, QImage.Format.Format_RGB32)
    wall.fill(QColor("#a01010"))
    assert wall.save(str(tmp_path / "asztal.png"))
    window = card.window()
    window.ctrl = SimpleNamespace(desktop_area="szabad")
    monkeypatch.setattr(Backdrop, "paintEvent", lambda *_a: None)               # az ablak itt átlátszó
    card.glass_btn.click()
    assert _wait(app, lambda: card.glass.path and QColor(card.glass.look[1]).red() > 60)
    assert QColor(card.glass.look[1]).blue() < 60
