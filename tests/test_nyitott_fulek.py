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


def test_ablakcimbol_a_tevekenyseg():
    from kapocs.desktop.programablak import window_activity as act
    assert act("YouTube - Zene — Mozilla Firefox", "Firefox") == "YouTube - Zene"
    assert act("Claude", "Claude") == "" and act("", "Firefox") == "" and act("Mozilla Firefox", "Mozilla Firefox") == ""
    assert act("Kapocs hibák - Claude", "Claude") == "Kapocs hibák" and act("a.txt - Kate", "Kate") == "a.txt"


PLAYER = """
import sys
from PyQt6.QtCore import QCoreApplication, QObject, QTimer, pyqtSlot, pyqtClassInfo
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
def step():
    print(repr(w.text_for(["firefox"])), repr(w.text_for(["org.mozilla.firefox"])), repr(w.text_for(["vlc"])))
def pause(): STATE["status"] = "Paused"
def leave():
    STATE["status"] = "Playing"
    bus.unregisterService("org.mpris.MediaPlayer2.firefox.instance_1_2")
for ms, work in ((900, step), (1000, pause), (1500, step), (1600, leave), (2100, step), (2200, app.quit)):
    QTimer.singleShot(ms, work)
app.exec()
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
