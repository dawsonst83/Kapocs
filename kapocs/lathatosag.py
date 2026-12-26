"""Látja-e most valaki az ablakot: rejtett, minimalizált vagy másik asztalon lévő ablaknál a vizuális időzítők állnak.

Waylanden a minimalizált ablak a Qt szerint továbbra is látható (isVisible), és hideEvent sem jön: csak az ablak
Expose eseménye árulja el, hogy a rendszer már nem mutatja."""
from PyQt6.QtCore import QEvent, QObject, QTimer, pyqtSignal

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
