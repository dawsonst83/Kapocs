"""Felesleges időzítők: ami nem látszik vagy nem változik, ahhoz ne ébredjen fel a gép."""
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QObject, QSettings, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QWidget

from kapocs import fajlnaplo, felulet, lathatosag
from test_fajlpanelek import folders, page, wait  # noqa: F401
from test_fajluveg import lab  # noqa: F401


@pytest.fixture
def seen(shared_ctrl, app):
    """A főablak láthatósága kézzel: a próbák képernyőjén a minimalizálást nem jelzi senki."""
    window = shared_ctrl.window
    window.show()
    QTest.qWait(50)
    watcher = window.seen
    assert watcher.on

    def turn(on):
        watcher.on = on
        watcher.changed.emit(on)
        app.processEvents()
    yield turn
    turn(True)


# ---------------------------------------------------------------- láthatóság
def test_lathatosag_kitakart_ablaknal(app, monkeypatch):
    """Waylanden a minimalizált ablak „látható” marad, csak a rendszerablak nincs kitéve."""
    window = QWidget()
    inside = QWidget(window)
    window.seen = watcher = lathatosag.Lathatosag(window)
    told = []
    watcher.changed.connect(told.append)
    assert not lathatosag.on_screen(inside)                                    # még meg sem nyílt
    try:
        window.show()
        assert lathatosag.on_screen(inside)                                    # az indulás ne várjon a rendszerre
        assert wait(lambda: watcher.shown) and not told
        monkeypatch.setattr(window, "windowHandle", lambda: SimpleNamespace(
            isExposed=lambda: False, installEventFilter=lambda _f: None))
        watcher.check()
        assert told == [False] and inside.isVisible() and not lathatosag.on_screen(inside)
        monkeypatch.undo()
        watcher.check()
        assert told == [False, True] and lathatosag.on_screen(inside)
        window.hide()
        assert wait(lambda: told == [False, True, False])
        window.show()
        assert wait(lambda: told[-1] is True)
    finally:
        window.close()
        window.deleteLater()


# ---------------------------------------------------------------- fájlnapló
def _sync(lab, *states):  # noqa: F811
    names = ("adat.bin", "jegyzet.txt")
    return [SimpleNamespace(state=state, part=lab.path(name), path=lab.path(name + ".kész"), total=0, done=0)
            for state, name in zip(states, names)]


def test_fajlnaplo_csak_lathato_mozgasnal_jar(lab, monkeypatch, seen):  # noqa: F811
    page, sync = lab.page, lab.page.sync  # noqa: F811
    lab("fSync")
    old, sync.downloads = sync.downloads, SimpleNamespace(items=[])
    try:
        assert not sync.timer.isActive()                                       # nincs érintett fájl
        for state in ("queued", "waiting", "paused"):
            sync.downloads.items = _sync(lab, state)
            sync.refresh()
            QTest.qWait(150)
            assert sync.states == {lab.path("adat.bin"): "wait"} and not sync.timer.isActive()     # álló jel
        sync.downloads.items = _sync(lab, "running", "paused")
        sync.refresh()
        assert wait(sync.timer.isActive)
        steps = []
        monkeypatch.setattr(sync, "_repaint", lambda paths, real=sync._repaint: (steps.append(set(paths)), real(paths)))
        QTest.qWait(300)
        assert sync.timer.isActive() and steps and all(step == {lab.path("adat.bin")} for step in steps)

        page.icons.hide()                                                      # rejtett fájlkezelő
        assert wait(lambda: not sync.timer.isActive())
        page.icons.show()
        assert wait(sync.timer.isActive)

        page.go(lab.path("Projekt"))                                           # más mappa: nincs mit mozgatni
        assert wait(lambda: not sync.timer.isActive())
        page.up()
        assert wait(sync.timer.isActive)

        monkeypatch.setattr(felulet, "quiet_motion", lambda: True)             # energiatakarékos mód
        assert wait(lambda: not sync.timer.isActive())
        page.icons.viewport().update()
        QTest.qWait(150)
        assert not sync.timer.isActive()
    finally:
        sync.downloads = old
        sync.refresh()
    assert not sync.states and not sync.timer.isActive()


def test_kesz_jel_egyetlen_idozitovel_tunik_el(lab, monkeypatch):  # noqa: F811
    page, sync = lab.page, lab.page.sync  # noqa: F811
    lab("fSync")
    monkeypatch.setattr(fajlnaplo, "DONE", .4)
    sync.arrived([lab.path("adat.bin")])
    assert sync.states == {lab.path("adat.bin"): "done"}
    assert sync.expiry.isActive() and not sync.timer.isActive()
    page.icons.hide()                                                          # rejtve is lejár
    assert wait(lambda: not sync.states)
    page.icons.show()
    assert not sync.expiry.isActive() and not sync.ready


# ---------------------------------------------------------------- kezdőlap
def test_kezdolap_minimalizalva_nem_mer(ctrl_home, seen, monkeypatch):
    home, _app = ctrl_home
    assert home.timer.isActive() and home.timer.interval() == 2000 and home.clock_timer.isActive()
    seen(False)
    assert home.isVisible() and not home.timer.isActive() and not home.clock_timer.isActive()
    assert home.alert_timer.isActive() and home.h_timer.isActive() and home.cal_timer.isActive()   # figyelmeztetések
    asked = []
    monkeypatch.setattr(home, "refresh_weather", lambda: asked.append(1))
    home._weather_due()
    home.check_reminders()
    assert not asked and home._weather_late and home._calendar_late
    ticks = []
    monkeypatch.setattr(home, "tick", lambda real=home.tick: (ticks.append(1), real()))
    seen(True)
    assert home.timer.isActive() and home.clock_timer.isActive() and len(ticks) == 1
    assert asked == [1] and not home._weather_late and not home._calendar_late      # a lejártak pótlása


def test_energiatakarekos_mod_uteme(ctrl_home, shared_ctrl):
    """Azonnal vált, és asztali módban, a háttér szüneteltetése után is megmarad."""
    home, _app = ctrl_home
    st = shared_ctrl.settings
    try:
        st.setValue("extra/eco", True)
        shared_ctrl.extras.refresh()
        assert home.timer.isActive() and home.timer.interval() == 10000 and home.w_timer.interval() == 3600000
        home.paused = True
        home.run()
        assert not home.timer.isActive()
        home.paused = False
        home.run()
        assert home.timer.interval() == 10000
    finally:
        st.remove("extra/eco")
        shared_ctrl.extras.refresh()
    assert home.timer.interval() == 2000 and home.w_timer.interval() == 1800000


def test_ora_percvaltaskor(ctrl_home, monkeypatch):
    from kapocs import kezdolap
    home, _app = ctrl_home

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 26, 9, 41, 57, 500000)
    monkeypatch.setattr(kezdolap, "datetime", Later)
    home.show_time()
    assert 2000 < home.clock_timer.remainingTime() <= 2520                     # 09:42:00 után egy kicsivel
    assert home.clock_timer.isSingleShot() and home.clock_timer.timerType() == Qt.TimerType.PreciseTimer
    monkeypatch.undo()
    home.show_time()


# ---------------------------------------------------------------- letöltések
def test_letoltesek_csak_forgalomnal(shared_ctrl, app, seen, monkeypatch):
    window, manager = shared_ctrl.window, shared_ctrl.downloads
    page, tools = window.downloads_page, window.downloads_page.tools  # noqa: F811
    window.select(window.home_index)
    page.chart.samples.clear()
    page.chart.uploads.clear()
    page.pace()
    manager._autosave()
    assert not page.speed_timer.isActive() and not tools.disk_timer.isActive() and not manager._tick.isActive()
    window.select(window.downloads_index)
    app.processEvents()
    assert tools.disk_timer.isActive()
    assert page.speed_timer.isActive() and page.speed_timer.interval() == 10000        # csak az időtengely halad
    seen(False)
    assert not page.speed_timer.isActive()
    seen(True)
    window.select(window.home_index)
    app.processEvents()
    item = SimpleNamespace(id="próba", state="running", speed=5e6, up_speed=0, done=1, total=9, active=True)
    monkeypatch.setattr(manager, "items", [item])
    monkeypatch.setattr(page, "_update_summary", lambda: None)
    monkeypatch.setattr(manager, "save", lambda *a: None)
    monkeypatch.setattr(shared_ctrl, "refresh_counts", lambda: None)
    comfort = shared_ctrl.comfort
    monkeypatch.setattr(shared_ctrl, "tray", object())
    comfort.timer.stop()
    manager.item_changed.emit(item)
    assert page.speed_timer.isActive() and page.speed_timer.interval() == 1000         # rejtve is gyűjti a grafikont
    assert manager._tick.isActive() and comfort.timer.isActive()
    assert page.chart.busy()
    item.state = "done"
    item.speed = 0
    manager._autosave()
    comfort.tick()
    page._speed_step()
    assert not manager._tick.isActive() and not comfort.timer.isActive() and not page.speed_timer.isActive()
    window.select(window.downloads_index)
    app.processEvents()
    assert page.speed_timer.interval() == 1000                                 # a csúcs még kifut a képből
    page.chart.samples.clear()
    page.chart.uploads.clear()
    page._speed_step()
    assert page.speed_timer.interval() == 10000
    window.select(window.home_index)


# ---------------------------------------------------------------- meghajtók
def test_meghajtok_jelzesre(shared_ctrl, seen, monkeypatch):
    window = shared_ctrl.window
    external, events, asked, built = window.external_volumes, window.disk_events, [], []
    external.scan.waitForFinished(5000)
    monkeypatch.setattr(external, "refresh", lambda: asked.append(1))
    monkeypatch.setattr(window, "rebuild_drives", lambda *a, **k: built.append(1))
    monkeypatch.setattr(type(events), "works", property(lambda self: True))
    external.asked = time.monotonic()
    window._poll_drives()
    assert built == [1] and not asked                                          # az lsblk nem indul 3 mp-enként
    external.asked -= 61
    window._poll_drives()
    assert asked == [1]
    monkeypatch.setattr(type(events), "works", property(lambda self: False))
    external.asked = time.monotonic()
    window._poll_drives()
    assert asked == [1, 1]                                                     # jelzések nélkül, mint régen
    seen(False)
    assert window.drive_timer.interval() == 3000
    monkeypatch.setattr(type(events), "works", property(lambda self: True))
    seen(False)
    assert window.drive_timer.interval() == 30000
    seen(True)
    assert window.drive_timer.interval() == 3000


def test_meghajto_jelzes_feldolgozasa(app):
    """Csak a lemezek eseménye számít, és a sok egymás utáni jelzés együtt egy."""
    import socket
    from kapocs.kulso_meghajtok import DiskEvents
    events, told = DiskEvents(), []
    events.changed.connect(lambda: told.append(1))
    events.stop()
    ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    ours.setblocking(False)
    events.sock = ours
    try:
        theirs.send(b"libudev\0ACTION=add\0SUBSYSTEM=input\0")
        events._device()
        assert not events.soon.isActive()
        for _ in range(3):
            theirs.send(b"libudev\0ACTION=add\0SUBSYSTEM=block\0DEVNAME=/dev/sdz1\0")
        events._device()
        events._mounted()
        assert wait(lambda: told)
        QTest.qWait(350)
        assert told == [1]
    finally:
        events.stop()
        theirs.close()
    assert not events.works


def test_felderites_kozben_jott_jelzes_nem_vesz_el(app):
    from kapocs.kulso_meghajtok import ExternalVolumes
    if not shutil.which("lsblk"):
        pytest.skip("nincs lsblk")
    parent, runs = QObject(), []
    external = ExternalVolumes(parent)
    external.scan.started.connect(lambda: runs.append(1))
    external.refresh()
    external.refresh()
    external.refresh()
    assert wait(lambda: len(runs) == 2)
    assert external.scan.waitForFinished(5000) or not external.scan.processId()
    QTest.qWait(200)
    assert len(runs) == 2


def test_meghajtovalaszto_mas_oldalon_nem_kerdez(shared_ctrl, app, monkeypatch):
    window = shared_ctrl.window
    window.show_drives()
    picker = window.files_page.drives if isinstance(getattr(window.files_page, "drives", None), QWidget) \
        else next(w for w in window.files_page.findChildren(QWidget) if type(w).__name__ == "DrivePicker")
    try:
        assert wait(picker.timer.isActive)
        window.select(window.home_index)
        app.processEvents()
        assert picker.is_open() and not picker.timer.isActive()
        window.select(window.files_index)
        app.processEvents()
        assert not picker.isVisible() or picker.timer.isActive()
    finally:
        picker.dismiss()
        window.select(window.home_index)
    assert not picker.timer.isActive()


# ---------------------------------------------------------------- egyebek
def test_rejtett_webkartya_nem_keres_videot(app, tmp_path, monkeypatch):
    from kapocs.kezdolap_web import WebCard, new_webcard
    st = QSettings(str(tmp_path / "web.ini"), QSettings.Format.IniFormat)
    monkeypatch.setattr(WebCard, "_load_pending", lambda *a: None)
    card = WebCard(dict(new_webcard("https://example.org"), url="about:blank"),
                   settings=st)
    try:
        assert not card.video_timer.isActive()
        card.show()
        assert card.video_timer.isActive()
        card.hide()
        assert not card.video_timer.isActive()
        st.setValue("web/detect", False)
        card.apply_web_options()
        card.show()
        assert not card.video_timer.isActive()
    finally:
        card.shutdown()
        card.deleteLater()


def test_minimalizalva_a_webkartyak_nem_keresnek_videot(shared_ctrl, app, monkeypatch, seen):
    """A minimalizált ablak kártyái a Qt szerint látszanak: az időzítőjüknek ekkor is állnia kell."""
    from kapocs.kezdolap_web import WebCard, new_webcard
    window = shared_ctrl.window
    home = window.home_page
    window.select(window.home_index)
    monkeypatch.setattr(WebCard, "_load_pending", lambda *a: None)
    monkeypatch.setattr(WebCard, "_scan_video", lambda *a: None)
    cards = []
    try:
        for n in range(8):
            card = home._attach_webcard(dict(new_webcard("https://example.org", f"video{n}"), url="about:blank"))
            cards.append(card)
        app.processEvents()
        assert wait(lambda: all(card.video_timer.isActive() for card in cards))
        for _ in range(20):
            seen(False)
            assert all(card.isVisible() and not card.video_timer.isActive() for card in cards)
            seen(True)
            assert all(card.video_timer.isActive() for card in cards)
        window.select(window.files_index)

        def only_split():                                      # más oldalnál csak az osztott nézetben látszó kártya jár
            active = [card for card in cards if card.video_timer.isActive()]
            return active == [card for card in cards if card.in_panel] and len(active) <= 1
        assert wait(only_split)                                # az oldalváltás átmenete után
        seen(False)
        assert not any(card.video_timer.isActive() for card in cards)
        seen(True)
        assert only_split()
        window.select(window.home_index)
        assert wait(lambda: all(card.video_timer.isActive() for card in cards))
        cards[0].shutdown()
        assert not cards[0].video_timer.isActive()
        cards[0]._video_pace()                                 # a bezárt kártya többé nem indul el
        assert not cards[0].video_timer.isActive()
        cards[1].web_options["detect"] = False
        cards[1]._video_pace()
        seen(False)
        seen(True)
        assert not cards[1].video_timer.isActive() and cards[2].video_timer.isActive()
    finally:
        for card in cards:
            home.web_cards.pop(card.data["id"], None)
            home.dash.remove_card(card.data["id"])
            card.shutdown()
            card.hide()
            card.deleteLater()


def test_terminal_kilepese_kerdezgetes_nelkul(app, tmp_path, monkeypatch):
    from kapocs.terminal_pty import TerminalSession
    monkeypatch.setenv("SHELL", "/bin/sh")
    session, done = TerminalSession(), []
    session.finished.connect(lambda: done.append(1))
    before = set(os.listdir("/proc/self/fd"))
    session.start(str(tmp_path))
    try:
        if hasattr(os, "pidfd_open"):
            assert not session.poll.isActive()
        session.input("exit\n")
        assert wait(lambda: done)
    finally:
        session.stop()
    assert done == [1] and not session.poll.isActive() and session.exit_fd is None
    assert len(set(os.listdir("/proc/self/fd")) - before) <= 1


def test_szunet_mas_folyamatbol(app, tmp_path):
    """A háttér szünetét a fájl változása jelzi, időzítő nélkül."""
    from kapocs.desktop.szunet import is_paused, set_paused, watch_paused
    runtime, told, parent = tmp_path / "futas", [], QObject()
    watch_paused(runtime, parent, lambda *_: told.append(is_paused(runtime)))
    set_paused(runtime, True)
    assert wait(lambda: told and told[-1])
    QTest.qWait(200)
    count = len(told)
    QTest.qWait(300)
    assert len(told) == count                                                  # az olvasás nem kelt újabb jelzést
    set_paused(runtime, False)
    assert wait(lambda: not told[-1])


def test_kattinthato_terulet_mozgasra(app):
    from kapocs.desktop import InputWatcher
    window, updates = QWidget(), []
    card = QWidget(window)
    watcher = InputWatcher(window, lambda: updates.append(1))
    watcher.watch(window, card, None, card)
    window.show()
    assert wait(lambda: updates)
    QTest.qWait(100)
    updates.clear()
    QTest.qWait(200)
    assert not updates                                                         # nyugalomban nem számol
    for n in range(5):
        card.move(n * 7 + 3, 4)
    assert wait(lambda: updates)
    QTest.qWait(100)
    assert updates == [1]
    watcher.pace(False)
    assert not watcher.timer.isActive()
    watcher.pace(True)
    assert watcher.timer.isActive() and watcher.timer.interval() == 2000
    window.close()
    window.deleteLater()


PLAYER = """
import sys, time
from PyQt6.QtCore import QCoreApplication, QEventLoop, QObject, pyqtSlot, pyqtClassInfo
from PyQt6.QtDBus import QDBusConnection, QDBusAbstractAdaptor, QDBusMessage, QDBusVariant
from kapocs.desktop.lejatszo import PlayerWatcher
app = QCoreApplication(sys.argv)
STATE = {"status": "Playing"}

@pyqtClassInfo("D-Bus Interface", "org.freedesktop.DBus.Properties")
class Props(QDBusAbstractAdaptor):
    @pyqtSlot(str, result="QVariantMap")
    def GetAll(self, interface):
        return {"PlaybackStatus": STATE["status"], "Metadata": {"xesam:title": "Dal"}}
    @pyqtSlot(str, str, result=QDBusVariant)
    def Get(self, interface, name):
        return QDBusVariant("vlc")

host = QObject()
Props(host)
bus = QDBusConnection.connectToBus(QDBusConnection.BusType.SessionBus, "lejatszo")
w = PlayerWatcher()
w.timer.setInterval(600000)                    # csak a jelzések számítanak
w.set_active(True)
def until(ready):                              # eseményre vár, nem fix időre: megakadó gépen is ugyanaz az eredmény
    end = time.monotonic() + 20
    while not ready() and time.monotonic() < end:
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
        time.sleep(.005)
def text(): return w.text_for(["vlc"])
def start():
    assert bus.registerObject("/org/mpris/MediaPlayer2", host) and bus.registerService("org.mpris.MediaPlayer2.vlc")
def pause():
    STATE["status"] = "Paused"
    note = QDBusMessage.createSignal("/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties", "PropertiesChanged")
    note.setArguments(["org.mpris.MediaPlayer2.Player", {"PlaybackStatus": "Paused"}, []])
    assert bus.send(note)
asked = []
listed, w._listed = w._listed, lambda names: (asked.append(names), listed(names))
until(lambda: asked and not w.waiting)         # az első lekérdezéskor még nincs lejátszó: csak a jelzésből tudhatja meg
start()
until(lambda: text() == "Dal")
print(repr(text()), flush=True)
pause()
until(lambda: text() == "")
print(repr(text()), flush=True)
"""


@pytest.mark.skipif(not shutil.which("dbus-run-session"), reason="nincs dbus-run-session")
def test_lejatszo_jelzesre(tmp_path):
    script = tmp_path / "jelzes_proba.py"
    script.write_text(PLAYER, encoding="utf-8")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([root, os.environ.get("PYTHONPATH", "")]))
    run = subprocess.run(["dbus-run-session", "--", sys.executable, str(script)], capture_output=True, text=True,
                         timeout=60, env=env)
    assert run.stdout.splitlines() == ["'Dal'", "''"], run.stderr


def test_lassu_lejatszo_jelzese_sem_vesz_el(app):
    """A szünet jelzése akkor jön, amikor a lejátszó az előző kérdésre még nem felelt: utána újra meg kell kérdezni."""
    from kapocs.desktop.lejatszo import PlayerWatcher
    player, pending = "org.mpris.MediaPlayer2.vlc", []

    class Bus:
        isConnected = staticmethod(lambda: True)
        connect = staticmethod(lambda *_: True)

    class Slow(PlayerWatcher):
        def _send(self, service, path, interface, method, args, answered):
            if method == "GetAll":
                pending.append(answered)
            else:
                answered([player] if method == "ListNames" else "vlc")

    def song(status):
        return {"PlaybackStatus": status, "Metadata": {"xesam:title": "Dal"}}
    watcher = Slow(bus=Bus())
    watcher.timer.start(600000)
    watcher.poll()
    watcher.poll()                                                             # közben szüneteltették
    assert len(pending) == 1                                                   # egyszerre csak egy kérdés megy
    pending.pop()(song("Playing"))
    assert len(pending) == 1                                                   # az elavult válasz után újra kérdez
    pending.pop()(song("Paused"))
    assert watcher.text_for(["vlc"]) == "" and not pending and not watcher.waiting and not watcher.again
    watcher.poll()
    watcher.poll()
    watcher.set_active(False)
    pending.pop()(None)
    assert not pending                                                         # kikapcsolva nem kérdez tovább
    watcher.deleteLater()


