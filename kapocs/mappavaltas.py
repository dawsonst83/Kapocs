"""Effekt a Meghajtók böngészésekor: mappa, meghajtó és a Meghajtók lap között.

Az effektek ugyanazok, mint a bal oldali lapoknál (oldalvaltas.py), de egy fájlpanelen belül futnak és gyorsabbak.
Saját effektje és színe van, és ki is kapcsolható."""

import os

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, Qt, QTimer
from PyQt6.QtGui import QContextMenuEvent, QMouseEvent, QPainter, QWheelEvent
from PyQt6.QtWidgets import QApplication
from PyQt6 import sip

from . import felulet
from .nyelv import tr
from .oldalvaltas import EFFECTS, HIDDEN, STYLES, Light, Pane, Way
from .prizma_inditas import snapshot

STYLE_KEY, COLOR_KEY = "glass/slide_files", "glass/slide_files_color"
PACE = 1.8                                                   # böngészés közben ennyiszer gyorsabb, mint a lapoknál
NONE = "none"
CHOICES = ((NONE, "Nincs"), *((key, title) for key, title in STYLES if key != "slide"))


def files_style(settings) -> str:
    """A választott effekt, vagy NONE. Alapból ugyanaz, mint a bal oldali lapoknál."""
    style = str(settings.value(STYLE_KEY, "") or "")
    return style if style in dict(CHOICES) else STYLES[0][0]


def files_light(settings) -> Light:
    from .porszallas import tones
    return Light(tones(str(settings.value(COLOR_KEY, "") or "")))


class PaneEffect:
    """A FilesPage effektje. A váltás előtt leave_view(), utána arrive_view(); az oldalvaltas.Slide a többit innen kérdezi."""
    slide = None                                             # a most futó effekt
    _left = None                                             # az elhagyott tartalom: (képe, mappája, neve)
    effect_shots = 6                                         # a lassan betöltődő mappát futás közben ennyiszer fényképezi le

    def effect_style(self) -> str:
        settings = self.ctrl.settings
        if settings.value("glass/reduced", False, type=bool) or felulet.quiet_motion():
            return ""
        style = files_style(settings)
        return "" if style == NONE else style

    # --- amit az effekt kérdez
    @property
    def card(self):
        return self.frame

    def effect_area(self) -> QRect:
        return QRect(self.frame.mapTo(self, QPoint(0, 0)), self.frame.size())

    def effect_parts(self) -> list:
        """Ami a panel fölött van, de a tartalmához tartozik: a Meghajtók lap."""
        picker = getattr(self.main, "drive_picker", None)
        return [picker] if picker is not None and picker.isVisible() and self.pane() is self else []

    def effect_picture(self):
        pix = snapshot(self.frame, HIDDEN)
        for part in self.effect_parts():
            p = QPainter(pix)
            p.drawPixmap(part.mapTo(self.main, QPoint(0, 0)) - self.frame.mapTo(self.main, QPoint(0, 0)), snapshot(part, HIDDEN))
            p.end()
        return pix

    def effect_state(self) -> tuple:
        """Ami közben változhat a képen; ha ugyanaz, nem kell új fénykép."""
        view, bar = self.view, self.view.verticalScrollBar()
        return (self.model.rowCount(view.rootIndex()), view.currentIndex().row(), bar.value(), bar.maximum(),
                getattr(self, "_news", 0), len(self.effect_parts()))

    def effect_news(self, *_):
        """Elkészült egy előkép."""
        self._news = getattr(self, "_news", 0) + 1

    def effect_done(self):
        picker = getattr(self.main, "drive_picker", None)
        if picker is not None:
            picker.clearMask()
        self.clip_files()

    def effect_hit(self, event) -> bool:
        """A még nem látszó fájlokat érte-e. Ami fölöttük lebeg (előnézet, Kuka, mappafa), az maga intézi a kattintását,
        és onnan továbbjuthat ide is: azt nem szabad még egyszer elküldeni."""
        page, spot = self.main, self.mapTo(self.main, event.position().toPoint())
        under = page.childAt(spot)
        return self.effect_area().contains(event.position().toPoint()) and (under is None or under.isAncestorOf(self.frame))

    def effect_input(self, event):
        """Futás közben kattintott vagy görgetett: az effekt már véget ért, a mozdulat a fájloké."""
        page = self.main                                     # a Meghajtók lap az első panelé, a második fölött is
        spot = self.mapTo(page, event.position().toPoint())
        target = page.childAt(spot)
        if target is None:
            return
        here, there, held = QPointF(target.mapFrom(page, spot)), event.globalPosition(), event.modifiers()
        if event.type() == QEvent.Type.Wheel:
            QApplication.sendEvent(target, QWheelEvent(here, there, event.pixelDelta(), event.angleDelta(), event.buttons(), held,
                                                       event.phase(), event.inverted()))
            return
        for kind, buttons in ((QEvent.Type.MouseButtonPress, event.buttons()), (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
            QApplication.sendEvent(target, QMouseEvent(kind, here, there, event.button(), buttons, held))
        if event.button() == Qt.MouseButton.RightButton:
            QTimer.singleShot(0, lambda: sip.isdeleted(target) or QApplication.sendEvent(
                target, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, here.toPoint(), there.toPoint(), held)))

    # --- a váltás
    def _effect_name(self) -> str:
        if self.effect_parts():
            return tr("Meghajtók")
        path = os.path.normpath(self.current())
        if self.drive is not None and path == os.path.normpath(self.drive.path):
            return self.drive.label
        return os.path.basename(path) or path

    def leave_view(self):
        """Még a váltás előtt: a mostani tartalom képe. Ha már van (a Meghajtók lapról választottak), az marad."""
        if self.slide is not None:
            self.slide.stop()
        window = getattr(self.ctrl, "window", None)
        if (self._left is not None or not self.effect_style() or not self.frame.isVisible() or getattr(self.ctrl, "locked", False)
                or window is None or getattr(window.stack, "slide", None) is not None):
            return
        self._left = self.effect_picture(), os.path.normpath(self.current()), self._effect_name(), bool(self.effect_parts())

    def arrive_view(self, forward=None):
        """Az új tartalom már a helyén van. forward: beljebb megy-e; ha nincs megadva, a mappákból derül ki."""
        left, self._left = self._left, None
        style = self.effect_style()
        if left is None or not style or not self.frame.isVisible():
            return
        old, before, name, from_list = left
        now, on_list = os.path.normpath(self.current()), bool(self.effect_parts())
        if forward is None:
            forward = not on_list and (from_list or not (before + os.sep).startswith(now.rstrip(os.sep) + os.sep))
        from .fajlikonok import folder_icon
        panes = [Pane(name, folder_icon()), Pane(self._effect_name(), folder_icon())]
        way = Way(files_light(self.ctrl.settings), forward, panes if forward else panes[::-1], 0 if forward else 1, 1 if forward else 0, pace=PACE)
        self.slide = EFFECTS[style](self, old, way)
        for top in (self.ftree, self.drawer, self.main.preview, self.main.bin):      # ezek a fájlok fölött lebegnek
            if top is not None and top.parentWidget() is self:
                top.raise_()
