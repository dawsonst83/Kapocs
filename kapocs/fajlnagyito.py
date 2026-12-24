"""Nagyító előnézet: ha az egér egy ideig egy fájl ikonján áll, az ikon üvege kinyílik, és felnagyítva
belelátni a fájlba. Az egeret az ikonon mozgatva a nagyító bejárja a képet vagy az oldalt.

Kép, videó, PDF és szöveg. Csak olvas, háttérszálon; amiről nincs mit mutatni, annál nem nyílik ki."""
import math
import os
import time

from PyQt6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, QSize, Qt, QThreadPool, QTimer
from PyQt6.QtGui import (QColor, QFont, QFontMetrics, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
                         QRadialGradient)
from PyQt6.QtWidgets import QWidget

from . import felulet, nevsav
from .common import icon_style
from .fajlpanelek import _Signals, _Task

WAIT = 850                                     # ezredmásodperc, amíg az egérnek a fájlon kell állnia
SIZE = QSize(286, 304)                         # a kinyílt nagyító
EDGE = 14                                      # körülötte ennyi hely az árnyéknak
LOAD = QSize(1100, 1300)                       # ekkora kép töltődik be hozzá
WRAP = int(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft) | int(Qt.TextFlag.TextWordWrap)


def covering(size, window, zoom) -> QSize:
    """A tartalom mérete: kitölti az ablakot, és zoom-szor nagyobb nála, hogy legyen mit bejárni."""
    k = max(window.width() / max(1, size.width()), window.height() / max(1, size.height())) * zoom
    return QSize(round(size.width() * k), round(size.height() * k))


class GlassLens(QWidget):
    """A két panel közös nagyítója; az egérnek átlátszó, így az ikon alatta kattintható marad."""
    def __init__(self, page, light):
        super().__init__(page)
        self.page, self.light = page, light
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.resize(SIZE.width() + 2 * EDGE, SIZE.height() + 2 * EDGE)
        self.path, self.token, self.content, self.span = "", 0, None, QSize()
        self.box = QRect()                                   # az ikon helye a fő oldalon
        self.k = self.speed = self.want = 0.0
        self.look, self.aim = QPointF(.5, .5), QPointF(.5, .5)      # a tartalom melyik része látszik (0–1)
        self.spot, self.top = QPointF(.5, .5), None          # top: innen számít a lefelé haladás
        self.last = 0.0
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.signals = _Signals(self)
        self.signals.ready.connect(self._loaded)
        self.delay = QTimer(self, singleShot=True, interval=WAIT)
        self.delay.timeout.connect(self._load)
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self.step)
        self.hide()

    def over(self, path, box, spot):
        """Az egér a fájl ikonján van; spot: a helye az oldalon."""
        if path != self.path:
            self.shut()
            self.path, self.box = path, box
            self.delay.start()
        self.spot = QPointF(max(0.0, min(1.0, (spot.x() - box.left()) / max(1, box.width()))),
                            max(0.0, min(1.0, (spot.y() - box.top()) / max(1, box.height()))))
        self._point()
        if self.want:
            self._wake()

    def _point(self):
        """Képnél az egér helye dönt; szöveg és PDF a tetején kezdődik, és lefelé mozdulva halad."""
        self.aim = QPointF(self.spot)
        if self.top is not None:
            if self.spot.y() < self.top:                     # följebb ment: onnan számítva halad újra lefelé
                self.top = self.spot.y()
            self.aim.setY(min(1.0, (self.spot.y() - self.top) * 1.9))

    def _load(self):
        if self.path and self.light.on("fLens"):
            self.token += 1
            self.pool.clear()
            self.pool.start(_Task(self.token, self.path, LOAD, self.signals))

    def _loaded(self, token, path, result, _info):
        if token != self.token or path != self.path or result is None:
            return
        if isinstance(result, QImage):
            self.content = QPixmap.fromImage(result)
            pdf = path.lower().endswith(".pdf")
            self.span = covering(self.content.size(), SIZE, 1.8 if pdf else 1.7)
            self.top = self.spot.y() if pdf else None
        else:
            result = self.content = result.head()
            self.top = self.spot.y()
            tall = QFontMetrics(self._font()).boundingRect(QRect(0, 0, SIZE.width() - 40, 100000), WRAP, result)
            self.span = QSize(SIZE.width(), max(SIZE.height(), tall.height() + 44))
        self._point()
        area = self.page.panes_rect()
        center = self.box.center()
        x = max(area.left(), min(area.right() - self.width(), center.x() - self.width() // 2))
        y = max(area.top(), min(area.bottom() - self.height(), center.y() - self.height() // 2))
        self.origin = QPointF(center.x() - x, center.y() - y)       # innen nyílik ki
        self.move(x, y)
        self.k = self.speed = 0.0
        self.want, self.look = 1.0, QPointF(self.aim)
        self.show()
        self.raise_()
        self._wake()

    def shut(self, now=False):
        self.delay.stop()
        self.token += 1                                      # a még készülő előnézet már nem kell
        self.path, self.want, self.top = "", 0.0, None
        if now or not self.isVisible() or felulet.quiet_motion():
            self.timer.stop()
            self.k, self.content = 0.0, None
            self.hide()
        else:
            self._wake()

    def _wake(self):
        if not self.timer.isActive():
            self.last = time.monotonic()
            self.timer.start()

    def step(self):
        now = time.monotonic()
        gone, self.last = min(.033, now - self.last), now
        if felulet.quiet_motion():
            self.k, self.speed, self.look = self.want, 0.0, QPointF(self.aim)
        elif self.want:
            for _ in range(4):                               # nyíláskor kicsit túllendül, mint a rugó
                h = gone / 4
                self.speed += (230 * (1 - self.k) - 21 * self.speed) * h
                self.k += self.speed * h
            self.look += (self.aim - self.look) * (1 - math.exp(-gone * 9))
        else:
            self.k *= math.exp(-gone * 16)
        if not self.want and self.k < .03:
            self.shut(now=True)
            return
        way = self.aim - self.look
        if self.want and abs(1 - self.k) < .002 and abs(self.speed) < .02 and abs(way.x()) + abs(way.y()) < .002:
            self.k, self.speed = 1.0, 0.0
            self.timer.stop()
        self.update()

    def _font(self):
        font = QFont("monospace")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPixelSize(13)
        return font

    def paintEvent(self, _event):
        if self.content is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        k = max(.02, self.k)
        full = QPointF(self.width() / 2, self.height() / 2)
        size = .28 + .72 * k
        w, h = SIZE.width() * size, SIZE.height() * size
        center = self.origin + (full - self.origin) * min(1.0, k)
        lens = QRectF(center.x() - w / 2, center.y() - h / 2, w, h)
        rounding = min(w, h) * (.46 - .385 * min(1.0, k))
        shape = QPainterPath()
        shape.addRoundedRect(lens, rounding, rounding)
        p.setOpacity(min(1.0, k * 2.4))
        for grow, alpha in ((11, 16), (7, 26), (3, 40)):     # puha árnyék
            shade = QPainterPath()
            shade.addRoundedRect(lens.adjusted(-grow, -grow + 5, grow, grow + 3), rounding + grow, rounding + grow)
            p.fillPath(shade, QColor(0, 18, 30, alpha))
        p.fillPath(shape, QColor(14, 50, 68, 250))
        p.save()
        p.setClipPath(shape)
        span = QRectF(0, 0, self.span.width() * size, self.span.height() * size)
        span.moveTopLeft(QPointF(lens.left() - (span.width() - w) * self.look.x(),
                                 lens.top() - (span.height() - h) * self.look.y()))
        if isinstance(self.content, QPixmap):
            p.drawPixmap(span, self.content, QRectF(self.content.rect()))
        else:
            p.translate(span.topLeft())
            p.scale(size, size)
            p.setFont(self._font())
            p.setPen(QColor("#f2fdff"))
            p.drawText(QRect(20, 20, self.span.width() - 40, self.span.height()), WRAP, self.content)
        p.restore()
        # az üveg fényei és pereme
        for spot, reach, squash, alpha in ((QPointF(lens.left() + w * .28, lens.top() + h * .02), w * .62, .42, 95),
                                           (QPointF(lens.left() + w * .74, lens.bottom()), w * .5, .3, 70)):
            p.save()
            p.setClipPath(shape)
            p.translate(spot)
            p.scale(1, squash)
            shine = QRadialGradient(QPointF(0, 0), reach)
            shine.setColorAt(0, QColor(255, 255, 255, alpha))
            shine.setColorAt(.8, QColor(255, 255, 255, 0))
            p.fillRect(QRectF(-reach, -reach, 2 * reach, 2 * reach), shine)
            p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(200, 238, 248, 60), 7))
        p.drawRoundedRect(lens.adjusted(4, 4, -4, -4), max(1.0, rounding - 4), max(1.0, rounding - 4))
        rim = QLinearGradient(lens.topLeft(), lens.bottomRight())
        for at, alpha in ((0, 255), (.5, 190), (1, 240)):
            rim.setColorAt(at, QColor(240, 252, 255, alpha))
        p.setPen(QPen(rim, 2))
        p.drawRoundedRect(lens.adjusted(1, 1, -1, -1), rounding, rounding)
        p.end()


class LensWatch(QObject):
    """Egy panel ikonnézetének egere."""
    def __init__(self, pane, lens):
        super().__init__(pane)
        self.pane, self.lens, self.view = pane, lens, pane.icons
        self.view.viewport().installEventFilter(self)
        self.view.installEventFilter(self)
        self.view.verticalScrollBar().valueChanged.connect(self._scrolled)

    def _scrolled(self, *_):
        self.lens.shut(now=True)

    def eventFilter(self, obj, event):
        kind = event.type()
        if obj is self.view:
            if kind == QEvent.Type.KeyPress:
                self.lens.shut()
        elif kind == QEvent.Type.MouseMove:
            if event.buttons():
                self.lens.shut(now=True)
            elif self.lens.path or self.lens.light.on("fLens"):
                self._moved(event.position().toPoint())
        elif kind in (QEvent.Type.MouseButtonPress, QEvent.Type.Wheel, QEvent.Type.Hide, QEvent.Type.Resize):
            self.lens.shut(now=True)
        elif kind == QEvent.Type.Leave:
            self.lens.shut()
        return False

    def _moved(self, pos):
        index = self.view.indexAt(pos)
        if index.isValid():
            rect, size = self.view.visualRect(index), self.view.iconSize()
            icon = index.data(Qt.ItemDataRole.DecorationRole)
            if icon_style() == "liquid" and hasattr(icon, "availableSizes"):
                box = nevsav.layout(rect, self.view.fontMetrics(), icon, size.width())[0]
            else:
                box = QRect(rect.center().x() - size.width() // 2, rect.top() + 4, size.width(), size.height())
            path = self.pane.model.filePath(index)
            if box.contains(pos) and (path == self.lens.path or os.path.isfile(path)):
                main = self.pane.main
                port = self.view.viewport()
                self.lens.over(path, QRect(port.mapTo(main, box.topLeft()), box.size()), port.mapTo(main, pos))
                return
        if self.lens.path:
            self.lens.shut()
