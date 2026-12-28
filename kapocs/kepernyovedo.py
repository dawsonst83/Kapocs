"""Képernyővédő: ha senki nem nyúl a géphez, a Kapocs képe lassan homokká porlad, majd újra összeáll.

A tétlenséget a Wayland ext-idle-notify protokollja jelzi az egész gépre (Tetlenseg), filmnézés közben nem. Csak
látvány, nem zár: amíg fut, a KDE-t is megkéri, hogy ne zárolja a gépet, és ne kapcsolja le a képernyőt. Magától nem
áll le, csak egérmozdulatra, kattintásra vagy billentyűre, de arra azonnal."""
import configparser
import os
import random
import shutil
import socket
import struct
import subprocess

from PyQt6 import sip
from PyQt6.QtCore import QElapsedTimer, QObject, QRectF, QSize, QSocketNotifier, Qt, QTimer, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QColor, QGuiApplication, QImageReader, QLinearGradient, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication, QWidget

from . import homokfuvas

FRAMES = 30                                    # lassú mozgáshoz ennyi kocka másodpercenként bőven elég
FADE = 2.0                                     # ennyi mp alatt tűnik elő az ablakok fölött
MOVE = 5                                       # ennyi képpontnál kisebb rezdülés (meglökött asztal) nem állítja le
DEAF = 300                                     # ennyi ms-on belül az ablaknak is éreznie kell, hogy hozzányúltak a géphez
DEFAULTS = {"on": False, "settle": False, "after": 3, "length": 5}     # after, length: percben
RANGES = {"after": (1, 120), "length": (1, 30)}


def options(st):
    out = {key: st.value("saver/" + key, DEFAULTS[key], type=bool) for key in ("on", "settle")}
    for key, (low, high) in RANGES.items():
        try:
            out[key] = max(low, min(high, int(st.value("saver/" + key, DEFAULTS[key]))))
        except (TypeError, ValueError):
            out[key] = DEFAULTS[key]
    return out


def kde_lock_minutes(path=None):
    """Hány perc tétlenség után zárol a KDE; 0, ha nem zárol magától."""
    conf = configparser.ConfigParser(strict=False, interpolation=None)
    try:
        conf.read(path or os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                                       "kscreenlockerrc"), encoding="utf-8")
        if not conf.getboolean("Daemon", "Autolock", fallback=True):
            return 0
        return max(0, int(conf.get("Daemon", "Timeout", fallback="5")))
    except (configparser.Error, ValueError, OSError):
        return 5


# ---------------------------------------------------------------- tétlenség
class Tetlenseg(QObject):
    """Az egész gép tétlensége a Wayland-kiszolgálótól. Külön kapcsolat, közvetlenül a protokoll szerint.

    Két jelzést kér: a WATCH szünetel, amíg egy ablak bekapcsolva tartja a képernyőt, az INPUT (2-es változat) csak az
    egeret és a billentyűzetet nézi. held: az utóbbi szerint nincs itt senki, de egy ablak ébren tartja a képernyőt."""
    idled = pyqtSignal()
    resumed = pyqtSignal()
    REGISTRY, READY, SEAT, NOTIFIER, WATCH, INPUT = 2, 3, 4, 5, 6, 7

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sock = self.reader = None
        self.ms, self.data, self.names, self.watching = 0, b"", {}, False
        self.input, self.quiet = False, False               # van-e INPUT jelzés; a WATCH szerint is tétlen-e
        self.again = QTimer(self, singleShot=True, interval=15000)
        self.again.timeout.connect(self._connect)

    @staticmethod
    def address():
        name = os.environ.get("WAYLAND_DISPLAY", "")
        folder = os.environ.get("XDG_RUNTIME_DIR", "")
        return name if name.startswith("/") else os.path.join(folder, name) if name and folder else ""

    def start(self, ms):
        self.stop()
        self.ms = int(ms)
        self._connect()

    def stop(self):
        self.again.stop()
        self.ms = 0
        self._close()

    def _close(self):
        if self.reader is not None:
            self.reader.setEnabled(False)
            self.reader.deleteLater()
        if self.sock is not None:
            self.sock.close()
        self.sock = self.reader = None
        self.data, self.names, self.watching = b"", {}, False
        self.input = self.quiet = False

    @property
    def held(self):
        return self.input and not self.quiet

    def _connect(self):
        self._close()
        address = self.address()
        if not self.ms or not address:
            return
        try:
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
            self.sock.settimeout(1)
            self.sock.connect(address)
            self._send(1, 1, struct.pack("=I", self.REGISTRY))
            self._send(1, 0, struct.pack("=I", self.READY))
            self.sock.setblocking(False)
        except OSError:
            self._close()
            self.again.start()
            return
        self.reader = QSocketNotifier(self.sock.fileno(), QSocketNotifier.Type.Read, self)
        self.reader.activated.connect(self._read)

    def _send(self, target, code, body=b""):
        self.sock.sendall(struct.pack("=II", target, (8 + len(body)) << 16 | code) + body)

    def _read(self, *_):
        try:
            more = self.sock.recv(65536)
        except BlockingIOError:
            return
        except (OSError, AttributeError):
            more = b""
        if not more:                                         # újraindult az ablakkezelő
            self._close()
            self.again.start()
            return
        self.data += more
        while len(self.data) >= 8:
            target, word = struct.unpack_from("=II", self.data)
            size = word >> 16
            if size < 8:
                self._close()
                return
            if len(self.data) < size:
                return
            body, self.data = self.data[8:size], self.data[size:]
            self._event(target, word & 0xffff, body)
            if self.sock is None:
                return

    def _event(self, target, code, body):
        if target == 1 and code == 0:                        # hibát jelzett, és bontja a kapcsolatot
            self._close()
        elif target == self.REGISTRY and code == 0:
            name, size = struct.unpack_from("=II", body)
            kind = body[8:8 + size - 1].decode("ascii", "replace")
            if kind in ("wl_seat", "ext_idle_notifier_v1"):
                version, = struct.unpack_from("=I", body, 8 + ((size + 3) & ~3))
                self.names.setdefault(kind, (name, version))
        elif target == self.READY and code == 0:
            if len(self.names) < 2:
                self._close()                                # ez az ablakkezelő nem tud ilyet
                return
            self.input = self.names["ext_idle_notifier_v1"][1] >= 2
            for kind, new, version in (("wl_seat", self.SEAT, 1),
                                       ("ext_idle_notifier_v1", self.NOTIFIER, 2 if self.input else 1)):
                text = kind.encode() + b"\0"
                self._send(self.REGISTRY, 0, struct.pack("=II", self.names[kind][0], len(text))
                           + text.ljust((len(text) + 3) & ~3, b"\0") + struct.pack("=II", version, new))
            self._send(self.NOTIFIER, 1, struct.pack("=III", self.WATCH, self.ms, self.SEAT))
            if self.input:
                self._send(self.NOTIFIER, 2, struct.pack("=III", self.INPUT, self.ms, self.SEAT))
            self.watching = True
        elif target in (self.WATCH, self.INPUT):
            if target == self.WATCH:
                self.quiet = code == 0
            if target == self.INPUT or not self.input:
                (self.idled if code == 0 else self.resumed).emit()


# ---------------------------------------------------------------- a KDE
def _bus(service, path, interface, method, *args):
    """Egy rövid D-Bus-kérés; None, ha nem válaszol."""
    from PyQt6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage
    target = QDBusInterface(service, path, interface, QDBusConnection.sessionBus())
    target.setTimeout(700)
    reply = target.call(method, *args)
    if reply.type() != QDBusMessage.MessageType.ReplyMessage or not reply.arguments():
        return None
    return reply.arguments()[0]


def _uint(value):
    from PyQt6.QtCore import QMetaType
    from PyQt6.QtDBus import QDBusArgument
    out = QDBusArgument()
    out.add(value, QMetaType.Type.UInt.value)
    return out


SAVER = ("org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver")
POLICY = ("org.kde.Solid.PowerManagement.PolicyAgent", "/org/kde/Solid/PowerManagement/PolicyAgent",
          "org.kde.Solid.PowerManagement.PolicyAgent")
SCREEN = 4                                     # a képernyő bekapcsolva tartását kérte valaki (film, bemutató)


def playing():
    """Szól-e valami, vagy lejátszik-e egy médialejátszó."""
    from PyQt6.QtDBus import QDBusConnection
    names = QDBusConnection.sessionBus().interface().registeredServiceNames().value() or []
    for name in names:
        if name.startswith("org.mpris.MediaPlayer2.") and "Playing" == _bus(
                name, "/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties", "Get",
                "org.mpris.MediaPlayer2.Player", "PlaybackStatus"):
            return True
    pactl = shutil.which("pactl")
    if pactl is None:
        return False
    try:
        out = subprocess.run([pactl, "list", "sink-inputs"], capture_output=True, text=True, timeout=2,
                             env={**os.environ, "LC_ALL": "C"}).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "Corked: no" in out


def busy(held=False):
    """Zárolva van a gép, vagy egy program (film, bemutató, hívás) bekapcsolva tartja a képernyőt.

    held: egy ablak a Waylanden kéri ugyanezt. Ez néha beragad, ezért csak akkor számít, ha tényleg megy is valami."""
    return (bool(_bus(*SAVER, "GetActive")) or bool(_bus(*POLICY, "HasInhibition", _uint(SCREEN)))
            or bool(held and playing()))


def keep_awake():
    return _bus(*SAVER, "Inhibit", "Kapocs", "Képernyővédő")


def let_sleep(cookie):
    if cookie is not None:
        _bus(*SAVER, "UnInhibit", _uint(cookie))


# ---------------------------------------------------------------- a kép
def picture(ctrl, size):
    """A Kapocs darabjai a képernyőre igazítva: [(hely, kép)], a prizma_inditas.capture sorrendjében."""
    from .prizma_inditas import capture, snapshot
    win = ctrl.window
    target, home = win.central, win.home_page
    layer = getattr(win, "side_layer", None)
    if layer is not None and layer.out:                      # a kinyitott sáv előbb a helyére kerül
        win.side_anim.stop()
        win._set_side_width(layer.stand.width())
        layer.home()
    if win.isVisible() and not ctrl.locked and win.stack.currentWidget() is home:
        parts = capture(win)
    else:
        def one(widget):
            if widget is None or not widget.isVisibleTo(win) or widget.size().isEmpty():
                return QRectF(), QPixmap()
            where = QRectF(widget.rect()).translated(widget.mapTo(target, widget.rect().topLeft()).toPointF())
            return where, snapshot(widget)
        if ctrl.locked:                                      # zárolva a lapok tartalma nem látszhat
            parts = [(QRectF(), QPixmap()), (QRectF(), QPixmap()), (QRectF(target.rect()), snapshot(target))]
        else:
            parts = [one(getattr(home, "header_glass", None)), one(win.side), one(win.stack)]
    whole = target.size()
    if whole == size or whole.isEmpty():
        return parts
    zoom = min(size.width() * .92 / whole.width(), size.height() * .92 / whole.height())
    left, top = (size.width() - whole.width() * zoom) / 2, (size.height() - whole.height() * zoom) / 2
    out = []
    for rect, pix in parts:
        if not pix.isNull():
            ratio = pix.devicePixelRatio()
            pix = pix.scaled((QSize(pix.size()) * zoom).expandedTo(QSize(1, 1)),
                             Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            pix.setDevicePixelRatio(ratio)
        out.append((QRectF(left + rect.x() * zoom, top + rect.y() * zoom, rect.width() * zoom, rect.height() * zoom),
                    pix))
    return out


def backdrop(ctrl, size, dpr):
    """A homok mögötti háttér: a Kapocsé, átlátszó asztalnál a KDE háttérképe."""
    from .ablak import kde_wallpaper
    target = ctrl.window.central
    out = QPixmap(homokfuvas.pixels(size, dpr))
    p = QPainter(out)
    source = target.background() if target.enabled else None
    if source is None:
        path = kde_wallpaper()
        if path and os.path.isfile(path):
            reader = QImageReader(path)
            reader.setAutoTransform(True)
            image = reader.read()
            source = None if image.isNull() else QPixmap.fromImage(image)
    if source is None:
        fill = QLinearGradient(0, 0, out.width(), out.height())
        fill.setColorAt(0, QColor("#0b2e3a"))
        fill.setColorAt(1, QColor("#0a1518"))
        p.fillRect(out.rect(), fill)
    else:
        big = source.scaled(out.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                            Qt.TransformationMode.SmoothTransformation)
        big.setDevicePixelRatio(1)
        p.drawPixmap((out.width() - big.width()) // 2, (out.height() - big.height()) // 2, big)
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


class Fedo(QWidget):
    """Egy képernyőt takaró ablak. Kép nélkül (a többi képernyőn) fekete."""
    woken = pyqtSignal()

    def __init__(self, screen, saver=None, grace=0):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle("Kapocs – képernyővédő")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setCursor(Qt.CursorShape.BlankCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.saver, self.bg = saver, None
        self.origin, self.grace = None, grace                # grace: ennyi ms-ig az egér nem számít (kipróbáláskor)
        self.clock = QElapsedTimer()
        self.clock.start()
        self.still = QElapsedTimer()
        self.still.start()
        self.felt = QElapsedTimer()                          # az utolsó egérmozdulat, amit ez az ablak megkapott
        self.setGeometry(screen.geometry())
        self.setScreen(screen)
        self.layered = False

    def open(self, cover):
        if cover is not None:
            self.winId()
            self.layered = bool(cover(sip.unwrapinstance(self.windowHandle())))
        if self.layered:
            self.show()
        else:
            self.showFullScreen()
            self.raise_()
            self.activateWindow()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.GlobalColor.transparent)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setOpacity(min(1.0, self.clock.elapsed() / 1000 / FADE))
        if self.saver is None or self.saver.sand is None:
            p.fillRect(self.rect(), Qt.GlobalColor.black)
        else:
            p.drawPixmap(0, 0, self.bg)
            self.saver.sand = homokfuvas.paint(p, self.saver.sand, self.saver.k)
        p.end()

    def mouseMoveEvent(self, event):
        at = event.globalPosition()
        if self.origin is None or self.clock.elapsed() < self.grace or self.still.elapsed() > 2000:
            self.origin = at                                 # az ablak megjelenése és a rezdülés nem számít
        self.still.restart()
        self.felt.start()
        if (at - self.origin).manhattanLength() > MOVE:
            self.woken.emit()

    def mousePressEvent(self, event):
        event.accept()
        self.woken.emit()

    def wheelEvent(self, event):
        event.accept()
        self.woken.emit()

    def keyPressEvent(self, event):
        event.accept()                                       # az ébresztő billentyű ne kerüljön egy programba
        self.woken.emit()

    def closeEvent(self, event):
        event.accept()
        self.woken.emit()


class Kepernyovedo(QObject):
    """Figyeli a tétlenséget, és mutatja a képernyővédőt."""

    def __init__(self, ctrl):
        super().__init__(ctrl if isinstance(ctrl, QObject) else None)
        self.ctrl = ctrl
        self.windows, self.sand, self.cookie = [], None, None
        self.k, self.turn, self.length, self.was_locked = 1.0, 0, 300.0, False
        self.waiting = False
        self.idle = Tetlenseg(self)
        self.idle.idled.connect(self._idled)
        self.idle.resumed.connect(self._resumed)
        self.retry = QTimer(self, singleShot=True)
        self.retry.timeout.connect(self._try)
        self.deaf = QTimer(self, singleShot=True, interval=DEAF)
        self.deaf.timeout.connect(self._unfelt)
        self.timer = QTimer(self, interval=1000 // FRAMES)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        self.clock = QElapsedTimer()
        self.apply()

    def apply(self):
        """Indításkor és a Beállítások mentése után."""
        self.waiting = False
        self.retry.stop()
        now = options(self.ctrl.settings)
        if now["on"]:
            self.idle.start(now["after"] * 60000)
        else:
            self.idle.stop()

    # --- mikor
    def _idled(self):
        self.waiting = True
        self.retry.start(400)                                # a két tétlenségi jelzés egymás után érkezik

    def _resumed(self):
        self.waiting = False
        self.retry.stop()
        if not self.windows:
            return
        if not self.windows[0].layered or self._blocked():
            self.stop()
        elif self.idle.input:                                # a rétegként kitett ablak maga látja az egeret, ha megkapja
            self.deaf.start()

    @staticmethod
    def _blocked():
        """Nyitva van-e a Kapocs egy kérdése: olyankor a Qt a képernyővédőtől is elveszi az egeret és a billentyűket."""
        return QApplication.activeModalWidget() is not None

    def _unfelt(self):
        """Hozzányúltak a géphez, de egyik ablak sem kapta meg: magától soha nem tűnne el."""
        if not any(shade.felt.isValid() and shade.felt.elapsed() < 1000 for shade in self.windows):
            self.stop()

    def _try(self):
        if not self.waiting or self.windows or getattr(self.ctrl, "quitting", False):
            return
        if busy(self.idle.held):
            self.retry.start(30000)                               # a film végén még induljon el, ha azóta sincs itt senki
        else:
            self.start()

    # --- látvány
    def _cover(self):
        from .desktop import cover_screen, runtime_directory
        try:
            return cover_screen(runtime_directory())
        except Exception:                                    # noqa: BLE001 – nincs fordító vagy layer-shell: teljes képernyős ablak
            return None

    def start(self, seconds=None, settle=None):
        """seconds: kipróbáláskor ennyi mp egy irány; különben a beállított percek. settle: minden szem beépül-e;
        kipróbáláskor a még el nem mentett kapcsoló szerint."""
        if self.windows:
            return
        now = options(self.ctrl.settings)
        self.length = float(seconds or now["length"] * 60)
        window = self.ctrl.window
        screen = window.screen() or QGuiApplication.primaryScreen()
        size, dpr = screen.geometry().size(), screen.devicePixelRatio()
        self.was_locked = self.ctrl.locked
        self.sand = homokfuvas.make(picture(self.ctrl, size), size, dpr, "little",
                                    homokfuvas.windy(self.ctrl.settings),
                                    now["settle"] if settle is None else settle)
        self.k, self.turn = 1.0, 0
        cover = self._cover()
        for one in [screen] + [s for s in QGuiApplication.screens() if s is not screen]:
            shade = Fedo(one, self if one is screen else None, 1200 if seconds else 0)
            if one is screen:
                shade.bg = backdrop(self.ctrl, size, dpr)
            shade.woken.connect(self.stop)
            self.windows.append(shade)
            shade.open(cover)
        self.cookie = keep_awake()
        self._watch_lock(True)
        self.clock.start()
        self.timer.start()

    def _watch_lock(self, on):
        """Ha a gépet mégis zárolják (Meta+L), a képernyővédő is leáll."""
        from PyQt6.QtDBus import QDBusConnection
        bus = QDBusConnection.sessionBus()
        (bus.connect if on else bus.disconnect)(*SAVER, "ActiveChanged", self._locked)

    @pyqtSlot(bool)
    def _locked(self, active):
        if active:
            self.stop()

    def _tick(self):
        if not self.waiting and self._blocked():             # itt van valaki, és közben ugrott fel egy kérdés
            self.stop()
            return
        seconds = self.clock.elapsed() / 1000
        phase = seconds / self.length
        turn = int(phase)
        self.k = phase - turn if turn % 2 else 1 - (phase - turn)
        locked = self.ctrl.locked != self.was_locked
        if locked or (turn != self.turn and turn % 2):       # üres a kép: friss óra, új szél
            self.was_locked = self.ctrl.locked
            self.sand.seed = random.random()
            parts = picture(self.ctrl, self.windows[0].size())
            try:
                self.sand.move(parts)
            except Exception:                                # noqa: BLE001 – elveszett videokártya
                self.sand = homokfuvas.again(self.sand, parts)
        self.turn = turn
        self.windows[0].update()

    def stop(self):
        windows, self.windows = self.windows, []
        if not windows:
            return
        self.timer.stop()
        self.deaf.stop()
        for shade in windows:                                # előbb a kép tűnjön el, a többi ráér
            shade.blockSignals(True)
            shade.hide()
            shade.deleteLater()
        self._watch_lock(False)
        if self.sand is not None:
            self.sand.close()
            self.sand = None
        cookie, self.cookie = self.cookie, None
        let_sleep(cookie)

    def shutdown(self):
        self.idle.stop()
        self.waiting = False
        self.retry.stop()
        self.stop()


# ---------------------------------------------------------------- beállítások
def controls(dialog):
    """A Beállítások → Általános lap csoportja."""
    from PyQt6.QtWidgets import QCheckBox, QGroupBox, QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout
    now = options(dialog.ctrl.settings)
    box = QGroupBox("Képernyővédő")
    v = QVBoxLayout(box)
    row = QHBoxLayout()
    dialog.saver_on = QCheckBox("Homokfúvás, ha nem nyúlok a géphez")
    dialog.saver_on.setChecked(now["on"])
    row.addWidget(dialog.saver_on, 1)
    dialog.saver_try = QPushButton("Kipróbálás")
    dialog.saver_try.setToolTip("Gyorsítva mutatja meg; egérmozgásra vagy billentyűre eltűnik")
    dialog.saver_try.clicked.connect(
        lambda: dialog.ctrl.saver.start(seconds=12, settle=dialog.saver_settle.isChecked()))
    row.addWidget(dialog.saver_try)
    v.addLayout(row)
    dialog.saver_settle = QCheckBox("Minden homokszem beépül, egy sem száll át a képen")
    dialog.saver_settle.setToolTip("Kikapcsolva minden második szem átszáll az egész képernyőn, és a jobb szélén kimegy")
    dialog.saver_settle.setChecked(now["settle"])
    dialog.saver_settle.setEnabled(now["on"])
    dialog.saver_on.toggled.connect(dialog.saver_settle.setEnabled)
    v.addWidget(dialog.saver_settle)
    dialog.saver_spins = {}
    for key, title in (("after", "   Ennyi perc tétlenség után induljon:"),
                       ("length", "   Ennyi perc alatt essen szét, majd ugyanennyi alatt álljon össze:")):
        row = QHBoxLayout()
        label = QLabel(title)
        row.addWidget(label)
        spin = QSpinBox()
        spin.setAccessibleName(title.strip())
        spin.setRange(*RANGES[key])
        spin.setSuffix(" perc")
        spin.setValue(now[key])
        spin.setEnabled(now["on"])
        dialog.saver_on.toggled.connect(spin.setEnabled)
        row.addWidget(spin)
        row.addStretch(1)
        v.addLayout(row)
        dialog.saver_spins[key] = spin
    hint = QLabel("Egérmozdulatra vagy bármelyik billentyűre azonnal eltűnik. Csak látvány, nem zár: amíg fut, a KDE "
                  "sem zárolja a gépet, és a képernyő is bekapcsolva marad. Film és bemutató közben nem indul el.")
    hint.setWordWrap(True)
    hint.setStyleSheet("color: palette(placeholder-text);")
    v.addWidget(hint)
    dialog.saver_late = QLabel("A KDE ennél hamarabb zárolja a gépet, ezért a képernyővédő nem fog látszani. "
                               "Állíts be kevesebb percet.")
    dialog.saver_late.setWordWrap(True)
    dialog.saver_late.setStyleSheet("color: #B9770E;")
    v.addWidget(dialog.saver_late)
    lock = kde_lock_minutes()

    def check(*_):
        dialog.saver_late.setVisible(bool(dialog.saver_on.isChecked() and lock
                                          and dialog.saver_spins["after"].value() >= lock))
    dialog.saver_on.toggled.connect(check)
    dialog.saver_spins["after"].valueChanged.connect(check)
    check()
    return box


def save(dialog, st):
    st.setValue("saver/on", dialog.saver_on.isChecked())
    st.setValue("saver/settle", dialog.saver_settle.isChecked())
    for key, spin in dialog.saver_spins.items():
        st.setValue("saver/" + key, spin.value())
    dialog.ctrl.saver.apply()
