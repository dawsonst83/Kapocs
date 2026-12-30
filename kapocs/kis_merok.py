"""Kis mérők: 2,5 × 2,5 cm-es, külön ablakban lebegő processzor-, videókártya-, memória-, hálózat- és
meghajtókártyák.

A Kezdőlap Szerkesztés módjában a kártya „Kicsi” gombja teszi ki őket. Egérrel bárhová húzhatók, a jobb gombos menüben
állítható, hogy minden fölött, csak az ablakok fölött vagy az asztalon legyenek. Waylanden a képernyővédőhöz hasonlóan
külön rétegre kerülnek (desktop/plasma-layer.cpp), máshol sima, felül tartott ablakok."""
import json
from collections import deque

from PyQt6 import sip
from PyQt6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QActionGroup, QColor, QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QMenu, QWidget

from .common import human_size, lucide_pixmap
from .nyelv import tr
from .rendszer import CpuMeter, NetMeter, cpu_temp, human_rate, memory

KEY = "home/mini"
SIZES = (2.5, 3.5, 5.0)                        # cm
DESKTOP, WINDOWS, EVERYTHING = 0, 1, 2         # az asztalon; az ablakok fölött; a teljes képernyősek fölött is
LEVELS = ((EVERYTHING, "Mindig minden fölött"), (WINDOWS, "Az ablakok fölött, teljes képernyőnél nem"),
          (DESKTOP, "Az asztalon, az ablakok mögött"))
GAP = 8
SAMPLES = 40
MAIN, SECOND, WARN = "#2FD3E3", "#FFB21E", "#FF7A45"


def side_px(screen, cm) -> int:
    """Ennyi képpont a képernyőn a megadott centiméter; hibás monitoradatnál is használható méret marad."""
    dpi = screen.physicalDotsPerInch()
    if not 60 <= dpi <= 260:
        dpi = 96
    return max(76, round(cm / 2.54 * dpi))


def clamp(point, side, size):
    return QPoint(max(0, min(point.x(), size.width() - side)), max(0, min(point.y(), size.height() - side)))


def free_spot(taken, side, size):
    """A jobb felső sarokból lefelé, majd balra az első hely, ahol nem takar másik kis mérőt."""
    x = size.width() - side - 24
    while x > 0:
        y = 64
        while y + side <= size.height():
            spot = QRect(x, y, side, side)
            if not any(spot.intersects(other) for other in taken):
                return spot.topLeft()
            y += side + GAP
        x -= side + GAP
    return QPoint(24, 64)


def load(settings) -> dict:
    """{kártya: {"level", "cm", "screen", "x", "y"}}; a hibás bejegyzés kimarad."""
    try:
        raw = json.loads(str(settings.value(KEY, "") or "{}"))
    except ValueError:
        raw = {}
    out = {}
    for cid, d in (raw.items() if isinstance(raw, dict) else ()):
        if not isinstance(d, dict):
            continue
        one = {"level": d.get("level") if d.get("level") in (DESKTOP, WINDOWS, EVERYTHING) else EVERYTHING,
               "cm": d.get("cm") if d.get("cm") in SIZES else SIZES[0]}
        if type(d.get("x")) is int and type(d.get("y")) is int:
            one.update(x=d["x"], y=d["y"], screen=str(d.get("screen", "")))
        out[cid] = one
    return out


class Lebego(QWidget):
    """Egy kis, keret nélküli ablak a képernyő adott pontján."""

    def __init__(self, screen, side, level, floater, host=None, keys=False):
        """keys: írni is lehet bele (jegyzetek.py)."""
        flags = Qt.WindowType.Widget if host is not None else Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if host is None and not keys:
            flags |= Qt.WindowType.WindowDoesNotAcceptFocus
        if level != DESKTOP and host is None:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        super().__init__(host, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setFixedSize(side, side)
        if host is None:
            self.setScreen(screen)
        self.level, self.floater, self.host, self.spot = level, floater, host, QPoint()

    def put(self, spot):
        self.spot = QPoint(spot)
        if self.host is not None:                                     # az asztali Kapocs ablakában, a kártyák fölött
            self.move(spot)
            self.raise_()
            return
        if self.floater is not None:
            self.winId()
            if self.floater(sip.unwrapinstance(self.windowHandle()), spot.x(), spot.y(),
                            self.width(), self.height(), self.level):
                self.update()
                return
        self.move(self.screen().geometry().topLeft() + spot)


class Arnyek(Lebego):
    """Húzás közben ez mutatja az új helyet. Maga a mérő addig nem mozdul, így az egér helye pontos marad."""

    def __init__(self, picture, *args):
        super().__init__(*args)
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput)
        self.picture = picture

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setOpacity(0.85)
        p.drawPixmap(0, 0, self.picture)


class KisMero(Lebego):
    def __init__(self, owner, cid, title, icon, *args):
        super().__init__(*args)
        self.owner, self.cid, self.title, self.icon = owner, cid, title, icon
        self.value, self.note, self.bar, self.hot = "–", "", None, False
        self.lines = (deque(maxlen=SAMPLES), deque(maxlen=SAMPLES))
        self.press = self.ghost = None
        self.setWindowTitle(f"Kapocs – {title}")
        self.setAccessibleName(title)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def show_values(self, value, note="", bar=None, points=(), hot=False, tip=""):
        self.value, self.note, self.bar, self.hot = value, note, bar, hot
        for line, point in zip(self.lines, points):
            line.append(max(0.0, float(point or 0)))
        self.setToolTip(tip)
        self.update()

    # --- rajz
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = self.width()
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        shape = QPainterPath()
        shape.addRoundedRect(box, s * .13, s * .13)
        fill = QLinearGradient(box.topLeft(), box.bottomRight())      # bármilyen ablak fölött olvasható, ezért alig átlátszó
        fill.setColorAt(0, QColor(28, 84, 108, 236))
        fill.setColorAt(1, QColor(12, 44, 62, 236))
        p.fillPath(shape, fill)
        p.save()
        p.setClipPath(shape)
        self._chart(p, QRectF(0, s * .70, s, s * .30))
        p.restore()
        p.setPen(QPen(QColor(200, 240, 255, 120), 1.2))
        p.drawPath(shape)

        pad, icon = s * .09, round(s * .16)
        mark = lucide_pixmap(self.icon, icon * 2, "#BFE6F2", 2.2, raw=True)
        if mark is not None:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawPixmap(QRectF(pad, s * .075, icon, icon), mark, QRectF(mark.rect()))
        self._text(p, QRectF(pad + icon + s * .05, s * .06, s - 2 * pad - icon - s * .05, s * .19),
                   self.title, .125, "#D8F1F8", True)
        if isinstance(self.value, tuple):                             # hálózat: le és fel, egymás alatt
            for i, (text, color) in enumerate(zip(self.value, ("#FF9D7A", "#7FE8DE"))):
                self._text(p, QRectF(pad, s * (.27 + .2 * i), s - 2 * pad, s * .19), text, .145, color, True)
        else:
            self._text(p, QRectF(pad, s * .25, s - 2 * pad, s * .28), self.value, .27,
                       WARN if self.hot else "#FFFFFF", True)
            self._text(p, QRectF(pad, s * .52, s - 2 * pad, s * .17), self.note, .12, "#BFE0EA", False)
        p.end()

    def _text(self, p, rect, text, size, color, bold):
        text = tr(text)
        font = self.font()
        font.setBold(bold)
        pixels = max(8, round(self.width() * size))
        font.setPixelSize(pixels)
        p.setFont(font)
        while pixels > 8 and p.fontMetrics().horizontalAdvance(text) > rect.width():
            pixels -= 1
            font.setPixelSize(pixels)
            p.setFont(font)
        p.setPen(QColor(color))
        p.drawText(rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(rect.width()) + 1))

    def _chart(self, p, area):
        if self.bar is not None:                                      # meghajtó: foglaltsági csík
            pad = self.width() * .09
            rail = QRectF(pad, area.top() + area.height() * .32, area.width() - 2 * pad, area.height() * .3)
            r = rail.height() / 2
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 46))
            p.drawRoundedRect(rail, r, r)
            rail.setWidth(max(rail.height(), rail.width() * min(100, self.bar) / 100))
            p.setBrush(QColor(WARN if self.hot else MAIN))
            p.drawRoundedRect(rail, r, r)
            return
        top = 100.0 if not self.lines[1] else max(1024.0, max(self.lines[0], default=0), max(self.lines[1], default=0))
        for line, color in zip(self.lines, (MAIN, SECOND)):
            if len(line) < 2:
                continue
            step = area.width() / (SAMPLES - 1)
            points = [QPointF(area.right() - (len(line) - 1 - i) * step,
                              area.bottom() - 3 - (area.height() - 6) * min(1.0, v / top)) for i, v in enumerate(line)]
            curve = QPainterPath(points[0])
            for point in points[1:]:
                curve.lineTo(point)
            under = QPainterPath(curve)
            under.lineTo(points[-1].x(), area.bottom())
            under.lineTo(points[0].x(), area.bottom())
            soft = QColor(color)
            soft.setAlpha(60)
            p.fillPath(under, soft)
            p.setPen(QPen(QColor(color), 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(curve)

    # --- mozgatás
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.press = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def _target(self, event):
        moved = self.spot + event.position().toPoint() - self.press
        return self.owner.fit(self, moved, not event.modifiers() & Qt.KeyboardModifier.ShiftModifier)

    def mouseMoveEvent(self, event):
        if self.press is None:
            return
        if self.ghost is None:
            if (event.position().toPoint() - self.press).manhattanLength() < 5:
                return
            self.ghost = Arnyek(self.grab(), self.screen(), self.width(), EVERYTHING, self.floater)
            self.ghost.put(self._target(event))
            self.ghost.show()
            return
        self.ghost.put(self._target(event))

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self.press is None:
            return
        if self.ghost is not None:
            self.owner.moved(self, self._target(event))
        self.drop_ghost()

    def drop_ghost(self):
        self.press = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        if self.ghost is not None:
            self.ghost.hide()
            self.ghost.deleteLater()
            self.ghost = None

    def contextMenuEvent(self, event):
        self.drop_ghost()
        self.owner.menu(self, event.globalPos())


class KisMerok(QObject):
    """A kitett kis mérők: melyik hol van, és mit mutat."""
    changed = pyqtSignal()

    def __init__(self, ctrl, home):
        super().__init__(home)
        self.ctrl, self.home, self.settings = ctrl, home, ctrl.settings
        self.saved = load(self.settings)
        self.windows, self.last = {}, {}                              # last: a bezárt ablak adatai az újranyitáshoz
        self.cpu, self.net = CpuMeter(), NetMeter()
        self.floater, self.asked = None, False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.again = QTimer(self, singleShot=True, interval=400)      # képernyő ki- és bedugásakor, együtt
        self.again.timeout.connect(self.rebuild)
        app = QGuiApplication.instance()
        app.screenAdded.connect(self.again.start)
        app.screenRemoved.connect(self.again.start)
        if self.saved:
            QTimer.singleShot(1500, self.apply)

    # --- melyik van kint
    def has(self, cid) -> bool:
        return cid in self.saved

    def toggle(self, cid):
        if self.has(cid):
            del self.saved[cid]
        else:
            self.saved[cid] = {"level": EVERYTHING, "cm": SIZES[0]}
        self._store()
        self.apply()
        self.changed.emit()

    def set_option(self, cid, **options):
        self.saved[cid].update(options)
        self._close(cid)                                              # az új réteghez és mérethez új ablak kell
        self.apply()
        self._store()

    def _store(self):
        self.settings.setValue(KEY, json.dumps(self.saved, ensure_ascii=False))

    def _kind(self, cid):
        """(név, ikon), vagy None, ha most nincs mit mérni (kihúzott meghajtó, nincs videókártya)."""
        if cid == "cpu":
            return "CPU", "cpu"
        if cid == "gpu":
            return ("GPU", "gpu") if self.home.gpu.vendor else None
        if cid == "mem":
            return "RAM", "memory-stick"
        if cid == "net":
            return tr("Hálózat"), "wifi"
        card = self.home._disk_by_key.get(cid.removeprefix("disk:"))
        return (card.drive.label, "hard-drive") if card is not None else None

    def _floater(self):
        if not self.asked:
            self.asked = True
            from .desktop import float_window, runtime_directory
            try:
                self.floater = float_window(runtime_directory())
            except Exception:                                         # noqa: BLE001 – nincs fordító vagy layer-shell: sima ablak
                self.floater = None
        return self.floater

    def apply(self):
        """Kiteszi a hiányzó, és beveszi a fölösleges mérőket."""
        if getattr(self.ctrl, "closing", False):
            return
        for cid in list(self.windows):
            if cid not in self.saved or self._kind(cid) is None:
                self._close(cid)
        for cid, d in self.saved.items():
            kind = self._kind(cid)
            if cid in self.windows or kind is None:
                continue
            screens = QGuiApplication.screens()
            screen = next((s for s in screens if s.name() == d.get("screen")), None) or (
                self.ctrl.window.screen() or QGuiApplication.primaryScreen())
            side, size = side_px(screen, d["cm"]), screen.geometry().size()
            if "x" in d:
                spot = clamp(QPoint(d["x"], d["y"]), side, size)
            if "x" not in d or any(QRect(spot.x(), spot.y(), side, side).intersects(o) for o in self._others(screen)):
                spot = free_spot(self._others(screen), side, size)    # új, vagy nagyobb lett, és takarná a szomszédját
                d.update(x=spot.x(), y=spot.y(), screen=screen.name())
                self._store()
            window = self.windows[cid] = KisMero(self, cid, *kind, screen, side, d["level"], self._floater(),
                                                 self._host(screen) if d["level"] == DESKTOP else None)
            if cid in self.last:
                window.value, window.note, window.bar, window.hot, window.lines = self.last.pop(cid)
            window.put(spot)
            window.show()
            QTimer.singleShot(700, self.tick)                         # a terheléshez két mérés kell
        if self.windows and not self.timer.isActive():
            self.tick()
        self.set_pace()

    def set_pace(self):
        """Indításkor és az Energiatakarékos mód átállítása után."""
        if not self.saved:
            self.timer.stop()
            return
        from .profil import pace as interval
        pace = interval(self.settings)
        if not self.timer.isActive() or self.timer.interval() != pace:
            self.timer.start(pace)

    def _host(self, screen):
        """Ha a Kapocs maga a teljes asztal, az asztalra tett mérő az ő ablakába kerül: így kattintásra sem takarja el."""
        window = self.ctrl.window
        whole = window.screen() is screen and window.size() == screen.geometry().size()
        return window if getattr(self.ctrl, "desktop_area", None) and whole else None

    def _others(self, screen, but=None):
        return [QRect(w.spot, w.size()) for w in self.windows.values() if w is not but and w.screen() is screen]

    def _close(self, cid):
        window = self.windows.pop(cid, None)
        if window is not None:
            self.last[cid] = window.value, window.note, window.bar, window.hot, window.lines
            window.drop_ghost()
            window.hide()
            window.deleteLater()

    def rebuild(self):
        for cid in list(self.windows):
            self._close(cid)
        self.apply()

    def shutdown(self):
        self.timer.stop()
        self.again.stop()
        self.saved = {}
        for cid in list(self.windows):
            self._close(cid)

    # --- hely és menü
    def fit(self, window, spot, snap=True):
        """A képernyőn belül marad, és közel a széléhez vagy egy másik mérőhöz odaigazodik (Shift: nem)."""
        size, side = window.screen().geometry().size(), window.width()
        spot = clamp(spot, side, size)
        if snap:
            from .desktop.szabad_racs import snap_position
            spot = snap_position(QRect(spot, window.size()), self._others(window.screen(), window), GAP, 12)
            spot = clamp(spot, side, size)
        return spot

    def moved(self, window, spot):
        window.put(spot)
        self.saved[window.cid].update(x=spot.x(), y=spot.y(), screen=window.screen().name())
        self._store()

    def menu(self, window, position):
        if self.ctrl.locked:
            return
        cid, d = window.cid, self.saved[window.cid]
        menu = QMenu(window)
        groups = [(LEVELS, "level", d["level"]),
                  (tuple((cm, f"{cm:g} × {cm:g} cm".replace(".", ",")) for cm in SIZES), "cm", d["cm"])]
        for rows, key, current in groups:
            group = QActionGroup(menu)
            for value, text in rows:
                action = menu.addAction(text)
                action.setCheckable(True)
                action.setChecked(value == current)
                group.addAction(action)
                action.triggered.connect(lambda _=False, k=key, v=value: self.set_option(cid, **{k: v}))
            menu.addSeparator()
        others = [s for s in QGuiApplication.screens() if s is not window.screen()]
        for screen in others:
            menu.addAction(f"{tr('Áthelyezés ide:')} {screen.name()}", lambda s=screen: self._to_screen(cid, s))
        if others:
            menu.addSeparator()
        menu.addAction("Kis mérő bezárása", lambda: self.toggle(cid))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(position)

    def _to_screen(self, cid, screen):
        self.set_option(cid, screen=screen.name())

    # --- mérés
    def tick(self):
        if any(cid.startswith("disk:") for cid in self.saved):
            self.home.rebuild_disks()                                 # a Kezdőlap mögött is kövesse a ki- és bedugást
            if any((cid in self.windows) != (self._kind(cid) is not None) for cid in self.saved):
                self.apply()
        for cid, window in list(self.windows.items()):
            getattr(self, "_" + (cid if cid in ("cpu", "gpu", "mem", "net") else "disk"))(window)

    def _cpu(self, window):
        load, heat = self.cpu.sample(), cpu_temp()
        if load is None:
            return
        window.show_values(f"{load:.0f}%", f"{heat:.0f} °C" if heat is not None else "", points=(load,), hot=load >= 90)

    def _gpu(self, window):
        data = self.home._gpu_latest()
        load, heat = data.get("load"), data.get("temp")
        window.show_values(f"{load:.0f}%" if load is not None else "–", f"{heat:.0f} °C" if heat else "",
                           points=() if load is None else (load,), hot=(load or 0) >= 98)

    def _mem(self, window):
        total, used, _cache = memory()
        if not total:
            return
        pct, have, whole = 100 * used / total, human_size(used), human_size(total)
        short = have.split()[0] if have.split()[1] == whole.split()[1] else have
        window.show_values(f"{pct:.0f}%", f"{short} / {whole}", points=(pct,), hot=pct >= 90)

    def _net(self, window):
        rates = self.net.sample()
        down, up = rates or (0, 0)
        window.show_values(("↓ " + human_rate(down), "↑ " + human_rate(up)) if rates else ("↓ –", "↑ –"), points=(down, up))

    def _disk(self, window):
        card = self.home._disk_by_key.get(window.cid.removeprefix("disk:"))
        if card is None:
            return
        card.refresh(self.home._nvme_latest())
        if not card.drive.usable or not hasattr(card, "pct"):
            window.show_values("–", tr("Nem elérhető"), bar=0)
            return
        window.show_values(f"{card.pct:.0f}%", card.free.text().split(" / ")[0], bar=card.pct, hot=card.pct >= 90,
                           tip=f"{card.drive.label}: {card.free.text()}")
