"""Asztali módban a kinyitott bal sáv a programok fölé kerül, becsukva vissza a főablakba (desktop/nyitott_sav.py)."""
import pytest
from PyQt6.QtCore import QEvent, QRect
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from kapocs.ablak import SIDE_NARROW, SIDE_WIDE
from kapocs.desktop.nyitott_sav import ABOVE, ARRIVE_MS, OpenSidebar, raise_sidebar, wall_strip


@pytest.fixture
def ctrl(shared_ctrl):
    return shared_ctrl                 # egy közös főablak a teljes futáshoz (conftest.py)


@pytest.fixture
def layer(ctrl, app):
    w, calls = ctrl.window, []
    w.select(w.home_index)
    w.show()
    app.processEvents()
    # A képernyő nélküli Qt egere a sáv fölött áll: egy korábbi, hosszabb próba közben a sáv kinyílhatott.
    for running in (w.side_open_timer, w.side_close_timer, w.side_anim):
        running.stop()
    w._set_side_width(SIDE_NARROW)
    layer = OpenSidebar(w, lambda *a: calls.append(a) or True, SIDE_WIDE)
    layer.early.stop()
    layer.calls = calls
    old, w.side_layer = w.side_layer, layer
    yield layer
    w.side_anim.stop()
    w._set_side_width(SIDE_NARROW)
    layer.home()
    w.side_layer = old
    w.removeEventFilter(layer)
    layer.stand.deleteLater()
    layer.deleteLater()
    app.processEvents()


def test_nyitaskor_a_programok_fole_kerul(layer, ctrl, app):
    w = ctrl.window
    assert layer.in_main() is w.side
    assert layer.open()
    app.processEvents()
    assert w.side.window() is layer and layer.isVisible() and w.side.isVisible()
    assert layer.calls[-1][-1] == ABOVE and layer.calls[-1][3] == SIDE_WIDE
    # a főablakban a sáv képe áll a helyén, így semmi nem villan
    assert layer.in_main() is layer.stand and layer.stand.isVisible()
    assert layer.stand.geometry() == QRect(0, 0, SIDE_NARROW, w.central.height()) and not layer.stand.pixmap().isNull()
    n = len(layer.calls)
    assert layer.open() and len(layer.calls) == n                        # már kint van
    w._set_side_width(SIDE_WIDE)
    w._side_settled()
    assert layer.out                                                     # kinyitva ott marad
    w._set_side_width(SIDE_NARROW)
    w._side_settled()
    app.processEvents()
    assert not layer.out and not layer.isVisible() and not layer.stand.isVisible()
    assert w.side.parentWidget() is w.central and w.side.isVisible()
    assert w.side.geometry() == QRect(0, 0, SIDE_NARROW, w.central.height())


def test_nem_csukodik_be_amig_az_eger_ater(layer, ctrl, app, monkeypatch):
    w = ctrl.window
    layer.open()
    assert layer.holds()                                                 # az egér még nem ért át
    w.side_close_timer.stop()
    w._slide_side(False)
    assert w.side_close_timer.isActive() and w.side_anim.state() == w.side_anim.State.Stopped
    w.side_close_timer.stop()
    layer.arrived = True
    assert not layer.holds()
    monkeypatch.setattr(QApplication, "activePopupWidget", staticmethod(lambda: w))
    assert layer.holds()                                                 # nyitott menünél is vár
    monkeypatch.undo()
    layer.arrived = False
    monkeypatch.setattr(layer, "since", type("Ora", (), {"elapsed": lambda self: ARRIVE_MS, "start": lambda self: None})())
    assert not layer.holds()                                             # ha az egér közben elment, becsukódhat


def test_zarolaskor_es_atmeretezeskor_visszakerul(layer, ctrl, app):
    w = ctrl.window
    layer.open()
    w._set_side_width(SIDE_WIDE)
    w.set_locked(True)
    try:
        assert not layer.out and w.side.parentWidget() is w.central and not w.side.isVisible()
    finally:
        w.set_locked(False)
    assert w.side.isVisible()
    layer.open()
    w._set_side_width(SIDE_WIDE)
    QApplication.sendEvent(w, QEvent(QEvent.Type.Hide))
    assert not layer.out and w.side.width() == SIDE_NARROW


def test_reteg_nelkul_marad_a_foablakban(ctrl, app, monkeypatch, tmp_path):
    from kapocs import desktop
    w = ctrl.window
    monkeypatch.setattr(desktop, "float_window", lambda _r: (_ for _ in ()).throw(OSError("nincs fordító")))
    assert raise_sidebar(w, tmp_path, SIDE_WIDE) is None
    monkeypatch.setattr(desktop, "float_window", lambda _r: None)        # nem Wayland
    assert raise_sidebar(w, tmp_path, SIDE_WIDE) is None
    refused = OpenSidebar(w, lambda *a: False, SIDE_WIDE)
    refused.early.stop()
    assert not refused.open() and w.side.parentWidget() is w.central
    w.removeEventFilter(refused)
    refused.stand.deleteLater()
    refused.deleteLater()


def test_a_hatterkep_darabja_a_helyere_illik(tmp_path):
    from PyQt6.QtCore import QSize
    image = QImage(400, 100, QImage.Format.Format_RGB32)                 # a széle középről vágva: 100..300 látszik
    image.fill(QColor("blue"))
    for x in range(100, 150):
        for y in range(100):
            image.setPixelColor(x, y, QColor("red"))
    path = str(tmp_path / "kep.png")
    image.save(path)
    piece = wall_strip(path, QSize(200, 100), QRect(0, 10, 80, 50), 1.0)
    assert piece.size() == QSize(80, 50)
    assert piece.pixelColor(20, 20).red() > 200 and piece.pixelColor(70, 20).blue() > 200
    assert wall_strip(str(tmp_path / "nincs.png"), QSize(200, 100), QRect(0, 0, 80, 50), 1.0) is None


def test_hatter_szine_kep_nelkul(layer, ctrl, app):
    from kapocs.common import on_dark
    layer.open()
    ctrl.window._set_side_width(SIDE_WIDE)
    layer.wall = None
    central = ctrl.window.central
    old, central.enabled = central.enabled, False
    try:
        shot = QImage(layer.size(), QImage.Format.Format_ARGB32_Premultiplied)
        shot.fill(0)
        from PyQt6.QtCore import QPoint
        from PyQt6.QtGui import QRegion
        from PyQt6.QtWidgets import QWidget
        layer.render(shot, QPoint(), QRegion(), QWidget.RenderFlag(0))
        middle = shot.pixelColor(120, layer.height() // 2)
        assert middle.alpha() == 255 and (middle.lightness() < 90) == on_dark()
        assert shot.pixelColor(0, 0).alpha() == 0                        # a lekerekített sarkon kívül átlátszó
    finally:
        central.enabled = old
