"""Hullámzó, szemcsés homokáram a fájlműveletek meglévő időzítésével."""
from math import hypot, sin, cos, pi
from random import Random

from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QColor, QPen, QPainter, QPolygonF, QRegion

from . import forgoszel as wind, porszallas as dust
from .szelfujas import paint_note

STREAM_COUNT = 6750
GOLD = ("#ffbf63", "#ffe4a0", "#db913f")


def fine_sand(p, bins, palette, strength):
    """Egy fizikai képpont szemcsénként, nagyításkor is, fényudvar nélkül."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    for i, points in enumerate(bins):
        if points.isEmpty():
            continue
        color = QColor(palette[i % len(palette)])
        color.setAlpha(round((236 if i >= len(palette) else 126) * strength))
        p.setPen(QPen(color, 0))
        p.drawPoints(points)
    p.restore()


def particles():
    rng = Random(319)
    return [(rng.random(), rng.uniform(.41, .67), rng.gauss(0, .54),
             rng.random()*2*pi, rng.random()) for _ in range(STREAM_COUNT)]


GRAINS = particles()


def stream(p, src, dst, t, fill, drain, built, shades, count=STREAM_COUNT):
    if fill <= drain:
        return
    palette = shades or GOLD
    bins = [QPolygonF() for _ in range(2*len(palette))]
    a, b = src.center(), dst.center()
    dx, dy = b.x()-a.x(), b.y()-a.y()
    length = max(1., hypot(dx, dy))
    nx, ny = -dy/length, dx/length
    scale = min(1.6, length/500, src.height()/55)
    level = dst.height()*(.5-built)*.8
    for i, (start, speed, scatter, phase, size) in enumerate(GRAINS[:count]):
        u = (start + t*speed) % 1
        if not drain <= u <= fill:
            continue
        envelope = sin(pi*u)
        curl = 30*sin(7*u-3*t) + 12*sin(19*u-5*t+phase*.28)
        cross = scale*envelope*(curl+scatter*24+12*cos(phase+8*u-5*t))
        x = a.x()+dx*u+nx*cross+sin(phase)*.24*dst.width()*(1-envelope)
        y = a.y()+dy*u+ny*cross+u*level+scatter*src.height()*.24*(1-u)
        bins[i % len(palette)+(len(palette) if size>.84 else 0)].append(QPointF(x,y))
    fine_sand(p, bins, palette, .78)


class SZALLO(dust.Szallo):
    """Rövid műveleteknél is az ikon tényleges darabjai épülnek fel."""
    def _sand(self, rnd, most, fine):
        super()._sand(rnd, most * 3 // 2 if self.src is None else most, fine)

    def paint(self, p):
        self._bodies(p, self.u)
        if not 0 < self.u < 1:
            return
        if self.src is None:
            p.save()
            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            self._grains(p, self.u, fine=True)
            p.restore()
            return
        stream(p, self.src, self.dst, self.u*5, min(1., self.u*4),
               max(0., self.u*4-3), self.u, self.shades, max(540, STREAM_COUNT//getattr(self, "many", 1)))


class Aram:
    def _regions(self):
        area = QRegion()
        for src in self.sources_for_paint():
            area += QRegion(src.united(self.dst).adjusted(-190, -190, 190, 190))
        return area

    def sources_for_paint(self):
        return [r for r, _ in self.starts] if hasattr(self, "starts") else [self.src]

    def paintEvent(self, event):
        if self.dst is None or self.born.shape is None:
            return
        sources = self.sources_for_paint()
        if not sources or sources[0] is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        drain = min(1., self.ended/1.55)
        built = self.shown+(1-self.shown)*drain
        if self.left is not None and self.left.shape is not None and self.whole and not self.over:
            self.left.paint(p, self.src, built)
        if self.seen or hasattr(self, "starts"):
            self.born.paint(p, self.dst, built)
        for i, src in enumerate(sources):
            stream(p, src, self.dst, self.t+.43*i, min(1., self.lit/1.25), drain,
                   built, self.shades, min(STREAM_COUNT, 9000//len(sources)))
        p.end()


class MASOLAS(Aram, wind.Forgoszel):
    pass


class CSOMAGOLAS(Aram, wind.Csomagolo):
    pass


class PackPreview(wind.CsomagoloProba, CSOMAGOLAS):
    pass


class PROBA(wind.ForgoszelProba, MASOLAS):
    @classmethod
    def play(cls, window, center, how, sound=True, shades=(), tube=True):
        if how == "pack":
            return PackPreview.play(window, center, sound, shades)
        return super().play(window, center, how, sound, shades, tube)


class TORLES(wind.ForgoszelTorles):
    density = 1.5

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        bins = [[QPolygonF() for _ in range(2*len(self.shades))] for _ in range(6)]
        for kep, (body, box, start, _, grains) in zip(self.kepek, self.bodies):
            elapsed = self.now-start
            if elapsed < self.ERODE:
                body.paint(p, box.toRect(), max(0., elapsed/self.ERODE))
            for i, (q, x, y, r, phase, ox, oy) in enumerate(grains):
                u = (elapsed-self.ERODE*q)/self.LIFE
                if 0 < u < 1:
                    px = x+self.unit*u*(1.64+.35*ox+.38*sin(phase+u*8))
                    py = y-self.unit*u*(2.45+.56*oy)+self.unit*.34*sin(pi*u)*sin(phase+u*10)
                    bins[int(u*6)][i % (2*len(self.shades))].append(QPointF(px,py))
        for i, group in enumerate(bins):
            fine_sand(p, group, self.shades, .82*(1-i/6))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        for kep, (_, box, *_) in zip(self.kepek, self.bodies):
            paint_note(p, kep, box, (self.now-self.length+self.NOTE+.1)/self.NOTE)
        p.end()


reaches = wind.reaches
