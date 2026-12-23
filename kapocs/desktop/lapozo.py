"""Két lap a nem széles képernyőn (pl. 1920×1080).

Széles monitoron a bal fél a Kapocsé, a jobb a megnyitott programoké. Ahol ez nem fér el egymás mellett,
ott a két oldal egy-egy teljes lap: előbb a bal, a Page Down a jobbra lapoz, a Page Up vissza. A programok
valódi ablakok, ezért a visszalapozás a tálcára teszi, az előrelapozás előhozza őket."""
from PyQt6.QtCore import QObject, QPointF, QRect, Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (QAbstractScrollArea, QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox,
                             QLineEdit, QPlainTextEdit, QTextEdit, QWidget)

from ..common import GAP


def is_paged(window) -> bool:
    """Két külön lap kell-e. Ha a felhasználó maga osztotta le a képernyőt, az az érvényes."""
    from .programablak import quick_width

    if getattr(window, "desktop_content_row", None) is None or quick_width(window):
        return False
    handle = window.windowHandle()
    if handle is None or handle.screen() is None:
        return False
    screen = handle.screen().geometry()
    return screen.width() < 2 * screen.height()


def full_pane(window, available, header_bottom, inset) -> QRect:
    """A 2. lap helye: a bal sáv mellett és a fejléc alatt a teljes képernyő."""
    row, central = window.desktop_content_row.geometry(), window.central
    left = central.mapToGlobal(row.topLeft()).x() + max(0, GAP - inset)
    top = max(available.y(), header_bottom) + GAP
    return QRect(left, top, max(0, available.right() + 1 - GAP - left), max(0, available.bottom() + 1 - GAP - top))


class PageDots(QWidget):
    """Két pötty a fejlécben: melyik lap látszik; kattintásra lapoz."""
    def __init__(self, pager):
        super().__init__()
        self.pager = pager
        self.setFixedSize(46, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Lapozás a Kapocs és a megnyitott programok között")
        self.setToolTip("Bal pötty – Kapocs (Page Up)\nJobb pötty – megnyitott programok (Page Down)")

    def paintEvent(self, _event):
        from ..common import on_dark
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        ink = QColor("#F2FBFF") if on_dark() else QColor("#12384C")
        side = self.pager.side
        for n, x in enumerate((13, 33)):
            r = 5.5 if n == side else 4
            color = QColor(ink)
            color.setAlpha(255 if n == side else 90)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawEllipse(QPointF(x, self.height() / 2), r, r)
        p.end()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if event.position().x() < self.width() / 2:
                self.pager.left()
            else:
                self.pager.right()


class Pager(QObject):
    def __init__(self, manager):
        super().__init__(manager)
        self.manager, self.window = manager, manager.window
        self.last = None                               # a 2. lapon utoljára látott program vagy webkártya
        self.dots = PageDots(self)
        head = self.window.home_page.header_layout
        head.insertWidget(max(0, head.indexOf(manager.panel)), self.dots)
        self.dots.hide()

    @property
    def active(self) -> bool:
        return not self.window.ctrl.locked and is_paged(self.window)

    def items(self) -> list:
        """A 2. lap tartalma, a fülek sorrendjében. A Kezdőlapon a webkártyák az 1. lap részei."""
        m = self.manager
        stack = getattr(self.window, "stack", None)
        home = stack is None or stack.currentWidget() is self.window.home_page
        webs = [] if home else list(m.web_buttons)
        return webs + [token for token, entry in m.entries.items() if entry["button"] is not None]

    @property
    def side(self) -> int:
        """0: a Kapocs, 1: a megnyitott program vagy webkártya látszik."""
        token = self.manager.active
        if str(token).startswith("web:"):
            return int(token in self.items())
        entry = self.manager.entries.get(token)
        return int(entry is not None and entry["button"] is not None and entry.get("away") is not True)

    def right(self) -> bool:
        items = self.items()
        if not self.active or not items:
            return False
        if not self.side:
            self.manager.activate(self.last if self.last in items else items[0])
            self.changed()
        return True

    def left(self) -> bool:
        if not self.active or not self.side:
            return False
        self.manager.put_away()
        self.manager.active = None
        self.manager.refresh()
        self.changed()
        return True

    def step(self, direction):
        """Ctrl+Alt+Page Up / Down bármelyik ablakból: Kapocs, 1. program, 2. program…"""
        items = self.items()
        here = items.index(self.manager.active) + 1 if self.side and self.manager.active in items else 0
        to = max(0, min(len(items), here + direction))
        if to == here:
            return
        if to:
            self.manager.activate(items[to - 1])
            self.changed()
        else:
            self.left()

    def changed(self):
        panel = getattr(self.window, "web_panel", None)
        if panel is not None:
            panel.sync()
        self.update()

    def update(self):
        active = self.active
        if active and self.side:
            self.last = self.manager.active
        self.dots.setVisible(active and bool(self.items()))
        self.dots.update()

    def key(self, receiver, direction, *, act=True) -> bool:
        """Page Down / Page Up a Kapocsban: amíg van mit görgetni, görget; az oldal végén lapoz."""
        from PyQt6.QtWebEngineWidgets import QWebEngineView

        if not self.active or not self.items():
            return False
        # az íráshoz használt mezők a nekik nem kellő billentyűt továbbadják a szülőnek: a fókusz dönt
        focus = QApplication.focusWidget()
        widget = focus if focus is not None and self.window.isAncestorOf(focus) else receiver
        while widget is not None and widget is not self.window:
            if isinstance(widget, (QLineEdit, QAbstractSpinBox, QComboBox, QWebEngineView)):
                return False
            if isinstance(widget, (QTextEdit, QPlainTextEdit)) and not widget.isReadOnly():
                return False
            # a 2. lap mögött a Kapocs nem látszik: onnan a Page Up egyből visszalapoz
            if not self.side and isinstance(widget, QAbstractScrollArea) and self._can(widget, direction):
                return False                           # a lista vagy az oldal maga görget
            widget = widget.parentWidget()
        home = self.window.home_page
        stack = getattr(self.window, "stack", None)
        if not self.side and stack is not None and stack.currentWidget() is home:
            scroll = getattr(home, "home_scroll", None)    # a bal sávról is a Kezdőlap görög
            if scroll is not None and self._can(scroll, direction):
                if act:
                    action = QAbstractSlider.SliderAction
                    scroll.verticalScrollBar().triggerAction(
                        action.SliderPageStepAdd if direction > 0 else action.SliderPageStepSub)
                return True
        if direction > 0 and self.side or direction < 0 and not self.side:
            return False
        if act:
            self.right() if direction > 0 else self.left()
        return True

    @staticmethod
    def _can(area, direction) -> bool:
        bar = area.verticalScrollBar()
        return bar.value() < bar.maximum() if direction > 0 else bar.value() > bar.minimum()
