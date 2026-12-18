"""A Kapocs asztali üvegfelületei."""

from PyQt6.QtCore import QRectF, Qt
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
        dark = ablak.on_dark()
        tint.setColorAt(0, ablak.glass_color(53, 56, 76, 195, solid=True) if dark else ablak.glass_color(255, 250, 246, 184, solid=True))
        tint.setColorAt(1, ablak.glass_color(14, 17, 26, 169, solid=True) if dark else ablak.glass_color(255, 240, 240, 144, solid=True))
        if ablak.crystal()["strength"] > 0 and getattr(self.window(), "on_home", lambda: False)():
            # a Kezdőlap kártyái fölé nyílik: a feliratuk ne üssön át rajta (a többi oldal a sáv alatt nem rajzol)
            for at, color in tint.stops():
                color.setAlpha(236)
                tint.setColorAt(at, color)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(tint)
        painter.setPen(Qt.PenStyle.NoPen if ablak.crystal()["strength"] > 0 else QPen(QColor(230, 229, 255, 150), 1.4))
        painter.drawRoundedRect(rect, 14, 14)
        painter.end()
        ablak.paint_crystal(self, rect.adjusted(-0.5, -0.5, 0.5, 0.5))


class TransparentDesktopCentral(ablak.GlassCentral):
    transparent_home = False
    page_boundary = None

    def paintEvent(self, event):
        if self.transparent_home:
            # Az áttetsző kártyák alól magunk töröljük az előző képet. Ha ezt a rendszerre bízzuk,
            # görgetéskor a régi tartalom szellemképként ott maradhat a következő frissítésig.
            painter = QPainter(self)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            painter.fillRect(event.rect(), Qt.GlobalColor.transparent)     # a rajzoló az érintett részre van vágva
            painter.end()
            return
        if self.enabled and self.page_boundary is None:
            super().paintEvent(event)
            return
        painter = QPainter(self)
        if self.page_boundary is not None:
            painter.setClipRect(0, 0, self.page_boundary, self.height())
        if self.enabled:
            painter.drawPixmap(0, 0, self.background())
        else:
            painter.fillRect(event.rect(), self.palette().window())
