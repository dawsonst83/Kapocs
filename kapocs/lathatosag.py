"""Látja-e most valaki az ablakot: rejtett, minimalizált vagy másik asztalon lévő ablaknál a vizuális időzítők állnak.

Waylanden a minimalizált ablak a Qt szerint továbbra is látható (isVisible), és hideEvent sem jön: csak az ablak
Expose eseménye árulja el, hogy a rendszer már nem mutatja."""
from PyQt6.QtCore import QEvent, QObject, QPoint, QTimer, pyqtSignal
from PyQt6.QtWidgets import QTreeView

_WINDOW = (QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.WindowStateChange, QEvent.Type.WinIdChange)


class Lathatosag(QObject):
    """changed(igaz/hamis): a főablak előkerült vagy eltűnt. Megnyitásig igaz, hogy az indulás ne várjon rá."""
    changed = pyqtSignal(bool)

    def __init__(self, window):
        super().__init__(window)
        self.window, self.handle, self.on = window, None, True
        self.soon = QTimer(self, singleShot=True, interval=0)
        self.soon.timeout.connect(self.check)
        self.shown = False                                   # volt-e már kint: az első megjelenésig nem számít rejtettnek
        window.installEventFilter(self)

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Type.Expose or obj is self.window and kind in _WINDOW:
            self.soon.start()
        return False

    def check(self):
        handle = self.window.windowHandle()
        if handle is not self.handle:                        # a Qt a webnézet miatt új rendszerablakot is készíthet
            self.handle = handle
            if handle is not None:
                handle.installEventFilter(self)
        on = (self.window.isVisible() and not self.window.isMinimized()
              and (handle is None or handle.isExposed()))
        self.shown = self.shown or on
        if self.shown and on != self.on:
            self.on = on
            self.changed.emit(on)


def on_screen(widget) -> bool:
    """Látszik-e az elem: a saját oldala van elöl, és az ablaka sincs minimalizálva."""
    if not widget.isVisible():
        return False
    seen = getattr(widget.window(), "seen", None)
    return seen is None or seen.on


def visible_rows(view):
    """A fájlnézetben éppen látható elemek; nagy mappában sem járja végig az összeset."""
    port = view.viewport().rect()
    if isinstance(view, QTreeView):
        index = view.indexAt(QPoint(4, 1))
        while index.isValid() and view.visualRect(index).top() < port.bottom():
            yield index.siblingAtColumn(0)
            index = view.indexBelow(index)
        return
    grid, seen = view.gridSize(), set()
    if grid.width() < 8 or grid.height() < 8:
        return
    for y in range(grid.height() // 4, port.height() + grid.height() // 2, grid.height() // 2):
        for x in range(grid.width() // 4, port.width() + grid.width() // 2, grid.width() // 2):
            index = view.indexAt(QPoint(x, y))
            if index.isValid() and index.row() not in seen:
                seen.add(index.row())
                yield index
