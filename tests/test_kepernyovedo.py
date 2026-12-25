"""Képernyővédő: a tétlenség figyelése, a zárolás és a film kezelése, a leállás és a beállításai."""
import os
import socket
import struct
import threading

import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, QSettings, QSize, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QMessageBox

from kapocs import homokfuvas, kepernyovedo
from kapocs.kepernyovedo import Tetlenseg, kde_lock_minutes, options


def wait(check, ms=4000):
    for _ in range(ms // 10):
        if check():
            return True
        QTest.qWait(10)
    return bool(check())


@pytest.fixture
def calm(monkeypatch):
    """A gép valódi KDE-jéhez a próba nem nyúl."""
    log = []
    monkeypatch.setattr(kepernyovedo, "busy", lambda held=False: False)
    monkeypatch.setattr(kepernyovedo, "keep_awake", lambda: log.append("ébren") or 7)
    monkeypatch.setattr(kepernyovedo, "let_sleep", lambda cookie: log.append(cookie))
    monkeypatch.setattr(kepernyovedo.Kepernyovedo, "_watch_lock", lambda self, on: None)
    return log


class Kiszolgalo:
    """Az ext-idle-notify kiszolgáló oldala: annyit tud, amennyit a figyelő kér."""

    def __init__(self, path, names=("wl_compositor", "wl_seat", "ext_idle_notifier_v1"), version=1):
        self.version = version
        self.names, self.asked, self.link = names, [], None
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(path)
        self.server.listen()
        threading.Thread(target=self._serve, daemon=True).start()

    def send(self, target, code, body=b""):
        self.link.sendall(struct.pack("=II", target, (8 + len(body)) << 16 | code) + body)

    def _serve(self):
        self.link, _ = self.server.accept()
        data = b""
        while more := self.link.recv(4096):
            data += more
            while len(data) >= 8 and len(data) >= struct.unpack_from("=II", data)[1] >> 16:
                target, word = struct.unpack_from("=II", data)
                body, data = data[8:word >> 16], data[word >> 16:]
                self.asked.append((target, word & 0xffff, body))
                if (target, word & 0xffff) == (1, 1):
                    for n, name in enumerate(self.names):
                        text = name.encode() + b"\0"
                        self.send(2, 0, struct.pack("=II", 10 + n, len(text)) + text.ljust((len(text) + 3) & ~3, b"\0")
                                  + struct.pack("=I", self.version))
                elif (target, word & 0xffff) == (1, 0):
                    self.send(3, 0, struct.pack("=I", 0))


def test_tetlenseg_a_waylandtol(app, socket_dir, monkeypatch):
    path = os.path.join(socket_dir, "wl")
    server = Kiszolgalo(path)
    monkeypatch.setenv("WAYLAND_DISPLAY", path)
    watch, seen = Tetlenseg(), []
    watch.idled.connect(lambda: seen.append("tétlen"))
    watch.resumed.connect(lambda: seen.append("itt van"))
    watch.start(180000)
    assert wait(lambda: watch.watching and len(server.asked) == 5)
    binds = [body for target, code, body in server.asked if (target, code) == (2, 0)]
    assert [struct.unpack_from("=I", body)[0] for body in binds] == [11, 12]
    assert server.asked[-1] == (5, 1, struct.pack("=III", 6, 180000, 4))
    server.send(6, 0)
    assert wait(lambda: seen == ["tétlen"])
    server.link.sendall(struct.pack("=I", 6))                    # két darabban érkező üzenet
    QTest.qWait(30)
    server.link.sendall(struct.pack("=I", 8 << 16 | 1))
    assert wait(lambda: seen == ["tétlen", "itt van"])
    server.link.shutdown(socket.SHUT_RDWR)                                          # újraindult az ablakkezelő: később újra próbálja
    assert wait(lambda: watch.again.isActive()) and watch.sock is None
    watch.stop()
    assert not watch.again.isActive()


def test_beragadt_ebrentartas(app, socket_dir, monkeypatch):
    path = os.path.join(socket_dir, "wl")
    server = Kiszolgalo(path, version=2)
    monkeypatch.setenv("WAYLAND_DISPLAY", path)
    watch, seen = Tetlenseg(), []
    watch.idled.connect(lambda: seen.append(watch.held))
    watch.resumed.connect(lambda: seen.append("itt van"))
    watch.start(60000)
    assert wait(lambda: watch.watching and len(server.asked) == 6)
    assert server.asked[-1] == (5, 2, struct.pack("=III", 7, 60000, 4))
    server.send(7, 0)                                            # senki nincs itt, de egy ablak ébren tartja a képernyőt
    assert wait(lambda: seen == [True])
    server.send(7, 1)
    server.send(6, 0)
    server.send(7, 0)
    assert wait(lambda: seen == [True, "itt van", False])
    watch.stop()
    monkeypatch.setattr(kepernyovedo, "_bus", lambda *args: False)
    for sound in (False, True):
        monkeypatch.setattr(kepernyovedo, "playing", lambda: sound)
        assert kepernyovedo.busy(True) is sound and kepernyovedo.busy(False) is False


def test_ahol_nincs_ilyen_protokoll(app, socket_dir, monkeypatch):
    path = os.path.join(socket_dir, "wl")
    Kiszolgalo(path, ("wl_seat",))
    monkeypatch.setenv("WAYLAND_DISPLAY", path)
    watch = Tetlenseg()
    watch.start(1000)
    assert wait(lambda: watch.sock is None) and not watch.watching and not watch.again.isActive()


def test_beallitott_ertekek(app, tmp):
    st = QSettings("kapocs-teszt", "vedo")
    st.clear()
    assert options(st) == {"on": False, "settle": False, "after": 3, "length": 5}
    st.setValue("saver/after", 999)
    st.setValue("saver/length", "x")
    assert options(st) == {"on": False, "settle": False, "after": 120, "length": 5}
    path = os.path.join(tmp, "zar")
    assert kde_lock_minutes(path) == 5                           # a KDE alapértéke
    for text, minutes in (("[Daemon]\nTimeout=12\n", 12), ("[Daemon]\nAutolock=false\n", 0), ("[x\n", 5)):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        assert kde_lock_minutes(path) == minutes


def test_mikor_indul(shared_ctrl, calm, monkeypatch):
    saver, started = kepernyovedo.Kepernyovedo(shared_ctrl), []
    monkeypatch.setattr(saver, "start", lambda: started.append(1))
    monkeypatch.setattr(kepernyovedo, "busy", lambda held: True)
    saver._idled()
    saver._try()
    assert not started and saver.retry.remainingTime() > 20000   # film megy: később újra megnézi
    monkeypatch.setattr(kepernyovedo, "busy", lambda held: False)
    saver._try()
    assert started == [1]
    saver._idled()
    saver._resumed()
    started.clear()
    saver._try()                                                 # közben visszajött
    assert not started and not saver.retry.isActive()
    saver.shutdown()


def test_fut_es_azonnal_leall(shared_ctrl, app, calm, monkeypatch):
    monkeypatch.setattr(kepernyovedo.homokfuvas, "make",
                        lambda parts, size, dpr, grain, wind, settle:
                        homokfuvas.RajzoltHomok(parts, size, dpr, settle=settle))
    window, saver = shared_ctrl.window, shared_ctrl.saver
    window.show()
    window.select(window.home_index)
    app.processEvents()

    def now(seconds):
        saver.clock = type("Ora", (), {"elapsed": lambda self: seconds * 1000, "start": lambda self: None})()
        saver._tick()
        return saver.k
    real = saver.clock

    def move(shade, x):
        at = QPointF(x, 300)
        shade.mouseMoveEvent(QMouseEvent(QEvent.Type.MouseMove, at, at, Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                                         Qt.KeyboardModifier.NoModifier))
    try:
        saver.start()
        assert calm == ["ébren"] and saver.timer.isActive() and saver.length == 300 and not saver.sand.settle
        shade = saver.windows[0]
        assert shade.size() == window.screen().size() and shade.cursor().shape() == Qt.CursorShape.BlankCursor
        assert now(0) == 1 and now(150) == pytest.approx(.5)     # 5 perc alatt szétesik
        before = saver.sand.seed if hasattr(saver.sand, "seed") else None
        assert now(300) == pytest.approx(0) and now(450) == pytest.approx(.5) and now(599.9) > .99
        assert before is None or before != saver.sand.seed       # minden körben más szél
        assert now(86400 * 3 + 1) > .99 and saver.windows        # magától sosem áll le
        assert not shade.grab().isNull()
        move(shade, 200)
        move(shade, 203)
        assert saver.windows                                     # meglökött asztal
        move(shade, 212)
        assert not saver.windows and not saver.timer.isActive() and saver.sand is None and calm == ["ébren", 7]
        saver.clock = real
        for wake in (lambda w: QTest.keyClick(w, Qt.Key.Key_Shift), lambda w: QTest.keyClick(w, Qt.Key.Key_A),
                     lambda w: QTest.mouseClick(w, Qt.MouseButton.LeftButton, pos=QPoint(50, 50)),
                     lambda w: saver._locked(True)):
            saver.start(seconds=12, settle=True)
            assert saver.windows and saver.length == 12 and saver.sand.settle
            wake(saver.windows[0])
            assert not saver.windows
        assert calm.count("ébren") == calm.count(7) == 5
    finally:
        saver.clock = real
        saver.stop()


def test_nem_ragad_be(shared_ctrl, app, calm, monkeypatch):
    """Nyitott kérdésnél a Qt elveszi a bevitelt a képernyővédőtől: ekkor az ablakkezelő jelzése állítja le."""
    monkeypatch.setattr(kepernyovedo.homokfuvas, "make",
                        lambda parts, size, dpr, grain, wind, settle:
                        homokfuvas.RajzoltHomok(parts, size, dpr, settle=settle))
    window, saver = shared_ctrl.window, shared_ctrl.saver
    window.show()
    app.processEvents()

    def run():
        saver.waiting = True                                     # így indul, amikor senki nincs a gépnél
        saver.start()
        saver.windows[0].layered = saver.idle.input = True
        return saver.windows[0]
    box = QMessageBox(window)
    try:
        box.setWindowModality(Qt.WindowModality.ApplicationModal)
        box.show()
        shade = run()
        QTest.qWait(60)
        QTest.mouseClick(shade.windowHandle(), Qt.MouseButton.LeftButton, pos=QPoint(50, 50))
        QTest.keyClick(shade.windowHandle(), Qt.Key.Key_A)
        assert saver.windows                                     # az ablak tényleg nem kap semmit
        saver._resumed()
        assert not saver.windows and calm == ["ébren", 7]
        box.hide()

        run()                                                    # más okból nem kapja meg
        saver._resumed()
        assert saver.windows and wait(lambda: not saver.windows, 1500)

        shade = run()                                            # meglökött asztal: megkapta, de kevés, ezért marad
        at = QPointF(200, 300)
        shade.mouseMoveEvent(QMouseEvent(QEvent.Type.MouseMove, at, at, Qt.MouseButton.NoButton,
                                         Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
        saver._resumed()
        QTest.qWait(kepernyovedo.DEAF + 150)
        assert saver.windows
        box.show()                                               # és ha csak ezután ugrik fel egy kérdés
        assert wait(lambda: not saver.windows, 1500)
    finally:
        saver.waiting = saver.idle.input = False
        saver.stop()
        box.hide()
        box.deleteLater()


def test_zarolt_kapocsnal_nem_latszanak_a_lapok(shared_ctrl, app, monkeypatch):
    window = shared_ctrl.window
    window.show()
    window.select(window.home_index)
    app.processEvents()
    size = QSize(1920, 1080)
    parts = kepernyovedo.picture(shared_ctrl, size)
    assert len(parts) > 3
    for rect, pix in parts:
        assert pix.isNull() or (rect.left() >= -1 and rect.right() <= 1921 and rect.bottom() <= 1081)
    window.select(window.downloads_index)
    assert len(kepernyovedo.picture(shared_ctrl, size)) == 3
    monkeypatch.setattr(shared_ctrl, "locked", True)
    parts = kepernyovedo.picture(shared_ctrl, size)
    assert parts[0][1].isNull() and parts[1][1].isNull() and not parts[2][1].isNull()
    window.select(window.home_index)


def test_rajzolt_homok_szetesik_es_osszeall(app):
    from test_homokfuvas import _parts, _seen
    sand = homokfuvas.RajzoltHomok(_parts(), QSize(600, 400))
    down = [_seen(sand.image(k)) for k in (1, .6, .3, 0)]
    up = [_seen(sand.image(k)) for k in (0, .3, .6, 1)]
    assert down[0] > down[1] > down[2] > down[3] and up[3] == down[0]
    assert all(abs(a - b) <= 2 for a, b in zip(down, reversed(up)))


def test_beallitas_az_altalanos_lapon(shared_ctrl, monkeypatch):
    from PyQt6.QtWidgets import QGroupBox

    from kapocs.beallitasok import SettingsDialog
    st = shared_ctrl.settings
    monkeypatch.setattr(kepernyovedo, "kde_lock_minutes", lambda: 5)
    started, applied = [], []
    monkeypatch.setattr(shared_ctrl.saver, "start", lambda **more: started.append(more))
    dialog = SettingsDialog(shared_ctrl, None, "general")
    try:
        page = dialog.tabs.widget(dialog.TABS.index("general"))
        assert "Képernyővédő" in [box.title() for box in page.findChildren(QGroupBox)]
        assert not dialog.saver_on.isChecked() and not dialog.saver_spins["after"].isEnabled()
        dialog.saver_on.setChecked(True)
        assert dialog.saver_spins["after"].isEnabled() and dialog.saver_late.isHidden()
        assert dialog.saver_settle.isEnabled() and not dialog.saver_settle.isChecked()      # alapból a megszokott homok
        dialog.saver_settle.setChecked(True)
        dialog.saver_spins["after"].setValue(10)                 # a KDE 5 perc után zárol: figyelmeztet
        assert not dialog.saver_late.isHidden()
        dialog.saver_spins["after"].setValue(4)
        dialog.saver_spins["length"].setValue(10)
        assert dialog.saver_late.isHidden()
        dialog.saver_try.click()
        assert started == [{"seconds": 12, "settle": True}]      # mentés előtt is azt mutatja
        monkeypatch.setattr(shared_ctrl.saver, "apply", lambda: applied.append(options(st)))
        kepernyovedo.save(dialog, st)
        assert applied == [{"on": True, "settle": True, "after": 4, "length": 10}]
    finally:
        for key in ("on", "settle", "after", "length"):
            st.remove("saver/" + key)
        dialog.reject()
        dialog.deleteLater()
