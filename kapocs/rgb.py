"""RGB világítás az OpenRGB SDK-szerverén keresztül (külön csomag nélkül).
Effekt: „színsöprés” – az új szín az első LED-től lágy átmenettel végigfut az összesen
(a kiválasztott zónák sorrendjében, mintha egyetlen hosszú füzér lenne), aztán jön a következő szín.
Az OpenRGB-ben kell: SDK Server → Start Server (vagy az openrgb indítása --server kapcsolóval)."""
from .kezdolap import *  # noqa: F401,F403
import struct as _struct
import socket as _socket
import colorsys as _colorsys
import math as _math
from PyQt6.QtWidgets import QSlider, QListWidget, QListWidgetItem, QAbstractItemView

SDK_PORT = 6742
DEFAULT_PALETTE = ["#19D3C5", "#9B4DFF", "#C6F03A", "#FF4FA3", "#3D7BFF", "#FF9A3D"]

# a hálózati csomagok azonosítói (OpenRGB SDK)
P_COUNT, P_DATA, P_NAME = 0, 1, 50
P_LOAD_PROFILE = 152
P_UPDATE_ZONE = 1051
P_CUSTOM_MODE = 1100


class OpenRGBError(Exception):
    pass


class _Reader:
    """Kis segéd a bináris eszközleírás olvasásához (0-s protokollváltozat)."""

    def __init__(self, data):
        self.d, self.i = data, 0

    def take(self, fmt):
        n = _struct.calcsize(fmt)
        if self.i + n > len(self.d):
            raise OpenRGBError("hiányos eszközadat")
        v = _struct.unpack_from(fmt, self.d, self.i)
        self.i += n
        return v[0] if len(v) == 1 else v

    def string(self):
        n = self.take("<H")
        s = self.d[self.i:self.i + n]
        self.i += n
        return s.decode("utf-8", "replace").rstrip("\x00")


def parse_controller(data: bytes) -> dict:
    """Az eszközleírásból csak ami kell: név, zónák (név, első LED, darab), LED-ek száma."""
    r = _Reader(data)
    r.take("<I")                                     # adatméret
    dtype = r.take("<i")
    name = r.string()
    for _ in range(4):                               # leírás, verzió, sorozatszám, hely
        r.string()
    nmodes = r.take("<H")
    r.take("<i")                                     # aktív mód
    for _ in range(nmodes):
        r.string()                                   # mód neve
        r.take("<iIIIIIIII")                         # érték, jelzők, sebesség min/max, színek min/max,
        ncol = r.take("<H")                          # sebesség, irány, színmód; majd a színek száma
        r.i += 4 * ncol
    zones, start = [], 0
    for _ in range(r.take("<H")):
        zname = r.string()
        r.take("<iII")                               # típus, min, max
        count = r.take("<I")
        if r.take("<H") > 0:                         # mátrix
            h, w = r.take("<II")
            r.i += 4 * h * w
        zones.append(dict(name=zname, index=len(zones), start=start, count=count))
        start += count
    nleds = r.take("<H")
    return dict(name=name, type=dtype, zones=zones, leds=nleds)


class OpenRGBClient:
    def __init__(self, host="127.0.0.1", port=SDK_PORT, name=APP_NAME):
        self.sock = _socket.create_connection((host, port), timeout=3)
        self.sock.settimeout(5)
        self._send(0, P_NAME, name.encode() + b"\0")

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def _send(self, dev, pid, data=b""):
        self.sock.sendall(_struct.pack("<4sIII", b"ORGB", dev, pid, len(data)) + data)

    def _recv_exact(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise OpenRGBError("az OpenRGB bontotta a kapcsolatot")
            buf += chunk
        return buf

    def _reply(self, pid):
        while True:                                  # a szerver közben más csomagot is küldhet
            magic, _dev, got, size = _struct.unpack("<4sIII", self._recv_exact(16))
            if magic != b"ORGB":
                raise OpenRGBError("nem OpenRGB válasz")
            data = self._recv_exact(size)
            if got == pid:
                return data

    def controllers(self) -> list:
        self._send(0, P_COUNT)
        n = _struct.unpack("<I", self._reply(P_COUNT))[0]
        out = []
        for i in range(n):
            self._send(i, P_DATA, _struct.pack("<I", 0))
            c = parse_controller(self._reply(P_DATA))
            c["index"] = i
            out.append(c)
        return out

    def custom_mode(self, dev):
        self._send(dev, P_CUSTOM_MODE)

    def update_zone(self, dev, zone, colors):
        body = _struct.pack("<IH", zone, len(colors)) + b"".join(
            _struct.pack("<BBBx", *c) for c in colors)
        self._send(dev, P_UPDATE_ZONE, _struct.pack("<I", len(body) + 4) + body)

    def load_profile(self, name):
        self._send(0, P_LOAD_PROFILE, name.encode() + b"\0")


# ---------------------------------------------------------------- effekt
def _rgb(hexcol):
    c = QColor(hexcol)
    return c.red(), c.green(), c.blue()


def sweep_frame(n, pos, soft, old, new):
    """n LED színe: a `pos` helyig (LED-ben) már az új szín, utána `soft` LED hosszan átmenet."""
    out = []
    for i in range(n):
        t = 1.0 if soft <= 0 else min(1.0, max(0.0, (pos - i) / soft))
        t = t * t * (3 - 2 * t)                      # lágy (smoothstep) átmenet
        out.append(tuple(int(o + (w - o) * t) for o, w in zip(old, new)))
    return out


class RgbEffect(QObject):
    """A színsöprés futtatója (háttérszálon, ~30 kép/mp)."""
    status = pyqtSignal(str, bool)                   # (szöveg, fut-e)

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.st = settings
        self.thread, self.stop_ev = None, threading.Event()
        self.devices = []

    # beállítások
    def opt(self, key, default, typ=None):
        v = self.st.value(f"rgb/{key}", default)
        try:
            return typ(v) if typ is not None else v
        except (TypeError, ValueError):
            return default

    def order(self) -> list:
        raw = str(self.st.value("rgb/order", "") or "")
        return [x for x in raw.split("|") if x]

    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def scan(self):
        """Az OpenRGB eszközei és zónái (ehhez is az SDK-szerver kell)."""
        c = OpenRGBClient()
        try:
            self.devices = c.controllers()
        finally:
            c.close()
        return self.devices

    def start(self):
        if self.running():
            return
        self.stop_ev = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(self.stop_ev,), daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_ev.set()

    def _emit(self, text, on):
        try:
            self.status.emit(text, on)
        except RuntimeError:
            pass

    def _run(self, stop):
        c = None
        for attempt in range(30):                    # induláskor az OpenRGB még töltődhet
            try:
                c = OpenRGBClient()
                devs = c.controllers()
                break
            except (OSError, OpenRGBError):
                if c:
                    c.close()
                    c = None
                if stop.wait(2) or attempt == 29:
                    self._emit("⚠ Nem érem el az OpenRGB-t. Kapcsold be benne: SDK Server → Start Server.",
                               False)
                    return
        self.devices = devs
        keys = {f"{d['name']}/{z['name']}": (d["index"], z) for d in devs for z in d["zones"]}
        chosen = [keys[k] for k in self.order() if k in keys] or \
                 [(d["index"], z) for d in devs for z in d["zones"]]
        chosen = [(di, z) for di, z in chosen if z["count"] > 0]
        total = sum(z["count"] for _, z in chosen)
        if not total:
            self._emit("⚠ Nincs kiválasztott LED.", False)
            c.close()
            return
        try:
            for di in sorted({di for di, _ in chosen}):
                c.custom_mode(di)
            pal = [_rgb(x) for x in (self.opt("palette", ",".join(DEFAULT_PALETTE)).split(",")) if x]
            if len(pal) < 2:
                pal = [_rgb(x) for x in DEFAULT_PALETTE]
            dur = max(1.0, self.opt("seconds", 8, float))            # egy söprés ideje
            soft = max(0.0, self.opt("soft", 25, float)) / 100 * total
            bright = max(5, min(100, self.opt("brightness", 100, int))) / 100
            reverse = str(self.opt("reverse", "false")).lower() == "true"
            self._emit(f"Fut: színsöprés {total} LED-en ({len(chosen)} zóna).", True)
            k, t0 = 0, time.monotonic()
            while not stop.is_set():
                el = time.monotonic() - t0
                pos = (el / dur) * (total + soft)
                if pos >= total + soft:                              # végigért: jön a következő szín
                    k, t0, pos = (k + 1) % len(pal), time.monotonic(), 0
                old, new = pal[k], pal[(k + 1) % len(pal)]
                frame = sweep_frame(total, pos, soft, old, new)
                if reverse:
                    frame.reverse()
                frame = [tuple(int(v * bright) for v in col) for col in frame]
                i = 0
                for di, z in chosen:
                    c.update_zone(di, z["index"], frame[i:i + z["count"]])
                    i += z["count"]
                stop.wait(1 / 30)
            prof = str(self.opt("profile", "") or "").strip()
            if prof:
                c.load_profile(prof)                                 # vissza a megszokott világítás
            self._emit("Leállítva.", False)
        except (OSError, OpenRGBError) as e:
            self._emit(f"⚠ Megszakadt a kapcsolat az OpenRGB-vel: {e}", False)
        finally:
            c.close()


# ---------------------------------------------------------------- Kezdőlap-kártya és beállítás
class RgbCard(HCard):
    def __init__(self, ctrl, effect, parent=None):
        super().__init__("RGB világítás", "sun", parent)
        self.ctrl, self.fx = ctrl, effect
        self.info = QLabel("Színsöprés: az új szín az első LED-től végigfut az összesen.")
        self.info.setProperty("muted", True)
        self.info.setWordWrap(True)
        self.lay.addWidget(self.info)
        self.state = QLabel("Áll.")
        self.state.setWordWrap(True)
        self.lay.addWidget(self.state)
        self.lay.addStretch(1)
        row = QHBoxLayout()
        self.go = QPushButton("Indítás")
        self.go.clicked.connect(self.toggle)
        row.addWidget(self.go)
        b = QPushButton("Beállítás…")
        b.clicked.connect(lambda: RgbDialog(self.ctrl, self.fx, self.window()).exec())
        row.addWidget(b)
        row.addStretch(1)
        self.lay.addLayout(row)
        effect.status.connect(self._status)
        if str(ctrl.settings.value("rgb/auto", "false")).lower() == "true":
            QTimer.singleShot(5000, effect.start)

    def toggle(self):
        if self.fx.running():
            self.fx.stop()
        else:
            self.state.setText("Kapcsolódás az OpenRGB-hez…")
            self.fx.start()

    def _status(self, text, on):
        self.state.setText(text)
        self.go.setText("Leállítás" if on else "Indítás")


class RgbDialog(QDialog):
    """Zónák kiválasztása és sorrendje (húzással), sebesség, lágyság, fényerő, irány."""

    def __init__(self, ctrl, effect, parent=None):
        super().__init__(parent)
        self.ctrl, self.fx, st = ctrl, effect, ctrl.settings
        self.setWindowTitle("RGB világítás – beállítás")
        self.setMinimumWidth(520)
        v = QVBoxLayout(self)
        v.addWidget(QLabel("<b>Mely részeken fusson, és milyen sorrendben?</b><br>"
                           "Pipáld be, és húzd sorba: az effekt az első sortól az utolsóig fut végig."))
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setMinimumHeight(220)
        v.addWidget(self.list)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        v.addWidget(self.msg)
        rescan = QPushButton("Eszközök újraolvasása")
        rescan.clicked.connect(self.fill)
        v.addWidget(rescan, 0, Qt.AlignmentFlag.AlignLeft)

        def slider(text, lo, hi, val, unit):
            row = QHBoxLayout()
            row.addWidget(QLabel(text))
            s = QSlider(Qt.Orientation.Horizontal)
            s.setRange(lo, hi)
            s.setValue(val)
            lab = QLabel(f"{val} {unit}")
            lab.setMinimumWidth(60)
            s.valueChanged.connect(lambda x: lab.setText(f"{x} {unit}"))
            row.addWidget(s, 1)
            row.addWidget(lab)
            v.addLayout(row)
            return s
        self.sec = slider("Egy söprés ideje:", 2, 30, int(effect.opt("seconds", 8, float)), "mp")
        self.soft = slider("Átmenet lágysága:", 0, 100, effect.opt("soft", 25, int), "%")
        self.bright = slider("Fényerő:", 5, 100, effect.opt("brightness", 100, int), "%")
        self.rev = QCheckBox("Fordított irány (a végétől az elejéig)")
        self.rev.setChecked(str(effect.opt("reverse", "false")).lower() == "true")
        v.addWidget(self.rev)
        self.auto = QCheckBox("A Kapocs indulásakor magától induljon")
        self.auto.setChecked(str(st.value("rgb/auto", "false")).lower() == "true")
        v.addWidget(self.auto)
        row = QHBoxLayout()
        row.addWidget(QLabel("Leállításkor ez az OpenRGB-profil töltődjön be:"))
        self.prof = QLineEdit(str(st.value("rgb/profile", "") or ""))
        self.prof.setPlaceholderText("pl. pezo – üresen: marad az utolsó szín")
        row.addWidget(self.prof)
        v.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Save).setText("Mentés")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Mégse")
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.fill()

    def fill(self):
        self.list.clear()
        try:
            devs = self.fx.scan()
        except (OSError, OpenRGBError):
            self.msg.setText("⚠ Nem érem el az OpenRGB-t. Indítsd el, és kapcsold be: "
                             "SDK Server → Start Server. Utána: Eszközök újraolvasása.")
            return
        self.msg.setText("")
        order = self.fx.order()
        items = [(f"{d['name']}/{z['name']}", d["name"], z["name"], z["count"])
                 for d in devs for z in d["zones"]]
        items.sort(key=lambda x: order.index(x[0]) if x[0] in order else len(order))
        for key, dname, zname, count in items:
            it = QListWidgetItem(f"{dname}  ›  {zname}   ({count} LED)")
            it.setData(Qt.ItemDataRole.UserRole, key)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if (key in order or not order)
                             else Qt.CheckState.Unchecked)
            if count == 0:
                it.setToolTip("Ebben a zónában 0 LED van: az OpenRGB-ben állítsd be a méretét (Resize).")
            self.list.addItem(it)

    def save(self):
        st = self.ctrl.settings
        keys = [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.CheckState.Checked]
        if self.list.count():
            st.setValue("rgb/order", "|".join(keys))
        st.setValue("rgb/seconds", self.sec.value())
        st.setValue("rgb/soft", self.soft.value())
        st.setValue("rgb/brightness", self.bright.value())
        st.setValue("rgb/reverse", self.rev.isChecked())
        st.setValue("rgb/auto", self.auto.isChecked())
        st.setValue("rgb/profile", self.prof.text().strip())
        if self.fx.running():                         # az új beállítással indul újra
            self.fx.stop()
            QTimer.singleShot(400, self.fx.start)
        self.accept()


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
