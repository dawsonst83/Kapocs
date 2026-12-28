"""A Kapocs asztali üvegfelületei."""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPainter

from kapocs import ablak


class DesktopSidebar(ablak.GlassSidebar):
    """Az asztali és ablakos mód ugyanazt az áttetsző sávot használja."""


class TransparentDesktopCentral(ablak.GlassCentral):
    transparent_home = False
    page_boundary = None
    desktop_wall = None

    def _shows_background(self):
        return self.enabled and not self.transparent_home

    def paintEvent(self, event):
        if self.transparent_home:
            # Az áttetsző kártyák alól magunk töröljük az előző képet. Ha ezt a rendszerre bízzuk,
            # görgetéskor a régi tartalom szellemképként ott maradhat a következő frissítésig.
            painter = QPainter(self)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            painter.fillRect(event.rect(), Qt.GlobalColor.transparent)     # a rajzoló az érintett részre van vágva
            if self.desktop_wall is not None:
                painter.drawPixmap(-self.mapTo(self.window(), self.rect().topLeft()), self.desktop_wall)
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
