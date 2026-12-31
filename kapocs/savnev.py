"""A bal sáv nevei: rámutatáskor a gomb jobbra megnyúlik, amíg a teljes neve olvasható (mint a fájloknál, nevsav.py).
"""

from PyQt6.QtCore import QEasingCurve, QPoint, QRectF, Qt, QVariantAnimation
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
        self.grow = QVariantAnimation(self)
        self.grow.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.grow.valueChanged.connect(self._step)
        self.grow.finished.connect(self._done)
        self.level = None
        self.set_level(level)
        self.show()

    def set_level(self, level):
        if self.level == level:
            return
        self.grow.stop()
        self.level = level
        self.closing = not level
        self.start_width, self.start_opacity = self.reach, self.opacity
        base = self.button.width()
        self.end_width = self.width() if level == 1 else base
        if 0 < level < 1:
            self.end_width = min(self.width(), max(base + round((self.width() - base) * .83),
                                                   base + self.button._name_width(True) + 10))
        self.grow.setDuration(felulet.duration(165 if level else 145))
        self.grow.setStartValue(0.)
        self.grow.setEndValue(1.)
        self.grow.start()

    def retract(self):
        self.set_level(0.)

    def _done(self):
        if self.closing:
            self.button._hide_whole()

    def _step(self, t):
        self.reach = round(self.start_width + t * (self.end_width - self.start_width))
        self.opacity = self.level if t >= 1 else self.start_opacity + t * (self.level - self.start_opacity)
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self.opacity)
        if icon_style() == "liquid":                         # a gomb üvege áttetsző: alatta ne látsszon át a lap szövege
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#1e4968" if on_dark() else "#d5eefa"))
            p.drawRoundedRect(QRectF(0, 0, self.reach, self.height()).adjusted(1.5, 2.5, -1.5, -2.5), 10, 10)
        self.button.paint_row(p, self.reach, True)
        p.end()
