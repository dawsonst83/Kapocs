"""Forgószél – vékony, sodródó homokszalag. Másoláskor és áthelyezéskor a két panel közt visz (Forgoszel), be- és
kicsomagoláskor minden forrásból a készülő elembe (Csomagolo), törléskor fölcsavarja és szétoszlatja (ForgoszelTorles)."""
import math
import os
import random
from types import SimpleNamespace

from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPolygonF, QRegion

from . import porszallas
from .homokcso import DUNE
from .szelfujas import STAGGER, Kep, Szelfujas, paint_note, smooth


def semicircle(a, b, fraction, width, height, size):
    """Félkör a levegőben. Ha kevés a hely, a belépés és a kilépés közelebb kerül."""
    vertical = abs(b.y() - a.y()) > abs(b.x() - a.x())
    start, stop = (a.y(), b.y()) if vertical else (a.x(), b.x())
    along, across = (height, width) if vertical else (width, height)
    margin = min(size * .66, along * .2, across * .2)
    limit = across - margin - min(45., across * .10)
    radius = min(abs(stop - start) / 2, limit - margin, along / 2 - margin)
    middle = max(radius + margin, min(along - radius - margin, (start + stop) / 2))
    level = (a.x() + b.x()) / 2 if vertical else (a.y() + b.y()) / 2
    level = max(margin, min(limit - radius, level))
    angle = math.pi * fraction
    u = middle - math.copysign(radius, stop - start) * math.cos(angle)
    v = level + radius * math.sin(angle)
    return (v, u) if vertical else (u, v)


TUBE_RADIUS = 17.5


class Ut:
    """Egy szalag íve két ikon közt: a húr felezőpontja, az iránya (ex, ey), és amerre kihajlik (nx, ny)."""

    def __init__(self, a, b, width, height, low=0., high=0.):
        """low, high nélkül a lap szélétől is távolságot tartó félkör; velük pontosan a két ikon közt fut, és legalább low,
        legfeljebb high a kihajlása."""
        dx, dy = b.x() - a.x(), b.y() - a.y()
        vertical = abs(dy) > abs(dx)
        if not high and min(abs(dx), abs(dy)) > .35 * max(abs(dx), abs(dy)):
            low, high = 0., math.hypot(dx, dy) / 2           # átlósan a vízszintes félkör túlfutna a célon
        if not high:
            size = min(120., height * .25)
            x0, y0 = semicircle(a, b, 0, width, height, size)
            x1, y1 = semicircle(a, b, 1, width, height, size)
            self.x, self.y = (x0 + x1) / 2, (y0 + y1) / 2
            self.span = self.deep = (abs(y1 - y0) if vertical else abs(x1 - x0)) * .5
            sign = 1 if (y1 > y0 if vertical else x1 > x0) else -1
            self.ex, self.ey, self.nx, self.ny = (0, sign, 1, 0) if vertical else (sign, 0, 0, 1)
            self.radius = min(TUBE_RADIUS, math.hypot(x1 - x0, y1 - y0) * .12)
            return
        far = max(1., math.hypot(dx, dy))
        self.x, self.y, self.span = (a.x() + b.x()) / 2, (a.y() + b.y()) / 2, far / 2
        self.ex, self.ey = dx / far, dy / far
        turn = 1 if (dx > 0 if not vertical else dy < 0) else -1                 # lefelé, illetve jobbra hajlik
        want, best = max(low, min(high, far / 2)), None
        for side in (turn, -turn):
            nx, ny = -self.ey * side, self.ex * side
            room = min((width - 30 - self.x if nx > 0 else self.x - 30) / max(1e-6, abs(nx)),
                       (height - 30 - self.y if ny > 0 else self.y - 30) / max(1e-6, abs(ny)), want)
            if best is None or room > 1.5 * best[0]:         # csak akkor fordul át, ha arra sokkal több a hely
                best = room, nx, ny
        self.deep, self.nx, self.ny = max(0., best[0]), best[1], best[2]
        self.radius = min(TUBE_RADIUS, max(7., far * .12))

    def at(self, z):
        du, dv = -self.span * math.cos(math.pi * z), self.deep * math.sin(math.pi * z)
        return self.x + self.ex * du + self.nx * dv, self.y + self.ey * du + self.ny * dv

    def region(self, src, dst, steps=20):
        """Amit a szalag érinthet: csak ezt kell újrafesteni, nem az egész oldalt."""
        pad = round(1.5 * self.radius) + 6
        spots = [QPointF(*self.at(i / steps)).toPoint() for i in range(steps + 1)]
        area = QRegion()
        for a, b in zip(spots, spots[1:]):
            area += QRect(a, b).normalized().adjusted(-pad, -pad, pad, pad)
        for box, near in ((src, spots[:3]), (dst, spots[-3:])):
            for spot in near:
                box = box.united(QRect(spot, QSize(1, 1)))
            area += box.adjusted(-pad, -pad, pad, pad)
        return area


def strand(rnd):
    """(sugár, fázis) egy szemnek: három sodrott szál és köztük szórt por."""
    lane = rnd.choices(range(4), (.34, .29, .25, .12))[0]
    r = rnd.gauss((.84, .68, .48, .78)[lane], (.042, .056, .078, .18)[lane])
    return max(.06, min(1., r)), lane * math.tau / 3 + rnd.gauss(0, (.12, .17, .24, 3.)[lane])


def pour(bins, grains, src, dst, road, t, fill, drain, offset):
    """Egy szalag szemei a bins kötegeibe: az első fele a hátsó, a második az elülső szemeké."""
    a, b, tones = QPointF(src.center()), QPointF(dst.center()), len(bins) // 2
    ax, ay, aw, ah, bx, by, bw, bh = a.x(), a.y(), src.width(), src.height(), b.x(), b.y(), dst.width(), dst.height()
    radius, half, deep, cx, cy = road.radius, road.span, road.deep, road.x, road.y
    ex, ey, nx, ny = road.ex, road.ey, road.nx, road.ny
    sin, cos, pi, tau = math.sin, math.cos, math.pi, math.tau
    for i, (q, x, y, u, v, r, phase) in enumerate(grains):
        if q >= fill:
            continue
        z = (fill - q + offset) % 1. + drain
        if z >= 1.:
            continue
        angle = pi * z
        # A sodrás a tengely közelében gyorsabb. A lökések közösek,
        # az egyes szemcsék eltérése időben folytonos, hosszú műveletnél sem nő korlátlanul.
        gust = .68 * sin(8*z - 2.2*t) + .32 * sin(17*z - 3.1*t + phase)
        spin = tau * ((3.1 + .82*(.72-r))*z - .5*t) + phase + gust
        spin += .55*sin(phase*3.7 + 1.4*t + 5*z) + .46*sin(i*2.39996)
        r *= .88 + .10*sin(10*z - 2.6*t + phase) + .075*cos(i*1.72 + 1.8*t)
        depth = sin(spin)
        across, along = radius * r * cos(spin), radius * r * depth * .25
        c, s = cos(angle), sin(angle)
        du, dv = -(half + across) * c + along * s, (deep + across) * s + along * c
        px, py = cx + ex * du + nx * dv, cy + ey * du + ny * dv
        k = min(z, 1 - z) * 8
        if k < 1:
            k = k * k * (3 - 2 * k)
            ix, iy = (ax + x * aw, ay + y * ah) if z < .5 else (bx + u * bw, by + v * bh)
            px, py = ix + (px - ix) * k, iy + (py - iy) * k
        bins[i % tones + (tones if depth > 0 else 0)].append(QPointF(px, py))


def silk(p, road, t, fill, drain, palette):
    """Két áttetsző szálköteg, a néző felé forduló szakaszok erősebb fényt kapnak."""
    p.save()
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    sin,cos,pi=math.sin, math.cos, math.pi
    for i in range(40):
        f=(i%20+.5)/20-.5
        phase=f*1.24+(3.32 if i>=20 else 0)
        off=.045*(1+sin(i*4.375))
        a=max(.008,drain+off*.65)
        b=min(.992,fill-off*.65)
        if b<=a:continue
        line=QPolygonF()
        n=max(3,round(138*(b-a)))
        col=QColor(palette[int(i*len(palette)/40)]).lighter(127)
        for j in range(n+1):
            z=a+(b-a)*j/n
            c,s=cos(pi*z),sin(pi*z)
            turn=15.4*z-3.85*t+.54*sin(8*z-2*t)+phase+.28*sin(9*z-2.7*t+phase*2)
            r=road.radius*(.88+.20*f+.085*cos(i*4.3)+.09*sin(11*z-2*t+phase))
            cross=r*cos(turn)
            along=.24*r*sin(turn)
            u=-(road.span+cross)*c+along*s
            v=(road.deep+cross)*s+along*c
            point=QPointF(road.x+road.ex*u+road.nx*v,road.y+road.ey*u+road.ny*v)
            line.append(point)
            if j and (j%4==0 or j==n):
                depth=.5+.5*sin(turn-.18)
                alpha=(.19+.81*depth)*min(1.,(b-a)*9)*min(1.,z*14,(1-z)*14)
                col.setAlpha(round((47+13*sin(i*1.77))*alpha))
                p.setPen(QPen(col,.75+.68*depth,cap=Qt.PenCapStyle.FlatCap,join=Qt.PenJoinStyle.RoundJoin))
                p.drawPolyline(line)
                line=QPolygonF([point])
    p.restore()


def shine(p, bins, palette, power=1.):
    """A sűrűbb örvénykarokban a szemcsék fénye összeadódik."""
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    for i, points in enumerate(bins):
        if points.isEmpty():
            continue
        glow = QColor(palette[i % len(palette)])
        glow.setAlpha(round(11 * power))
        p.setPen(QPen(glow, 4.5, cap=Qt.PenCapStyle.RoundCap))
        p.drawPoints(points)
        front = i >= len(palette)
        color = QColor(palette[i % len(palette)])
        color.setAlpha(round((111 if front else 54) * power))
        p.setPen(QPen(color, 1.15 if front else 1.0, cap=Qt.PenCapStyle.RoundCap))
        p.drawPoints(points)


class Forgoszel(porszallas.Folyam):
    # A nézetek és a mintakép is ugyanazt a mozgást használják.
    GRAINS = 0
    DRAIN = 1.65                                             # a művelet után ennyi idő alatt ér célba, ami még a szalagban van (mp)

    def __init__(self, owner, source, target, move):
        super().__init__(owner, source, target, move)
        self.timer.setInterval(33)
        self.ended = 0.
        self.sample = None
        self.particles = []
        self.dirty = QRegion()

    def _sample(self):
        # Az ikon tényleges, nem átlátszó pontjait kapcsoljuk össze. Az
        # elindulás és az érkezés sorrendje a Szemcses.paint sorrendje.
        src = self.left if self.left and self.left.cells else self.born
        if not src.cells or not self.born.cells:
            return
        key = src.key, self.born.key
        if key == self.sample:
            return
        self.sample = key
        rnd = random.Random(731)
        self.particles.clear()

        def point(body, fraction):
            cell = body.cells[int(fraction * len(body.cells))]
            return ((cell.x() + rnd.random() * cell.width()) / body.pix.width() - .5,
                    (cell.y() + rnd.random() * cell.height()) / body.pix.height() - .5)

        for i in range(3600):
            order = i / 3600
            x, y = point(src, order)
            u, v = point(self.born, order)
            self.particles.append((order, x, y, u, v, *strand(rnd)))

    def _road(self):
        return Ut(self.src.center(), self.dst.center(), self.width(), self.height())

    def _regions(self):
        return self._road().region(self.src, self.dst)

    def _refresh(self):
        """Csak a szalag mostani és előző helyét festi újra."""
        area = self._regions()
        self.update(area + self.dirty)
        self.dirty = area

    def step(self):
        dt = min(.1, self.clock.restart() / 1000)
        page = self.owner.page
        if self.ending:
            if not page.isVisible() or page.window().isMinimized() or not self._drift(dt) or not self._end(dt):
                self._gone()
                return
        else:
            found = self.place(self.target, self.born)
            self._mind()
            start = self.place(self.source, self.left) or self.held and (self.src, self.whole, self.view)
            if not found or not start or not page.isVisible() or page.window().isMinimized():
                self._fading(None)
                self.hide()
                return
            self.src, self.whole, view = start
            self.dst, self.seen, _ = found
            self._fading(view if self.left else None)
            if page.ops.paused:
                return
            self.shown += (self.part - self.shown) * min(1., dt * 5)
            self.lit += dt
        self.t += dt
        self.setGeometry(page.rect())
        if self.isHidden():
            self.show()
            self.raise_()
        self._refresh()

    def _end(self, dt) -> bool:
        """A művelet kész: előbb letelik, ami még hátravan (rest), aztán kiürül a szalag. False, ha már az is megvolt."""
        if self.rest > 0:
            self._ripen(dt)
            self.lit += dt
        else:
            self._let_go()
            self.ended += dt
        return self.ended < self.DRAIN

    def stop(self):
        self._fading(None)
        if self.part < .97 or not self.born.cells or not self._finale(self.DRAIN):
            self._gone()

    def paintEvent(self, event):
        if self.dst is None or self.src is None:
            return
        self._sample()
        if not self.particles:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        # A cső másolás közben végig tele van. A végén a még benne
        # lévő szemcsék is megérkeznek, az ikon alulról épül vissza.
        fill = min(1., self.lit / 1.35)
        drain = min(1., self.ended / 1.55)
        if self.left and self.left.shape and self.whole and not self.over:
            self.left.paint(p, self.src, fill)
        if self.seen:
            self.born.paint(p, self.dst, drain)
        palette = self.shades or DUNE
        bins = [QPolygonF() for _ in range(2 * len(palette))]
        road = self._road()
        silk(p, road, self.t, fill, drain, palette)
        pour(bins, self.particles, self.src, self.dst, road, self.t, fill, drain, max(0., self.t - self.ended - 1.35) / 2.35)
        shine(p, bins, palette, .25)
        p.end()


class Kiprobalas:
    """A Beállítások mintája: magától lefut, fájlhoz nem nyúl."""

    def step(self):
        self.at(self.clock.elapsed() / 1000)

    def at(self, now):
        self.t = self.lit = max(0., now - .45)
        self.shown = self.part = min(1., max(0., (now - 1.6) / 2.85))
        self.ending = now >= 4.45
        self.ended = max(0., now - 4.45)
        if now > 6.9:
            self.stop()
        else:
            self.update()

    def stop(self):
        if not self._closed:
            self._gone()
            self.finished.emit()


class ForgoszelProba(Kiprobalas, Forgoszel):
    finished = pyqtSignal()

    @classmethod
    def play(cls, window, center, how, sound=True, shades=(), tube=True):
        if how == "pack":
            return CsomagoloProba.play(window, center, sound, shades)
        layer = cls(SimpleNamespace(page=window), "", "", how == "move")
        layer.shades = [QColor(c) for c in shades]
        layer.setGeometry(window.rect())
        side = max(40, min(128, window.width() // 7, window.height() // 5))
        layer.src = QRect(0, 0, side, side)
        center = center + QPoint(0, -window.height() // 5)
        layer.src.moveCenter(center)
        radius = min(window.width() // 4, int(window.height() * .32))
        layer.src.translate(-radius, 0)
        layer.dst = layer.src.translated(2 * radius, 0)
        layer.whole = layer.seen = True
        for body in (layer.born, layer.left):
            if body is not None:
                body.fit(porszallas.document_icon("mp4"), QSize(side, side), layer.devicePixelRatioF())
        layer.show()
        layer.raise_()
        if sound:
            porszallas.play_sound(6)
        return layer

    def paintEvent(self, event):
        if self.left is None:
            painter = QPainter(self)
            painter.drawPixmap(self.src, self.born.pix)
            painter.end()
        super().paintEvent(event)


class Pontok:
    """Egy ikon látszó részének néhány száz pontja, fölülről lefelé: innen indulnak a szemek."""

    def __init__(self, count, seed):
        self.count, self.seed, self.key, self.grains = count, seed, None, []

    def fit(self, icon, size, ratio):
        key = (icon.cacheKey(), size.width(), size.height(), ratio)
        if key == self.key:
            return []
        self.key, rnd = key, random.Random(self.seed)
        image, spots = Kep.from_icon(icon, QRect(QPoint(), size), 1.).pix.toImage(), []
        for _ in range(12 * self.count):
            x, y = rnd.random(), rnd.random()
            if image.pixelColor(int(x * image.width()), int(y * image.height())).alpha() > 60:
                spots.append((y + rnd.gauss(0, .06), x - .5, y - .5))
                if len(spots) == self.count:
                    break
        spots.sort()
        self.grains = [(i / len(spots), x, y, .84 * (rnd.random() - .5), rnd.random() - .5, *strand(rnd))
                       for i, (_order, x, y) in enumerate(spots)]
        return []


class Csomagolo(Forgoszel):
    """Be- és kicsomagolás: minden forrásból külön szalag fut a készülő elembe, amely a valódi százalék szerint épül föl.
    A források a helyükön maradnak."""
    MOST = 8                                                 # ennél több forrásból már nem indul külön szalag

    def __init__(self, owner, sources, target, there=None):
        """there: a művelet már kész (rövid volt), az új elem ebben a panelben van: a látvány magától lefut."""
        super().__init__(owner, sources[0], target, False)
        self.there, self.here, self.waited = there, None, 0.  # a Porhid.runs ezekből tudja, hol fut
        self.replay = there is not None
        if self.replay:
            self._faint(there.view)
            if getattr(owner.page, "ctrl", None) is not None and owner.page.ctrl.opt("glass_break_sound", True):
                porszallas.play_sound(porszallas.SEEN)
        self.sources = list(sources[:self.MOST])
        count = max(760, 5400 // len(self.sources)) if len(self.sources) > 1 else 3600
        self.points = [Pontok(count, 731 + n) for n in range(len(self.sources))]
        self.starts = []                                     # (az ikon helye, a pontjai)

    enough = property(lambda self: True)                     # egyetlen nagy fájlnál nincs százalék: a vége itt épül föl

    def step(self):
        dt = min(.1, self.clock.restart() / 1000)
        page = self.owner.page
        if not page.isVisible() or page.window().isMinimized():
            self._gone() if self.ending else self.hide()
            return
        if self.ending:
            if not self._end(dt):
                self._gone()
                return
            found = self.place(self.target)                  # az átnevezett archívum egy pillanattal később jelenik meg
            if found:                                        # a sorban máshová is kerülhet: a szalaggal együtt úszik át
                self.still = self.still + dt if found[0] == self.home else 0.
                self.home = found[0]
                if self.still > .15:                         # az új elem előbb a lista végén tűnik föl, és onnan rendeződik be
                    self.glide += (QPointF(self.home.center()) - self.glide) * min(1., dt * 9)
                    self.dst = QRect(self.home)
                    self.dst.moveCenter(self.glide.toPoint())
        else:
            found = self.found()
            starts = [(at[0], spots) for at, spots in ((self.place(path, spots), spots)
                                                       for path, spots in zip(self.sources, self.points)) if at]
            if not found or not starts:
                self.hide()
                self.waited += dt
                if self.replay and self.waited > 2:          # nem jelent meg, vagy elnavigáltak
                    self._gone()
                return
            self.dst, self.seen, _view = found
            self.starts, self.src = starts, starts[0][0]
            if page.ops.paused and not self.replay:
                return
            if self.replay:
                self.part = max(0., min(1., (self.lit - 1.1) / 1.5))
            self.shown += (self.part - self.shown) * min(1., dt * 5)
            self.lit += dt
        self.t += dt
        self.setGeometry(page.rect())
        if self.isHidden():
            self.show()
            self.raise_()
        self._refresh()
        if self.replay and not self.ending and self.shown > .97:
            self.stop()

    def _faint(self, view):
        """A készülő elemet a nézet addig csak halványan rajzolja."""
        self.highlight = view
        view.leaving = view.leaving | {self.target}
        view.viewport().update()

    def _gone(self):
        super()._gone()
        if self in self.owner.runs:
            self.owner.runs.remove(self)

    def _roads(self):
        middle, side, out = self.dst.center(), self.dst.height(), []
        for src, spots in self.starts:
            far = math.hypot(src.center().x() - middle.x(), src.center().y() - middle.y())
            road = Ut(src.center(), middle, self.width(), self.height(), min(1.25 * side, .8 * far), 3.2 * side)
            if len(self.starts) > 1:
                road.radius *= .62                           # a sok vékonyabb szalag így is összefüggő marad
            out.append((road, src, spots))
        return out

    def _regions(self):
        area = QRegion()
        for road, src, _spots in self._roads():
            area += road.region(src, self.dst)
        return area

    def stop(self):
        self.target = self.target.removesuffix(porszallas.PART)
        self.home, self.still = None, 0.
        if self.replay:
            self.rest = porszallas.SEEN - self.lit
        super().stop()

    def paintEvent(self, _event):
        if self.dst is None or not self.starts or self.born.shape is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        fill, drain = min(1., self.lit / 1.35), min(1., self.ended / 1.55)
        built = self.shown + (1 - self.shown) * drain if self.ending else self.shown
        self.born.paint(p, self.dst, built)
        # a szemek oda hullanak, ahol az új ikon éppen tart
        level = self.dst.bottom() - self.dst.height() * max(.06, min(.94, built))
        front = QRectF(self.dst.x(), level - .07 * self.dst.height(), self.dst.width(), .14 * self.dst.height())
        palette = self.shades or DUNE
        bins = [QPolygonF() for _ in range(2 * len(palette))]
        offset = max(0., self.t - self.ended - 1.35) / 2.35
        for n, (road, src, spots) in enumerate(self._roads()):
            # rövid úton kevesebb szem is elég, különben a szalag fehér csíkká áll össze
            share = min(1., 3.4 * (2 * road.span + road.deep) / max(1, len(spots.grains)))
            grains = spots.grains if share == 1. else [g for i, g in enumerate(spots.grains) if i * .618034 % 1. < share]
            silk(p, road, self.t + .37 * n, fill, drain, palette)
            pour(bins, grains, src, front, road, self.t + .37 * n, fill, drain, offset + .21 * n)
        shine(p, bins, palette, .25)
        p.end()


class CsomagoloProba(Kiprobalas, Csomagolo):
    """Csomagolás kipróbálása: három mintafájlból készül egy archívum."""
    finished = pyqtSignal()

    @classmethod
    def play(cls, window, center, sound=True, shades=()):
        layer = cls(SimpleNamespace(page=window, runs=[]), ["", "", ""], "")
        layer.shades = [QColor(c) for c in shades]
        layer.setGeometry(window.rect())
        side, ratio = max(40, min(110, window.width() // 8, window.height() // 6)), layer.devicePixelRatioF()
        layer.dst = QRect(0, 0, side, side)
        layer.dst.moveCenter(center + QPoint(round(1.6 * side), 0))
        layer.born.fit(porszallas.document_icon("zip"), QSize(side, side), ratio)
        layer.kept = []
        for n, (kind, spots) in enumerate(zip(("pdf", "mp4", "docx"), layer.points)):
            box = layer.dst.translated(round(-3.2 * side), round(1.15 * (n - 1) * side))
            icon = porszallas.document_icon(kind)
            spots.fit(icon, box.size(), ratio)
            layer.starts.append((box, spots))
            layer.kept.append((box, Kep.from_icon(icon, QRect(QPoint(), box.size()), ratio).pix))
        layer.src, layer.seen = layer.starts[0][0], True
        layer.show()
        layer.raise_()
        if sound:
            porszallas.play_sound(6)
        return layer

    def paintEvent(self, event):
        painter = QPainter(self)
        for box, pix in self.kept:
            painter.drawPixmap(box, pix)
        painter.end()
        super().paintEvent(event)


class ForgoszelTorles(Szelfujas):
    """Végleges törlés: a szél fölülről bontja le az ikonokat, a szalagjuk egy közös tölcsérben csavarodik föl, és fent szétoszlik."""
    START, ERODE, LIFE, NOTE = .25, 1.9, 2.7, 2.4            # várakozás, egy ikon lebomlása, egy szem útja, a felirat ideje (mp)
    density = 1.0
    TURNS, SPIN = 3.0, 1.7

    def __init__(self, window, kepek, seed=None, shades=(), area=None):
        self.shades = [QColor(c) for c in shades] or [QColor(c) for c in DUNE]
        super().__init__(window, kepek, seed)
        self._timer.setInterval(33)

    def _make(self, kepek, rnd):
        self.kepek, self.now, self.dirty = kepek, 0., QRegion()
        count, ratio = max(700, (4400 if len(kepek) > 1 else 3000) // len(kepek)), self.devicePixelRatioF()
        count = round(count * self.density)
        boxes = [QRectF(k.rect.translated(-self.pos())) for k in kepek]
        self.unit = max(40., min(150., sum(b.height() for b in boxes) / len(boxes)))
        self.x = sum(b.center().x() for b in boxes) / len(boxes)
        self.y = sum(b.center().y() for b in boxes) / len(boxes)
        self.tall = max(1.3 * self.unit, min(3.6 * self.unit, self.y - 16))
        self.wide = .44 * self.tall
        self.bodies = []
        for n, (kep, box) in enumerate(zip(kepek, boxes)):
            body = porszallas.Szemcses(True)
            body.fit(QIcon(kep.pix), kep.rect.size(), ratio)
            far = math.hypot(box.center().x() - self.x, box.center().y() - self.y)
            share = 0. if far < .4 * box.height() else .2 + .26 * far / (far + 5 * self.unit)
            grains, cells = [], body.cells
            for i in range(count if cells else 0):
                cell = cells[int(i / count * len(cells))]
                r, phase = strand(rnd)
                grains.append((i / count, box.x() + (cell.x() + rnd.random() * cell.width()) / body.pix.width() * box.width(),
                               box.y() + (cell.y() + rnd.random() * cell.height()) / body.pix.height() * box.height(),
                               r, phase, rnd.gauss(0, 1), rnd.gauss(0, 1)))
            self.bodies.append((body, box, self.START + n * STAGGER, share, grains))
        last = self.START + (len(kepek) - 1) * STAGGER + self.ERODE
        self.clean, self.length = last + .1, max(last + self.LIFE, last + .3 + self.NOTE)

    @staticmethod
    def margins(kepek):
        tall = max(k.rect.height() for k in kepek)
        return 2 * tall + 60, 4 * tall + 40, 2 * tall + 140, 2 * tall

    def _advance(self, now):
        self.now = now
        return now > self.clean

    def _spot(self, w, t):
        """A tölcsér közepvonala: w: hol tart fölfelé (0..1) → (x, y, mélység)."""
        turn = math.tau * self.TURNS * w + self.SPIN * t
        wide = self.wide * w ** 1.15
        sway = .1 * self.wide * w * math.sin(1.5 * t + 3 * w) + .5 * self.wide * w * w
        depth = math.sin(turn)
        return self.x + wide * math.cos(turn) + sway, self.y - self.tall * w ** .9 + .3 * wide * depth, depth

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        now, tones = self.now, len(self.shades)
        layers = [[QPolygonF() for _ in range(2 * tones)] for _ in range(4)]
        thick, sin, cos = min(TUBE_RADIUS, .15 * self.unit), math.sin, math.cos
        for body, box, start, share, grains in self.bodies:
            gone = (now - start) / self.ERODE
            if gone < 1:
                body.paint(p, box.toRect(), max(0., gone))
            cx, cy = box.center().x(), box.center().y()
            bend = min(.3 * math.hypot(cx - self.x, cy - self.y), 1.3 * self.unit)
            for i, (q, x, y, r, phase, ox, oy) in enumerate(grains):
                z = (now - start - self.ERODE * q) / self.LIFE
                if not 0 < z < 1:
                    continue
                spin = math.tau * (4.6 * z - .5 * now) + phase
                side, lift, level = thick * r * cos(spin), thick * r * sin(spin), 0
                if z < share:                                # a távolabbi ikonokból ívben, egy szalagban ér a tölcsérhez
                    k = z / share
                    e = k * k * (3 - 2 * k)
                    side, lift = .62 * side, .62 * lift
                    px, py, depth = cx + (self.x - cx) * e, cy + (self.y - cy) * e + bend * sin(math.pi * k), sin(spin)
                else:
                    w = (z - share) / (1 - share)
                    px, py, depth = self._spot(w, now)
                    side, lift = side * (.62 + 1.25 * w), lift * (.62 + 1.25 * w)
                    away = (w - .58) / .42
                    if away > 0:                             # fent kinyílik, és szétoszlik a levegőben
                        level = min(3, int(4 * away))
                        away = away ** 1.7
                        side += (ox * .55 * self.wide + .5 * self.wide) * away
                        lift += (oy * .4 * self.wide - .15 * self.tall) * away
                px, py = px + side, py + .7 * lift
                k = z * 7
                if k < 1:
                    k = k * k * (3 - 2 * k)
                    px, py = x + (px - x) * k, y + (py - y) * k
                layers[level][i % tones + (tones if depth > 0 else 0)].append(QPointF(px, py))
        for level, bins in enumerate(layers):
            shine(p, bins, self.shades, (1., .72, .42, .18)[level])
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        for kep, (_body, box, *_rest) in zip(self.kepek, self.bodies):
            paint_note(p, kep, box, (now - self.length + self.NOTE + .1) / self.NOTE)
        p.end()


MASOLAS, CSOMAGOLAS, TORLES, PROBA = Forgoszel, Csomagolo, ForgoszelTorles, ForgoszelProba
SZALLO = porszallas.CsoSzallo                                # a rövid másoláshoz a cső marad


def reaches(here, there) -> bool:
    """Csak két különböző panel közt megy, máskor a cső."""
    return here is not None and there is not None and here is not there
