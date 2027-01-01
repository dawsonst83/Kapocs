"""Kezdőlap – weblap-kártyák: egy-egy weboldal (pl. Portfolio, HVG) közvetlenül a Kezdőlapon.

Akárhány felvehető (Kezdőlap → testreszabás → „＋ Weblap kártya”). A szélesség a többi kártyához
hasonlóan a „Méret” gombbal állítható, a magasság, a nagyítás és az automatikus frissítés a kártya
Beállítások menüjéből. A lista a beállításokba kerül (home/webcards); a weblapok sütijei egy közös, tartós
profilban maradnak meg (~/.local/share/kapocs/QtWebEngine/weblapok), így a bejelentkezés is megmarad.
"""
from urllib.parse import urlencode

from PyQt6.QtWidgets import QSizePolicy

from . import adathalasz, fordito
from .biztonsag import display_address, display_host, event, unencrypted
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .kezdolap_elemek import HCard
from .lathatosag import on_screen
from .letoltes import web_download_name
from .nyelv import tr
from .router import default_gateway

WEB_KEY = "home/webcards"
WEB_PREFIX = "web-"
from . import webikonok
from .konyvjelzok import Bookmarks, BOOKMARKS_KEY
from .konyvjelzo_sav import BookmarkBar
from .webszuro import WebAdBlocker
from .webuveg import WebGlass
from .uvegkerdes import GlassConfirm
from .weblapok import ColorTabBar, GoogleLogin, fill_tab_width_menu
from PyQt6.QtCore import QEventLoop
from PyQt6.QtGui import QDrag

WEB_OPTIONS = (
    ("ads", "Hirdetések szűrése a kártyánkénti kivételekkel"),
    ("popups", "Kattintás nélkül megnyíló felugró ablakok tiltása"),
    ("detect", "Videók automatikus felismerése az aktív lapon"),
    ("download", "Videóletöltő gomb a címsor után (MP4 vagy MP3)"),
)
DRIVE_URL = "https://drive.google.com/drive/my-drive"
FIREFOX_ACCOUNT_URL = "https://accounts.firefox.com/"
NAV_BUTTON, NAV_ICON = 28, 20                 # a címsor gombjai és ikonjaik: mind egyforma
MAX_WAITING_DOWNLOADS = 20                    # ennyi letöltés várhat egyszerre ugyanarra a válaszra
WEB_SPAN = 6                                  # alapból fél szélesség
HEIGHTS = (("Alacsony", 320), ("Közepes", 480), ("Magas", 680), ("Nagyon magas", 900))
ZOOMS = (50, 67, 75, 90, 100, 110, 125)
REFRESHES = ((0, "Nincs"), (5, "5 percenként"), (15, "15 percenként"), (30, "30 percenként"),
             (60, "Óránként"))
DEFAULT_HEIGHT, DEFAULT_ZOOM = 480, 90
PANEL_PCT_DEFAULT = 50
PANEL_PCT_RANGE = (20, 80)
PANEL_PCT_PRESETS = (25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80)


def _current_pct(card):
    if getattr(card, "in_panel", False):
        from .webpanel import split_percent
        return split_percent(card.window(), card)
    return clamp_panel_pct(card.data.get("panel_pct", PANEL_PCT_DEFAULT))


def add_split_ratio_menu(menu, card):
    """Közös almenü a webkártya oldalsáv melletti szélességéhez (%)."""
    sub = menu.addMenu("Osztott nézet aránya")
    cur_pct = _current_pct(card)
    for pct in PANEL_PCT_PRESETS:
        a = sub.addAction(f"{pct}% kártya / {100 - pct}% oldal")
        a.setCheckable(True)
        a.setChecked(cur_pct == pct)
        a.triggered.connect(lambda _=False, p=pct: card._set(panel_pct=p, resize_home=True))
    sub.addSeparator()
    custom = sub.addAction(
        f"Egyéni ({cur_pct}%)…" if cur_pct not in PANEL_PCT_PRESETS else "Egyéni (%)…")
    custom.setCheckable(cur_pct not in PANEL_PCT_PRESETS)
    custom.setChecked(cur_pct not in PANEL_PCT_PRESETS)
    custom.triggered.connect(card._ask_panel_pct)
    return sub


def clamp_panel_pct(value) -> int:
    try:
        pct = int(value)
    except (TypeError, ValueError):
        pct = PANEL_PCT_DEFAULT
    return max(PANEL_PCT_RANGE[0], min(PANEL_PCT_RANGE[1], pct))


# ---------------------------------------------------------------- adatok
def normalize_url(text) -> str:
    """A beírt cím → teljes http(s) cím; "" ha nem weblap. A https:// elhagyható (pl. hvg.hu)."""
    t = str(text or "").strip()
    if not t or any(c.isspace() for c in t):
        return ""
    if "://" not in t:
        t = "https://" + t
    try:
        u = urlsplit(t)
    except ValueError:
        return ""
    host = u.hostname or ""
    if u.scheme not in ("http", "https") or not host or ("." not in host and host != "localhost"):
        return ""
    return t


def title_from_url(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host or "Weblap"


def _clean(d) -> dict:
    """Egy mentett kártya ellenőrizve, a hiányzó értékek alapértékkel; None, ha használhatatlan."""
    if not isinstance(d, dict):
        return None
    url = normalize_url(d.get("url"))
    cid = str(d.get("id") or "")
    if not url or not cid.startswith(WEB_PREFIX):
        return None
    try:
        height = int(d.get("height", DEFAULT_HEIGHT))
        zoom = int(d.get("zoom", DEFAULT_ZOOM))
        refresh = int(d.get("refresh", 0))
    except (TypeError, ValueError):
        height, zoom, refresh = DEFAULT_HEIGHT, DEFAULT_ZOOM, 0
    return dict(id=cid, url=url, title=str(d.get("title") or "").strip()[:60] or title_from_url(url),
                height=max(200, min(8192, height)), zoom=max(25, min(300, zoom)),
                refresh=refresh if refresh in dict(REFRESHES) else 0,
                panel_pct=clamp_panel_pct(d.get("panel_pct", PANEL_PCT_DEFAULT)),
                adblock=d.get("adblock", True) is not False, glass=d.get("glass") is True)


def load_webcards(settings) -> list:
    try:
        data = json.loads(str(settings.value(WEB_KEY, "") or "[]"))
    except ValueError:
        data = []
    out, seen = [], set()
    for d in data if isinstance(data, list) else []:
        c = _clean(d)
        if c and c["id"] not in seen:
            seen.add(c["id"])
            out.append(c)
    return out


def save_webcards(settings, cards: list):
    settings.setValue(WEB_KEY, json.dumps([_clean(c) for c in cards if _clean(c)], ensure_ascii=False))


def new_webcard(url: str, title: str = "", panel_pct: int = PANEL_PCT_DEFAULT) -> dict:
    u = normalize_url(url)
    if not u:
        raise ValueError("Ez nem weblap címe (pl. https://hvg.hu vagy portfolio.hu).")
    return _clean(dict(id=WEB_PREFIX + uuid.uuid4().hex[:8], url=u, title=title, panel_pct=panel_pct))


TABS_KEY = "web/tabs/"                    # + kártyaazonosító: a nyitott lapok
KEEP_TABS_KEY = "web/keep_tabs"
MAX_KEPT_TABS = 30


def load_tabs(settings, cid):
    """([{url, title, start}], az aktív lap sorszáma). A start lap címe üres, ha a kártya saját címe nyílik meg."""
    if not settings.value("opt/restore_session", True, type=bool) or not settings.value(KEEP_TABS_KEY, True, type=bool):
        return [], 0
    try:
        data = json.loads(str(settings.value(TABS_KEY + cid, "") or "{}"))
        tabs = [dict(url=normalize_url(t.get("url")), title=str(t.get("title") or ""), start=bool(t.get("start")))
                for t in data.get("tabs", [])[:MAX_KEPT_TABS]]
        current = int(data.get("current", 0))
    except (ValueError, TypeError, AttributeError):
        return [], 0
    if sum(t["start"] for t in tabs) != 1 or not all(t["url"] or t["start"] for t in tabs):
        return [], 0                                 # sérült vagy kézzel átírt mentés
    return tabs, max(0, min(len(tabs) - 1, current))


# ---------------------------------------------------------------- böngésző
_PROFILES = {}


def web_profile(name="weblapok") -> QWebEngineProfile:
    if name not in _PROFILES:
        prof = QWebEngineProfile(name)
        prof.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        prof.setHttpUserAgent(re.sub(r"\s*QtWebEngine/\S+", "", prof.httpUserAgent()))
        prof.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, True)
        prof.google_login = GoogleLogin(prof)
        _PROFILES[name] = prof
    return _PROFILES[name]


def shutdown_profiles():
    """Kilépéskor a megosztott profilok törlése az oldalak után (különben a QtWebEngine figyelmeztet)."""
    for prof in list(_PROFILES.values()):
        if not sip.isdeleted(prof):
            sip.delete(prof)
    _PROFILES.clear()


def _icon_color():
    return page_icon("#E6F4F5" if on_dark() else "#5D6166")


def address_url(text: str) -> QUrl:
    text = text.strip()
    if not text:
        return QUrl()
    url = normalize_url(text)
    if url:
        return QUrl(url)
    return QUrl("https://www.google.com/search?" + urlencode({"q": text}))


class WebCardPage(QWebEnginePage):
    def __init__(self, profile, parent, open_tab):
        super().__init__(profile, parent)
        self.open_tab = open_tab

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        from .biztonsag import allowed_address
        if is_main_frame and not allowed_address(url, getattr(self, "policy_settings", None)):
            card = self.open_tab.__self__ if hasattr(self.open_tab, "__self__") else None
            if hasattr(card, "side"):
                card.side.setText("Gyanús cím letiltva")
            return False
        card = getattr(self.open_tab, "__self__", None)
        if is_main_frame and isinstance(card, WebCard):
            source = adathalasz.listed(url, card.settings)
            # a motor hívásából kilépve: közben ne rendezze át a kártyát
            target = QUrl(url) if source else None
            QTimer.singleShot(0, lambda: sip.isdeleted(card) or sip.isdeleted(self)
                              or card.set_phishing(self, target, source))
            if source:
                event("Ismert adathalász webhely blokkolva")
                return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def createWindow(self, window_type):
        background = window_type == QWebEnginePage.WebWindowType.WebBrowserBackgroundTab
        return self.open_tab(make_current=not background).page()


# a Qt böngészőmenüjének pontjai: magyar szótár nem jár hozzá
WEB_MENU = {
    "Back": "Vissza", "Forward": "Előre", "Reload": "Újratöltés", "Stop": "Leállítás", "Undo": "Visszavonás",
    "Redo": "Ismét", "Cut": "Kivágás", "Copy": "Másolás", "Paste": "Beillesztés",
    "Paste and match style": "Beillesztés formázás nélkül", "Select all": "Összes kijelölése",
    "Open link in new tab": "Hivatkozás megnyitása új lapon", "Open link in new window": "Hivatkozás megnyitása új ablakban",
    "Open link in this window": "Hivatkozás megnyitása itt", "Copy link address": "Hivatkozás címének másolása",
    "Save link": "Hivatkozás mentése", "Save image": "Kép mentése", "Copy image": "Kép másolása",
    "Copy image address": "Kép címének másolása", "Save media": "Médiafájl mentése",
    "Copy media address": "Médiafájl címének másolása", "Toggle Play/Pause": "Lejátszás/szünet",
    "Toggle Mute": "Némítás be/ki", "Toggle Looping": "Ismétlés be/ki", "Toggle Media Controls": "Vezérlők be/ki",
    "Save page": "Oldal mentése", "View page source": "Oldal forrása", "Exit full screen": "Kilépés a teljes képernyőből"}


class CardView(QWebEngineView):
    """Egy lap nézete: a kijelölt szöveg a helyi menüből lefordítható (a Beállításokban kikapcsolható)."""

    def __init__(self, parent, settings):
        super().__init__(parent)
        self.kapocs_settings = settings                    # a settings() a Qt saját függvénye

    def context_menu(self):
        menu = self.createStandardContextMenu()
        for action in menu.actions():
            if action.text() in WEB_MENU:
                action.setText(tr(WEB_MENU[action.text()]))
        text = self.selectedText().strip()
        if text and fordito.enabled(self.kapocs_settings):
            menu.addSeparator()
            menu.addAction(lucide_icon("type", "#5D6166"), tr("Kijelölt szöveg fordítása"),
                           lambda: fordito.show(self.window(), self.kapocs_settings, text, "Fordítás", translate=True))
        return menu

    def contextMenuEvent(self, event):
        if self.lastContextMenuRequest() is None:          # az oldal még nem kapott jobb kattintást: a Qt összeomlana
            return
        menu = self.context_menu()
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(event.globalPos())


class AddressBar(QLineEdit):
    """Az első kattintás a teljes címet kijelöli, a következő már a kurzort teszi le (mint a böngészőkben).
    Húzásra a lap címét viszi (pl. a kártya könyvjelzősávjába)."""
    page_title = staticmethod(lambda: "")
    _press = None
    _fresh = True                 # a következő kattintás jelölje ki az egészet
    _select = False

    def all_selected(self) -> bool:
        return bool(self.text()) and self.selectedText() == self.text()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if not self.isModified() and (self._fresh or self.all_selected()):
                self._press = event.position().toPoint()
            self._select, self._fresh = self._fresh, False
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._press is None:
            super().mouseMoveEvent(event)
            return
        if (event.position().toPoint() - self._press).manhattanLength() < QApplication.startDragDistance():
            return
        self._press = None
        url = normalize_url(self.text())
        if not url:
            return
        self.deselect()
        mime = QMimeData()
        mime.setUrls([QUrl(url)])
        mime.setText(url)
        mime.setData("application/x-kapocs-title", self.page_title().encode())
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(webikonok.icon_for(url).pixmap(24, 24))
        drag.exec(Qt.DropAction.CopyAction)
        self.clearFocus()

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = None
            if self._select and not self.hasSelectedText():        # ha egérrel kijelölt egy részt, az maradjon
                self.selectAll()
            self._select = False

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if event.reason() != Qt.FocusReason.PopupFocusReason:      # a helyi menü után ne jelöljön ki újra
            self._fresh = True
        if not self.text().strip():
            self.restore()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.restore()
            self._fresh = True
            return
        self._fresh = False
        super().keyPressEvent(event)


class CardTabs(QStackedWidget):
    """A kártya lapjai. Ugyanúgy kezelhető, mint egy QTabWidget, de a lapfülek sora (tabBar) bárhová tehető:
    a kártya tetejére kerül, a lapok a címsor alá."""
    currentChanged = pyqtSignal(int)
    tabCloseRequested = pyqtSignal(int)

    def __init__(self, settings):
        super().__init__()
        self.pages = []                              # a fülek sorrendjében
        self.bar = ColorTabBar(self, settings)
        self.bar.setDocumentMode(True)
        self.bar.setDrawBase(False)
        self.bar.setUsesScrollButtons(True)
        self.bar.setExpanding(False)                 # kevés lapnál se nyúljanak szét a fülek
        self.bar.setMovable(True)
        self.bar.setElideMode(Qt.TextElideMode.ElideRight)
        self.bar.tabMoved.connect(lambda old, new: self.pages.insert(new, self.pages.pop(old)))
        self.bar.currentChanged.connect(self._switch)
        self.bar.tabCloseRequested.connect(self.tabCloseRequested)

    def tabBar(self):
        return self.bar

    def cornerWidget(self, _corner=Qt.Corner.TopRightCorner):
        """A fülek sarkában nincs külön elem: az Új lap gomb és a könyvjelzők a kártya felső sorában vannak."""
        return None

    # amit a fülsor tud, azt az végzi
    def setTabText(self, *args):
        return self.bar.setTabText(*args)

    def tabText(self, *args):
        return self.bar.tabText(*args)

    def setTabIcon(self, *args):
        return self.bar.setTabIcon(*args)

    def tabIcon(self, *args):
        return self.bar.tabIcon(*args)

    def setTabToolTip(self, *args):
        return self.bar.setTabToolTip(*args)

    def tabToolTip(self, *args):
        return self.bar.tabToolTip(*args)

    def setTabsClosable(self, *args):
        return self.bar.setTabsClosable(*args)

    def tabsClosable(self, *args):
        return self.bar.tabsClosable(*args)

    def setCurrentIndex(self, *args):
        return self.bar.setCurrentIndex(*args)

    def currentIndex(self, *args):
        return self.bar.currentIndex(*args)

    def count(self):
        return len(self.pages)

    def widget(self, index):
        return self.pages[index] if 0 <= index < len(self.pages) else None

    def indexOf(self, page):
        return next((i for i, p in enumerate(self.pages) if p is page), -1)

    def currentWidget(self):
        return self.widget(self.bar.currentIndex())

    def setCurrentWidget(self, page):
        self.bar.setCurrentIndex(self.indexOf(page))

    def addTab(self, page, text):
        self.pages.append(page)
        self.addWidget(page)
        return self.bar.addTab(text)

    def removeTab(self, index):
        page = self.pages.pop(index)
        self.bar.removeTab(index)
        self.removeWidget(page)
        self._switch(self.bar.currentIndex(), tell=False)

    def _switch(self, index, tell=True):
        page = self.widget(index)
        if page is not None:
            super().setCurrentWidget(page)
        if tell:
            self.currentChanged.emit(index)

    def minimumSizeHint(self):
        size = super().minimumSizeHint()
        size.setWidth(0)
        return size


# ---------------------------------------------------------------- a kártya
class WebCard(HCard):
    """Egy weboldal a Kezdőlapon. Jelzések: changed(dict) – beállítás változott; remove_requested(id)."""
    changed = pyqtSignal(dict)
    home_width_requested = pyqtSignal(str, int)
    remove_requested = pyqtSignal(str)
    download_requested = pyqtSignal(object)
    video_requested = pyqtSignal(str)
    page_changed = pyqtSignal()                  # másik lap vagy új lapcím látszik

    def __init__(self, data: dict, parent=None, *, settings=None, private_profile=None):
        super().__init__(data["title"], "globe", parent)
        self.in_panel = False
        self.private_profile = private_profile
        self.start_url = ""
        self.closing = False
        self.download_box, self.download_site = None, ""   # a nyitott letöltési kérdés, és hogy melyik webhelyé
        self.downloads_waiting = 0
        self.downloads_refused = 0.0                 # az utolsó Nem ideje
        self.ads_blocked = 0                         # a kártya megnyitása óta kiszűrt kérések
        self.data = dict(data)
        self.settings = settings if settings is not None else QSettings(APP_ID, APP_ID)
        self.firefox_mode = private_profile is None and self.settings.value("opt/web_browser") == "firefox"
        self.web_options = {}
        self.scan_id = 0
        self.video_timer = QTimer(self, interval=3000)
        self.video_timer.timeout.connect(self._scan_video)
        self.loaded = False
        self.lay.setContentsMargins(FRAME + 1, FRAME, FRAME + 1, FRAME)
        head = self.lay.itemAt(0).layout()
        # felül a lapfülek, mellettük a könyvjelzősáv és a Beállítások; a kártya neve a Kezdőlap szerkesztésekor látszik
        self.title.hide()
        self._icon_lbl.hide()
        self.tabs = CardTabs(self.settings)
        self.plus_btn = QToolButton()
        self._line_icons = [(self.plus_btn, "plus")]
        self.plus_btn.setIcon(lucide_icon("plus", _icon_color(), 40))
        self.plus_btn.setIconSize(QSize(16, 16))
        self.plus_btn.setFixedSize(26, 26)
        self.plus_btn.setToolTip("Új lap  (Ctrl+T)")
        self.plus_btn.setAccessibleName("Új lap")
        self.plus_btn.clicked.connect(self._open_new_tab)
        at = head.indexOf(self.title) + 1
        head.insertWidget(at, self.tabs.tabBar())
        head.insertWidget(at + 1, self.plus_btn)
        self.bookmark_bar = None
        if private_profile is None:
            self.bookmark_bar = BookmarkBar(self.settings, self.open_url)
            head.insertWidget(at + 2, self.bookmark_bar, 5)
        else:
            head.insertStretch(at + 2, 5)
        self.menu_btn = QToolButton()
        self.menu_btn.setText("Beállítások")
        self._line_icons.append((self.menu_btn, "settings"))
        self.menu_btn.setIcon(lucide_icon("settings", _icon_color(), 40))
        self.menu_btn.setIconSize(QSize(16, 16))
        self.menu_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.menu_btn.setMinimumWidth(132)
        self.menu_btn.setMinimumHeight(26)
        self.menu_btn.setToolTip("A webkártya beállításai, könyvjelzők és Firefox")
        self.menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu_btn.setMenu(QMenu(self.menu_btn))
        self.menu_btn.menu().aboutToShow.connect(self._fill_menu)
        self.glass_btn = QToolButton()
        self._line_icons.append((self.glass_btn, "droplet"))
        self.glass_btn.setIcon(lucide_icon("droplet", _icon_color(), 40))
        self.glass_btn.setIconSize(QSize(16, 16))
        self.glass_btn.setFixedSize(34, 26)
        self.glass_btn.setCheckable(True)
        self.glass_btn.setAccessibleName("Üveg háttér")
        self.glass_btn.setChecked(self.data.get("glass", False))
        self.glass_btn.toggled.connect(self.set_glass)
        head.addWidget(self.glass_btn)
        head.addWidget(self.menu_btn)
        self.glass = WebGlass(self)
        self._name_glass()
        navigation = QHBoxLayout()
        navigation.setSpacing(4)
        self.back_btn = self._navigation_button("arrow-left", "Vissza", lambda: self.view.back())
        self.forward_btn = self._navigation_button("arrow-right", "Előre", lambda: self.view.forward())
        navigation.addWidget(self.back_btn)
        navigation.addWidget(self.forward_btn)
        self.home_btn = self._navigation_button("house", "Kezdőlap – Google",
                                                lambda: self.view.setUrl(QUrl("https://www.google.com")))
        navigation.addWidget(self.home_btn)
        self.reload_btn = self._navigation_button("refresh-cw", "Frissítés", self.reload)
        navigation.addWidget(self.reload_btn)
        self.assistant_btns = {}
        self.address = AddressBar()
        self.address.restore = self._sync_navigation
        self.address.setAccessibleName("Webcím vagy keresés")
        self.address.setPlaceholderText("Webcím vagy keresés")
        self.address.setToolTip("Egy kattintás kijelöli a teljes címet. A kártya tetejére húzva könyvjelző lesz belőle.")
        self.address.page_title = lambda: self.view.title() if self.view is not None else ""
        self.insecure = QLabel()                     # titkosítatlan (http) oldalnál látszik
        self.insecure.setStyleSheet("background:#A8481F; color:white; border-radius:6px; padding:2px 7px;")
        self.insecure.setToolTip("Az oldal nem titkosított (http): amit beírsz, útközben mások is láthatják. "
                                 "Jelszót és bankkártyaadatot ne adj meg.")
        self.insecure.setAccessibleName("Nem titkosított")
        self.insecure.hide()
        navigation.addWidget(self.insecure)
        self.address.setMinimumWidth(0)
        self.address.setFixedHeight(NAV_BUTTON)
        self.address.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.address.returnPressed.connect(self._open_address)
        navigation.addWidget(self.address, 1)
        self.zoom_btn = QToolButton()                # a látható lap nagyítása, a Ctrl + görgővel állított is
        self.zoom_btn.setFixedHeight(NAV_BUTTON)
        self.zoom_btn.setMinimumWidth(52)
        self.zoom_btn.setAutoRaise(True)
        self.zoom_btn.setToolTip("Az oldal nagyítása (Ctrl + görgő)")
        self.zoom_btn.setAccessibleName("Nagyítás")
        self.zoom_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.zoom_btn.setMenu(QMenu(self.zoom_btn))
        self.zoom_btn.menu().aboutToShow.connect(self._fill_zoom_menu)
        # Qt 6.8 előtt a Ctrl + görgőről nem jön jelzés: téves szám helyett inkább ne látsszon
        if not hasattr(QWebEnginePage, "zoomFactorChanged"):
            self.zoom_btn.hide()
        navigation.addWidget(self.zoom_btn)
        self.video_mark = QLabel("▶")
        self.video_mark.setToolTip("Videó található az oldalon")
        self.video_mark.hide()
        navigation.addWidget(self.video_mark)
        self.video_btn = self._navigation_button("download", "Videó letöltése az aktuális oldalról", self._download_video)
        navigation.addWidget(self.video_btn)
        self.bookmarks = Bookmarks(self, navigation)
        if private_profile is None:
            from .vpn import start
            vpn = QToolButton()
            vpn.setText("VPN")
            vpn.setFixedHeight(NAV_BUTTON)
            vpn.setToolTip("Megnyitás külön WireGuard VPN-ablakban")
            vpn.clicked.connect(lambda: start(self))
            navigation.addWidget(vpn)
            self.drive_btn = self._navigation_button("cloud", "Google Drive megnyitása új lapon",
                                                     lambda: self.open_url(DRIVE_URL))
            self.assistant_btns[DRIVE_URL] = self.drive_btn
            icon = webikonok.cached(DRIVE_URL)
            if not icon.isNull():
                self._line_icons.pop()
                self.drive_btn.setIcon(icon)
            navigation.insertWidget(navigation.indexOf(self.reload_btn) + 1, self.drive_btn)
            login = web_profile().google_login
            login.changed.connect(self._sync_drive)
            self._sync_drive()
            webikonok.bus().changed.connect(self._site_icon_changed)
        self.new_tab_btn = self._navigation_button("plus", "Új lap", self._open_new_tab)
        before = self.drive_btn if private_profile is None else self.reload_btn
        navigation.insertWidget(navigation.indexOf(before) + 1, self.new_tab_btn)
        self.lay.addLayout(navigation)
        if not self.firefox_mode:
            self._setup_find()
        self.warning = self._phishing_bar()
        self.lay.addWidget(self.warning)

        self.tabs.currentChanged.connect(self._sync_navigation)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        bar = self.tabs.tabBar()
        bar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        bar.customContextMenuRequested.connect(self._show_tab_menu)
        for keys, action in ((("Ctrl+Tab", "Ctrl+PgDown"), lambda: self.step_tab(1)),
                             (("Ctrl+Shift+Tab", "Ctrl+PgUp"), lambda: self.step_tab(-1)),
                             (("Ctrl+T",), self._open_new_tab),
                             (("Ctrl+W",), lambda: self._close_tab(self.tabs.currentIndex()))):
            for key in keys:
                shortcut = QShortcut(QKeySequence(key), self)
                shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
                shortcut.activated.connect(action)
        self.lay.addWidget(self.tabs, 1)
        self.tabs_timer = QTimer(self, singleShot=True, interval=1500)
        self.tabs_timer.timeout.connect(self.save_tabs)
        self.start_replaced = False                  # az eredeti első lapot bezárták: a mostani címét is megjegyzi
        self.apply_web_options()
        self.start_view = self._new_tab()
        if not self.firefox_mode:
            self._restore_tabs()
        self.tabs.currentChanged.connect(self._tabs_changed)
        self.tabs.currentChanged.connect(lambda _index: self.page_changed.emit())
        bar.tabMoved.connect(self._tabs_changed)
        self.start_view.page().profile().downloadRequested.connect(self._route_download)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._reload_start_tab)
        self.apply()
        if self.firefox_mode:
            self.title.show()
            self.tabs.hide()
            bar.hide()
            self.plus_btn.hide()
            self.glass_btn.hide()
            for i in range(navigation.count()):
                widget = navigation.itemAt(i).widget()
                if widget is not None and widget not in (self.address, self.drive_btn, vpn):
                    widget.hide()
            self.address.setText(self.data["url"])
            self.address.restore = lambda: self.address.setText(self.data["url"])
            self.lay.addStretch()
            for label, action in (
                    ("Megnyitás Firefoxban", self._open_address),
                    ("Google-bejelentkezés", lambda: self.open_url("https://accounts.google.com/"))):
                button = QPushButton(label)
                button.clicked.connect(action)
                self.lay.addWidget(button, 0, Qt.AlignmentFlag.AlignHCenter)
            self.lay.addStretch()

    @property
    def view(self):
        return self.tabs.currentWidget()

    def resizeEvent(self, event):
        """Keskeny kártyán a füleké a hely: előbb a Beállítások felirata, aztán a könyvjelzősáv tűnik el."""
        super().resizeEvent(event)
        width = event.size().width()
        named = width >= 680
        self.menu_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon if named
                                         else Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.menu_btn.setMinimumWidth(132 if named else 40)
        self.insecure.setText("⚠ " + tr("Nem titkosított") if named else "⚠")
        if self.bookmark_bar is not None:
            self.bookmark_bar.setVisible(width >= 540)

    # --- a nyitott lapok megjegyzése (a VPN-ablaké soha)
    def _tab_url(self, view) -> str:
        return view.property("pending_url") or view.url().toString()

    def _tabs_changed(self, *_):
        if self.private_profile is None and not self.closing:
            self.tabs_timer.start()

    def save_tabs(self):
        self.tabs_timer.stop()
        if self.firefox_mode or self.private_profile is not None or not self.settings.value(KEEP_TABS_KEY, True, type=bool):
            return
        kept, current = [], 0
        for index in range(self.tabs.count()):
            view = self.tabs.widget(index)
            start = view is self.start_view
            url = normalize_url(self._tab_url(view))
            if start and not self.start_replaced:
                url = ""                             # a kártya saját címe nyílik meg
            elif not url and not start:
                continue                             # üres lap
            if view is self.view:
                current = len(kept)
            kept.append(dict(url=url, title=self.tabs.tabText(index).replace("&&", "&"), start=start))
        key = TABS_KEY + self.data["id"]
        if len(kept) > 1 or self.start_replaced:
            self.settings.setValue(key, json.dumps(dict(tabs=kept[:MAX_KEPT_TABS], current=current),
                                                   ensure_ascii=False))
        else:
            self.settings.remove(key)

    def forget_tabs(self):
        self.tabs_timer.stop()
        self.settings.remove(TABS_KEY + self.data["id"])

    def _restore_tabs(self):
        """A lapok a helyükre kerülnek, de csak akkor töltődnek be, amikor rájuk kattintasz."""
        if self.private_profile is not None:
            return
        entries, current = load_tabs(self.settings, self.data["id"])
        for position, entry in enumerate(entries):
            if entry["start"]:
                self.start_url = entry["url"]
                self.start_replaced = bool(self.start_url)
                self.tabs.tabBar().moveTab(self.tabs.indexOf(self.start_view), position)
                continue
            view = self._new_tab(make_current=False)
            view.setProperty("pending_url", entry["url"])
            self._update_tab_title(view, entry["title"] or entry["url"])
            self.tabs.setTabIcon(self.tabs.indexOf(view), webikonok.icon_for(entry["url"], entry["title"]))
            self.tabs.tabBar().moveTab(self.tabs.indexOf(view), position)
        if entries:
            self.tabs.setCurrentIndex(current)

    def _load_pending(self, view):
        url = view.property("pending_url") if view is not None else None
        if url and self.loaded:
            view.setProperty("pending_url", None)
            view.setUrl(QUrl(url))

    def _keep_tabs(self, on):
        self.settings.setValue(KEEP_TABS_KEY, bool(on))
        if on:
            self.save_tabs()
        else:                                        # kikapcsoláskor a már mentett lapok is törlődnek
            for key in [k for k in self.settings.allKeys() if k.startswith(TABS_KEY)]:
                self.settings.remove(key)

    def _bookmarks(self):
        return {url: str(title) for url, title in self.settings.value(BOOKMARKS_KEY, {}, type=dict).items()
                if normalize_url(url)}

    def _fill_bookmarks(self, menu):
        self.bookmarks.menu(menu)

    def _set_bookmark(self, url, title):
        if normalize_url(url):
            self.bookmarks.save(url, url if title is not None else "", title, self.bookmarks.folders().get(url, ""))

    def _update_icon(self):
        """Világos / sötét váltáskor a vonalas gombikonok is újraszíneződnek."""
        super()._update_icon()
        color = _icon_color()
        if getattr(self, "_icon_tone", None) != color:
            self._icon_tone = color
            for button, name in getattr(self, "_line_icons", ()):
                button.setIcon(lucide_icon(name, color, 40))

    def _sync_drive(self, *_):
        """A Google Drive gomb akkor látszik, ha a webkártyában vagy a Kapocs Drive-jában be vagy jelentkezve."""
        on = web_profile().google_login.signed_in
        self.drive_btn.setVisible(on or self.settings.value("opt/gdrive", False, type=bool))

    def _site_icon_changed(self, name):
        for url, button in self.assistant_btns.items():
            if webikonok.host(url) == name:
                button.setIcon(webikonok.icon_for(url))
                self._line_icons = [entry for entry in self._line_icons if entry[0] is not button]

    def open_url(self, url):
        """Megnyitás új lapon. A kártya kezdőlapját nem cseréli le."""
        if self.firefox_mode:
            from .firefox_ablak import launch
            return launch(self, url)
        view = self._new_tab()
        view.setUrl(QUrl(url))
        view.setFocus()
        return view

    def step_tab(self, step):
        if self.tabs.count() > 1:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + step) % self.tabs.count())
            self.view.setFocus()

    def _tab_icon(self, view):
        index = self.tabs.indexOf(view)
        if index >= 0:
            muted = view.page().isAudioMuted()
            self.tabs.setTabIcon(index, lucide_icon("volume-x", "#B4532A", 40) if muted else view.icon())

    def _icon_changed(self, view, icon):
        self._tab_icon(view)
        if self.private_profile is None:             # a VPN-ablak oldalairól nem marad nyom
            webikonok.save(view.url().toString(), icon)

    def duplicate_tab(self, index):
        source = self.tabs.widget(index)
        view = self._new_tab()
        self.tabs.tabBar().moveTab(self.tabs.indexOf(view), index + 1)
        view.setUrl(QUrl(self._tab_url(source)))
        return view

    def toggle_mute(self, index):
        view = self.tabs.widget(index)
        view.page().setAudioMuted(not view.page().isAudioMuted())
        self._tab_icon(view)

    def tab_menu(self, index):
        menu = QMenu(self)
        muted = self.tabs.widget(index).page().isAudioMuted()
        menu.addAction(lucide_icon("copy", "#5D6166"), "Lap duplikálása", lambda: self.duplicate_tab(index))
        menu.addAction(lucide_icon("volume-2" if muted else "volume-x", "#5D6166"),
                       "Némítás feloldása" if muted else "Lap némítása", lambda: self.toggle_mute(index))
        close = menu.addAction(lucide_icon("x", "#B23B3B"), "Lap bezárása", lambda: self._close_tab(index))
        close.setEnabled(self.tabs.count() > 1)
        return menu

    def _show_tab_menu(self, pos):
        bar = self.tabs.tabBar()
        index = bar.tabAt(pos)
        if index >= 0:
            menu = self.tab_menu(index)
            menu.addSeparator()
            fill_tab_width_menu(menu.addMenu("Fülek szélessége"), self.settings, self)
            menu.exec(bar.mapToGlobal(pos))
            menu.deleteLater()

    def _navigation_button(self, icon, label, action):
        button = QToolButton(self)
        button.setIcon(lucide_icon(icon, _icon_color(), 40))
        self._line_icons.append((button, icon))
        button.setIconSize(QSize(NAV_ICON, NAV_ICON))
        button.setFixedSize(NAV_BUTTON, NAV_BUTTON)
        button.setToolTip(label)
        button.setAccessibleName(label)
        button.setAutoRaise(True)
        button.clicked.connect(action)
        return button

    def _setup_find(self):
        self.find_bar = QWidget(self)
        row = QHBoxLayout(self.find_bar)
        row.setContentsMargins(2, 2, 2, 2)
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText(tr("Keresés az oldalon"))
        self.find_edit.setMinimumWidth(30)
        row.addWidget(self.find_edit, 1)
        self.find_count = QLabel()
        row.addWidget(self.find_count)
        for symbol, label, action in (
                ("↑", tr("Előző találat") + " (Shift+Enter)", lambda: self._find(True)),
                ("↓", tr("Következő találat") + " (Enter)", self._find),
                ("×", tr("Bezárás") + " (Esc)", self._close_find)):
            button = QToolButton()
            button.setText(symbol)
            button.setToolTip(label)
            button.setAccessibleName(label)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda checked, fn=action: fn())
            row.addWidget(button)
        self.lay.addWidget(self.find_bar)
        self.find_bar.hide()
        self.find_page = None
        self.find_edit.textChanged.connect(lambda: self._find())
        self.tabs.currentChanged.connect(self._find_tab_changed)
        for key, owner, action in (
                ("Ctrl+F", self, self._open_find),
                ("Return", self.find_edit, self._find),
                ("Enter", self.find_edit, self._find),
                ("Shift+Return", self.find_edit, lambda: self._find(True)),
                ("Shift+Enter", self.find_edit, lambda: self._find(True)),
                ("Esc", self.find_bar, self._close_find)):
            shortcut = QShortcut(QKeySequence(key), owner)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(action)

    def _open_find(self):
        if self.view is None:
            return
        self.find_page = self.view.page()
        self.find_bar.show()
        self.find_edit.setFocus()
        self.find_edit.selectAll()

    def _find(self, backward=False):
        if self.find_page is None:
            return
        flags = QWebEnginePage.FindFlag
        self.find_count.clear()
        self.find_page.findText(self.find_edit.text(), flags.FindBackward if backward else flags(0))

    def _find_result(self, result):
        if self.sender() is self.find_page and self.find_edit.text():
            self.find_count.setText(f"{result.activeMatch()}/{result.numberOfMatches()}")

    def _find_navigation(self):
        if self.sender() is self.find_page:
            self._close_find(False)

    def _find_tab_changed(self, *_):
        if self.find_page is not None and (self.view is None or self.view.page() is not self.find_page):
            self._close_find(False)

    def _close_find(self, focus=True):
        if self.find_page is not None:
            self.find_page.findText("")
            self.find_page = None
        self.find_edit.clear()
        self.find_count.clear()
        self.find_bar.hide()
        if focus and self.view is not None:
            self.view.setFocus()

    def _new_tab(self, *, make_current=True):
        view = CardView(self.tabs, self.settings)
        page = WebCardPage(self.private_profile or web_profile(), view, self._new_tab)
        page.policy_settings = self.settings
        view.setPage(page)
        if not self.firefox_mode:
            page.findTextFinished.connect(self._find_result)
            page.loadStarted.connect(self._find_navigation)
        if self.private_profile is None:
            self._apply_popups(page)
            page.ad_blocker = WebAdBlocker(page, self._ads_enabled, self._ad_blocked)
        page.recommendedStateChanged.connect(self._background_state)
        self.glass.attach(page)
        if hasattr(page, "zoomFactorChanged"):
            page.zoomFactorChanged.connect(self._sync_zoom)
        view.setZoomFactor(self.data["zoom"] / 100)
        view.setProperty("tab_color", self.tabs.tabBar().next_color())
        self.tabs.addTab(view, "Új lap")
        view.iconChanged.connect(lambda icon: self._icon_changed(view, icon))
        self.tabs.setTabsClosable(self.tabs.count() > 1)
        view.titleChanged.connect(lambda title: self._update_tab_title(view, title))
        view.urlChanged.connect(lambda _url: self._update_address(view))
        page.loadFinished.connect(lambda ok: self._loaded(view, ok))
        for action in (page.WebAction.Back, page.WebAction.Forward):
            page.action(action).changed.connect(self._sync_history_buttons)
        if make_current:
            self.tabs.setCurrentWidget(view)
        return view

    def _ads_enabled(self):
        return self.web_options["ads"] and self.data.get("adblock", True)

    def _apply_popups(self, page):
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows,
                                     not self.web_options["popups"])

    def apply_web_options(self):
        old = self.web_options
        self.web_options = {key: self.settings.value("web/" + key, True, type=bool)
                            for key, _ in WEB_OPTIONS}
        normal = self.private_profile is None
        self.video_btn.setVisible(normal and not self.firefox_mode and self.web_options["download"])
        if normal:
            for index in range(self.tabs.count()):
                page = self.tabs.widget(index).page()
                self._apply_popups(page)
                if old.get("ads") != self.web_options["ads"]:
                    page.ad_blocker.sync()
        self._video_pace()
        self._reset_video()

    def _video_pace(self):
        """A videókeresés csak a látható weblapnál jár; minimalizált vagy tálcára rejtett ablaknál sem."""
        if self.private_profile is None and self.web_options["detect"] and not self.closing and on_screen(self):
            self.video_timer.start()
        else:
            self.video_timer.stop()

    def _reset_video(self):
        self.scan_id += 1
        self.video_mark.hide()
        view = self.view
        self.video_btn.setEnabled(view is not None and view.url().scheme() in ("http", "https"))
        if self.video_timer.isActive():
            self._scan_video()

    def _scan_video(self):
        view = self.view
        if self.closing or not self.video_timer.isActive() or view is None or not on_screen(view):
            return
        if view.url().scheme() not in ("http", "https"):
            return
        generation = self.scan_id

        def found(result):
            if not sip.isdeleted(self) and generation == self.scan_id and not self.closing:
                self.video_mark.setVisible(bool(result))

        # Elszigetelt JavaScript-környezet. Csak az elem jelenlétét kérdezzük le.
        view.page().runJavaScript(
            """Array.from(document.querySelectorAll('video')).some(v =>
                v.currentSrc || v.srcObject || v.getAttribute('src') || v.querySelector('source[src]:not([src=""])')) ||
                !!document.querySelector('meta[property="og:video"], meta[property="og:video:url"], iframe[src*="youtube.com/embed/"], iframe[src*="player.vimeo.com/video/"]')""",
            1, found)

    def _download_video(self):
        if self.private_profile is None and self.web_options["download"] and self.view is not None:
            url = self.view.url()
            if url.scheme() in ("http", "https"):
                self.video_requested.emit(url.toString())

    def _ad_blocked(self):
        self.ads_blocked += 1

    def set_adblock(self, on):
        """A hirdetésszűrő be- vagy kikapcsolása ezen a kártyán; a látható lap újratöltődik."""
        self._set(adblock=bool(on))
        for index in range(self.tabs.count()):
            self.tabs.widget(index).page().ad_blocker.sync()
        self.reload()

    def set_glass(self, on):
        """A weblap fehér háttere helyett üveg; kártyánként kapcsolható, a lap nem töltődik újra."""
        self._set(glass=bool(on))
        self._name_glass()
        self.glass.refresh()

    def _name_glass(self):
        self.glass_btn.setToolTip("Üveg háttér: bekapcsolva. Kattintásra az oldal eredeti színei jönnek vissza."
                                  if self.data.get("glass") else "Üveg háttér a weblap mögé (most kikapcsolva)")

    def _background_state(self, state):
        page = self.sender()
        # Csak a Chromium szerint is felfüggeszthető háttérlapokat állítjuk meg.
        from .profil import active, background
        background(page, state, active(self.settings))

    def _route_download(self, request):
        page = request.page()
        if page is not None and any(self.tabs.widget(index).page() is page for index in range(self.tabs.count())):
            # A VPN-ablak maga kérdezi meg a mentés helyét, a teljes oldal mentését pedig a felhasználó kéri.
            if self.private_profile is None and not request.isSavePageDownload() and not self._may_download(request):
                if not sip.isdeleted(request):
                    request.cancel()
                return
            # A kérdés közben a lap vagy maga a kérés is megszűnhetett.
            if not sip.isdeleted(self) and not self.closing and not sip.isdeleted(request):
                self.download_requested.emit(request)

    def _may_download(self, request) -> bool:
        """Kérdés minden letöltés előtt: a weblap kattintás nélkül is indíthat egyet. Ami ugyanarról a webhelyről a
        kérdés közben érkezik, arra ugyanaz a válasz vonatkozik."""
        if self.closing:
            return False
        page = request.page()
        site = display_host(page.url()) or display_host(request.url()) or "weblap"
        if self.download_box is not None:
            if site != self.download_site or self.downloads_waiting >= MAX_WAITING_DOWNLOADS:
                return False
            box = self.download_box
            self.downloads_waiting += 1
            box.text.setText(box.question + "\n\n" + tr("És még {n} fájl. A válasz mindegyikre érvényes.").format(
                n=self.downloads_waiting))
            loop = QEventLoop()
            box.finished.connect(loop.quit)
            box.destroyed.connect(loop.quit)
            loop.exec()
            return self._download_answer(box)
        if time.monotonic() - self.downloads_refused < 3:    # a Nem után a lap ne kérdezhessen vég nélkül
            return False
        # a láthatatlan (pl. írásirányt fordító) jelek a kiterjesztést is elrejthetnék
        name = "".join(c for c in web_download_name(request) if c.isprintable())
        box = GlassConfirm(self.window(), APP_NAME, tr("Ez a webhely fájlt töltene le a gépedre:") +
                           f" {site}\n\n{name}\n\n" + tr("Letöltöd?"))
        box.question = box.text.text()
        self.download_box, self.download_site, self.downloads_waiting = box, site, 0
        yes = False
        try:
            box.exec()
            yes = self._download_answer(box)
            return yes
        finally:
            if not sip.isdeleted(self):
                self.download_box = None
                if not yes:
                    self.downloads_refused = time.monotonic()
            if not sip.isdeleted(box):
                box.deleteLater()

    def _download_answer(self, box) -> bool:
        """Igen, ha közben sem a kártya, sem a kérdés nem szűnt meg."""
        return (not sip.isdeleted(self) and not self.closing and not sip.isdeleted(box)
                and box.result() == GlassConfirm.DialogCode.Accepted)

    def _open_new_tab(self):
        if self.firefox_mode:
            return self.open_url(self.data["url"])
        view = self._new_tab()
        view.setUrl(QUrl(self.data["url"]))
        self.address.setFocus()
        self.address.clear()
        self.address.setModified(True)

    def _update_tab_title(self, view, title):
        index = self.tabs.indexOf(view)
        if index >= 0:
            self.tabs.setTabText(index, title.replace("&", "&&") or tr("Új lap"))
            self.tabs.setTabToolTip(index, title)
            if view is self.view:
                self.page_changed.emit()

    def page_title(self) -> str:
        """Az éppen látszó lap címe; üres, ha még nem töltődött be, vagy privát a kártya."""
        view = self.view if self.loaded and not self.firefox_mode and self.private_profile is None else None
        return view.title() if view is not None and view.url().scheme() in ("http", "https") else ""

    def _close_tab(self, index):
        if self.tabs.count() <= 1:
            return
        view = self.tabs.widget(index)
        view.stop()
        self.tabs.removeTab(index)
        view.deleteLater()
        if view is self.start_view:
            self.start_view = self.tabs.widget(0)
            self.start_replaced = True
        self._tabs_changed()
        self.tabs.setTabsClosable(self.tabs.count() > 1)

    def _open_address(self):
        url = address_url(self.address.text())
        if self.firefox_mode:
            return self.open_url(url if not url.isEmpty() else self.data["url"])
        if self.view is not None and not url.isEmpty():
            self.address.setModified(False)
            self.view.setUrl(url)
            self.view.setFocus()

    def _sync_history_buttons(self):
        view = self.view
        # Üres lapnál nem kérdezzük: már a history() is elindítaná a lap webes folyamatát, a rejtett kártyákét is.
        opened = view is not None and not view.url().isEmpty()
        self.back_btn.setEnabled(opened and view.history().canGoBack())
        self.forward_btn.setEnabled(opened and view.history().canGoForward())

    def _update_address(self, view):
        self._tabs_changed()
        if view is self.view:
            self._reset_video()
            self.bookmarks.update()
            self._sync_insecure()
        if view is self.view and not (self.address.hasFocus() and self.address.isModified()):
            selected = self.address.hasFocus() and self.address.all_selected()
            self.address.setText(display_address(view.url()))
            if selected:                              # betöltés közben kattintott bele: a kijelölés maradjon
                self.address.selectAll()

    def zoom_percent(self) -> int:
        """A látható lap tényleges nagyítása; a Ctrl + görgő miatt eltérhet a kártya mentett értékétől."""
        return round(self.view.zoomFactor() * 100) if self.view is not None else self.data["zoom"]

    def _sync_zoom(self, *_):
        if not self.closing:
            self.zoom_btn.setText(f"{self.zoom_percent()}%")

    def _fill_zoom_menu(self):
        menu = self.zoom_btn.menu()
        menu.clear()
        self._add_choices(menu, [(f"{z}%", z) for z in ZOOMS], "zoom", self.zoom_percent())

    def _add_choices(self, menu, items, key, current):
        for label, value in items:
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(current == value)
            action.triggered.connect(lambda _=False, v=value: self._set(**{key: v}))

    # --- ismert adathalász webhely: nem nyílik meg, a kártya saját sávja szól (a weblap nem nyúlhat hozzá)
    def _phishing_bar(self):
        bar = QFrame()
        bar.setObjectName("phishingBar")
        bar.setStyleSheet("""
            QFrame#phishingBar {background:#8E1F2B; border-radius:8px;}
            QFrame#phishingBar QLabel {color:white; background:transparent;}
            QFrame#phishingBar QPushButton {color:white; background:rgba(255,255,255,40); padding:4px 12px;
                border:1px solid rgba(255,255,255,130); border-radius:8px;}
            QFrame#phishingBar QPushButton:hover {background:rgba(255,255,255,80);}""")
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 8, 12, 8)
        row.setSpacing(8)
        self.warning_text = QLabel()
        self.warning_text.setTextFormat(Qt.TextFormat.PlainText)
        self.warning_text.setWordWrap(True)
        self.warning_text.setMinimumWidth(0)
        self.warning_text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(self.warning_text, 1)
        self.warning_close, self.warning_open = QPushButton("Bezárás"), QPushButton("Mégis megnyitom")
        for button, action in ((self.warning_close, self._dismiss_phishing), (self.warning_open, self._open_phishing)):
            button.setProperty("keepColor", True)
            button.clicked.connect(action)
            row.addWidget(button)
        bar.hide()
        return bar

    def set_phishing(self, page, url, source=""):
        """url: a most letiltott cím; None: a lap engedélyezett címre lép, a régi figyelmeztetés eltűnik."""
        if self.closing:
            return
        for index in range(self.tabs.count()):
            view = self.tabs.widget(index)
            if view.page() is page:
                view.setProperty("phishing", None if url is None else (url, source))
                if url is not None and view is self.view:
                    self.side.setText("")            # a sáv megmondja, miért nem nyílt meg
                self._sync_phishing()

    def _sync_phishing(self):
        found = self.view.property("phishing") if self.view is not None else None
        if found:
            self.warning_text.setText(tr("Csalónak jelölt webhely: {site}. A Kapocs nem nyitotta meg. Ne adj meg rajta "
                                         "jelszót vagy bankkártyaadatot. (Forrás: {source})").format(
                                             site=display_host(found[0]), source=found[1]))
        self.warning.setVisible(bool(found))

    def _dismiss_phishing(self):
        self.view.setProperty("phishing", None)
        self._sync_navigation()

    def _open_phishing(self):
        view = self.view
        url = view.property("phishing")[0]
        adathalasz.open_anyway(url)
        view.setUrl(url)

    def _sync_insecure(self):
        view = self.view
        self.insecure.setVisible(not self.firefox_mode and view is not None and unencrypted(QUrl(self._tab_url(view))))

    def _sync_navigation(self):
        self._sync_zoom()
        self._sync_insecure()
        self._sync_phishing()
        self.bookmarks.update()
        self._sync_history_buttons()
        view = self.view
        self._load_pending(view)
        self._reset_video()
        self.address.setText(display_address(QUrl(self._tab_url(view))) if view is not None else "")

    # --- beállítások
    @property
    def home_height(self):
        return self.data["height"]

    def apply(self):
        d = self.data
        d["panel_pct"] = clamp_panel_pct(d.get("panel_pct", PANEL_PCT_DEFAULT))
        self.title.setText(f"<b>{_esc(d['title'])}</b>")
        self.title.setToolTip(d["url"])
        if not self.in_panel:
            self.setFixedHeight(d["height"])
        for index in range(self.tabs.count()):
            self.tabs.widget(index).setZoomFactor(d["zoom"] / 100)
        self._sync_zoom()
        if d["refresh"]:
            self.timer.start(d["refresh"] * 60 * 1000)
        else:
            self.timer.stop()

    def _set(self, *, resize_home=False, **kw):
        url_changed = "url" in kw and kw["url"] != self.data["url"]
        self.data.update(kw)
        self.apply()
        if resize_home and self.in_panel and "panel_pct" in kw and hasattr(self.window(), "desktop_content_row"):
            from .desktop.programablak import panel_resized
            panel_resized(self.window(), self.data["panel_pct"])
        if resize_home and not self.in_panel:
            self.home_width_requested.emit(self.data["id"], self.data["panel_pct"])
        if url_changed:
            self.start_url, self.start_replaced = "", False
        if url_changed and self.firefox_mode:
            self.address.setText(self.data["url"])
        if url_changed and self.loaded:
            self.start_view.setUrl(QUrl(self.data["url"]))
        self.changed.emit(dict(self.data))

    # --- betöltés: csak ha először látszik (a rejtett kártya nem tölt)
    def hideEvent(self, e):
        super().hideEvent(e)
        self.video_timer.stop()

    def showEvent(self, e):
        super().showEvent(e)
        self._video_pace()
        if self.firefox_mode:
            return
        if not self.loaded:
            self.loaded = True
            self.side.setText("Betöltés…")
            self.start_view.setProperty("pending_url", None)
            self.start_view.setUrl(QUrl(self.start_url or self.data["url"]))
            self._load_pending(self.view)

    def _loaded(self, view, ok):
        if view is self.view:
            self._sync_history_buttons()
            self._reset_video()
            self.side.setText("" if ok or view.property("phishing") else "Nem sikerült betölteni")

    def _reload_start_tab(self):
        if self.loaded and self.start_view.isVisible():
            self.start_view.reload()

    def reload(self):
        if not self.loaded:
            return
        self.side.setText("Frissítés…")
        self.view.reload()

    # --- menü
    def _fill_menu(self):
        m = self.menu_btn.menu()
        for action in m.actions():
            submenu = action.menu()
            if submenu and submenu.parent() is m:
                submenu.deleteLater()
        m.clear()
        if self.private_profile is not None:
            self._fill_bookmarks(m.addMenu("Könyvjelzők"))
            return
        m.addAction("Cím és név módosítása…", self.edit)
        window = self.window()
        if hasattr(window, "fill_web_side_menu"):
            window.fill_web_side_menu(m, self.data["id"])
        if self.firefox_mode:
            self._fill_bookmarks(m.addMenu("Könyvjelzők"))
            m.addAction("Kezdőcím megnyitása Firefoxban", lambda: self.open_url(self.data["url"]))
            m.addAction("Webkártya eltávolítása", self._remove)
            return
        for title, items, key, current in (
                ("Magasság", HEIGHTS, "height", self.data["height"]),
                ("Nagyítás", [(f"{z}%", z) for z in ZOOMS], "zoom", self.zoom_percent()),
                ("Automatikus frissítés", [(t, n) for n, t in REFRESHES], "refresh", self.data["refresh"])):
            self._add_choices(m.addMenu(title), items, key, current)
        add_split_ratio_menu(m, self)
        fill_tab_width_menu(m.addMenu("Fülek szélessége"), self.settings, self)
        keep = m.addAction("Nyitott lapok megjegyzése")
        keep.setCheckable(True)
        keep.setChecked(self.settings.value(KEEP_TABS_KEY, True, type=bool))
        keep.toggled.connect(self._keep_tabs)
        ads = m.addAction(tr("Hirdetésszűrő") + (tr(f" ({self.ads_blocked} kiszűrve)") if self.ads_blocked else ""))
        ads.setToolTip("Ha egy oldal rosszul működik, kapcsold ki ezen a kártyán")
        ads.setCheckable(True)
        ads.setChecked(self._ads_enabled())
        ads.setEnabled(self.web_options["ads"])
        if not self.web_options["ads"]:
            ads.setText("Hirdetésszűrő (központilag kikapcsolva)")
        ads.toggled.connect(self.set_adblock)
        m.addSeparator()
        firefox = m.addMenu("Firefox")
        firefox.addAction("Bejelentkezés a Firefox-fiókba…", lambda: self.open_url(FIREFOX_ACCOUNT_URL))
        firefox.addAction("Könyvjelzők átvétele a gépen lévő Firefoxból…", self.bookmarks.import_firefox_profile)
        firefox.addAction("Könyvjelzők importálása HTML-fájlból…", self.bookmarks.import_firefox)
        self._fill_bookmarks(m.addMenu("Könyvjelzők"))
        m.addAction("Megnyitás a böngészőben",
                    lambda: QDesktopServices.openUrl(self.view.url() if self.loaded else QUrl(self.data["url"])))
        m.addAction("Vissza a kezdő címre", lambda: self.view.setUrl(QUrl(self.data["url"])))
        m.addSeparator()
        m.addAction("Kártya törlése", self._remove)

    def _ask_panel_pct(self):
        cur = _current_pct(self)
        pct, ok = QInputDialog.getInt(
            self.window(), "Osztott nézet aránya",
            "A webkártya szélessége oldalsáv melletti nézetben (%):\n"
            "(A fennmaradó rész a bal oldali oldalé.)",
            cur, PANEL_PCT_RANGE[0], PANEL_PCT_RANGE[1], 1)
        if ok:
            self._set(panel_pct=pct, resize_home=True)

    def edit(self):
        r = ask_webcard(self.window(), self.data["url"], self.data["title"],
                        "Weblap kártya módosítása", _current_pct(self))
        if r:
            self._set(url=r[0], title=r[1], panel_pct=r[2], resize_home=r[2] != _current_pct(self))

    def _remove(self):
        if confirm(self.window(), f"Törlöd a(z) „{self.data['title']}” weblap kártyát a Kezdőlapról?"):
            self.remove_requested.emit(self.data["id"])

    def shutdown(self):
        self.video_timer.stop()
        self.timer.stop()
        if not self.closing:
            self.save_tabs()
        self.closing, self.loaded = True, False      # a lapok lebontása már ne töltsön és ne mentsen
        if self.download_box is not None and not sip.isdeleted(self.download_box):
            self.download_box.reject()
        while self.tabs.count():
            view = self.tabs.widget(0)
            view.stop()
            self.tabs.removeTab(0)
            if not sip.isdeleted(view):
                sip.delete(view)


def _esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def ask_webcard(parent, url: str = "", title: str = "", caption: str = "Új weblap kártya",
                panel_pct: int = PANEL_PCT_DEFAULT):
    """Cím, név és osztott nézeti arány bekérése. (url, név, panel_pct) vagy None."""
    dlg = QDialog(parent)
    dlg.setWindowTitle(caption)
    form = QFormLayout(dlg)
    info = QLabel("Egy weboldal a Kezdőlapon, pl. <b>portfolio.hu</b> vagy <b>hvg.hu</b>. "
                  "Szerkesztés módban a „Méret” gombbal szélesebbre vagy keskenyebbre állíthatod, "
                  "a kártya Beállítások menüjében pedig a magasságát, a nagyítást és az osztott nézet arányát.")
    info.setWordWrap(True)
    form.addRow(info)
    new_card = not url and not title
    if new_card:
        url, title = "www.google.hu", "google"
    url_e = QLineEdit(url)
    url_e.selectAll()
    url_e.setPlaceholderText("https://…")
    name_e = QLineEdit(title)
    name_e.setPlaceholderText("(üresen: a weboldal neve)")
    def clear_default_name():
        if new_card and not name_e.isModified() and name_e.text() == "google":
            name_e.clear()

    url_e.textEdited.connect(clear_default_name)
    urow = QHBoxLayout()
    urow.addWidget(url_e, 1)
    rb = QPushButton("Router")
    rb.setToolTip("A router beállítófelülete (a Kapocs kitalálja a címét)")

    def fill_router():
        gw = default_gateway()
        if gw:
            clear_default_name()
            url_e.setText(f"http://{gw}/")
            if not name_e.text().strip():
                name_e.setText("Router")
        else:
            err.setText("Nem találom a routert (nincs hálózat?). Írd be a címét, pl. 192.168.1.1")
            err.show()
    rb.clicked.connect(fill_router)
    urow.addWidget(rb)
    form.addRow("Cím:", urow)
    form.addRow("Név:", name_e)
    pct_box = QSpinBox()
    pct_box.setRange(PANEL_PCT_RANGE[0], PANEL_PCT_RANGE[1])
    pct_box.setSingleStep(5)
    pct_box.setSuffix(" %")
    pct_box.setValue(clamp_panel_pct(panel_pct))
    pct_box.setToolTip("Oldalsávból megnyitott oldal mellett a webkártya szélessége %-ban.")
    form.addRow("Osztott nézetben:", pct_box)
    err = QLabel()
    err.setStyleSheet("color: #dc2626;")
    err.hide()
    form.addRow(err)
    bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    form.addRow(bb)
    result = []

    def ok():
        u = normalize_url(url_e.text())
        if not u:
            err.setText("Ez nem weblap címe (pl. https://hvg.hu vagy portfolio.hu).")
            err.show()
            return
        result.append((u, name_e.text().strip()[:60] or title_from_url(u), pct_box.value()))
        dlg.accept()
    bb.accepted.connect(ok)
    bb.rejected.connect(dlg.reject)
    dlg.resize(460, dlg.sizeHint().height())
    dlg.exec()
    return result[0] if result else None


__all__ = [n for n in list(globals()) if not n.startswith("_")]
