"""Takarékos memóriahasználat: méretkorlátos képtár, és a felszabadult memória visszaadása a rendszernek."""
import ctypes
from collections import OrderedDict

from PyQt6.QtCore import QObject, QTimer

MB = 1024 * 1024


def picture_bytes(picture) -> int:
    """Egy QPixmap vagy QImage helye a memóriában; a hiányzó kép (None) nem foglal."""
    return 0 if picture is None else picture.width() * picture.height() * max(8, picture.depth()) // 8


class PictureCache(OrderedDict):
    """Képek tára méretkorláttal: ha megtelik, a legrégebben használtak esnek ki. A legutóbbi mindig bent marad."""

    def __init__(self, limit):
        super().__init__()
        self.limit, self.used = limit, 0

    def __getitem__(self, key):
        picture = super().__getitem__(key)
        self.move_to_end(key)
        return picture

    def get(self, key, default=None):
        return self[key] if key in self else default

    def __setitem__(self, key, picture):
        if key in self:
            del self[key]
        super().__setitem__(key, picture)
        self.used += picture_bytes(picture)
        while self.used > self.limit and len(self) > 1:
            del self[next(iter(self))]

    def __delitem__(self, key):
        self.used -= picture_bytes(OrderedDict.__getitem__(self, key))
        super().__delitem__(key)

    def pop(self, key, default=None):
        if key not in self:
            return default
        picture = OrderedDict.__getitem__(self, key)
        del self[key]
        return picture

    def clear(self):
        super().clear()
        self.used = 0


def give_back() -> bool:
    """A már felszabadított, de a folyamatnál maradt memória visszaadása. 1-2 ezredmásodperc; csak glibc-vel van."""
    try:
        return bool(ctypes.CDLL(None).malloc_trim(0))
    except (AttributeError, OSError):
        return False


class Tidy(QObject):
    """Oldalváltás után, amikor már nyugalom van, visszaadja a felszabadult memóriát. Hosszú használat közben
    ritkán magától is, mert nagy mappák és képek után oldalváltás nélkül is marad hátra."""
    QUIET, SELDOM = 6000, 300000             # ezredmásodperc

    def __init__(self, parent=None):
        super().__init__(parent)
        self.soon = QTimer(self, singleShot=True, interval=self.QUIET)
        self.soon.timeout.connect(give_back)
        self.seldom = QTimer(self, interval=self.SELDOM)
        self.seldom.timeout.connect(give_back)
        self.seldom.start()
        self.later()

    def later(self, *_):
        self.soon.start()
