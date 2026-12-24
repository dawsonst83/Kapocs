"""Adatok az üveghatások mögött: mennyire használt egy elem (hőtérkép), mi volt tegnap a neve (tegnapi utókép),
és vár-e, érkezik-e vagy kész-e (szinkronpulzus).

Csak akkor gyűjt, ha a hatás be van kapcsolva; kikapcsoláskor a hozzá tartozó adat törlődik. A használat az útvonal
lenyomatához kötődik, így a fájlból nem olvasható ki, mit nyitottál meg. Minden ezen a gépen marad."""
import hashlib
import json
import math
import os
import time
from datetime import date, timedelta

from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPen, QRadialGradient

from . import extra_uveg, felulet
from .common import DATA_DIR
from .porszallas import alone

STORE = os.path.join(DATA_DIR, "fajlnyomok.json")
HALF = 10 * 86400                              # ennyi idő alatt feleződik egy megnyitás súlya
COLD = 90 * 86400                              # ennyi ideje változatlan és nem nyitott elem hűl ki
MOST = 500
DONE = 4.0                                     # a „kész” jelzés ennyi másodpercig látszik
COLORS = {"wait": (255, 204, 120), "move": (110, 226, 255), "done": (128, 240, 172)}


def mark(path) -> str:
    return hashlib.blake2b(os.path.normpath(path).encode("utf-8", "surrogateescape"), digest_size=9).hexdigest()


class Traces:
    """A használat és a korábbi nevek; a két panel közös."""
    def __init__(self, light, store=STORE):
        self.light, self.store = light, store
        self.heats, self.names = {}, {}                      # lenyomat → [súly, idő]; mostani útvonal → [régi név, idő]
        try:
            with open(store, encoding="utf-8") as f:
                data = json.load(f)
            self.heats = {str(key): [float(v[0]), float(v[1])] for key, v in data["heat"].items()}
            self.names = {str(key): [str(v[0]), float(v[1])] for key, v in data["names"].items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
            self.heats, self.names = {}, {}

    def save(self):
        if not self.heats and not self.names:
            try:
                os.remove(self.store)
            except OSError:
                pass
            return
        temp = self.store + ".uj"
        try:
            os.makedirs(os.path.dirname(self.store), mode=0o700, exist_ok=True)
            with open(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                json.dump({"heat": self.heats, "names": self.names}, f, ensure_ascii=False)
            os.replace(temp, self.store)
        except (OSError, UnicodeError):                      # e nélkül is minden működik
            pass

    def tidy(self, st):
        """A beállítások mentése után: a kikapcsolt hatás adatai törlődnek."""
        chosen = extra_uveg.selected(st)
        chosen = extra_uveg.DEFAULT if chosen is None else chosen
        before = len(self.heats) + len(self.names)
        if "fHeat" not in chosen:
            self.heats.clear()
        if "fStamp" not in chosen:
            self.names.clear()
        if before != len(self.heats) + len(self.names):
            self.save()

    # --- hőtérkép
    @staticmethod
    def _left(entry, now) -> float:
        return entry[0] * .5 ** (max(0.0, now - entry[1]) / HALF)

    def opened(self, path):
        if not self.light.on("fHeat"):
            return
        now, key = time.time(), mark(path)
        entry = self.heats.get(key)
        self.heats[key] = [(self._left(entry, now) if entry else 0.0) + 1, now]
        if len(self.heats) > MOST:
            order = sorted(self.heats, key=lambda k: self._left(self.heats[k], now))
            for old in order[:len(self.heats) - MOST]:
                del self.heats[old]
        self.save()

    def heat(self, path) -> float:
        """0–1; négy-öt friss megnyitás után már izzik."""
        entry = self.heats.get(mark(path)) if self.heats else None
        return 1 - math.exp(-self._left(entry, time.time()) / 3) if entry else 0.0

    def cold(self, info) -> bool:
        return 0 < info.changed < time.time() - COLD and self.heat(info.path) < .03

    # --- tegnapi név
    def renamed(self, pairs):
        """pairs: [(régi út, új út)], egyszerre: két elem nevet is cserélhet."""
        pairs = [(os.path.normpath(old), os.path.normpath(new)) for old, new in pairs]
        pairs = [(old, new) for old, new in pairs if old != new]
        heats = {old: self.heats.pop(mark(old), None) for old, _new in pairs}
        names = {old: self.names.pop(old, None) for old, _new in pairs}
        now, today, keep = time.time(), date.today(), self.light.on("fStamp")
        for old, new in pairs:
            if heats[old]:
                self.heats[mark(new)] = heats[old]
            if keep:
                before = names[old]                          # ha ma már át volt nevezve, a tegnapi neve az első előtti
                name = before[0] if before and date.fromtimestamp(before[1]) == today else os.path.basename(old)
                if name != os.path.basename(new):
                    self.names[new] = [name, now]
        if pairs and (keep or any(heats.values()) or any(names.values())):
            self._forget_old()
            self.save()

    def _forget_old(self):
        first = date.today() - timedelta(days=1)
        kept = [(path, entry) for path, entry in self.names.items() if date.fromtimestamp(entry[1]) >= first]
        self.names = dict(sorted(kept, key=lambda item: item[1][1])[-MOST:])

    def yesterday(self, path) -> str:
        """Az elem tegnapi neve, ha tegnap vagy ma kapott újat; különben üres."""
        entry = self.names.get(os.path.normpath(path)) if self.light.on("fStamp") else None
        return entry[0] if entry and date.fromtimestamp(entry[1]) >= date.today() - timedelta(days=1) else ""


def paint_heat(q, w, h, k):
    """Parázs az üveg belsejében."""
    ember = QRadialGradient(QPointF(w * .5, h * .62), w * (.34 + .3 * k))
    for at, color, alpha in ((0, (255, 236, 170), 225), (.35, (255, 158, 66), 190), (.7, (255, 92, 40), 92), (1, (255, 70, 30), 0)):
        ember.setColorAt(at, QColor(*color, round(alpha * min(1.0, .25 + k))))
    q.fillRect(QRectF(0, 0, w, h), ember)


def paint_cold(q, w, h):
    frost = QLinearGradient(0, 0, w, h)
    for at, alpha in ((0, 150), (.5, 96), (1, 138)):
        frost.setColorAt(at, QColor(206, 218, 226, alpha))
    q.fillRect(QRectF(0, 0, w, h), frost)


class SyncPulse(QObject):
    """Mi vár, mi érkezik és mi lett kész: a Kapocs saját fájlműveletei és letöltései; a két panel közös."""
    def __init__(self, page, light):
        super().__init__(page)
        self.page, self.light = page, light
        self.states, self.ready, self.item = {}, {}, ""      # útvonal → állapot; útvonal → a „kész” vége; a készülő elem
        self.timer = QTimer(self, interval=66)
        self.timer.timeout.connect(self.step)
        ops = page.ops
        for signal in (ops.sig_queue, ops.sig_idle, ops.sig_done):
            signal.connect(self.refresh)
        ops.sig_stats.connect(self._copied)
        ops.sig_arrived.connect(self._landed)
        self.downloads = getattr(page.ctrl, "downloads", None)
        if self.downloads is not None:
            self.downloads.item_changed.connect(self._downloaded)
            self.downloads.removed.connect(self.refresh)

    def _landed(self, paths):
        if not alone(self.page.ctrl):                        # a porhatás maga mutatja, hogy megérkezett
            self.arrived(paths)

    def _copied(self, st):
        self.item = st.get("item") or ""
        self.refresh()

    def _downloaded(self, item):
        path = getattr(item, "path", "") or ""
        if item.state == "done" and path and self._part(item) in self.states:
            self.arrived([path])
        else:
            self.refresh()

    @staticmethod
    def _part(item) -> str:
        path = getattr(item, "part", "") or getattr(item, "path", "") or ""
        return os.path.normpath(path) if path else ""

    def arrived(self, paths):
        if self.light.on("fSync"):
            end = time.monotonic() + DONE
            self.ready.update((os.path.normpath(path), end) for path in paths[:200])
        self.refresh()

    def refresh(self, *_):
        """Az állapotok újraszámolása; ami változott, az újrarajzolódik."""
        old, new, now = self.states, {}, time.monotonic()
        if self.light.on("fSync"):
            ops = self.page.ops
            for item in getattr(self.downloads, "items", ()) if self.downloads is not None else ():
                path = self._part(item)
                if path and item.state in ("queued", "waiting", "paused", "running"):
                    new[path] = "move" if item.state == "running" else "wait"
            new.update((os.path.normpath(path), "wait") for path in ops.waiting_paths()[:500])
            if ops.busy:
                running = list(ops.sources[:500]) + ([self.item] if self.item else [])
                new.update((os.path.normpath(path), "move") for path in running)
            else:
                self.item = ""
            self.ready = {path: end for path, end in self.ready.items() if end > now}
            new.update((path, "done") for path in self.ready if new.get(path) != "move" or not ops.busy)
        else:
            self.ready.clear()
        self.states = new
        self._repaint({path for path in old.keys() | new.keys() if old.get(path) != new.get(path)})
        if new and not self.timer.isActive():
            self.timer.start()

    def step(self):
        if any(end <= time.monotonic() for end in self.ready.values()) or not self.light.on("fSync"):
            self.refresh()
        if not self.states:
            self.timer.stop()
        elif not felulet.quiet_motion():
            self._repaint(self.states)

    def _repaint(self, paths):
        for page in self.page.panes():
            view = page.icons
            if not view.isVisible():
                continue
            shown = os.path.normpath(page.current())
            for path in paths:
                index = page.model.index(path) if os.path.dirname(path) == shown else None
                if index is not None and index.isValid():
                    view.viewport().update(view.visualRect(index).adjusted(-4, -4, 4, 4))

    def paint(self, p, path, rect, radius):
        """A felirat körül lüktető gyűrű, a sarkában kis jel: pontok (vár), forgó ív (érkezik) vagy pipa (kész)."""
        state = self.states.get(path)
        if state is None:
            return
        color, t, still = COLORS[state], time.monotonic(), felulet.quiet_motion()

        def ink(alpha):
            return QColor(*color, max(0, min(255, round(alpha))))
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(Qt.BrushStyle.NoBrush)
        beat = 1.0 if still else .6 + .4 * math.sin(t * 1.9)
        p.setPen(QPen(ink(235 * beat if state == "wait" else 235), 1.7))
        p.drawRoundedRect(rect, radius, radius)
        if state == "move" and not still:                    # két táguló hullám
            for late in (0, .5):
                k = (t / 1.9 + late) % 1.0
                grow = 6 * k
                p.setPen(QPen(ink(200 * (1 - k)), 1.5))
                p.drawRoundedRect(rect.adjusted(-grow, -grow, grow, grow), radius + grow, radius + grow)
        badge = QPointF(rect.right() - 7, rect.top() + 1)
        p.setPen(QPen(ink(255), 1.2))
        p.setBrush(QColor(8, 34, 48, 240))
        p.drawEllipse(badge, 7.5, 7.5)
        if state == "wait":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ink(255))
            for n in (-1, 0, 1):
                p.drawEllipse(badge + QPointF(3.4 * n, 0), 1.15, 1.15)
        elif state == "move":
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(ink(255), 1.8, cap=Qt.PenCapStyle.RoundCap))
            p.drawArc(QRectF(badge - QPointF(3.6, 3.6), badge + QPointF(3.6, 3.6)), 0 if still else round(-t * 330 % 360 * 16), 250 * 16)
        else:
            p.setPen(QPen(ink(255), 1.8, cap=Qt.PenCapStyle.RoundCap))
            p.drawLine(badge + QPointF(-3.2, .2), badge + QPointF(-.9, 2.6))
            p.drawLine(badge + QPointF(-.9, 2.6), badge + QPointF(3.4, -2.4))
        p.restore()
