"""Forgószél – az ikon szemcséi együtt utaznak a két panel között."""
import math
import os
import random
from types import SimpleNamespace

from PyQt6.QtCore import QPoint, QPointF, QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QPolygonF

from . import porszallas
from .homokcso import DUNE
from .szelfujas import smooth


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


class Forgoszel(porszallas.Folyam):
    # A nézetek és a mintakép is ugyanazt a mozgást használják.
    GRAINS = 0

    def __init__(self, owner, source, target, move):
        super().__init__(owner, source, target, move)
        self.timer.setInterval(33)
        self.ended = 0.
        self.highlight = None
        self.sample = None
        self.particles = []
        self._closed = False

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
            lane = rnd.choices(range(4), (.31, .24, .18, .27))[0]
            r = rnd.gauss((.84, .68, .48, .78)[lane], (.074, .095, .13, .21)[lane])
            phase = lane * math.tau / 3 + rnd.gauss(0, (.22, .33, .46, 3.)[lane])
            self.particles.append((order, x, y, u, v, max(.06, min(1., r)), phase))

    def step(self):
        dt = min(.1, self.clock.restart() / 1000)
        page = self.owner.page
        if self.ending:
            self.ended += dt
            if self.ended >= 1.65 or not page.isVisible() or page.window().isMinimized():
                self._gone()
                return
            found = self.place(self.target)
            if not found or found[2] is not self.highlight:
                self._gone()
                return
            self.dst = found[0]

        else:
            found = self.place(self.target, self.born)
            start = self.place(self.source, self.left)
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
        self.update()

    def stop(self):
        self._fading(None)
        if self.ending or not self.isVisible() or self.part < .97 or not self.born.cells:
            self._gone()
            return
        pane = self.owner._pane(os.path.dirname(self.target))
        if pane is None:
            self._gone()
            return
        self.ending = True
        self.highlight = pane.view
        self.highlight.leaving = self.highlight.leaving | {self.target}
        self.highlight.viewport().update()

    def _gone(self):
        if self._closed:
            return
        self._closed = True
        if self.highlight is not None:
            self.highlight.leaving = self.highlight.leaving - {self.target}
            self.highlight.viewport().update()
            self.highlight = None
        super()._gone()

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
        if self.left and self.left.shape and self.whole and not self.ending:
            self.left.paint(p, self.src, fill)
        if self.seen:
            self.born.paint(p, self.dst, drain)
        a, b = self.src.center(), self.dst.center()
        width, height = self.width(), self.height()
        size = min(120., height * .25)
        vertical = abs(a.y() - b.y()) > abs(a.x() - b.x())
        x0, y0 = semicircle(a, b, 0, width, height, size)
        x1, y1 = semicircle(a, b, 1, width, height, size)
        radius = min(TUBE_RADIUS, math.hypot(x1 - x0, y1 - y0) * .12)
        palette = self.shades or DUNE
        bins = [QPolygonF() for _ in range(2 * len(palette))]
        span = abs(y1 - y0) if vertical else abs(x1 - x0)
        sign = 1 if (y1 > y0 if vertical else x1 > x0) else -1
        offset = max(0., self.t - self.ended - 1.35) / 2.35
        for i, (q, x, y, u, v, r, phase) in enumerate(self.particles):
            if q >= fill:
                continue
            z = (fill - q + offset) % 1. + drain
            if z >= 1.:
                continue
            angle = math.pi * z
            spin = math.tau * (5.6 * z - .72 * self.t) + phase + .36 * math.sin(18 * z - 5 * self.t)
            depth = math.sin(spin)
            across = radius * r * math.cos(spin)
            along = radius * r * depth * .25
            arc = span * .5 + across
            du = sign * (-arc * math.cos(angle) + along * math.sin(angle))
            dv = arc * math.sin(angle) + along * math.cos(angle)
            px = (x0 + x1) / 2 + (dv if vertical else du)
            py = (y0 + y1) / 2 + (du if vertical else dv)
            k = smooth(min(z, 1 - z) * 12)
            if z < .5:
                ix, iy = a.x() + x * self.src.width(), a.y() + y * self.src.height()
            else:
                ix, iy = b.x() + u * self.dst.width(), b.y() + v * self.dst.height()
            bins[i % len(palette) + (len(palette) if depth > 0 else 0)].append(
                QPointF(ix + (px - ix) * k, iy + (py - iy) * k))
        # A sűrűbb örvénykarokban a szemcsék fénye összeadódik.
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        for i, points in enumerate(bins):
            glow = QColor(palette[i % len(palette)])
            glow.setAlpha(17)
            p.setPen(QPen(glow, 4.5, cap=Qt.PenCapStyle.RoundCap))
            p.drawPoints(points)
            front = i >= len(palette)
            color = QColor(palette[i % len(palette)])
            color.setAlpha(222 if front else 95)
            p.setPen(QPen(color, 1.95 if front else 1.35, cap=Qt.PenCapStyle.RoundCap))
            p.drawPoints(points)
        p.end()


class ForgoszelProba(Forgoszel):
    finished = pyqtSignal()

    @classmethod
    def play(cls, window, center, how, sound=True, shades=(), tube=True):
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

    def paintEvent(self, event):
        if self.left is None:
            painter = QPainter(self)
            painter.drawPixmap(self.src, self.born.pix)
            painter.end()
        super().paintEvent(event)

    def stop(self):
        if not self._closed:
            self._gone()
            self.finished.emit()
