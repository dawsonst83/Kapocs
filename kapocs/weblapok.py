"""A webkártya lapfülei: laponként más szín, jobb gombos menü, és a Google-bejelentkezés figyelése."""
import weakref

from PyQt6 import sip
from PyQt6.QtCore import QObject, QRectF, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QInputDialog, QStyle, QStyleOptionTab, QStylePainter, QTabBar

from .common import on_dark
from .nyelv import tr

# (világos, sötét) háttér; mindkettőn olvasható a felirat
TAB_COLORS = (("#CFE3FF", "#234A78"), ("#FFDDB8", "#74481A"), ("#CDEFD3", "#24583A"), ("#F6CFE3", "#6E2C50"),
              ("#DDD3FA", "#48387F"), ("#FBF0B0", "#665711"), ("#C6EEF0", "#1C565C"), ("#FACDC8", "#73302A"),
              ("#DCE8B4", "#475A1B"), ("#D9DDE4", "#454D5A"))


TAB_WIDTH_KEY = "web/tab_width"          # a fülek szélessége képpontban; 0 = a címhez igazodik
TAB_WIDTH_DEFAULT = 160
TAB_WIDTHS = (120, 160, 200, 240)
TAB_WIDTH_RANGE = (80, 400)
_bars = weakref.WeakSet()


def tab_width(settings) -> int:
    try:
        width = int(settings.value(TAB_WIDTH_KEY, TAB_WIDTH_DEFAULT))
    except (TypeError, ValueError):
        return TAB_WIDTH_DEFAULT
    return max(TAB_WIDTH_RANGE[0], min(TAB_WIDTH_RANGE[1], width)) if width > 0 else 0


def set_tab_width(settings, width):
    """Minden webkártyára érvényes, és azonnal látszik."""
    settings.setValue(TAB_WIDTH_KEY, int(width))
    for bar in list(_bars):
        if not sip.isdeleted(bar):                   # egy közben törölt kártyáé
            bar.apply_width()


def fill_tab_width_menu(menu, settings, parent):
    current = tab_width(settings)
    for width, label in [(w, tr(f"{w} képpont")) for w in TAB_WIDTHS] + [(0, tr("Automatikus (a cím hosszához)"))]:
        action = menu.addAction(label)
        action.setCheckable(True)
        action.setChecked(width == current)
        action.triggered.connect(lambda _=False, w=width: set_tab_width(settings, w))
    menu.addSeparator()

    def ask():
        width, ok = QInputDialog.getInt(parent, "Fülek szélessége", "Egy fül szélessége képpontban:",
                                        current or TAB_WIDTH_DEFAULT, *TAB_WIDTH_RANGE, 10)
        if ok:
            set_tab_width(settings, width)

    own = current and current not in TAB_WIDTHS
    menu.addAction(f"Egyéni ({current} képpont)…" if own else "Egyéni…", ask)


class ColorTabBar(QTabBar):
    """Minden fül a lap saját színét kapja (a lap widgetjének tab_color tulajdonsága), és a beállított,
    egyforma szélességet. Ha nem férnek ki, a sor görgethető."""

    def __init__(self, tabs, settings):
        super().__init__(tabs)
        self.tabs = tabs
        self.settings = settings
        self.fixed = tab_width(settings)
        _bars.add(self)

    def apply_width(self):
        self.fixed = tab_width(self.settings)
        self.setElideMode(self.elideMode())          # ettől számolja újra a fülek helyét
        self.updateGeometry()

    def tabSizeHint(self, index):
        size = super().tabSizeHint(index)
        if self.fixed:
            size.setWidth(self.fixed)
        return size

    def minimumTabSizeHint(self, index):
        size = super().minimumTabSizeHint(index)
        if self.fixed:
            size.setWidth(self.fixed)
        return size

    def minimumSizeHint(self):
        """Sok lapnál görgethető: ne a fülek szabják meg, milyen keskeny lehet a kártya."""
        size = super().minimumSizeHint()
        size.setWidth(min(size.width(), 60))
        return size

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
        return QColor(TAB_COLORS[number % len(TAB_COLORS)][int(on_dark())])

    def paintEvent(self, event):
        p = QStylePainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = on_dark()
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
