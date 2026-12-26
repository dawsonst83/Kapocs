"""A fejlécben a megnyitott gyorsműveletek fülei: szélesség, bezáró X."""
import os
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest


def test_megnyitott_program_fule_bezarhato(app, monkeypatch):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QHBoxLayout, QWidget
    from kapocs.desktop import programablak as pa

    monkeypatch.setattr(pa, "QDBusConnection", SimpleNamespace(
        sessionBus=lambda: SimpleNamespace(registerObject=lambda *a: False, unregisterObject=lambda *a: None),
        RegisterOption=SimpleNamespace(ExportAllSlots=0)))
    scripts = []
    monkeypatch.setattr(pa, "_run_script", lambda name, source: scripts.append(source) or True)
    monkeypatch.setattr(pa, "_unload", lambda name: None)
    w = QWidget()
    w.resize(1600, 100)
    w.ctrl = SimpleNamespace(locked=False)
    w.home_page = SimpleNamespace(header_layout=QHBoxLayout(w))
    w.home_page.header_layout.addStretch(1)
    m = pa.QuickWindows(w)
    try:
        for token in ("a", "b"):
            m.entries[token] = {"item": {"label": "Firefox", "target": "firefox", "kind": "app"},
                                "id": None, "button": None}
            m.windowEvent(token, "open", "ablak-" + token)
        w.show()
        app.processEvents()
        tab = m.entries["b"]["button"]
        # A 3,5 másodperces indítási ellenőrzés a csúszás közepére esik.
        m.frame_pane = w.rect()
        m.windowEvent("b", "unframed", "ablak-b")
        m.rescue(m.entries["b"]["item"])
        assert m.entries["b"]["button"] is tab and tab.isVisible()
        assert not scripts
        m.frame_pane = None
        m.windowEvent("b", "title", "ablak-b|Hírek <b> — Mozilla Firefox")
        m.windowEvent("b", "title", "másik|Nem ez")
        assert tab.activity == "Hírek <b>" and "&lt;b&gt;" in tab.toolTip() and tab.height() == pa.TAB_HEIGHT
        m.players = SimpleNamespace(set_active=lambda on: None, text_for=lambda ids: "Dal – Előadó")
        m.show_activity()
        assert tab.activity == "♪ Dal – Előadó" and not tab.grab().isNull()
        m.players = None
        m.windowEvent("b", "title", "ablak-b|Mozilla Firefox")
        assert tab.activity == ""
        x = tab.close_button
        assert tab.width() == pa.TAB_WIDTH and tab.text() == "Firefox"
        assert x.geometry().right() >= tab.width() - 4 and x.y() <= 3          # a jobb felső sarokban
        QTest.mouseClick(x, Qt.MouseButton.LeftButton)
        assert len(scripts) == 1 and "ablak-b" in scripts[0] and "closeWindow()" in scripts[0]
        assert m.active == "a" and "b" in m.entries          # nem vált rá; a fül az ablakkal együtt tűnik el
        QTest.mouseClick(tab, Qt.MouseButton.MiddleButton)
        assert len(scripts) == 2
        m.windowEvent("b", "closed", "ablak-b")
        QTest.qWait(20)
        assert "b" not in m.entries
        w.ctrl.locked = True
        m.close_window("a")
        assert len(scripts) == 2
        assert m.header_button("Webkártya", m.entries["a"]["button"].icon()).close_button is None
        w.resize(600, 100)
        m.fit_tabs()
        assert m.entries["a"]["button"].width() == pa.TAB_WIDTH
        w.resize(300, 100)
        m.fit_tabs()
        assert m.entries["a"]["button"].width() == 120
    finally:
        app.removeEventFilter(m)
        app.aboutToQuit.disconnect(m.close)
        m.closed = True


def test_ful_egy_kattintasra_valt(app):
    """Akkor is, ha kattintás közben elvész a fókusz, vagy az egér lecsúszik a fülről."""
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtGui import QIcon
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QHBoxLayout, QLineEdit, QWidget
    from kapocs.desktop.programablak import HeaderTab
    window, other, chosen, closed = QWidget(), QLineEdit(), [], []
    row = QHBoxLayout(window)
    tab = HeaderTab("Firefox", QIcon(), None, lambda: closed.append(1))
    row.addWidget(tab)
    tab.chosen.connect(lambda: chosen.append(1))
    window.show()
    other.show()
    left = Qt.MouseButton.LeftButton
    window.activateWindow()
    tab.setFocus()
    app.processEvents()
    QTest.mousePress(tab, left)
    other.activateWindow()
    app.processEvents()
    QTest.mouseRelease(tab, left)
    assert len(chosen) == 1
    QTest.mousePress(tab, left)
    QTest.mouseMove(tab, QPoint(-5, 5))
    QTest.mouseRelease(tab, left, pos=QPoint(-5, 5))
    assert len(chosen) == 2
    tab.click()                                              # billentyűzet
    assert len(chosen) == 3
    QTest.mouseClick(tab.close_button, left)                 # az X nem vált, csak bezár
    QTest.mouseClick(tab, Qt.MouseButton.MiddleButton)
    assert len(chosen) == 3 and len(closed) == 2
    window.close()
    other.close()


def test_ablakcimbol_a_tevekenyseg():
    from kapocs.desktop.programablak import window_activity as act
    assert act("YouTube - Zene — Mozilla Firefox", "Firefox") == "YouTube - Zene"
    assert act("Claude", "Claude") == "" and act("", "Firefox") == "" and act("Mozilla Firefox", "Mozilla Firefox") == ""
    assert act("Kapocs hibák - Claude", "Claude") == "Kapocs hibák" and act("a.txt - Kate", "Kate") == "a.txt"


PLAYER = """
import sys, time
from PyQt6.QtCore import QCoreApplication, QEventLoop, QObject, pyqtSlot, pyqtClassInfo
from PyQt6.QtDBus import QDBusConnection, QDBusAbstractAdaptor, QDBusVariant
from kapocs.desktop.lejatszo import PlayerWatcher
app = QCoreApplication(sys.argv)
STATE = {"status": "Playing"}

@pyqtClassInfo("D-Bus Interface", "org.freedesktop.DBus.Properties")
class Props(QDBusAbstractAdaptor):
    @pyqtSlot(str, result="QVariantMap")
    def GetAll(self, interface):
        return {"PlaybackStatus": STATE["status"],
                "Metadata": {"xesam:title": "Dal", "xesam:artist": ["Előadó"]}}
    @pyqtSlot(str, str, result=QDBusVariant)
    def Get(self, interface, name):
        return QDBusVariant("org.mozilla.firefox")

host = QObject()
Props(host)
bus = QDBusConnection.connectToBus(QDBusConnection.BusType.SessionBus, "lejatszo")
assert bus.registerObject("/org/mpris/MediaPlayer2", host) and bus.registerService("org.mpris.MediaPlayer2.firefox.instance_1_2")
w = PlayerWatcher()
w.timer.setInterval(100)
w.set_active(True)
def until(ready):                              # eseményre vár, nem fix időre: megakadó gépen is ugyanaz az eredmény
    end = time.monotonic() + 15
    while not ready() and time.monotonic() < end:
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
        time.sleep(.005)
def step():
    print(repr(w.text_for(["firefox"])), repr(w.text_for(["org.mozilla.firefox"])), repr(w.text_for(["vlc"])))
until(lambda: w.text_for(["org.mozilla.firefox"]))
step()
STATE["status"] = "Paused"
until(lambda: not w.text_for(["firefox"]))
step()
STATE["status"] = "Playing"
until(lambda: w.text_for(["firefox"]))         # újra szól, így a kilépése után a címnek is el kell tűnnie
bus.unregisterService("org.mpris.MediaPlayer2.firefox.instance_1_2")
until(lambda: not w.names)
step()
"""


@pytest.mark.skipif(not shutil.which("dbus-run-session"), reason="nincs dbus-run-session")
def test_lejatszo_figyelese_valodi_buszon(tmp_path):
    script = tmp_path / "lejatszo_proba.py"
    script.write_text(PLAYER, encoding="utf-8")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([root, os.environ.get("PYTHONPATH", "")]))
    run = subprocess.run(["dbus-run-session", "--", sys.executable, str(script)], capture_output=True, text=True,
                         timeout=60, env=env)
    assert run.stdout.splitlines() == ["'Dal – Előadó' 'Dal – Előadó' ''", "'' '' ''", "'' '' ''"], run.stderr


@pytest.mark.skipif(not shutil.which("node"), reason="nincs node")
def test_valtas_utan_ujra_elohozza_ha_kell(app, monkeypatch, tmp_path):
    """A valódi KWin-szkript egy utánzott KWinben, amely az első előhozást elveszíti."""
    from PyQt6.QtWidgets import QHBoxLayout, QWidget
    from kapocs.desktop import programablak as pa
    monkeypatch.setattr(pa, "QDBusConnection", SimpleNamespace(
        sessionBus=lambda: SimpleNamespace(registerObject=lambda *a: False, unregisterObject=lambda *a: None),
        RegisterOption=SimpleNamespace(ExportAllSlots=0)))
    scripts, gone = [], []
    monkeypatch.setattr(pa, "_run_script", lambda name, source: scripts.append((name, source)) or True)
    monkeypatch.setattr(pa, "_unload", gone.append)
    w = QWidget()
    w.ctrl = SimpleNamespace(locked=False)
    w.home_page = SimpleNamespace(header_layout=QHBoxLayout(w))
    m = pa.QuickWindows(w)
    try:
        for token in ("a", "b"):
            m.entries[token] = {"item": {"label": "Firefox", "target": "firefox", "kind": "app"},
                                "id": None, "button": None}
            m.windowEvent(token, "open", "ablak-" + token)
        m.entries["b"]["button"].chosen.emit()
        assert m.active == "b" and m.motion_scripts == [scripts[0][0]] and not gone
        m.entries["a"]["button"].chosen.emit()
        assert m.active == "a" and not gone
        m.clear_motion()
        assert gone == [scripts[1][0], scripts[0][0]]
    finally:
        app.removeEventFilter(m)
        app.aboutToQuit.disconnect(m.close)
        m.closed = True
    fake = """
const sets = [], target = {internalId: "ablak-b", minimized: true};
let active = {internalId: "kapocs"}, lose = LOSE;
const workspace = {windowList: () => [target], raiseWindow() {},
    get activeWindow() { return active; },
    set activeWindow(w) { sets.push(1); if (lose-- > 0) return; active = w; }};
class QTimer { constructor() { this.timeout = {connect: f => { this.f = f; }}; }
    start() { this.t = setInterval(() => this.f(), this.interval); } stop() { clearInterval(this.t); } }
{ SCRIPT }
setTimeout(() => console.log(active.internalId, sets.length, target.minimized), 500);
"""
    for lose, expected in ((0, "ablak-b 1 false"), (1, "ablak-b 2 false"), (2, "ablak-b 3 false")):
        path = tmp_path / f"kwin{lose}.js"
        path.write_text(fake.replace("LOSE", str(lose)).replace("SCRIPT", scripts[0][1]), encoding="utf-8")
        assert subprocess.run(["node", str(path)], capture_output=True, text=True, timeout=20).stdout.strip() == expected
    # Sikeres első váltás után a fejléc újra magához veheti a fókuszt.
    for returned, expected in (("kapocs.desktop", "ablak-b 2 false"), ("editor", "other 1 false")):
        extra = """
setTimeout(() => {active = {internalId:"other",desktopFileName:RETURNED};}, 25);
""".replace("RETURNED", repr(returned))
        path = tmp_path / (returned + ".js")
        path.write_text(fake.replace("LOSE", "0").replace("SCRIPT", scripts[0][1] + extra), encoding="utf-8")
        run = subprocess.run(["node", str(path)], capture_output=True, text=True, timeout=20)
        assert run.stdout.strip() == expected, run.stderr
