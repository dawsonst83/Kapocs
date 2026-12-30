"""Végleges törléskor a fájl ikonja a bal szélétől kezdve homokká porlad, és a szél jobbra elfújja, színes fátylak közt.
Ugyanígy tűnnek el az élő beszélgetés üzenetei (elo_beszelgetes.py).

A képek a törlés előtt készülnek (Kep), az effekt egy átlátszó fedőrétegen fut, amelyen a kattintás átmegy. Az ikon
közben egy helyben marad, és az ikonnézetben a többi fájl is, amíg el nem tűnt. Minden helyzet az eltelt időből
számolódik, így kihagyott képkocka után is ott folytatódik, ahol tartania kell."""
import array
import math
import os
import random
import subprocess
import tempfile
import threading
import time

from PyQt6.QtCore import QElapsedTimer, QEvent, QPoint, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import QTreeView, QWidget

from . import felulet, intro
from .common import human_size
from .nyelv import tr
from .uveglap import blank, seen_through, text_ink, tinted

LONG, SHORT = 7.0, 4.6                         # egy ikon, illetve több ikon elfújása (mp)
STAGGER = .14                                  # ennyivel később kezdi a következő
MAX_TILES = 8                                  # ennél több képet nem fúj el (a többi egyszerűen eltűnik)
WHOLE = 3.0                                    # egy ikon ideje belül ennyi egység
START, GONE = .07, .6                          # a porladás kezdete és vége (0..1)
FLIGHT = .36                                   # egy homokszem ennyi ideig száll
SAND = QColor("#ecd0a2")
REACH = 3.4                                    # a fátyol az ikon szélességének ennyiszereséig nyúlik
SILK = ("#f0a9bf", "#eba46a", "#8fd987", "#c9b3f2", "#f6d2a4")


def smooth(n) -> float:
    n = max(0.0, min(1.0, n))
    return n * n * (3 - 2 * n)


def main_color(pix) -> QColor:
    """Az ikon átlagos színe, az átlátszó részei nélkül."""
    image = pix.toImage().scaled(12, 12, Qt.AspectRatioMode.IgnoreAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
    total, sums = 0, [0, 0, 0]
    for x in range(12):
        for y in range(12):
            c = image.pixelColor(x, y)
            total += c.alpha()
            for i, v in enumerate((c.red(), c.green(), c.blue())):
                sums[i] += v * c.alpha()
    return QColor(*(round(v / total) for v in sums)) if total else QColor("#a9c8d4")


class _Veil:
    """Egy fátyol: sok vékony, egymás melletti szál. Ahol összefutnak, ott látszik a redő."""

    def __init__(self, rnd, color, top, low, light):
        u = rnd.uniform
        self.color, self.top, self.low = QColor(color), top, low
        self.threads = 14 if light else 36
        self.steps = 14 if light else 24
        self.waves = [(u(.12, .24), u(.6, 1.0), u(2.0, 3.4), u(0, 6.3), u(.6, 1.7)),
                      (u(.06, .13), u(1.4, 2.2), u(3.5, 5.5), u(0, 6.3), u(-2.6, 2.6)),
                      (u(.015, .035), u(3.2, 4.6), u(6, 9), u(0, 6.3), u(-4, 4))]
        self.rise, self.length, self.late = u(-.32, .26), u(.72, 1.0), u(0, .1)

    def y(self, s, f, u):
        """A szál helye az ikon magasságában mérve; s: hol tart hosszában, f: hányadik szál (0..1)."""
        grow = s ** .75 * (.45 + .9 * u)
        y = self.top + (self.low - self.top) * f * (1 - .25 * s) + self.rise * s * s * (.5 + u)
        for size, turns, speed, phase, twist in self.waves:
            y += size * 1.5 * grow * math.sin(6.283 * turns * s - speed * 2.2 * u + phase + twist * f * (.4 + s))
        return y


class Fuvas:
    """Egy ikon elfújása. A t 0-tól WHOLE-ig megy."""

    def __init__(self, kep, origin, rnd, delay, light):
        self.kep, self.delay, self.t = kep, delay, 0.0
        self.pix = kep.pix
        self.x, self.y = kep.rect.x() - origin.x(), kep.rect.y() - origin.y()
        self.w, self.h = kep.rect.width(), kep.rect.height()
        self.unit = max(.5, min(2.2, self.h / 110))
        self.reach = min(REACH * self.w, max(260 * self.unit, 1.2 * self.w))
        u, own = rnd.uniform, main_color(self.pix)
        colors = [own.lighter(125)] + rnd.sample(SILK, 3 if light else 5)
        self.veils = []
        for i, color in enumerate(colors):
            middle = .14 + .72 * (i + .5) / len(colors)
            self.veils.append(_Veil(rnd, color, middle - u(.12, .34), middle + u(.12, .34), light))
        rnd.shuffle(self.veils)
        self.streaks = [(u(-.1, 1.0), u(-.55, .55), u(.6, 1.2), u(0, 6.3), i * .09 + u(0, .05), u(.8, 1.5))
                        for i in range(3 if light else 6)]
        self.dust = [(u(-.7, 1.0), u(-.25, 1.25), u(.9, 2.6), u(.5, 1.5), u(0, 6.3), u(0, .45), rnd.random() < .3)
                     for _ in range(26 if light else 80)]
        self._make_sand(rnd, 500 if light else 6000)

    def _make_sand(self, rnd, most):
        """Az ikon apró kockákra osztva: mindegyik a maga idejében eltűnik, és homokszemként száll tovább."""
        image = self.pix.toImage()
        width, height = image.width(), image.height()
        dpr = self.pix.devicePixelRatio() or 1.0
        side = max(1, round(1.4 * dpr), round(math.sqrt(width * height / (6000 if most < 1000 else 14000))))
        self.cells, seeds = [], []
        for x in range(0, width, side):
            for y in range(0, height, side):
                color = image.pixelColor(min(width - 1, x + side // 2), min(height - 1, y + side // 2))
                if color.alpha() < 12:
                    continue
                k, v = x / width, y / height
                ragged = .05 * math.sin(v * 11 + 1) + .03 * math.sin(v * 27) + rnd.gauss(0, .045)
                when = START + (GONE - START) * max(0.0, min(1.0, k + ragged))
                self.cells.append((when, QRect(x, y, side, side)))
                if color.alpha() > 60:
                    seeds.append((when, k, v, color))
        self.cells.sort(key=lambda cell: cell[0])
        self.grains = {}                                    # {szín: [szemek]}; színenként egyszerre rajzolódnak
        for when, k, v, color in rnd.sample(seeds, min(most, len(seeds))):
            veil = min(self.veils, key=lambda one: abs((one.top + one.low) / 2 - v) + rnd.uniform(0, .25))
            f = max(-.1, min(1.1, (v - veil.top) / (veil.low - veil.top)))
            mix = rnd.uniform(.35, .85)
            key = tuple(round((a * (1 - mix) + b * mix) / 24) * 24 for a, b in
                        zip((color.red(), color.green(), color.blue()), (SAND.red(), SAND.green(), SAND.blue())))
            self.grains.setdefault(key, []).append(
                (when, k * self.w, v, veil, f, rnd.uniform(.45, 1.15), rnd.uniform(-.09, .09), rnd.random() < .3))
        self.left, self.erased, self.last = None, 0, 0.0

    def front(self, u) -> float:
        """Hol tart a porladás (0: az ikon bal széle, 1: a jobb)."""
        return (u - START) / (GONE - START)

    def _paint_body(self, p, u):
        """Az ikon megmaradt része. Csak az újonnan elporladt kockákat kell kitörölni belőle."""
        if self.left is None or u < self.last:
            self.left, self.erased = QPixmap(self.pix), 0
        self.last = u
        end = self.erased
        while end < len(self.cells) and self.cells[end][0] <= u:
            end += 1
        if end > self.erased:
            q = QPainter(self.left)
            q.scale(1 / self.left.devicePixelRatio(), 1 / self.left.devicePixelRatio())
            q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            q.setPen(Qt.PenStyle.NoPen)
            q.setBrush(Qt.GlobalColor.black)
            q.drawRects([cell for _when, cell in self.cells[self.erased:end]])
            q.end()
            self.erased = end
        if end == len(self.cells):
            return
        p.drawPixmap(QPointF(self.x, self.y), self.left)     # az ikon végig egy helyben marad

    def _paint_sand(self, p, u):
        """A homokszemek a fátylak hullámain szállnak jobbra."""
        size = max(1.0, 1.15 * self.unit ** .5)
        for color, grains in self.grains.items():
            layers = {}
            for when, x, v, veil, f, speed, stray, big in grains:
                t = (u - when) / FLIGHT
                if not 0 < t < 1:
                    continue
                far = speed * (.25 * t + .75 * t ** 1.7)
                calm = smooth(t / .55)                       # eleinte a helyéről indul, aztán sodródik a fátyollal
                y = v * (1 - calm) + (veil.y(min(1.0, far), f, u) + stray * t * 2) * calm
                level = 3 if t < .5 else 2 if t < .7 else 1 if t < .87 else 0
                layers.setdefault((level, big), []).append(QPointF(self.x + x + self.reach * far, self.y + self.h * y))
            for (level, big), points in layers.items():
                p.setPen(QPen(QColor(*(min(255, c) for c in color), (50, 115, 185, 240)[level]),
                              size * (1.55 if big else 1), cap=Qt.PenCapStyle.RoundCap))
                p.drawPoints(points)

    def _paint_veils(self, p, u):
        """A fátylak kisebb képre kerülnek, és nagyítva simulnak össze: ettől selymesek, nem csíkosak."""
        area = QRectF(self.x - .2 * self.w, self.y - .95 * self.h, self.reach * 1.4 + 1.6 * self.w, 2.9 * self.h)
        zoom = min(1.0, .5 / max(.6, self.unit ** .5))
        soft = QImage(max(1, round(area.width() * zoom)), max(1, round(area.height() * zoom)),
                      QImage.Format.Format_ARGB32_Premultiplied)
        soft.fill(Qt.GlobalColor.transparent)
        q = QPainter(soft)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.scale(soft.width() / area.width(), soft.height() / area.height())
        q.translate(-area.topLeft())
        rims = [rim for veil in self.veils for rim in self._paint_veil(q, veil, u, 1 / zoom)]
        q.end()
        p.drawImage(area, soft)
        for pen, line in rims:
            p.setPen(pen)
            p.drawPolyline(line)

    def _paint_veil(self, p, veil, u, pixel) -> list:
        """A fátyol szálai; vissza: [(toll, vonal)] a két széle és egy redője, élesen."""
        age = (u - START - veil.late) / (1 - START)
        power = smooth(age / .25) * (1 - smooth((u - .62) / .32)) if age > 0 else 0
        if power <= 0:
            return []
        front = max(.62, min(1.0, self.front(u) - .1 + veil.late))
        tail = self.x + self.w * front + self.reach * (.2 + veil.late * 2) * smooth((u - GONE + .06) / .46)
        head = (self.x + self.w * .6 + self.reach * veil.length * (1 - (1 - min(1, age * 1.7)) ** 2)
                + self.reach * .3 * smooth((u - .45) / .5))
        if head - tail < 4:
            return []

        def brush(color, alpha):
            line = QLinearGradient(tail, 0, head, 0)
            for at, k in ((0, 0), (.15, .1), (.42, .8), (.6, 1), (.82, .45), (1, 0)):
                line.setColorAt(at, QColor(color.red(), color.green(), color.blue(), round(255 * alpha * k)))
            return line
        thick = max(1.3 * pixel, 3.2 * self.h * (veil.low - veil.top) / veil.threads)
        c = veil.color
        body = [QPen(brush(tone, .075 * power), thick, cap=Qt.PenCapStyle.FlatCap)
                for tone in (c.darker(165), c.darker(120), c, c.lighter(125), c, c.darker(120))]
        rims = []
        for n in range(veil.threads):
            f = n / (veil.threads - 1)
            line = QPolygonF([QPointF(tail + (head - tail) * i / veil.steps,
                                      self.y + self.h * veil.y(i / veil.steps, f, u))
                              for i in range(veil.steps + 1)])
            p.setPen(body[int(n * 18 / veil.threads) % 6])                 # világos és sötét redők váltják egymást
            p.drawPolyline(line)
            if n in (0, veil.threads - 1, veil.threads // 2):
                bright = .2 if n == veil.threads // 2 else .42
                rims.append((QPen(brush(c.lighter(118), bright * power), 1.1 * min(1.4, self.unit)), line))
        return rims

    def _paint_streaks(self, p, u):
        """Fehér széllökések: balról jönnek, és áthúznak az ikon fölött."""
        left, wide = self.x - .75 * self.w, self.reach + 1.6 * self.w
        for level, slope, turns, phase, late, thick in self.streaks:
            t = (u - late) / .55
            if not 0 < t < 1:
                continue
            head, tail = min(1.0, t * 1.5), max(0.0, t * 1.5 - .5)
            points = []
            for i in range(25):
                s = tail + (head - tail) * i / 24
                y = level + slope * s + .22 * math.sin(6.283 * turns * s + phase + u * 3) * (.4 + s)
                points.append(QPointF(left + wide * s, self.y + self.h * y))
            line = QLinearGradient(points[0], points[-1])
            glow = math.sin(math.pi * t)
            for width, alpha in ((9, 16), (5, 26), (2.2, 60), (.9, 120)):
                for at, k in ((0, 0), (.45, .7), (.8, 1), (1, 0)):
                    line.setColorAt(at, QColor(238, 250, 252, round(alpha * k * glow)))
                p.setPen(QPen(line, width * thick * self.unit, cap=Qt.PenCapStyle.FlatCap,
                              join=Qt.PenJoinStyle.RoundJoin))
                p.drawPolyline(QPolygonF(points))

    def _paint_bits(self, p, u):
        p.setPen(Qt.PenStyle.NoPen)
        for x, y, size, speed, phase, late, dark in self.dust:
            t = (u - late) / .6
            if not 0 < t < 1:
                continue
            at = QPointF(self.x + self.w * x + self.reach * speed * t,
                         self.y + self.h * (y + .07 * math.sin(phase + t * 6)))
            tone = QColor(24, 34, 42) if dark else QColor(246, 252, 255)
            tone.setAlphaF(math.sin(math.pi * t) * (.5 if dark else .85))
            p.setBrush(tone)
            r = size * self.unit * .5
            p.drawEllipse(at, r * 1.35, r * .8)

    def paint(self, p):
        if not 0 <= self.t < WHOLE:
            return
        u = self.t / WHOLE
        self._paint_body(p, u)
        self._paint_veils(p, u)
        self._paint_sand(p, u)
        self._paint_streaks(p, u)
        self._paint_bits(p, u)
        paint_note(p, self.kep, QRectF(self.x, self.y, self.w, self.h), (u - .64) / .35)


def paint_note(p, kep, rect, f):
    """A felszabadult hely üvegtáblán, a kép fölött lassan emelkedve; f: hol tart (0..1 között látszik)."""
    if not kep.text or not 0 < f < 1:
        return
    p.setOpacity(min(1.0, f * 6, (1 - f) * 4))
    font = QFont(p.font())
    font.setPixelSize(26)
    font.setBold(True)
    p.setFont(font)
    middle = QRectF(rect.x(), rect.center().y() - 30 - f * 22, rect.width(), 34)
    wide = max(130, p.fontMetrics().horizontalAdvance(kep.text) + 36)
    p.save()                                                        # üvegtábla: világos témán is olvasható
    p.translate(middle.center().x() - wide / 2, middle.y() - 5)
    p.setPen(QPen(QColor(255, 255, 255, 190), 1.4))
    plate = QLinearGradient(0, 0, 0, 68)
    plate.setColorAt(0, tinted(QColor(122, 142, 152, seen_through(245, 170))))
    plate.setColorAt(1, tinted(QColor(84, 104, 116, seen_through(245, 170))))
    p.setBrush(plate)
    p.drawRoundedRect(QRectF(0, 0, wide, 68), 12, 12)
    p.restore()
    ink = QColor(text_ink())
    for text, size, down in ((kep.text, 26, 0), (tr("felszabadult"), 13, 30)):
        font.setPixelSize(size)
        p.setFont(font)
        r = QRectF(middle.center().x() - wide / 2, middle.y() + down, wide, 34)
        if ink.lightness() > 120:
            p.setPen(QColor(20, 35, 45, 150))
            p.drawText(r.translated(1, 1), Qt.AlignmentFlag.AlignCenter, text)
        p.setPen(ink)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
    p.setOpacity(1.0)


class Kep:
    """Egy törlendő kép: a pillanatképe, a helye a főablakban és a felirata (pl. „+4,2 GB”)."""
    def __init__(self, widget, text=""):
        self.pix = widget.grab()
        self.rect = QRect(widget.mapTo(widget.window(), QPoint(0, 0)), widget.size())
        self.text = text

    @classmethod
    def part(cls, widget, seen):
        """Csak a látszó része (görgethető listában a többi kilógna)."""
        kep = cls.__new__(cls)
        kep.pix, kep.text = widget.grab(seen), ""
        kep.rect = QRect(widget.mapTo(widget.window(), seen.topLeft()), seen.size())
        return kep

    @classmethod
    def from_icon(cls, icon, rect, dpr):
        kep = cls.__new__(cls)
        kep.pix = blank(rect.width(), rect.height(), dpr)
        p = QPainter(kep.pix)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        icon.paint(p, QRect(QPoint(), rect.size()), Qt.AlignmentFlag.AlignCenter)
        p.end()
        kep.rect, kep.text = rect, ""
        return kep

    @classmethod
    def sample(cls, window, center):
        from .fajlikonok import document_icon
        size = max(80, min(320, int(window.width()*.5), int(window.height()*.55)))
        rect = QRect(0, 0, size, size)
        rect.moveCenter(center)
        kep = cls.from_icon(document_icon("mp4"), rect, window.devicePixelRatioF())
        kep.text = "+4,2 GB"
        return kep


def measure(path, until):
    """Ennyi helyet foglal a fájl vagy mappa; None, ha az until időpontig nem derül ki (nagy mappa)."""
    try:
        if os.path.islink(path) or not os.path.isdir(path):
            return os.lstat(path).st_size
        total = 0
        for folder, _dirs, files in os.walk(path):
            for name in files:
                total += os.lstat(os.path.join(folder, name)).st_size
            if time.monotonic() > until:
                return None
        return total
    except OSError:
        return None


class TorlesKepe:
    """Törlés egy fájllistából: a törlés előtt kell elkészíteni, utána a play fújja el azt, ami tényleg eltűnt."""

    def __init__(self, view, paths, sizes=True):
        """sizes=False: áthelyezésnél, másolásnál csak a helyük és a képük kell (porszallas.py)."""
        self.view, self.paths, self.sand, self.ctrl = view, list(paths), not sizes, None
        until = time.monotonic() + 0.4                      # sok mappánál a mérés ne tartsa fel a törlést
        self.sizes = {p: measure(p, until) for p in self.paths} if sizes else {}
        self.rects, self.icons, self.places = {}, {}, None

    def picture(self):
        """A látszó elemek helye és a lista képe."""
        view = self.view
        if not view.isVisible():
            return self
        area_, rows, model = view.viewport().rect(), isinstance(view, QTreeView), view.model()
        if hasattr(view, "hold"):
            self.places = view.places()
        for p in self.paths[:3000]:
            index = view.model().index(p)
            if not index.isValid() or index.parent() != view.rootIndex():
                continue
            r = view.visualRect(index)
            if r.isEmpty():
                continue
            if rows:
                r.setLeft(0)
                r.setWidth(min(area_.width(), view.header().length()))
            seen = r & area_
            if seen.height() * 2 >= r.height() and seen.width() * 2 >= r.width():
                from .fajlikonok import folder_icon, document_icon
                from .nevsav import layout
                from PyQt6.QtCore import QSize
                icon = index.data(Qt.ItemDataRole.DecorationRole)
                own = view.sand_icon(index) if self.sand and hasattr(view, "sand_icon") else None
                if own is not None:                          # a sor saját bélyegképe, a saját helyén
                    self.rects[p], self.icons[p] = view.sand_box(r), own
                    continue
                folder = model.isDir(index) if hasattr(model, "isDir") else os.path.isdir(p)
                media = hasattr(icon, "availableSizes") and QSize(256, 160) in icon.availableSizes()
                if not media and not (folder and hasattr(icon, "availableSizes") and icon.availableSizes()):
                    icon = folder_icon() if folder else document_icon(os.path.splitext(p)[1][1:])
                if rows:
                    size = max(36, min(70, 2*r.height()))
                    box = QRect(r.left()+6, r.center().y()-size//2, size, size)
                else:
                    box, _, _ = layout(r, view.fontMetrics(), icon, max(32, view.iconSize().width()))
                if not box.isEmpty():
                    self.rects[p], self.icons[p] = box, icon
        return self

    def gone(self) -> list:
        return [p for p in self.paths if not os.path.lexists(p)]

    def freed(self):
        """Az eltűntek mérete; None, ha valamelyiket nem sikerült időben megmérni."""
        sizes = [self.sizes[p] for p in self.gone()]
        return None if not sizes or None in sizes else sum(sizes)

    def play(self, sound=True):
        paths = sorted((p for p in self.gone() if p in self.rects),
                       key=lambda p: (self.rects[p].y(), self.rects[p].x()))
        if not paths or not self.view.isVisible():
            return None
        window = self.view.window()
        corner = self.view.viewport().mapTo(window, QPoint(0, 0))
        kepek = [Kep.from_icon(self.icons[p], self.rects[p].translated(corner), window.devicePixelRatioF())
                 for p in paths[:MAX_TILES]]
        from . import porszallas
        mover = getattr(porszallas.whirl_of(porszallas.dust_style(self.ctrl)), "SZALLO", None)
        for p, kep in zip(paths, kepek) if mover is not None else ():            # ahogy az effekt a lista ikonját rajzolja
            kep.pix = mover.picture(self.view, self.icons[p], kep.rect, window.devicePixelRatioF())
        size, main = self.freed(), kepek[len(kepek) // 2]
        if size:                                             # az összeg egyszer, középen
            main.text = "+" + human_size(size)
        effect = play_break(self.ctrl, window, kepek, sound, QRect(corner, self.view.viewport().size()))
        if effect is not None:
            effect.follow(self.view)
            if self.places:
                self.view.hold(self.places)
                effect.settled.connect(self.view.release)
                effect.finished.connect(self.view.release)
        return effect


def freed_text(size, trash=False) -> str:
    """Az állapotsorba: mennyi hely szabadult fel."""
    if not size:
        return ""
    return f" · {human_size(size)}" + (tr(", a hely a Kuka ürítésekor szabadul fel") if trash else tr(" felszabadult"))


def play_break(ctrl, window, kepek, sound=True, area=None, look=None):
    """A törlés effektje: a szél elfújja, vagy ha a homok útja a Forgószél, az Örvény, a Villám, a Parázs vagy a Fénycsövek, akkor az
    bontja le. area: a lista helye a főablakban; look: (út, árnyalatok) a beállított helyett, a kipróbáláshoz."""
    from . import porszallas
    style, shades = look or (porszallas.dust_style(ctrl), porszallas.chosen(ctrl))
    whirl = porszallas.whirl_of(style)
    if whirl is not None:
        return whirl.TORLES.play(window, kepek, sound, shades=shades, area=area)
    return Szelfujas.play(window, kepek, sound)


def list_break(ctrl, view, paths):
    """A törlés előtt hívandó. Kikapcsolt effektnél csak a méreteket méri meg."""
    shot = TorlesKepe(view, paths)
    shot.ctrl = ctrl
    return shot.picture() if hasattr(ctrl, "opt") and ctrl.opt("glass_break", True) else shot


class Szelfujas(QWidget):
    """Fedőréteg a főablak érintett része fölött. finished: lefutott vagy leállították (egyszer szól)."""
    finished = pyqtSignal()
    settled = pyqtSignal()                                  # a képekből már nem látszik semmi

    @staticmethod
    def margins(kepek):
        """Ennyivel lóghat ki a rajz a képeken túl: balra, föl, jobbra, le."""
        w, h = max(k.rect.width() for k in kepek), max(k.rect.height() for k in kepek)
        return round(.8 * w) + 12, max(90, h), round(max(300, REACH * w) * 1.15), max(90, h)

    def __init__(self, window, kepek, seed=None):
        super().__init__(window)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        kepek = kepek[:MAX_TILES]
        zone = QRect()
        for k in kepek:
            zone = zone.united(k.rect)
            if k.text:                                      # alacsony soron a felirat föléje lóg
                middle = k.rect.center()
                zone = zone.united(QRect(middle.x() - 110, middle.y() - 60, 220, 100))
        left, up, right, down = self.margins(kepek)
        self.setGeometry(zone.adjusted(-left, -up, right, down).intersected(window.rect()))
        rnd = random.Random(seed)
        self._make(kepek, rnd)
        self._over, self._view, self.free = False, None, False
        self._clock = QElapsedTimer()
        self._timer = QTimer(self, interval=16)
        self._timer.timeout.connect(self._tick)

    def _make(self, kepek, rnd):
        """A képekből elkészíti a rajzolnivalót és a hosszát."""
        one = len(kepek) == 1
        length = LONG if one else SHORT
        self.speed = WHOLE / length
        self.glasses = [Fuvas(k, self.pos(), rnd, i * STAGGER, not one) for i, k in enumerate(kepek)]
        self.length = length + (len(kepek) - 1) * STAGGER

    def _advance(self, now) -> bool:
        """Az effekt ideje most; igaz, ha a képekből már nem látszik semmi."""
        for g in self.glasses:
            g.t = max(0, now - g.delay) * self.speed
        return all(g.t > (GONE + .06) * WHOLE for g in self.glasses)

    @classmethod
    def play(cls, window, kepek, sound=True, **look):
        """None, ha nincs mit elfújni."""
        kepek = [k for k in kepek if not k.pix.isNull() and k.rect.intersects(window.rect())]
        if not kepek:
            return None
        w = cls(window, kepek, **look)
        w.show()
        w.raise_()
        w._clock.start()
        w._timer.start()
        if sound:
            play_sound(LONG if len(kepek) == 1 else SHORT)
        return w

    def _tick(self):
        now = self._clock.elapsed() * felulet.speed() / 1000
        if self._advance(now) and not self.free:
            self.free = True
            self.settled.emit()
        if now >= self.length:
            self.stop()
        else:
            self.update()

    def follow(self, view):
        """Ha a lista eltűnik (másik oldal, másik nézet), az effekt is abbamarad."""
        self._view = view
        view.installEventFilter(self)

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Type.Hide and obj is self._view:
            self.stop()
        return False

    def stop(self):
        if self._over:
            return
        self._over = True
        self._timer.stop()
        self.hide()
        self.finished.emit()
        self.deleteLater()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        for g in self.glasses:
            p.save()
            g.paint(p)
            p.restore()
        p.end()


# ---------------------------------------------------------------- hang
def wind_samples(length=LONG, sr=intro.SR, rnd=None, rest=4000):
    """Feltámadó, majd elcsendesedő széllökés. → float tömb (2 percnyi listaként több száz MB lenne)"""
    rnd = rnd or random.Random()
    count, skip = int(sr * (length + .1)), intro.SR / sr         # kisebb mintavételnél ugyanolyan mély hang kell
    out, low, band, wobble = array.array("f", bytes(4 * count)), 0.0, 0.0, rnd.uniform(0, 6.3)
    for i in range(count):
        if not i % rest:
            time.sleep(.001)                                            # közben a rajzolás se akadjon
        u = i / count
        gust = math.sin(math.pi * min(1.0, u * 1.08)) ** 1.6 * (.75 + .25 * math.sin(u * 15 + wobble))
        cut = .015 + .13 * gust                                         # erősebb szélnél magasabb a süvítés
        slow = cut * .22
        if skip != 1:
            cut, slow = 1 - (1 - cut) ** skip, 1 - (1 - slow) ** skip
        low += (rnd.uniform(-1, 1) - low) * cut
        band += (low - band) * slow
        out[i] = (low - band) * gust
    peak = max(1e-9, max(map(abs, out)))
    for i in range(count):
        if not i % rest:
            time.sleep(.0005)
        out[i] *= .32 / peak
    return out


def play_sound(length=LONG):
    """Háttérszálon kiszámolja és lejátssza a szél hangját."""
    cmd = intro.player()
    if not cmd:
        return

    def work():
        path = ""
        try:
            fd, path = tempfile.mkstemp(prefix="kapocs-szel-", suffix=".wav")
            os.close(fd)
            intro.write_wav(path, wind_samples(length))
            subprocess.run(cmd + [path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=length + 5)
        except Exception:                                # noqa: BLE001 – hang nélkül is megy tovább
            pass
        finally:
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass
    threading.Thread(target=work, daemon=True).start()
