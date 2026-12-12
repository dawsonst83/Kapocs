"""A Kapocs asztali üvegfelületei."""

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPen

from kapocs import ablak


class DesktopSidebar(ablak.GlassSidebar):
    def paintEvent(self, event):
        if not self.glass or self.width() <= ablak.SIDE_NARROW:
            super().paintEvent(event)
            return
        rect = QRectF(self.rect()).adjusted(4.5, 8.5, -4.5, -8.5)
        if rect.isEmpty():
            return
        tint = QLinearGradient(rect.topLeft(), rect.bottomRight())
        dark = ablak.is_dark()
        tint.setColorAt(0, QColor(53, 56, 76, 195) if dark else QColor(255, 250, 246, 184))
        tint.setColorAt(1, QColor(14, 17, 26, 169) if dark else QColor(255, 240, 240, 144))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(tint)
        painter.setPen(QPen(QColor(230, 229, 255, 150), 1.4))
        painter.drawRoundedRect(rect, 14, 14)


class TransparentDesktopCentral(ablak.GlassCentral):
    transparent_home = False

    def paintEvent(self, event):
        if self.transparent_home:
            return
        if self.enabled:
            super().paintEvent(event)
        else:
            painter = QPainter(self)
            painter.fillRect(event.rect(), self.palette().window())
