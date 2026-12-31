"""A bal sáv nevei: rámutatáskor a gomb jobbra megnyúlik, amíg a teljes neve olvasható (mint a fájloknál, nevsav.py).
"""

from PyQt6.QtCore import QElapsedTimer, QPoint, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QWidget

from . import felulet
from .common import icon_style, on_dark


class SideName(QWidget):
    """A megnyúlt gomb képe saját rétegen, így a sávon túl, a megnyitott programok fölött is látszik.
    Az egér átmegy rajta: a kattintást és a húzást továbbra is a gomb kapja."""

    def __init__(self, button, width, level=1.):
        super().__init__(button, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.WindowTransparentForInput)
        for attribute in (Qt.WidgetAttribute.WA_TranslucentBackground, Qt.WidgetAttribute.WA_ShowWithoutActivating,
                          Qt.WidgetAttribute.WA_TransparentForMouseEvents):
            self.setAttribute(attribute)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.button, self.reach = button, button.width()
        self.closing = False
        self.opacity = 0.
        self.setFixedSize(width, button.height())
        self.move(button.mapToGlobal(QPoint(0, 0)))
        self.grow = QTimer(self, interval=16, timerType=Qt.TimerType.PreciseTimer)
        self.clock = QElapsedTimer()
        self.grow.timeout.connect(self._step)
        self.level = None
        self.set_level(level)
        self.show()

    def set_level(self, level):
        if self.level == level:
            return
        self.level = level
        self.closing = not level
        base = self.button.width()
        middle = min(self.width(), max(base + (self.width() - base) * .83,
                                       base + self.button._name_width(True) + 10))
        if level <= .46:
            self.end_width = base + (middle - base) * level / .46
        else:
            self.end_width = middle + (self.width() - middle) * (level - .46) / .54
        self.duration = felulet.duration(165 if level else 145)
        if not self.grow.isActive():
            self.clock.start()
            self.grow.start()

    def retract(self):
        self.set_level(0.)

    def _step(self):
        t = 1 - .01 ** (self.clock.restart() / self.duration)
        self.reach += t * (self.end_width - self.reach)
        self.opacity += t * (self.level - self.opacity)
        if abs(self.level - self.opacity) < .01 and abs(self.end_width - self.reach) < 1:
            self.grow.stop()
            self.reach, self.opacity = self.end_width, self.level
            if self.closing:
                self.button._hide_whole()
                return
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self.opacity)
        if icon_style() == "liquid":                         # a gomb üvege áttetsző: alatta ne látsszon át a lap szövege
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#1e4968" if on_dark() else "#d5eefa"))
            p.drawRoundedRect(QRectF(0, 0, self.reach, self.height()).adjusted(1.5, 2.5, -1.5, -2.5), 10, 10)
        self.button.paint_row(p, round(self.reach), True)
        p.end()
