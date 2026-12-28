"""A bal sáv hosszú neve rámutatáskor végig olvasható (savnev.py)."""
import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QFontMetrics, QIcon, QMouseEvent, QWheelEvent
from PyQt6.QtWidgets import QWidget

from kapocs.ablak import SIDE_WIDE
from kapocs.elemek import SIDE_ICON_COL, SideButton
from test_fajlpanelek import wait

LONG = "Google Drive  /home/valaki/Nagyon hosszú nevű mappa a felhőben"


@pytest.fixture
def side(app, monkeypatch):
    holder = QWidget()
    holder.resize(SIDE_WIDE, 200)
    buttons = [SideButton(QIcon(), "gomb", parent=holder, label=label) for label in (LONG, "Gmail")]
    for n, button in enumerate(buttons):
        button.move(7, 10 + 50 * n)
        button.setFixedWidth(SIDE_WIDE - 14)
        button.over = False
        monkeypatch.setattr(button, "underMouse", lambda button=button: button.over)
    holder.show()
    app.processEvents()
    yield buttons
    holder.hide()
    holder.deleteLater()
    app.processEvents()


def point(app, button):
    from PyQt6.QtGui import QEnterEvent
    button.over = True
    here = QPointF(10, 10)
    app.sendEvent(button, QEnterEvent(here, here, QPointF(button.mapToGlobal(QPoint(10, 10)))))


def leave(app, button):
    button.over = False
    app.sendEvent(button, QEvent(QEvent.Type.Leave))


def test_a_hosszu_nev_jobbra_kibomlik(side, app):
    long, short = side
    point(app, long)
    assert long.whole is None                                            # csak ha az egér megáll rajta
    assert wait(lambda: long.whole is not None and long.whole.reach == long.whole.width())
    tag = long.whole
    assert tag.isVisible() and tag.width() > long.width() and tag.height() == long.height()
    assert tag.pos() == long.mapToGlobal(QPoint(0, 0))                   # pontosan a gombból nő ki
    room = tag.width() - SIDE_ICON_COL - 10
    metrics = QFontMetrics(long._name_font(True))
    assert metrics.elidedText(LONG, Qt.TextElideMode.ElideRight, room) == LONG       # nincs levágva
    assert tag.windowFlags() & Qt.WindowType.WindowTransparentForInput   # a kattintás a gombé marad
    leave(app, long)
    assert long.whole is None and not tag.isVisible()


def test_ami_kifer_az_nem_nyulik_meg(side, app):
    long, short = side
    point(app, short)
    assert not wait(lambda: short.whole is not None, .5)
    leave(app, short)
    long.setFixedWidth(SIDE_ICON_COL)                                    # becsukott sáv: csak az ikon látszik
    point(app, long)
    assert not wait(lambda: long.whole is not None, .5)
    long.setFixedWidth(SIDE_WIDE - 14)                                   # kicsúszott alatta: most már jöhet
    assert wait(lambda: long.whole is not None)


@pytest.mark.parametrize("what", ("katt", "görgő", "elrejtés", "átméretezés"))
def test_eltunik_ha_mas_tortenik(side, app, what):
    long, _short = side
    clicks = []
    long.clicked.connect(lambda: clicks.append(1))
    point(app, long)
    assert wait(lambda: long.whole is not None)
    here, glob = QPointF(20, 20), QPointF(long.mapToGlobal(QPoint(20, 20)))
    if what == "katt":
        for kind, held in ((QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton), (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
            app.sendEvent(long, QMouseEvent(kind, here, glob, Qt.MouseButton.LeftButton, held, Qt.KeyboardModifier.NoModifier))
            assert long.whole is None
        assert clicks == [1]
    elif what == "görgő":
        app.sendEvent(long, QWheelEvent(here, glob, QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                                        Qt.ScrollPhase.NoScrollPhase, False))
    elif what == "elrejtés":
        long.hide()
    else:
        long.setFixedWidth(100)
    assert long.whole is None
