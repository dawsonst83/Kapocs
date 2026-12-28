"""Asztali módban a kinyitott bal sáv a megnyitott programok fölött.

Az asztali Kapocs minden ablak mögött van, ezért a mellé vagy fölé nyitott program a kicsúszó sávot is eltakarná.
Nyitáskor a sáv átköltözik egy saját rétegbe, a programok fölé (mint a Kapocs polc), becsukva pedig vissza a főablakba.
A főablakban addig a képe áll a helyén, így a váltás nem villan."""

import os
import threading

from PyQt6 import sip
from PyQt6.QtCore import QElapsedTimer, QEvent, QPoint, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QImageReader, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import QApplication, QLabel, QWidget

from ..common import on_dark

ABOVE = 1                                # a plasma-layer.cpp szintje: az ablakok fölött, a teljes képernyősek alatt
ARRIVE_MS = 700                          # ennyi ideig várja, hogy az egér megérkezzen az új rétegre
DARK, LIGHT = QColor(9, 34, 46), QColor(246, 251, 253)      # ha a háttérkép nem olvasható (webuveg.py)


def wall_strip(path: str, size, area: QRect, ratio: float) -> QImage | None:
    """A háttérképnek a képernyő area részére eső darabja; a kép kitölti a képernyőt, a széle középről vágva."""
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    image = reader.read()
    if image.isNull():
        return None
    w, h = round(size.width() * ratio), round(size.height() * ratio)
    big = image.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
    piece = big.copy((big.width() - w) // 2 + round(area.x() * ratio), (big.height() - h) // 2 + round(area.y() * ratio),
                     max(1, round(area.width() * ratio)), max(1, round(area.height() * ratio)))
    piece.setDevicePixelRatio(ratio)
    return piece


class OpenSidebar(QWidget):
    """A kinyitott sáv rétege. A feliratok mögött a háttérkép van, a program szövege nem látszik át rajta."""
    _read = pyqtSignal(object, object)

    def __init__(self, window, floater, width):
        super().__init__(window, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.WindowStaysOnTopHint)
        for attribute in (Qt.WidgetAttribute.WA_TranslucentBackground, Qt.WidgetAttribute.WA_ShowWithoutActivating,
                          Qt.WidgetAttribute.WA_WindowPropagation):
            self.setAttribute(attribute)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setWindowTitle("Kapocs – bal sáv")
        self.main, self.side, self.floater, self.full = window, window.side, floater, width
        self.stand = QLabel(window.central)              # a sáv képe a főablakban, amíg a sáv idekint van
        self.stand.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.stand.hide()
        self.out = self.arrived = False
        self.since = QElapsedTimer()
        self.wall = self.wall_key = self.asked = None
        self._read.connect(self._wall_ready)
        self.early = QTimer(self, singleShot=True, interval=4000)      # az első nyitásra a háttér már kész legyen
        self.early.timeout.connect(self.warm)
        self.early.start()
        window.installEventFilter(self)

    # --- ki és vissza
    def place(self) -> QRect:
        """A réteg helye a képernyőn: a sáv oszlopa, a rendszer paneljei nélkül."""
        screen, main, area = self.main.screen(), self.main, getattr(self.main.ctrl, "desktop_area", None)
        whole, free = screen.geometry(), screen.availableGeometry()
        x = whole.width() - main.width() if area == "jobb" else 0
        y = whole.height() - main.height() if area == "alul" else 0
        column = QRect(x, y, self.full, self.main.central.height())
        return column.intersected(QRect(x, free.top() - whole.top(), self.full, free.height()))

    def open(self) -> bool:
        if self.out:
            return True
        side, rect = self.side, self.place()
        if rect.isEmpty() or not self.main.isVisible() or not side.isVisible():
            return False
        self.setScreen(self.main.screen())
        self.setFixedSize(rect.size())
        self.move(self.main.screen().geometry().topLeft() + rect.topLeft())
        fresh = self.windowHandle() is None
        self.winId()
        if fresh:
            self.windowHandle().installEventFilter(self)
        if self.floater is None or not self.floater(sip.unwrapinstance(self.windowHandle()), rect.x(), rect.y(),
                                                    rect.width(), rect.height(), ABOVE):
            return False
        self._ask_wall(rect)
        from ..prizma_inditas import snapshot
        self.stand.setPixmap(snapshot(side))
        self.stand.setGeometry(side.geometry())
        self.stand.show()
        self.stand.stackUnder(side)
        self.out, self.arrived = True, False
        self.since.start()
        self.shift = QPoint(0, self._column_top() - rect.y())
        side.setParent(self)
        side.move(self.shift)
        side.show()
        self.show()
        return True

    def _column_top(self) -> int:
        whole = self.main.screen().geometry()
        return whole.height() - self.main.height() if getattr(self.main.ctrl, "desktop_area", None) == "alul" else 0

    def home(self):
        """A sáv vissza a főablakba; a réteg eltűnik."""
        if not self.out:
            return
        self.out = False
        side, central = self.side, self.main.central
        side.setParent(central)
        side.setGeometry(0, 0, side.width(), central.height())
        side.setVisible(not self.main.ctrl.locked)
        side.raise_()
        self.stand.hide()
        self.stand.clear()
        self.hide()

    def in_main(self) -> QWidget:
        """Ami a sáv helyén a főablakban áll."""
        return self.stand if self.out else self.side

    def holds(self) -> bool:
        """Ne csukódjon még be: az egér most ér át ide, vagy a sáv egyik menüje nyitva van."""
        return self.out and (QApplication.activePopupWidget() is not None
                             or not self.arrived and self.since.elapsed() < ARRIVE_MS)

    def enterEvent(self, event):
        super().enterEvent(event)
        self.arrived = True

    def eventFilter(self, obj, event):
        kind = event.type()
        if obj is self.main and self.out and kind in (QEvent.Type.Hide, QEvent.Type.Resize):
            self.main.side_anim.stop()
            self.side.resize(self.stand.width(), self.side.height())
            self.home()
        elif kind == QEvent.Type.MouseButtonPress and obj is self.windowHandle():
            handle = self.main.windowHandle()            # a réteg nem kap billentyűzetet: a kattintás a Kapocsnak szól
            if handle is not None:
                handle.requestActivate()
        return False

    # --- a háttér
    def _ask_wall(self, rect):
        """Az asztal képének ide eső darabja, külön szálon; a kész darab a következő nyitásig megmarad."""
        central = self.main.central
        if central.enabled and not getattr(central, "transparent_home", False):
            return                                       # a Kapocs saját háttere, azt a főablak már megrajzolta
        path = getattr(getattr(self.main, "_backdrop", None), "path", None)
        size, ratio = self.main.screen().size(), self.devicePixelRatioF()
        if path is not None:
            try:
                key = (path, os.stat(path).st_mtime_ns, size.width(), size.height(), rect.getRect(), ratio)
            except OSError:
                key = None
            if key is None or key == self.wall_key:
                return
        if self.asked is not None and self.asked.is_alive():
            return

        free = getattr(self.main.ctrl, "desktop_area", None) == "szabad"

        def work():
            from ..ablak import kde_wallpaper
            found, piece, made = path, None, None
            try:
                found = found if found is not None else kde_wallpaper() or ""
                made = (found, os.stat(found).st_mtime_ns, size.width(), size.height(), rect.getRect(), ratio)
                piece = wall_strip(found, size, QRect(QPoint(), size) if free else rect, ratio)
            except Exception:                            # noqa: BLE001 – kép nélkül sima színű a háttér
                pass
            try:
                self._read.emit(made, piece)
            except RuntimeError:                         # közben bezárták az ablakot
                pass
        self.asked = threading.Thread(target=work, name="kapocs-sav-hatter", daemon=True)
        self.asked.start()

    def warm(self):
        """A háttér elkészítése előre."""
        rect = self.place()
        if not rect.isEmpty():
            self._ask_wall(rect)

    def _wall_ready(self, key, piece):
        self.wall_key, self.wall = key, QPixmap.fromImage(piece) if piece is not None else None
        if getattr(self.main.ctrl, "desktop_area", None) == "szabad":
            central = self.main.central
            central.desktop_wall = self.wall
            central.update()
        self.update()

    def paintEvent(self, _event):
        if not self.out:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        shape = QPainterPath()                           # a sáv üveglapjának alakja (ablak.GlassSidebar)
        shape.addRoundedRect(QRectF(self.side.geometry()).adjusted(4.5, 8.5, -4.5, -8.5), 14, 14)
        p.setClipPath(shape)
        central = self.main.central
        if central.enabled and not getattr(central, "transparent_home", False):
            p.drawPixmap(self.shift, central.background())
        elif self.wall is not None:
            offset = -self.place().topLeft() if getattr(central, "desktop_wall", None) is self.wall else QPoint()
            p.drawPixmap(offset, self.wall)
        else:
            p.fillRect(self.rect(), DARK if on_dark() else LIGHT)
        veil = QColor(DARK if on_dark() else LIGHT)      # világos vagy tarka képen is olvasható maradjon a felirat
        veil.setAlpha(96)
        p.fillRect(self.rect(), veil)
        p.end()


def raise_sidebar(window, runtime, width):
    """A kinyitott sáv rétege; None, ha a réteg itt nem használható (ilyenkor a sáv a főablakban nyílik ki)."""
    from . import float_window
    try:
        floater = float_window(runtime)
    except Exception:                                    # noqa: BLE001 – hiányzó réteg: marad a régi viselkedés
        floater = None
    return OpenSidebar(window, floater, width) if floater is not None else None
