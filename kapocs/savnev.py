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

    def __init__(self, button, width):
        super().__init__(button.window(), Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint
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
        self.grow.setDuration(felulet.duration(220 if button.names_alone else 145))
        self.grow.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.grow.setStartValue(float(self.reach))
        self.grow.setEndValue(float(width))
        self.grow.valueChanged.connect(self._reach)
        self.show()
        self.grow.start()

    def retract(self):
        if self.closing:
            return
        self.closing = True
        self.grow.stop()
        self.start_opacity = self.opacity
        self.grow.setDuration(felulet.duration(180))
        self.grow.setStartValue(float(self.reach))
        self.grow.setEndValue(float(self.button.width()))
        self.grow.finished.connect(self.button._hide_whole)
        self.grow.start()

    def _reach(self, width):
        t = self.grow.currentTime() / self.grow.duration()
        self.opacity = self.start_opacity * (1 - t) if self.closing else min(1., t * 220 / 150)

        self.reach = int(width)
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if icon_style() == "liquid":                         # a gomb üvege áttetsző: alatta ne látsszon át a lap szövege
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#1e4968" if on_dark() else "#d5eefa"))
            p.drawRoundedRect(QRectF(0, 0, self.reach, self.height()).adjusted(1.5, 2.5, -1.5, -2.5), 10, 10)
        self.button.paint_row(p, self.reach, True, self.opacity if self.button.names_alone else 1.)
        p.end()
