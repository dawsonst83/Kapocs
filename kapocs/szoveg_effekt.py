"""Szétcsúszó szöveg az élő beszélgetésben: ugyanaz a csíkos hatás, mint a Kapocs megnyitásakor (intro.py),
de csak az üzenet szövegének helyén – megjelenéskor összeáll, eltűnéskor szétesik és elhalványul."""
import math
import os
import random

from . import felulet
from PyQt6 import sip
from PyQt6.QtCore import QElapsedTimer, QPoint, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QSizePolicy, QWidget

DURATION_MS = 900
RESEED_MS = 180


def enabled():
    return not os.environ.get("KAPOCS_NO_INTRO")


def strips(height, rnd):
    out, y = [], 0
    while y < height:
        h = min(rnd.randint(2, 8), height - y)
        out.append((y, h, rnd.random() * 2 - 1))
        y += h
    return out


class _Torn(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.rnd = random.Random()
        self.clock = QElapsedTimer()
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self._tick)
        self.bands, self.seeded = [], -RESEED_MS
        self.q = 0.0

    def begin(self):
        self.clock.start()
        self.timer.start()

    def _tick(self):
        now = self.clock.elapsed() * felulet.speed()
        self.q = min(1.0, now / DURATION_MS)
        if now - self.seeded >= RESEED_MS:
            self.seeded = now
            self.bands = []
        if self.q >= 1:
            self.timer.stop()
            self.done()
            return
        self.update()

    def draw(self, p, pixmap, rect, strength, opacity):
        if not self.bands:
            self.bands = strips(rect.height(), self.rnd)
        ratio = pixmap.devicePixelRatio() or 1.0
        reach = min(160.0, rect.width() * 0.45) * strength
        p.save()
        p.setClipRect(rect)
        p.setOpacity(opacity)
        for y, h, level in self.bands:
            p.drawPixmap(QRectF(rect.x() + level * reach, rect.y() + y, rect.width(), h), pixmap,
                         QRectF(0, y * ratio, rect.width() * ratio, h * ratio))
        p.restore()


class TextIn(_Torn):
    """A friss üzenet szövege fölött: csíkokból áll össze."""

    def __init__(self, label, color):
        super().__init__(label.parentWidget())
        self.label, self.color, self.pixmap = label, QColor(color), None
        self._place()
        self.show()
        self.raise_()
        QTimer.singleShot(40, self._start)             # az elrendezés után

    def _place(self):
        self.setGeometry(self.label.geometry())

    def _start(self):
        if sip.isdeleted(self) or sip.isdeleted(self.label):
            return
        if not self.label.isVisible() or self.label.width() < 4:
            self.done()
            return
        self._place()
        self.raise_()
        self.pixmap = self.label.grab()
        self.begin()

    def done(self):
        self.hide()
        self.deleteLater()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), self.color)             # addig a kész szöveg ne látsszon
        if self.pixmap is not None:
            self.draw(p, self.pixmap, self.rect(), math.pow(1 - self.q, 1.4), min(1.0, 0.25 + self.q * 1.5))


class TextOut(_Torn):
    """A már törölt üzenet helyén marad egy pillanatra; csak a képe, az üzenet maga nem."""

    def __init__(self, line, label, color):
        super().__init__(line.parentWidget())
        self.color = QColor(color)
        self.area = QRect(label.mapTo(line, QPoint()), label.size())
        self.frame = line.grab()
        self.pixmap = label.grab()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(line.height())

    def done(self):
        self.frame = self.pixmap = None
        self.hide()
        self.deleteLater()

    def paintEvent(self, _event):
        if self.frame is None:
            return
        p = QPainter(self)
        fade = 1.0 if self.q < 0.6 else (1 - self.q) / 0.4
        p.setOpacity(fade)
        p.drawPixmap(0, 0, self.frame)
        p.fillRect(self.area, self.color)
        self.draw(p, self.pixmap, self.area, math.pow(self.q, 1.4), fade * (1 - self.q * 0.5))
