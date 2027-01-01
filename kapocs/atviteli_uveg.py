"""A fájlátvitel tényleges határáig épülő üveg, közös a kártyákon és a sávokon."""
from math import sin, pi
from time import monotonic

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import QProgressBar

from . import felulet

OPTIONS = (("rate", "Áramlás sebessége", 100, 25, 200),
           ("density", "Szemcsék mennyisége", 100, 10, 200),
           ("opacity", "Üveg fedése", 55, 0, 100),
           ("glint", "Perem fénye", 75, 0, 100))
PALETTES = {"bolt": ("#78daff", "#ffffff"), "ember": ("#ff7124", "#ffd273"),
            "strands": ("#86beff", "#e7bbff"), "stream": ("#00e7ed", "#ffd568"),
            "aurora": ("#69ffbe", "#78cdff", "#c79cff"), "mesh": ("#40f7ef", "#cd9aff")}


def values(settings):
    result = []
    for key, _, default, low, high in OPTIONS:
        try:
            n = int(settings.value("transfer/" + key, default)) if settings is not None else default
        except (ValueError, TypeError):
            n = default
        result.append(max(low, min(high, n)))
    return result


def enabled(ctrl):
    return not hasattr(ctrl, "opt") or ctrl.opt("transfer_glass", True)


def grains(p, edge, w, h, phase, style, shades, density):
    from .homokaram import GRAINS, GOLD, fine_sand
    colors = shades or PALETTES.get(style, GOLD)
    span = w - edge
    bins = [QPolygonF() for _ in range(2 * len(colors))]
    # A mozgás utolsó szakaszán a szem a peremhez tapad, majd beleolvad.
    count = min(1100, round((30 + span * min(h, 120) / 135) * density))
    if style in ("mesh", "strands", "aurora", "stream", "bolt"):
        for i in range(5 if style != "bolt" else 2):
            line = QPolygonF()
            for j in range(49):
                u = j / 48
                wave = 7*u - phase*3 + i*1.25
                y = .5 + .31*sin(wave)*u
                if style == "mesh":
                    y = .5 + .34*sin(17*u + phase + i*1.25)
                elif style == "strands":
                    y = .16 + .17*i + .08*sin(wave)
                elif style == "bolt":
                    y = .5 + .23*sin(j*77 + int(phase*10)*5 + i) * sin(pi*u)
                elif style == "stream":
                    y = .5 + .17*sin(12*u-phase*3+i*.3)
                line.append(QPointF(edge + u*span, h*y))
            color = QColor(colors[i % len(colors)])
            color.setAlpha(96 if style == "bolt" else 60)
            p.setPen(QPen(color, 1.2 if style != "aurora" else max(2., h*.055)))
            p.drawPolyline(line)
    for i, (start, speed, scatter, angle, size) in enumerate(GRAINS[:count]):
        t = (start + phase*speed) % 1
        u = max(0., 1 - t/.89)
        x = edge + u*span if u else edge + 2*sin((t-.89)*pi/.11) - 1
        y = .5 + scatter*.48 + .11*sin(8*u - phase*3 + angle)
        if style == "tube":
            y = .5 + .19*scatter
        elif style in ("whirl", "vortex"):
            y = .5 + (.12 + .32*u)*sin(phase*5 + u*(12 if style == "whirl" else 24) + angle)
        elif style == "wind":
            y = .5 + .23*sin(5*u-phase*2) + .25*scatter
        elif style == "ember":
            y += u*.46 - .24
        if 0 < y < 1:
            bins[i % len(colors) + (len(colors) if size > .77 or not u else 0)].append(QPointF(x, y*h))
    fine_sand(p, bins, colors, .85)
    p.setPen(Qt.PenStyle.NoPen)
    for i, points in enumerate(bins[len(colors):]):
        c = QColor(colors[i]).lighter(135)
        c.setAlpha(185)
        p.setBrush(c)
        for point in points:
            radius = 1.35 if point.x() < edge + 3 else .95
            p.drawEllipse(point, radius, radius)


class Flow:
    def __init__(self, widget, ctrl):
        self.widget, self.ctrl = widget, ctrl
        self.timer = QTimer(widget, interval=40)
        self.timer.timeout.connect(self.tick)
        self.last = None
        self.partial = False
        self.flash = -1.
        self.changed = self.started = monotonic()
        self.preview = None
        self.config = None
        self.refresh = 0

    def tick(self):
        if not self.widget.isVisible() or self.widget.visibleRegion().isEmpty():
            self.timer.stop()
        else:
            self.widget.update()

    def paint(self, p, shape, edge, active, token, speed=None):
        w, h = self.widget.width(), self.widget.height()
        now = monotonic()
        if token != self.last:
            self.last, self.changed = token, now
        if self.preview:
            style, colors, options = self.preview()
        else:
            if self.config is None or now >= self.refresh:
                from .porszallas import dust_style, chosen
                self.config = dust_style(self.ctrl), chosen(self.ctrl), values(getattr(self.ctrl, "settings", None))
                self.refresh = now + .6
            style, colors, options = self.config
        rate, density, opacity, glint = options
        moving = (active and 0 < edge < w and not felulet.quiet_motion()
                  and (self.preview or now - self.changed < 4))
        if self.partial and edge >= w:
            self.flash = now
        self.partial = 0 < edge < w
        flashing = edge >= w and now - self.flash < .55 and not felulet.quiet_motion()
        if (moving or flashing) and self.widget.isVisible():
            if not self.timer.isActive():
                self.timer.start()
        else:
            self.timer.stop()
        if edge <= 0 or w <= 1:
            return
        p.save()
        p.setClipPath(shape, Qt.ClipOperation.IntersectClip)
        glass = QLinearGradient(0, 0, 0, h)
        for pos, alpha in ((0., 2.2), (.22, .65), (.58, .08), (.95, .45), (1., 1.6)):
            glass.setColorAt(pos, QColor(241, 252, 255, round(alpha*opacity)))
        p.fillRect(QRectF(0, 0, edge, h), glass)
        if flashing:
            progress = (now-self.flash)/.55
            p.fillPath(shape, QColor(246, 254, 255, round(glint*sin(pi*progress))))
        if edge < w:
            depth = min(edge, h*.56, 68.)
            light = QLinearGradient(edge-depth, 0, edge, 0)
            for pos, alpha in ((0., 0.), (.72, .6), (.96, 1.4), (1., 2.5)):
                light.setColorAt(pos, QColor(248, 253, 255, round(alpha*glint)))
            p.fillRect(QRectF(edge-depth, 0, depth, h), light)
            if moving:
                strength = 1 if speed is None else .45 + min(1., max(0., speed)/2000000)**.4
                grains(p, edge, w, h, (now-self.started)*felulet.speed()*rate/100,
                       style, colors, density*strength/100)
            p.fillRect(QRectF(edge-1, 0, 1.5, h), QColor(255, 255, 255, round(2.5*glint)))
        p.restore()

    def track(self, percent, active, token, text=""):
        p = QPainter(self.widget)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.widget.rect())
        shape = QPainterPath()
        radius = min(10., r.height()/2)
        shape.addRoundedRect(r, radius, radius)
        p.fillPath(shape, QColor(21, 33, 54, 185))
        edge = r.width()*max(0., min(percent, 100.))/100
        p.save()
        p.setClipPath(shape)
        tint = self.widget.palette().highlight().color()
        tint.setAlpha(180)
        p.fillRect(QRectF(0, 0, edge, r.height()), tint)
        p.restore()
        self.paint(p, shape, edge, active, token)
        if text:
            if r.height() >= 26:
                tw = p.fontMetrics().horizontalAdvance(text) + 18
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(12, 24, 42, 155))
                p.drawRoundedRect(QRectF((r.width()-tw)/2, r.height()/2-11, tw, 22), 11, 11)
            p.setPen(QColor(0, 0, 0, 175))
            p.drawText(r.translated(0, 1), Qt.AlignmentFlag.AlignCenter, text)
            p.setPen(Qt.GlobalColor.white)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
        p.end()


class TransferBar(QProgressBar):
    def __init__(self, ctrl):
        super().__init__()
        self.flow = Flow(self, ctrl)
        self.active = True
        self.completed_bytes = None

    def transferred(self, done):
        # A kerekített százalék lassú átvitelkor percekig azonos maradhat.
        if self.completed_bytes != done:
            self.completed_bytes = done
            self.update()

    def paintEvent(self, event):
        span = self.maximum() - self.minimum()
        if span <= 0 or (not self.flow.preview and not enabled(self.flow.ctrl)):
            self.flow.timer.stop()
            return super().paintEvent(event)
        percent = 100 * (self.value() - self.minimum()) / span
        self.flow.track(percent, self.active, (self.value(), self.completed_bytes), self.text() if self.isTextVisible() else "")
