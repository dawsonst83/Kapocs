"""Két lap a nem széles képernyőn: előbb a Kapocs, a Page Down a megnyitott programokra lapoz."""
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import (QHBoxLayout, QLineEdit, QPushButton, QScrollArea, QStackedWidget, QVBoxLayout,
                             QWidget)

from kapocs.desktop import lapozo, programablak

DOWN, UP = Qt.Key.Key_PageDown, Qt.Key.Key_PageUp


@pytest.fixture
def desk(app, monkeypatch):
    monkeypatch.setattr(programablak, "QDBusConnection", SimpleNamespace(
        sessionBus=lambda: SimpleNamespace(registerObject=lambda *a: False, unregisterObject=lambda *a: None),
        RegisterOption=SimpleNamespace(ExportAllSlots=0)))
    scripts = []
    monkeypatch.setattr(programablak, "_run_script", lambda name, source, **k: scripts.append(source) or True)
    monkeypatch.setattr(programablak, "_unload", lambda name: None)
    size = [QRect(0, 0, 1920, 1080)]
    settings = {}
    window = QWidget()
    window.screen_size, window.scripts, window.values = size, scripts, settings
    window.windowHandle = lambda: SimpleNamespace(screen=lambda: SimpleNamespace(
        geometry=lambda: size[0], availableGeometry=lambda: size[0]))
    window.ctrl = SimpleNamespace(locked=False, opt=lambda _k, default=None: default, settings=SimpleNamespace(
        value=lambda key, default=None, type=None: settings.get(key, default)))
    window.resize(1920, 1080)
    window.central = QWidget(window)
    window.central.resize(1920, 1080)
    window.side = QWidget(window.central)
    outer = QVBoxLayout(window.central)
    outer.setContentsMargins(58, 0, 0, 0)
    home = QWidget()
    home.header_glass = QWidget()
    home.header_glass.setFixedHeight(64)
    home.header_layout = QHBoxLayout(home.header_glass)
    outer.addWidget(home.header_glass)
    window.home_page = home
    window.stack, window.other = QStackedWidget(), QWidget()
    home_layout = QVBoxLayout(home)
    home.home_scroll = QScrollArea()
    tall = QWidget()
    tall.setFixedSize(600, 2600)
    home.home_scroll.setWidget(tall)
    window.card_button = QPushButton("kártya", tall)
    home_layout.addWidget(home.home_scroll)
    window.stack.addWidget(home)
    window.stack.addWidget(window.other)
    window.field = QLineEdit(window.other)
    window.desktop_content_row = QHBoxLayout()
    window.desktop_content_row.addWidget(window.stack)
    outer.addLayout(window.desktop_content_row, 1)
    window.show()
    app.processEvents()
    manager = window._quick_windows = programablak.QuickWindows(window)
    yield window
    app.removeEventFilter(manager)
    app.aboutToQuit.disconnect(manager.close)
    manager.close()
    window.hide()
    window.deleteLater()


def open_program(manager, token):
    button = manager.header_button(token, QPushButton().icon(), None)
    manager.row.addWidget(button)
    manager.entries[token] = dict(id="ablak-" + token, button=button, app_ids=[], item=dict(label=token, target=""))
    manager.refresh()


def test_melyik_kepernyon(desk):
    assert lapozo.is_paged(desk)
    for size, paged in (((3440, 1440), False), ((2560, 1440), True), ((2560, 1080), False), ((1366, 768), True)):
        desk.screen_size[0] = QRect(0, 0, *size)
        assert lapozo.is_paged(desk) is paged
    desk.screen_size[0] = QRect(0, 0, 1920, 1080)
    desk.values[programablak.QUICK_WIDTH_KEY] = 40           # aki maga osztotta le, annál az marad
    assert not lapozo.is_paged(desk)


def test_a_program_teljes_lapot_kap(desk):
    pane = programablak._quick_pane(desk)
    header = desk.home_page.header_glass
    assert pane.x() > desk.central.mapToGlobal(QPoint(58, 0)).x() - 1 and pane.right() == 1920 - 1 - programablak.GAP
    assert pane.y() > header.mapToGlobal(QPoint(0, header.height())).y()
    assert pane.bottom() == 1080 - 1 - programablak.GAP and pane.width() > 1800


def test_lapozas(desk):
    manager = desk._quick_windows
    pager, bar = manager.pager, desk.home_page.home_scroll.verticalScrollBar()
    assert not pager.dots.isVisible()
    QTest.keyClick(desk.side, DOWN)
    assert pager.side == 0 and not desk.scripts               # nincs mire lapozni
    open_program(manager, "firefox")
    open_program(manager, "konsole")
    assert pager.dots.isVisible() and pager.side == 0
    # a Kezdőlap előbb végiggörög, csak a végén lapoz
    bar.setValue(0)
    pressed = 0
    while pager.side == 0 and pressed < 12:
        before = bar.value()
        target = desk.side if pressed % 2 else desk.card_button      # a bal sávról és a kártyáról is
        target.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        target.setFocus()
        QTest.keyClick(target, DOWN)
        pressed += 1
        assert pager.side == 1 or bar.value() > before
    assert pager.side == 1 and manager.active == "firefox" and bar.value() == bar.maximum() and pressed > 2
    assert "window.minimized = false" in desk.scripts[-1]
    QTest.keyClick(desk.side, DOWN)
    assert manager.active == "firefox"                        # a 2. lap az utolsó
    # vissza: a programok a tálcára kerülnek, a fülük marad
    QTest.keyClick(desk.side, UP)
    assert pager.side == 0 and manager.active is None and "window.minimized = true" in desk.scripts[-1]
    assert len(pager.items()) == 2
    # legközelebb az jön elő, amelyik utoljára látszott
    manager.activate("konsole")
    pager.left()
    assert pager.right() and manager.active == "konsole"


def test_kozos_billentyu_barmelyik_programbol(desk):
    manager = desk._quick_windows
    for name in ("a", "b"):
        open_program(manager, name)
    seen = []
    for event in ("next", "next", "next", "previous", "previous", "previous"):
        manager.windowEvent("shortcut", event, "")
        seen.append(manager.active)
    assert seen == ["a", "b", "b", "a", None, None]


def test_iras_kozben_nem_lapoz(desk):
    manager = desk._quick_windows
    open_program(manager, "a")
    desk.stack.setCurrentWidget(desk.other)
    desk.field.setFocus()
    QTest.keyClick(desk.field, DOWN)
    assert manager.pager.side == 0
    desk.field.clearFocus()
    QTest.keyClick(desk.other, DOWN)
    assert manager.pager.side == 1
    desk.ctrl.locked = True
    assert not manager.pager.left() and not manager.pager.active


def test_potty_es_talcara_tett_ablak(desk):
    manager = desk._quick_windows
    open_program(manager, "a")
    dots = manager.pager.dots
    QTest.mouseClick(dots, Qt.MouseButton.LeftButton, pos=QPoint(36, 12))
    assert manager.pager.side == 1
    manager.frame_pane = QRect(0, 0, 100, 100)
    manager.windowEvent("a", "geometry", "ablak-a|hidden")    # a felhasználó maga tette a tálcára
    assert manager.pager.side == 0
    QTest.mouseClick(dots, Qt.MouseButton.LeftButton, pos=QPoint(36, 12))
    assert manager.pager.side == 1
    QTest.mouseClick(dots, Qt.MouseButton.LeftButton, pos=QPoint(8, 12))
    assert manager.pager.side == 0


def test_szeles_kepernyon_minden_a_regi(desk):
    desk.screen_size[0] = QRect(0, 0, 3440, 1440)
    manager = desk._quick_windows
    open_program(manager, "a")
    assert not manager.pager.dots.isVisible() and not manager.pager.right()
    desk.stack.setCurrentWidget(desk.other)
    QTest.keyClick(desk.other, DOWN)
    assert not desk.scripts
