"""Üvegtörés törléskor: a törölt fájl képét vagy sorát füstös üveglap borítja be, megreped, szilánkokra törik, a
darabok forogva lehullanak és porrá válnak, közben megjelenik a felszabadult hely. Az üveg ugyanaz, mint a másolás
ablakában (uveglap).

A képek a törlés előtt készülnek (Kep), az effekt egy átlátszó fedőrétegen fut, amelyen a kattintás átmegy. Egy
képnél DURATION mp-ig tart, többnél gyorsabban, egymás után törnek. A hangja itt készül, WAV-ba számolva, és a
megnyitási effekt lejátszója szólaltatja meg; több képnél is csak egyszer szól.
"""
import math
import os
import random
import subprocess
import tempfile
import threading
import time

from PyQt6.QtCore import QElapsedTimer, QEvent, QLineF, QPoint, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import QTreeView, QWidget

from . import intro
from .common import human_size
from .uveglap import blank, flipped, paint_glass, pane_pixmap, seen_through, text_ink, tinted

DURATION = 3.0                  # egy kép törése ennyi ideig tart
FAST = 1.6                      # több képnél ennyi
STAGGER = 0.14                  # ennyivel később kezdi a következő
MAX_TILES = 8                   # ennél több képet nem tör (a többi egyszerűen eltűnik)
HIT, BREAK = 0.15, 0.55         # koppanás, szétesés (a 3 mp-es időben)
FALL = 120                      # a kép alja alatt ennyivel van a „padló”
SIDE, ABOVE = 70, 24            # ennyivel lóghatnak ki oldalt és fölül a szilánkok
GRAVITY = 640
COVER = 150                     # ennyire fedi az üveg a törölt elem képét (255: teljesen)


def clip_polygon(points, w, h):
    """A sokszög 0..w × 0..h téglalapba eső része; üres lista, ha nincs."""
    for axis, limit, sign in ((0, 0, 1), (0, w, -1), (1, 0, 1), (1, h, -1)):
        out = []
        for i, a in enumerate(points):
            b = points[(i + 1) % len(points)]
            in_a, in_b = (a[axis] - limit) * sign >= 0, (b[axis] - limit) * sign >= 0
            if in_a:
                out.append(a)
            if in_a != in_b:
                t = (limit - a[axis]) / (b[axis] - a[axis])
                out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
        points = out
        if len(points) < 3:
            return []
    return points


def area(points) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))) / 2


def shatter(w, h, rnd, spokes=15):
    """(az ütés helye, repedések [(tól, ig, távolság)], szilánkok [sokszög]) egy w × h méretű üvegen."""
    hx, hy = w * rnd.uniform(0.4, 0.6), h * rnd.uniform(0.28, 0.42)
    far = math.hypot(w, h)
    rings = [0, 0.06 * far, 0.14 * far, 0.25 * far, 0.39 * far, 0.58 * far, 1.3 * far]
    angles = [(i + rnd.uniform(-0.32, 0.32)) * 2 * math.pi / spokes for i in range(spokes)]
    net = []
    for r, radius in enumerate(rings):
        # a legkülső gyűrű nem lötyög befelé: a sarkok se maradjanak le
        row = []
        for a in angles:
            q = radius * (rnd.uniform(0.84, 1.16) if 0 < r < len(rings) - 1 else 1)
            row.append((hx + math.cos(a) * q, hy + math.sin(a) * q))
        net.append(row)
    cracks, shards = [], []
    for r in range(len(rings) - 1):
        for i in range(spokes):
            j = (i + 1) % spokes
            a, b, c, d = net[r][i], net[r + 1][i], net[r + 1][j], net[r][j]
            cracks.append((a, b, rings[r]))
            if r:
                cracks.append((a, d, rings[r]))
            parts = [[a, b, c]] if not r else [[a, b, c], [a, c, d]] if rnd.random() < 0.55 else [[a, b, c, d]]
            shards += [p for p in (clip_polygon(x, w, h) for x in parts) if p and area(p) > 2]
    return (hx, hy), cracks, shards


def shatter_strip(w, h, rnd, pieces=110):
    """Ugyanaz, mint a shatter, széles, alacsony üvegre (a fájllisták sorai): elcsúsztatott rácsból tör."""
    cell = max(11.0, math.sqrt(w * h / pieces))
    cols, rows = max(1, round(w / cell)), max(1, round(h / cell))
    dx, dy = w / cols, h / rows
    hx, hy = w * rnd.uniform(0.3, 0.6), h / 2

    def point(c, r):                                      # a szélén lévő pontok a szélen maradnak
        x = c * dx + (rnd.uniform(-0.36, 0.36) * dx if 0 < c < cols else 0)
        return x, r * dy + (rnd.uniform(-0.36, 0.36) * dy if 0 < r < rows else 0)
    net = [[point(c, r) for c in range(cols + 1)] for r in range(rows + 1)]
    cracks, shards = [], []
    for r in range(rows):
        for c in range(cols):
            a, b, e, d = net[r][c], net[r][c + 1], net[r + 1][c + 1], net[r + 1][c]
            parts = [[a, b, e], [a, e, d]] if rnd.random() < 0.6 else [[a, b, d], [b, e, d]]
            shards += [p for p in parts if area(p) > 1]
            for p, q in ((a, b), (a, d), parts[0][1:] if parts[0][2] is d else (a, e)):
                cracks.append((p, q, math.hypot((p[0] + q[0]) / 2 - hx, (p[1] + q[1]) / 2 - hy)))
    return (hx, hy), cracks, shards


class _Shard:
    __slots__ = ("pix", "half", "x", "y", "vx", "vy", "a", "w", "f", "fw", "wait", "size", "on")


class _Dust:
    __slots__ = ("x", "y", "vx", "vy", "r", "life", "age", "color")


class Kep:
    """Egy törlendő kép: a pillanatképe, a helye a főablakban és a felirata (pl. „+4,2 GB”)."""
    note = "felszabadult"
    ready = False                                          # már eleve üveglap (a minta)

    def __init__(self, widget, text=""):
        self.pix = widget.grab()
        self.rect = QRect(widget.mapTo(widget.window(), QPoint(0, 0)), widget.size())
        self.text = text

    @classmethod
    def piece(cls, pix, rect, corner):
        """Egy lista pillanatképének (pix) egy része; corner: a lista bal felső sarka a főablakban."""
        kep, dpr = cls.__new__(cls), pix.devicePixelRatio() or 1.0
        kep.pix = pix.copy(QRectF(rect.x() * dpr, rect.y() * dpr, rect.width() * dpr, rect.height() * dpr).toRect())
        kep.rect, kep.text = rect.translated(corner), ""
        return kep

    @classmethod
    def sample(cls, window, center):
        """Mintakép a kipróbáláshoz, a center körül: egy kész üveglap a beállított színekkel."""
        w, h, kep = 300, 190, cls.__new__(cls)
        kep.pix = pane_pixmap(w, h, window.devicePixelRatioF(), "minta.mp4", pad=0)
        kep.rect, kep.text, kep.ready = QRect(center.x() - w // 2, center.y() - h // 2, w, h), "+4,2 GB", True
        return kep

    def glazed(self) -> QPixmap:
        """A kép az üveggel együtt; alatta halványan felismerhető marad, mi volt ott."""
        if self.ready or self.pix.isNull():
            return self.pix
        w, h = self.rect.width(), self.rect.height()
        out = blank(w, h, self.pix.devicePixelRatio() or 1.0)
        p = QPainter(out)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.drawPixmap(0, 0, self.pix)
        paint_glass(p, w, h, self.radius(), COVER)
        p.end()
        return out

    def radius(self) -> float:
        w, h = self.rect.width(), self.rect.height()
        return min(18.0, w * 0.055) if self.ready else min(12.0, h * 0.2)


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


class ListaTores:
    """Törlés egy fájllistából: a törlés előtt kell elkészíteni, utána a play töri össze azt, ami tényleg eltűnt.

    A listában az egymás alatti sorok egy közös üvegtábla, a nagy képek nézetében minden elem külön törik."""

    def __init__(self, view, paths):
        self.view, self.paths = view, list(paths)
        until = time.monotonic() + 0.4                      # sok mappánál a mérés ne tartsa fel a törlést
        self.sizes = {p: measure(p, until) for p in self.paths}
        self.rects, self.pix = {}, None

    def picture(self):
        """A látszó elemek helye és a lista képe."""
        view = self.view
        if not view.isVisible():
            return self
        area_, rows = view.viewport().rect(), isinstance(view, QTreeView)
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
                self.rects[p] = seen
        if self.rects:
            self.pix = self._opaque(view)
        return self

    @staticmethod
    def _opaque(view):
        """A lista képe a mögötte lévő háttérrel együtt: az üvegen ne üssön át a közben felcsúszó sor."""
        port, window = view.viewport(), view.window()
        shot = window.grab(QRect(port.mapTo(window, QPoint(0, 0)), port.size()))
        pix = QPixmap(shot.size())
        pix.setDevicePixelRatio(shot.devicePixelRatio())
        base = view.palette().color(view.palette().ColorRole.Base)
        base.setAlpha(255)
        pix.fill(base)
        p = QPainter(pix)
        p.drawPixmap(0, 0, shot)
        p.end()
        return pix

    def gone(self) -> list:
        return [p for p in self.paths if not os.path.lexists(p)]

    def freed(self):
        """Az eltűntek mérete; None, ha valamelyiket nem sikerült időben megmérni."""
        sizes = [self.sizes[p] for p in self.gone()]
        return None if not sizes or None in sizes else sum(sizes)

    def panes(self) -> list:
        left = sorted((self.rects[p] for p in self.gone() if p in self.rects), key=lambda r: (r.y(), r.x()))
        if not isinstance(self.view, QTreeView):
            return left[:MAX_TILES]
        out = []
        for r in left:
            if out and r.y() <= out[-1].bottom() + 3:
                out[-1] = out[-1] | r
            else:
                out.append(r)
        return out[:MAX_TILES]

    def play(self, sound=True, trash=False):
        panes = self.panes()
        if not panes or self.pix is None or not self.view.isVisible():
            return None
        window = self.view.window()
        corner = self.view.viewport().mapTo(window, QPoint(0, 0))
        kepek = [Kep.piece(self.pix, r, corner) for r in panes]
        size, main = self.freed(), kepek[len(kepek) // 2]
        if size:                                             # az összeg egyszer, középen
            main.text = human_size(size) if trash else "+" + human_size(size)
            main.note = "a Kukában" if trash else "felszabadult"
        effect = Uvegtores.play(window, kepek, sound)
        if effect is not None:
            effect.follow(self.view)
        return effect


def freed_text(size, trash=False) -> str:
    """Az állapotsorba: mennyi hely szabadult fel."""
    if not size:
        return ""
    return f" · {human_size(size)}" + (", a hely a Kuka ürítésekor szabadul fel" if trash else " felszabadult")


def list_break(ctrl, view, paths):
    """A törlés előtt hívandó. Kikapcsolt effektnél csak a méreteket méri meg."""
    shot = ListaTores(view, paths)
    return shot.picture() if hasattr(ctrl, "opt") and ctrl.opt("glass_break", True) else shot


class _Glass:
    def __init__(self, kep, origin, rnd, delay, light):
        self.kep, self.delay, self.t = kep, delay, 0.0
        self.pix = kep.glazed()
        self.x, self.y = kep.rect.x() - origin.x(), kep.rect.y() - origin.y()
        self.w, self.h = kep.rect.width(), kep.rect.height()
        self.floor = self.y + self.h + FALL
        self.hit, self.cracks, polygons = (
            shatter_strip(self.w, self.h, rnd, 70 if light else 130) if self.w > 3 * self.h
            else shatter(self.w, self.h, rnd, 9 if light else 15))
        self.reach = max(d for _a, _b, d in self.cracks)
        self.rnd, self.dust, self.light = rnd, [], light
        self.shards = [self._shard(p) for p in polygons]

    def _shard(self, points):
        """A szilánk képe előre elkészül, hogy esés közben csak forgatni kelljen."""
        s, rnd = _Shard(), self.rnd
        cx, cy = sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points)
        half = math.ceil(max(math.hypot(p[0] - cx, p[1] - cy) for p in points)) + 1
        dpr = self.pix.devicePixelRatio() or 1.0
        s.pix = QPixmap(round(2 * half * dpr), round(2 * half * dpr))
        s.pix.setDevicePixelRatio(dpr)
        s.pix.fill(Qt.GlobalColor.transparent)
        path = QPainterPath()
        path.addPolygon(QPolygonF([QPointF(x - cx + half, y - cy + half) for x, y in points]))
        path.closeSubpath()
        p = QPainter(s.pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setClipPath(path)
        p.drawPixmap(QPointF(half - cx, half - cy), self.pix)
        # innentől csak oda fest, ahol üveg van: a lekerekített sarkon kívülre nem
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
        shine = QLinearGradient(0, 0, 2 * half, 2 * half)                   # üveges csillanás
        shine.setColorAt(rnd.uniform(0.1, 0.35), QColor(255, 255, 255, rnd.randint(5, 36)))
        shine.setColorAt(rnd.uniform(0.45, 0.6), QColor(255, 255, 255, rnd.randint(50, 140)))
        shine.setColorAt(rnd.uniform(0.7, 0.9), QColor(60, 85, 100, 30))
        p.fillPath(path, shine)
        p.setClipping(False)
        small = min(1.0, area(points) / 250)                                # apró szilánkot ne fedjen el az éle
        for color, width in ((QColor(40, 62, 76, 90), 4 * small), (QColor(250, 255, 255, 235), 1 + small)):
            p.setPen(QPen(color, width))
            p.drawPath(path)
        p.end()
        dx, dy = cx - self.hit[0], cy - self.hit[1]
        dist = math.hypot(dx, dy) or 1.0
        v = rnd.uniform(20, 95) * (1 - min(0.75, dist / max(1, self.reach)))
        s.half, s.x, s.y, s.size = half, self.x + cx, self.y + cy, area(points)
        s.vx, s.vy = dx / dist * v, dy / dist * v - rnd.uniform(0, 45)
        s.a, s.w, s.on = 0.0, rnd.uniform(-185, 185), True
        s.f, s.fw = 0.0, rnd.uniform(-5, 5)                 # bukfenc: közben az élére is fordul
        s.wait = BREAK + dist / 420 + rnd.uniform(0, 0.16)
        return s

    def _burst(self, s):
        rnd = self.rnd
        for _ in range(int(min(5 if self.light else 12, 2 + s.size / 60))):
            d = _Dust()
            d.x, d.y = s.x + rnd.uniform(-9, 9), self.floor - rnd.uniform(0, 5)
            d.vx, d.vy = rnd.uniform(-46, 46) + s.vx * 0.25, -rnd.uniform(8, 88)
            d.r, d.life, d.age = rnd.uniform(0.6, 2.0), rnd.uniform(0.6, 1.3), 0.0
            d.color = rnd.choice(((240, 250, 253), (205, 220, 227), (158, 176, 186)))
            self.dust.append(d)

    def step(self, dt):
        """dt: eltelt idő a 3 mp-es időben."""
        self.t += dt
        for s in self.shards:
            if s.on and self.t > s.wait:
                s.vy += GRAVITY * dt
                s.x += s.vx * dt
                s.y += s.vy * dt
                s.a += s.w * dt
                s.f += s.fw * dt
                if s.y > self.floor - 3:
                    s.on = False
                    self._burst(s)
        drag = max(0.0, 1 - 1.7 * dt)
        for d in self.dust:
            d.age += dt
            d.vy += 165 * dt
            d.vx *= drag
            d.x += d.vx * dt
            d.y = min(self.floor, d.y + d.vy * dt)
        self.dust = [d for d in self.dust if d.age < d.life]

    def paint(self, p):
        t = self.t
        box = QRectF(self.x, self.y, self.w, self.h)
        if t < BREAK:
            shake = self.rnd.uniform(-2.5, 2.5) if HIT < t < HIT + 0.12 else 0
            if t < HIT:                                     # az üveg a koppanásig tűnik elő a képen
                p.drawPixmap(QPointF(self.x, self.y), self.kep.pix)
                p.setOpacity(t / HIT)
            p.drawPixmap(QPointF(self.x + shake, self.y), self.pix)
            p.setOpacity(1.0)
            if t > HIT:
                grown = (t - HIT) / 0.22 * self.reach * 1.6
                p.save()
                glass = QPainterPath()
                radius = self.kep.radius()
                glass.addRoundedRect(box.translated(shake, 0), radius, radius)
                p.setClipPath(glass)
                p.translate(self.x + shake, self.y)
                lines = []
                for a, b, dist in self.cracks:
                    if dist < grown:
                        f = min(1.0, (grown - dist) / 46)
                        lines.append(QLineF(a[0], a[1], a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
                for color, off in ((QColor(35, 55, 68, 125), 1), (QColor(250, 255, 255, 240), 0)):   # világoson is lássék
                    p.setPen(QPen(color, 1.1))
                    p.drawLines([line.translated(off, off) for line in lines])
                flash = 1 - (t - HIT) / 0.16
                if flash > 0:
                    p.fillRect(QRectF(0, 0, self.w, self.h), QColor(255, 255, 255, int(95 * flash)))
                p.restore()
        else:
            for s in self.shards:
                if s.on:
                    p.save()
                    p.translate(s.x, s.y)
                    p.rotate(s.a)
                    p.scale(flipped(s.f), 1)
                    p.drawPixmap(QPointF(-s.half, -s.half), s.pix)
                    p.restore()
        p.setPen(Qt.PenStyle.NoPen)
        for d in self.dust:
            p.setBrush(QColor(*d.color, int(255 * min(1.0, (d.life - d.age) * 2.2))))
            p.drawEllipse(QPointF(d.x, d.y), d.r, d.r)
        f = (t - 1.35) / 1.3
        if self.kep.text and 0 < f < 1:
            p.setOpacity(min(1.0, f * 6, (1 - f) * 4))
            font = QFont(p.font())
            font.setPixelSize(26)
            font.setBold(True)
            p.setFont(font)
            middle = QRectF(self.x, self.y + self.h / 2 - 30 - f * 22, self.w, 34)
            wide = max(130, p.fontMetrics().horizontalAdvance(self.kep.text) + 36)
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
            for text, size, down in ((self.kep.text, 26, 0), (self.kep.note, 13, 30)):
                font.setPixelSize(size)
                p.setFont(font)
                r = middle.translated(0, down)
                if ink.lightness() > 120:
                    p.setPen(QColor(20, 35, 45, 150))
                    p.drawText(r.translated(1, 1), Qt.AlignmentFlag.AlignCenter, text)
                p.setPen(ink)
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
            p.setOpacity(1.0)


class Uvegtores(QWidget):
    """Fedőréteg a főablak érintett része fölött. finished: lefutott vagy leállították (egyszer szól)."""
    finished = pyqtSignal()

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
        self.setGeometry(zone.adjusted(-SIDE, -ABOVE, SIDE, FALL + 6).intersected(window.rect()))
        rnd = random.Random(seed)
        one = len(kepek) == 1
        self.speed = 3.0 / (DURATION if one else FAST)
        self.glasses = [_Glass(k, self.pos(), rnd, i * STAGGER, not one) for i, k in enumerate(kepek)]
        self.length = (DURATION if one else FAST) + (len(kepek) - 1) * STAGGER
        self._last, self._over, self._view = 0.0, False, None
        self._clock = QElapsedTimer()
        self._timer = QTimer(self, interval=16)
        self._timer.timeout.connect(self._tick)

    @classmethod
    def play(cls, window, kepek, sound=True):
        """None, ha nincs mit törni."""
        kepek = [k for k in kepek if not k.pix.isNull() and k.rect.intersects(window.rect())]
        if not kepek:
            return None
        w = cls(window, kepek)
        w.show()
        w.raise_()
        w._clock.start()
        w._timer.start()
        if sound:
            play_sound(DURATION if len(kepek) == 1 else FAST)
        return w

    def _tick(self):
        now = self._clock.elapsed() / 1000
        dt = min(0.05, now - self._last)                  # egy megakadás után se ugorjanak át a padlón
        self._last = now
        for g in self.glasses:
            if now >= g.delay:
                g.step(dt * self.speed)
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
            g.paint(p)
        p.end()


# ---------------------------------------------------------------- hang
def glass_samples(length=DURATION, sr=intro.SR, rnd=None):
    """Koppanás, csattanás, majd egyre ritkuló csilingelés, ahogy a szilánkok földet érnek. → float lista."""
    rnd = rnd or random.Random()
    k = length / 3.0
    out = [0.0] * int(sr * (length + 0.1))

    def noise(at, seconds, volume, smooth):
        """Elhaló zaj; smooth: ennyire vág le a mélyéből (0..1, nagyobb = élesebb)."""
        start, n, low = int(at * sr), max(1, int(seconds * sr)), 0.0
        for i in range(min(n, len(out) - start)):
            v = rnd.uniform(-1, 1)
            low += (v - low) * smooth
            out[start + i] += (v - low) * volume * (1 - i / n) ** 3

    def ping(at, volume, hz, seconds):
        start, n = int(at * sr), int(seconds * sr)
        turn, fade, level = 2 * math.pi * hz / sr, 0.001 ** (1 / max(1, n)), volume
        for i in range(min(n, len(out) - start)):
            out[start + i] += math.sin(turn * i) * level
            level *= fade
    noise(HIT * k, 0.08, 0.5, 0.25)
    for _ in range(4):
        ping(HIT * k + rnd.uniform(0, 0.02), 0.08, rnd.uniform(1900, 4600), rnd.uniform(0.08, 0.2))
    noise(BREAK * k, 0.42, 0.55, 0.4)
    for _ in range(20):
        ping((BREAK + rnd.uniform(0, 0.16)) * k, rnd.uniform(0.03, 0.09), rnd.uniform(2200, 7800),
             rnd.uniform(0.08, 0.35))
    for _ in range(36):
        q = rnd.random()
        ping((BREAK + 0.42 + q * q * 1.25) * k, rnd.uniform(0.012, 0.05) * (1.1 - q), rnd.uniform(3000, 9000),
             rnd.uniform(0.04, 0.2))
    peak = max(1e-9, max(map(abs, out)))
    return [x * 0.5 / peak for x in out]


_ready = {}                      # {hossz: kész minták}: a számolás ne késleltesse a hangot
_lock = threading.Lock()


def _take(length):
    with _lock:
        return _ready.pop(length, None) or glass_samples(length)


def prepare_sound():
    """Előre kiszámolja a következő törések hangját, háttérszálon."""
    if intro.player() is None:
        return

    def work():
        for length in (DURATION, FAST):
            if length not in _ready:
                samples = glass_samples(length)
                with _lock:
                    _ready[length] = samples
    threading.Thread(target=work, daemon=True).start()


def play_sound(length=DURATION):
    cmd = intro.player()
    if not cmd:
        return

    def work():
        path = ""
        try:
            fd, path = tempfile.mkstemp(prefix="kapocs-uveg-", suffix=".wav")
            os.close(fd)
            intro.write_wav(path, _take(length))
            subprocess.run(cmd + [path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=length + 5)
        except Exception:                                # noqa: BLE001 – hang nélkül is megy tovább
            pass
        finally:
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass
            prepare_sound()                              # a következő megint kicsit más lesz
    threading.Thread(target=work, daemon=True).start()
