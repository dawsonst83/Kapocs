"""Fájlok és mappák ikonjainak törése a törlés előtti állapotból.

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

from . import felulet
from PyQt6.QtCore import QElapsedTimer, QEvent, QPoint, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QTransform, QRegion
from PyQt6.QtWidgets import QTreeView, QWidget

from . import intro
from .common import human_size
from .uveglap import blank, paint_glass, seen_through, text_ink, tinted

DURATION = 5.6                  # egy kép törése ennyi ideig tart
FAST = 1.6                      # több képnél ennyi
STAGGER = 0.14                  # ennyivel később kezdi a következő
MAX_TILES = 8                   # ennél több képet nem tör (a többi egyszerűen eltűnik)
HIT, BREAK = 0.4, 0.86         # koppanás, szétesés (a 3 mp-es időben)
FALL = 120                      # a kép alja alatt ennyivel van a „padló”
SIDE, ABOVE = 220, 110            # ennyivel lóghatnak ki oldalt és fölül a szilánkok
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
    __slots__ = ("x0", "y0", "x", "y", "path", "size", "dist", "z", "phase", "ax", "ay", "az",
                 "vx", "vy", "acc", "bottom", "wait")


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
    def from_icon(cls, icon, rect, dpr):
        kep = cls.__new__(cls)
        kep.pix = blank(rect.width(), rect.height(), dpr)
        p = QPainter(kep.pix)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        icon.paint(p, QRect(QPoint(), rect.size()), Qt.AlignmentFlag.AlignCenter)
        p.end()
        kep.rect, kep.text, kep.ready = rect, "", True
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
        self.rects, self.icons = {}, {}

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
                from .fajlikonok import folder_icon, document_icon
                from .nevsav import layout
                from PyQt6.QtCore import QSize
                icon = index.data(Qt.ItemDataRole.DecorationRole)
                media = hasattr(icon, "availableSizes") and QSize(256, 160) in icon.availableSizes()
                if not media and not (os.path.isdir(p) and hasattr(icon, "availableSizes") and icon.availableSizes()):
                    icon = folder_icon() if os.path.isdir(p) else document_icon(os.path.splitext(p)[1][1:])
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

    def play(self, sound=True, trash=False):
        paths = sorted((p for p in self.gone() if p in self.rects),
                       key=lambda p: (self.rects[p].y(), self.rects[p].x()))
        if not paths or not self.view.isVisible():
            return None
        window = self.view.window()
        corner = self.view.viewport().mapTo(window, QPoint(0, 0))
        kepek = [Kep.from_icon(self.icons[p], self.rects[p].translated(corner), window.devicePixelRatioF())
                 for p in paths[:MAX_TILES]]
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
    """A mozgást az eltelt időből számolja, így képkockakimaradáskor sem csúszik el a hang."""

    def __init__(self, kep, origin, rnd, delay, light):
        self.kep, self.delay, self.t = kep, delay, 0.0
        self.pix = kep.glazed()
        self.x, self.y = kep.rect.x() - origin.x(), kep.rect.y() - origin.y()
        self.w, self.h = kep.rect.width(), kep.rect.height()
        self.floor = self.y + self.h + FALL
        self.light = light
        self.hit, _, polygons = (
            shatter_strip(self.w, self.h, rnd, 55 if light else 110) if self.w > 3 * self.h
            else shatter(self.w, self.h, rnd, 10 if light else 21))
        self.zoom = min(.22, 75 / self.w, 70 / self.h)
        self.unit = max(.26, min(1.0, math.sqrt(self.w*self.h / (696*318))))
        mask = QPainterPath()
        if kep.ready:
            # Az átlátszó részekből ne keletkezzenek szilánkok.
            small = self.pix.scaled(self.w, self.h)
            bitmap = small.mask()
            if bitmap.isNull():
                mask.addRect(QRectF(0, 0, self.w, self.h))
            else:
                mask.addRegion(QRegion(bitmap))
            mask = mask.simplified()
        else:
            mask.addRoundedRect(QRectF(0, 0, self.w, self.h), kep.radius(), kep.radius())
        self.shards = []
        u = rnd.uniform
        for points in polygons:
            path = QPainterPath()
            path.addPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
            path.closeSubpath()
            path = path.intersected(mask)
            if path.isEmpty():
                continue
            s = _Shard()
            s.x0, s.y0 = (sum(axis)/len(points) for axis in zip(*points))
            s.x, s.y = self.x+s.x0, self.y+s.y0
            s.path = path.translated(-s.x0, -s.y0)
            s.size = math.sqrt(area(points))
            dx, dy = s.x0-self.hit[0], s.y0-self.hit[1]
            s.dist = math.hypot(dx, dy) / math.hypot(self.w, self.h)
            s.z, s.phase = u(-1, 1), u(0, 2*math.pi)
            s.ax, s.ay, s.az = u(-3, 3), u(-3, 3), u(-1.6, 1.6)
            s.vx = max(-165, min(165, dx*.45 + u(-80, 80)*self.unit))
            s.vy = dy*.5 + u(-110, 5)*self.unit
            s.acc = max(120, (self.h/2 + FALL)*.87)*u(.86, 1.22)
            s.bottom = self.floor + s.z*27*self.unit - s.size*.07
            s.wait = BREAK + .22*s.dist - .04*math.cos(s.phase)
            self.shards.append(s)
        self.shards.sort(key=lambda s: s.z)
        self.dust = [(u(0, 2*math.pi), u(80, 460)*self.unit, u(1, 5)*self.unit,
                      u(-9, 9), u(0, .35), u(.7, 1.15)) for _ in range(36 if light else 150)]

    @staticmethod
    def smooth(n):
        n = max(0.0, min(1.0, n))
        return n*n*(3-2*n)

    def _piece(self, p, s, zoom):
        crack = self.smooth((self.t-HIT-.36*s.dist)*21)
        if not crack:
            return
        tau = max(0, (self.t-s.wait)*1.87)
        k = tau*.52 + tau*tau*.42
        base = self.y + self.h/2 + (s.y0-self.h/2)*zoom
        # A padlóval való metszés idejét a függőleges mozgásegyenlet adja.
        land = (math.sqrt(s.vy**2 + 4*s.acc*max(0, s.bottom-base))-s.vy)/(2*s.acc)
        fall, rem = min(land, k), max(0, k-land)
        s.y = base + fall*(s.vy+s.acc*fall)
        s.x = self.x + self.w/2 + (s.x0-self.w/2)*zoom + s.vx*(fall+.22*(1-math.exp(-rem*4)))
        settle = self.smooth((k-land+.05)/.49)
        if rem:
            bounce = (2*s.acc*land+s.vy)*(.255+.11*math.sin(s.phase))
            for _ in range(4):
                if rem < bounce/s.acc:
                    s.y -= rem*(bounce-s.acc*rem)
                    break
                rem -= bounce/s.acc
                bounce *= .39
        turn = .035*self.smooth((self.t-.62)/.32) + min(3, k)
        b = s.ax*turn*(1-settle)+settle*1.43
        c = s.ay*turn*(1-settle)
        scale = zoom*(1+s.z*.32*self.smooth(k))
        light = (.5+.5*math.cos(s.phase+6*b+3*c))**6
        p.save()
        p.setOpacity(crack*(1-self.smooth((self.t-2.39-.075*s.z)/.46)))
        p.translate(s.x, s.y)
        p.scale(scale, scale)
        p.setTransform(QTransform(math.cos(c), math.sin(b)*math.sin(c), 0, math.cos(b), 0, 0), True)
        p.rotate(math.degrees(s.az*min(k, land+.36)))
        p.setPen(QPen(QColor(3, 14, 24, 195), 1.3))
        p.drawPath(s.path)
        if self.t >= BREAK:
            p.save()
            p.setClipPath(s.path)
            p.drawPixmap(QPointF(-s.x0, -s.y0), self.pix)
            p.restore()
        if k:
            beam = QLinearGradient(-s.size*.3, -s.size*.5, s.size*.4, s.size*.6)
            for pos, val in ((0, 13), (.36, 51), (.38, 8), (1, 29)):
                beam.setColorAt(pos, QColor(197, 234, 255, int((val+light*138)*self.smooth(turn*3))))
            p.fillPath(s.path, beam)
        p.setPen(QPen(QColor(215, 243, 255, round(75+light*175)), .65+light*1.3))
        p.drawPath(s.path.translated(0, -.75))
        p.restore()

    def paint(self, p):
        t = self.t
        if not 0 <= t < 3:
            return
        zoom = 1+self.zoom*self.smooth(t/1.34)
        p.save()
        if t < BREAK:
            p.save()
            p.translate(self.x+self.w/2, self.y+self.h/2)
            p.scale(zoom, zoom)
            p.drawPixmap(QPointF(-self.w/2, -self.h/2), self.pix)
            p.restore()
        for s in self.shards:
            self._piece(p, s, zoom)
        p.setPen(Qt.PenStyle.NoPen)
        for angle, speed, size, spin, delay, grav in self.dust:
            q = (t-HIT)*1.87-delay
            if q <= 0:
                continue
            k = .35*q+.34*q*q
            x = self.x+self.hit[0]+math.cos(angle)*speed*k
            y = self.y+self.hit[1]+math.sin(angle)*speed*k+155*k*k*grav
            opacity = (1-self.smooth((t-2.38)/.46))*(.5+.38*math.cos(k*spin))
            p.setBrush(QColor(220, 244, 255, int(255*opacity)))
            if y < self.floor:
                p.save()
                p.translate(x, y)
                p.rotate(math.degrees(spin*k))
                p.drawPolygon(QPolygonF([QPointF(0, -size), QPointF(size, size*.7), QPointF(-size*.6, size*.3)]))
                p.restore()
            secs = t*1.87-2.44-delay*2.7
            if secs > 0:
                x = self.x+self.w/2+math.cos(angle)*speed*.78+math.sin(angle)*min(secs,.8)*145*self.unit
                y = self.floor+math.sin(spin)*21*self.unit-abs(math.sin(secs*7))*95*math.exp(-secs*2.9)*grav
                p.drawEllipse(QPointF(x,y), size*.64, size*.32)
        p.restore()
        f = (t - 1.78) / 1.08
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
        self.setGeometry(zone.adjusted(-SIDE, -ABOVE, SIDE, FALL + 38).intersected(window.rect()))
        rnd = random.Random(seed)
        one = len(kepek) == 1
        self.speed = 3.0 / (DURATION if one else FAST)
        self.glasses = [_Glass(k, self.pos(), rnd, i * STAGGER, not one) for i, k in enumerate(kepek)]
        self.length = (DURATION if one else FAST) + (len(kepek) - 1) * STAGGER
        self._over, self._view = False, None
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
        now = self._clock.elapsed() * felulet.speed() / 1000
        for g in self.glasses:
            g.t = max(0, now - g.delay) * self.speed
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
