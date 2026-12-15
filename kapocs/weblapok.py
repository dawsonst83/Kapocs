"""A webkártya lapfülei: laponként más szín, jobb gombos menü, és a Google-bejelentkezés figyelése."""
from PyQt6.QtCore import QObject, QRectF, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QStyle, QStyleOptionTab, QStylePainter, QTabBar

from .common import is_dark

# (világos, sötét) háttér; mindkettőn olvasható a felirat
TAB_COLORS = (("#CFE3FF", "#234A78"), ("#FFDDB8", "#74481A"), ("#CDEFD3", "#24583A"), ("#F6CFE3", "#6E2C50"),
              ("#DDD3FA", "#48387F"), ("#FBF0B0", "#665711"), ("#C6EEF0", "#1C565C"), ("#FACDC8", "#73302A"),
              ("#DCE8B4", "#475A1B"), ("#D9DDE4", "#454D5A"))


class ColorTabBar(QTabBar):
    """Minden fül a lap saját színét kapja (a lap widgetjének tab_color tulajdonsága)."""

    def __init__(self, tabs):
        super().__init__(tabs)
        self.tabs = tabs

    def next_color(self) -> int:
        counts = [0] * len(TAB_COLORS)
        for i in range(self.tabs.count()):
            number = self.tabs.widget(i).property("tab_color")
            if number is not None:
                counts[number % len(TAB_COLORS)] += 1
        return counts.index(min(counts))

    def color(self, index) -> QColor:
        view = self.tabs.widget(index)
        number = (view.property("tab_color") if view is not None else 0) or 0
        return QColor(TAB_COLORS[number % len(TAB_COLORS)][int(is_dark())])

    def paintEvent(self, event):
        p = QStylePainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = is_dark()
        ink = QColor("#F4F6F8" if dark else "#1C2430")
        for index in range(self.count()):
            option = QStyleOptionTab()
            self.initStyleOption(option, index)
            selected = index == self.currentIndex()
            color = self.color(index)
            if not selected:
                color.setAlpha(165)
            p.setBrush(color)
            p.setPen(QPen(QColor("#8FB6F2" if dark else "#3467B8"), 1.6) if selected
                     else QPen(QColor(255, 255, 255, 40) if dark else QColor(0, 0, 0, 28), 1))
            p.drawRoundedRect(QRectF(self.tabRect(index)).adjusted(1.5, 1.5, -1.5, -1.5), 7, 7)
            for role in (option.palette.ColorRole.WindowText, option.palette.ColorRole.ButtonText,
                         option.palette.ColorRole.Text):
                option.palette.setColor(role, ink)
            p.drawControl(QStyle.ControlElement.CE_TabBarTabLabel, option)


GOOGLE_COOKIES = {b"SID", b"SAPISID", b"__Secure-1PSID"}


class GoogleLogin(QObject):
    """Igaz, ha a webkártyák profiljában van élő Google-bejelentkezés. A süti értékét nem olvassa ki."""
    changed = pyqtSignal(bool)

    def __init__(self, profile):
        super().__init__(profile)
        self.names = set()
        store = profile.cookieStore()
        store.cookieAdded.connect(self._added)
        store.cookieRemoved.connect(self._removed)
        store.loadAllCookies()

    @property
    def signed_in(self):
        return bool(self.names)

    @staticmethod
    def _key(cookie):
        name, domain = bytes(cookie.name()), cookie.domain().lstrip(".")
        if name in GOOGLE_COOKIES and (domain == "google.com" or domain.endswith(".google.com")):
            return name, domain
        return None

    def _change(self, action, cookie):
        key = self._key(cookie)
        if key is None:
            return
        before = self.signed_in
        action(key)
        if before != self.signed_in:
            self.changed.emit(self.signed_in)

    def _added(self, cookie):
        self._change(self.names.add, cookie)

    def _removed(self, cookie):
        self._change(self.names.discard, cookie)
