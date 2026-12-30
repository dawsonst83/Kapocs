"""A bal sáv nevei: rámutatáskor a gomb jobbra megnyúlik, amíg a teljes neve olvasható (mint a fájloknál, nevsav.py).
Ha a sáv keskeny marad, a felette és az alatta lévő ikon neve is megjelenik, 50%-ban áttetszően."""

from PyQt6.QtCore import QEasingCurve, QPoint, QRectF, Qt, QVariantAnimation
from PyQt6.QtGui import QColor, QLinearGradient, QPainter
from PyQt6.QtWidgets import QWidget

from . import felulet
from .common import icon_style, on_dark


class SideName(QWidget):
    """A megnyúlt gomb képe saját rétegen, így a sávon túl, a megnyitott programok fölött is látszik.
    Az egér átmegy rajta: a kattintást és a húzást továbbra is a gomb kapja."""

    def __init__(self, button, width, near=False):
        super().__init__(button.window(), Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.WindowTransparentForInput)
        for attribute in (Qt.WidgetAttribute.WA_TranslucentBackground, Qt.WidgetAttribute.WA_ShowWithoutActivating,
                          Qt.WidgetAttribute.WA_TransparentForMouseEvents):
            self.setAttribute(attribute)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.button, self.reach, self.near = button, button.width(), near      # near: egy szomszéd halvány neve
        self.setFixedSize(width, button.height())
        self.move(button.mapToGlobal(QPoint(0, 0)))
        self.grow = QVariantAnimation(self)
        self.grow.setDuration(felulet.duration(145))
        self.grow.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.grow.setStartValue(self.reach)
        self.grow.setEndValue(width)
        self.grow.valueChanged.connect(self._reach)
        self.show()
        self.grow.start()

    def _reach(self, width):
        self.reach = int(width)
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if icon_style() == "liquid":                         # a gomb üvege áttetsző: alatta ne látsszon át a lap szövege
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#1e4968" if on_dark() else "#d5eefa"))
            p.drawRoundedRect(QRectF(0, 0, self.reach, self.height()).adjusted(1.5, 2.5, -1.5, -2.5), 10, 10)
        self.button.paint_row(p, self.reach, not self.near)
        if self.near:                                        # az ikon éles marad, csak a név és a lapja áttetsző
            veil = QLinearGradient(self.button.width() - 8, 0, self.button.width() + 4, 0)
            veil.setColorAt(0, QColor(0, 0, 0, 255))
            veil.setColorAt(1, QColor(0, 0, 0, 128))
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
            p.fillRect(self.rect(), veil)
        p.end()
