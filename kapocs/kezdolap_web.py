"""Kezdőlap – weblap-kártyák: egy-egy weboldal (pl. Portfolio, HVG) közvetlenül a Kezdőlapon.

Akárhány felvehető (Kezdőlap → testreszabás → „＋ Weblap kártya”). A szélesség a többi kártyához
hasonlóan a „Méret” gombbal állítható, a magasság, a nagyítás és az automatikus frissítés a kártya
„⋯” menüjéből. A lista a beállításokba kerül (home/webcards); a weblapok sütijei egy közös, tartós
profilban maradnak meg (~/.local/share/kapocs/QtWebEngine/weblapok), így a bejelentkezés is megmarad.
"""
from urllib.parse import urlencode

from PyQt6.QtWidgets import QSizePolicy

from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .kezdolap_elemek import HCard
from .router import default_gateway

WEB_KEY = "home/webcards"
WEB_PREFIX = "web-"
from .konyvjelzok import Bookmarks, BOOKMARKS_KEY
WEB_SPAN = 6                                  # alapból fél szélesség
HEIGHTS = (("Alacsony", 320), ("Közepes", 480), ("Magas", 680), ("Nagyon magas", 900))
ZOOMS = (50, 67, 75, 90, 100, 110, 125)
REFRESHES = ((0, "Nincs"), (5, "5 percenként"), (15, "15 percenként"), (30, "30 percenként"),
             (60, "Óránként"))
DEFAULT_HEIGHT, DEFAULT_ZOOM = 480, 90
PANEL_PCT_DEFAULT = 50
PANEL_PCT_RANGE = (20, 80)
PANEL_PCT_PRESETS = (25, 30, 35, 40, 50, 60, 65, 70)


def add_split_ratio_menu(menu, card):
    """Közös almenü a webkártya oldalsáv melletti szélességéhez (%)."""
    sub = menu.addMenu("Osztott nézet aránya")
    cur_pct = clamp_panel_pct(card.data.get("panel_pct", PANEL_PCT_DEFAULT))
    for pct in PANEL_PCT_PRESETS:
        a = sub.addAction(f"{pct}% kártya / {100 - pct}% oldal")
        a.setCheckable(True)
        a.setChecked(cur_pct == pct)
        a.triggered.connect(lambda _=False, p=pct: card._set(panel_pct=p))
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
                height=max(200, min(1400, height)), zoom=max(25, min(300, zoom)),
                refresh=refresh if refresh in dict(REFRESHES) else 0,
                panel_pct=clamp_panel_pct(d.get("panel_pct", PANEL_PCT_DEFAULT)))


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


# ---------------------------------------------------------------- böngésző
_PROFILES = {}


def web_profile(name="weblapok") -> QWebEngineProfile:
    if name not in _PROFILES:
        prof = QWebEngineProfile(name)
        prof.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        prof.setHttpUserAgent(re.sub(r"\s*QtWebEngine/\S+", "", prof.httpUserAgent()))
        prof.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, True)
        _PROFILES[name] = prof
    return _PROFILES[name]


def shutdown_profiles():
    """Kilépéskor a megosztott profilok törlése az oldalak után (különben a QtWebEngine figyelmeztet)."""
    for prof in list(_PROFILES.values()):
        if not sip.isdeleted(prof):
            sip.delete(prof)
    _PROFILES.clear()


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

    def createWindow(self, window_type):
        background = window_type == QWebEnginePage.WebWindowType.WebBrowserBackgroundTab
        return self.open_tab(make_current=not background).page()


class AddressBar(QLineEdit):
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.isModified():
            self.clear()
            self.setModified(True)
        super().mousePressEvent(event)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if not self.text().strip():
            self.restore()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.restore()
            return
        super().keyPressEvent(event)


class BookmarkTabs(QTabWidget):
    def __init__(self):
        super().__init__()
        self.setUsesScrollButtons(True)

    def minimumSizeHint(self):
        size = super().minimumSizeHint()
        size.setWidth(0)
        return size


# ---------------------------------------------------------------- a kártya
class WebCard(HCard):
    """Egy weboldal a Kezdőlapon. Jelzések: changed(dict) – beállítás változott; remove_requested(id)."""
    changed = pyqtSignal(dict)
    remove_requested = pyqtSignal(str)
    download_requested = pyqtSignal(object)

    def __init__(self, data: dict, parent=None, *, settings=None, private_profile=None):
        super().__init__(data["title"], "globe", parent)
        self.in_panel = False
        self.private_profile = private_profile
        self.data = dict(data)
        self.settings = settings if settings is not None else QSettings(APP_ID, APP_ID)
        self.loaded = False
        head = self.lay.itemAt(0).layout()
        self.reload_btn = QToolButton()
        self.reload_btn.setIcon(lucide_icon("refresh-cw", "#5D6166", 40))
        self.reload_btn.setIconSize(QSize(16, 16))
        self.reload_btn.setToolTip("Frissítés")
        self.reload_btn.setAutoRaise(True)
        self.reload_btn.clicked.connect(self.reload)
        head.addWidget(self.reload_btn)
        self.menu_btn = QToolButton()
        self.menu_btn.setText("⋯")
        self.menu_btn.setToolTip("Könyvjelzők és további műveletek")
        self.menu_btn.setAutoRaise(True)
        self.menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu_btn.setMenu(QMenu(self.menu_btn))
        self.menu_btn.menu().aboutToShow.connect(self._fill_menu)
        head.addWidget(self.menu_btn)
        navigation = QHBoxLayout()
        navigation.setSpacing(4)
        self.back_btn = self._navigation_button("arrow-left", "Vissza", lambda: self.view.back())
        self.forward_btn = self._navigation_button("arrow-right", "Előre", lambda: self.view.forward())
        navigation.addWidget(self.back_btn)
        navigation.addWidget(self.forward_btn)
        self.home_btn = self._navigation_button("house", "Kezdőlap – Google",
                                                lambda: self.view.setUrl(QUrl("https://www.google.com")))
        navigation.addWidget(self.home_btn)
        self.address = AddressBar()
        self.address.restore = self._sync_navigation
        self.address.setAccessibleName("Webcím vagy keresés")
        self.address.setPlaceholderText("Webcím vagy keresés")
        self.address.setMinimumWidth(0)
        self.address.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.address.returnPressed.connect(self._open_address)
        navigation.addWidget(self.address, 1)
        self.bookmarks = Bookmarks(self, navigation)
        if private_profile is None:
            from .vpn import start
            vpn = QToolButton()
            vpn.setText("VPN")
            vpn.setToolTip("Megnyitás külön WireGuard VPN-ablakban")
            vpn.clicked.connect(lambda: start(self))
            navigation.addWidget(vpn)
        navigation.addWidget(self._navigation_button("plus", "Új lap", self._open_new_tab))
        self.lay.addLayout(navigation)

        self.tabs = BookmarkTabs()
        self.tabs.setDocumentMode(True)
        self.tabs.setMovable(True)
        self.tabs.setElideMode(Qt.TextElideMode.ElideRight)
        self.tabs.currentChanged.connect(self._sync_navigation)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.lay.addWidget(self.tabs, 1)
        self.start_view = self._new_tab()
        self.start_view.page().profile().downloadRequested.connect(self._route_download)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._reload_start_tab)
        self.apply()

    @property
    def view(self):
        return self.tabs.currentWidget()

    def _bookmarks(self):
        return {url: str(title) for url, title in self.settings.value(BOOKMARKS_KEY, {}, type=dict).items()
                if normalize_url(url)}

    def _fill_bookmarks(self, menu):
        self.bookmarks.menu(menu)

    def _set_bookmark(self, url, title):
        if normalize_url(url):
            self.bookmarks.save(url, url if title is not None else "", title, self.bookmarks.folders().get(url, ""))

    def _navigation_button(self, icon, label, action):
        button = QToolButton()
        button.setIcon(lucide_icon(icon, "#5D6166", 40))
        button.setIconSize(QSize(16, 16))
        button.setToolTip(label)
        button.setAccessibleName(label)
        button.setAutoRaise(True)
        button.clicked.connect(action)
        return button

    def _new_tab(self, *, make_current=True):
        view = QWebEngineView(self.tabs)
        page = WebCardPage(self.private_profile or web_profile(), view, self._new_tab)
        view.setPage(page)
        page.recommendedStateChanged.connect(self._background_state)
        view.setZoomFactor(self.data["zoom"] / 100)
        self.tabs.addTab(view, "Új lap")
        self.tabs.setTabsClosable(self.tabs.count() > 1)
        view.titleChanged.connect(lambda title: self._update_tab_title(view, title))
        view.urlChanged.connect(lambda _url: self._update_address(view))
        page.loadFinished.connect(lambda ok: self._loaded(view, ok))
        for action in (page.WebAction.Back, page.WebAction.Forward):
            page.action(action).changed.connect(self._sync_history_buttons)
        if make_current:
            self.tabs.setCurrentWidget(view)
        return view

    def _background_state(self, state):
        page = self.sender()
        # Csak a Chromium szerint is felfüggeszthető háttérlapokat állítjuk meg.
        if state == page.LifecycleState.Active:
            page.setLifecycleState(state)
        elif not page.isVisible() and page.lifecycleState() == page.LifecycleState.Active:
            page.setLifecycleState(page.LifecycleState.Frozen)

    def _route_download(self, request):
        page = request.page()
        if page is not None and any(self.tabs.widget(index).page() is page for index in range(self.tabs.count())):
            self.download_requested.emit(request)

    def _open_new_tab(self):
        view = self._new_tab()
        view.setUrl(QUrl(self.data["url"]))
        self.address.setFocus()
        self.address.clear()
        self.address.setModified(True)

    def _update_tab_title(self, view, title):
        index = self.tabs.indexOf(view)
        if index >= 0:
            self.tabs.setTabText(index, title.replace("&", "&&") or "Új lap")
            self.tabs.setTabToolTip(index, title)

    def _close_tab(self, index):
        if self.tabs.count() <= 1:
            return
        view = self.tabs.widget(index)
        view.stop()
        self.tabs.removeTab(index)
        view.deleteLater()
        if view is self.start_view:
            self.start_view = self.tabs.widget(0)
        self.tabs.setTabsClosable(self.tabs.count() > 1)

    def _open_address(self):
        url = address_url(self.address.text())
        if self.view is not None and not url.isEmpty():
            self.address.setModified(False)
            self.view.setUrl(url)
            self.view.setFocus()

    def _sync_history_buttons(self):
        view = self.view
        self.back_btn.setEnabled(view is not None and view.history().canGoBack())
        self.forward_btn.setEnabled(view is not None and view.history().canGoForward())

    def _update_address(self, view):
        if view is self.view:
            self.bookmarks.update()
        if view is self.view and not (self.address.hasFocus() and self.address.isModified()):
            self.address.setText(view.url().toDisplayString())

    def _sync_navigation(self):
        self.bookmarks.update()
        self._sync_history_buttons()
        view = self.view
        self.address.setText(view.url().toDisplayString() if view is not None else "")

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
        if d["refresh"]:
            self.timer.start(d["refresh"] * 60 * 1000)
        else:
            self.timer.stop()

    def _set(self, **kw):
        url_changed = "url" in kw and kw["url"] != self.data["url"]
        self.data.update(kw)
        self.apply()
        if url_changed and self.loaded:
            self.start_view.setUrl(QUrl(self.data["url"]))
        self.changed.emit(dict(self.data))

    # --- betöltés: csak ha először látszik (a rejtett kártya nem tölt)
    def showEvent(self, e):
        super().showEvent(e)
        if not self.loaded:
            self.loaded = True
            self.side.setText("Betöltés…")
            self.start_view.setUrl(QUrl(self.data["url"]))

    def _loaded(self, view, ok):
        if view is self.view:
            self._sync_history_buttons()
            self.side.setText("" if ok else "Nem sikerült betölteni")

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
        m.addAction("Frissítés", self.reload)
        if self.private_profile is not None:
            self._fill_bookmarks(m.addMenu("Könyvjelzők"))
            return
        m.addAction("Cím és név módosítása…", self.edit)
        for title, items, key, fmt in (
                ("Magasság", HEIGHTS, "height", None),
                ("Nagyítás", [(f"{z}%", z) for z in ZOOMS], "zoom", None),
                ("Automatikus frissítés", [(t, n) for n, t in REFRESHES], "refresh", None)):
            sub = m.addMenu(title)
            for label, val in items:
                a = sub.addAction(label)
                a.setCheckable(True)
                a.setChecked(self.data[key] == val)
                a.triggered.connect(lambda _=False, k=key, v=val: self._set(**{k: v}))
        add_split_ratio_menu(m, self)
        m.addSeparator()
        self._fill_bookmarks(m.addMenu("Könyvjelzők"))
        m.addAction("Megnyitás a böngészőben",
                    lambda: QDesktopServices.openUrl(self.view.url() if self.loaded else QUrl(self.data["url"])))
        m.addAction("Vissza a kezdő címre", lambda: self.view.setUrl(QUrl(self.data["url"])))
        m.addSeparator()
        m.addAction("Kártya törlése", self._remove)

    def _ask_panel_pct(self):
        cur = clamp_panel_pct(self.data.get("panel_pct", PANEL_PCT_DEFAULT))
        pct, ok = QInputDialog.getInt(
            self.window(), "Osztott nézet aránya",
            "A webkártya szélessége oldalsáv melletti nézetben (%):\n"
            "(A fennmaradó rész a bal oldali oldalé.)",
            cur, PANEL_PCT_RANGE[0], PANEL_PCT_RANGE[1], 1)
        if ok:
            self._set(panel_pct=pct)

    def edit(self):
        r = ask_webcard(self.window(), self.data["url"], self.data["title"],
                        "Weblap kártya módosítása", self.data.get("panel_pct", PANEL_PCT_DEFAULT))
        if r:
            self._set(url=r[0], title=r[1], panel_pct=r[2])

    def _remove(self):
        if confirm(self.window(), f"Törlöd a(z) „{self.data['title']}” weblap kártyát a Kezdőlapról?"):
            self.remove_requested.emit(self.data["id"])

    def shutdown(self):
        self.timer.stop()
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
                  "a kártya ⋯ menüjében pedig a magasságát, a nagyítást és az osztott nézet arányát.")
    info.setWordWrap(True)
    form.addRow(info)
    url_e = QLineEdit(url)
    url_e.setPlaceholderText("https://…")
    name_e = QLineEdit(title)
    name_e.setPlaceholderText("(üresen: a weboldal neve)")
    urow = QHBoxLayout()
    urow.addWidget(url_e, 1)
    rb = QPushButton("Router")
    rb.setToolTip("A router beállítófelülete (a Kapocs kitalálja a címét)")

    def fill_router():
        gw = default_gateway()
        if gw:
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
