"""Kezdőlap – weblap-kártyák: egy-egy weboldal (pl. Portfolio, HVG) közvetlenül a Kezdőlapon.

Akárhány felvehető (Kezdőlap → testreszabás → „＋ Weblap kártya”). A szélesség a többi kártyához
hasonlóan a „Méret” gombbal állítható, a magasság, a nagyítás és az automatikus frissítés a kártya
„⋯” menüjéből. A lista a beállításokba kerül (home/webcards); a weblapok sütijei egy közös, tartós
profilban maradnak meg (~/.local/share/kapocs/QtWebEngine/weblapok), így a bejelentkezés is megmarad.
"""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .kezdolap_elemek import HCard
from .router import install_local_handlers, default_gateway

WEB_KEY = "home/webcards"
WEB_PREFIX = "web-"
WEB_SPAN = 6                                  # alapból fél szélesség
HEIGHTS = (("Alacsony", 320), ("Közepes", 480), ("Magas", 680), ("Nagyon magas", 900))
ZOOMS = (50, 67, 75, 90, 100, 110, 125)
REFRESHES = ((0, "Nincs"), (5, "5 percenként"), (15, "15 percenként"), (30, "30 percenként"),
             (60, "Óránként"))
DEFAULT_HEIGHT, DEFAULT_ZOOM = 480, 90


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
                refresh=refresh if refresh in dict(REFRESHES) else 0)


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


def new_webcard(url: str, title: str = "") -> dict:
    u = normalize_url(url)
    if not u:
        raise ValueError("Ez nem weblap címe (pl. https://hvg.hu vagy portfolio.hu).")
    return _clean(dict(id=WEB_PREFIX + uuid.uuid4().hex[:8], url=u, title=title))


# ---------------------------------------------------------------- böngésző
_PROFILE = []


def web_profile() -> QWebEngineProfile:
    """A weblap-kártyák közös, tartós profilja (sütik, bejelentkezés)."""
    if not _PROFILE:
        prof = QWebEngineProfile("weblapok")
        prof.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        prof.setHttpUserAgent(re.sub(r"\s*QtWebEngine/\S+", "", prof.httpUserAgent()))
        prof.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, True)
        _PROFILE.append(prof)
    return _PROFILE[0]


class _ExternalPage(QWebEnginePage):
    """Új ablakot kérő link (target=_blank): a rendes böngészőben nyílik meg, nem a kártyában."""

    def __init__(self, profile, parent=None):
        super().__init__(profile, parent)
        self.urlChanged.connect(self._open)

    def _open(self, url):
        if url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)
        self.deleteLater()


class WebCardPage(QWebEnginePage):
    def createWindow(self, _type):
        return _ExternalPage(self.profile(), self)


# ---------------------------------------------------------------- a kártya
class WebCard(HCard):
    """Egy weboldal a Kezdőlapon. Jelzések: changed(dict) – beállítás változott; remove_requested(id)."""
    changed = pyqtSignal(dict)
    remove_requested = pyqtSignal(str)

    def __init__(self, data: dict, parent=None):
        super().__init__(data["title"], "globe", parent)
        self.data = dict(data)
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
        self.menu_btn.setToolTip("Magasság, nagyítás, automatikus frissítés, cím módosítása, törlés")
        self.menu_btn.setAutoRaise(True)
        self.menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu_btn.setMenu(QMenu(self.menu_btn))
        self.menu_btn.menu().aboutToShow.connect(self._fill_menu)
        head.addWidget(self.menu_btn)
        self.view = QWebEngineView(self)
        self.view.setPage(WebCardPage(web_profile(), self.view))
        install_local_handlers(self.view.page(), self.window)   # router / NAS: saját tanúsítvány, jelszóablak
        self.view.page().loadFinished.connect(self._loaded)
        self.lay.addWidget(self.view, 1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.reload)
        self.apply()

    # --- beállítások
    def apply(self):
        d = self.data
        self.title.setText(f"<b>{_esc(d['title'])}</b>")
        self.title.setToolTip(d["url"])
        self.setFixedHeight(d["height"])
        self.view.setZoomFactor(d["zoom"] / 100)
        if d["refresh"]:
            self.timer.start(d["refresh"] * 60 * 1000)
        else:
            self.timer.stop()

    def _set(self, **kw):
        url_changed = "url" in kw and kw["url"] != self.data["url"]
        self.data.update(kw)
        self.apply()
        if url_changed and self.loaded:
            self.view.setUrl(QUrl(self.data["url"]))
        self.changed.emit(dict(self.data))

    # --- betöltés: csak ha először látszik (a rejtett kártya nem tölt)
    def showEvent(self, e):
        super().showEvent(e)
        if not self.loaded:
            self.loaded = True
            self.side.setText("Betöltés…")
            self.view.setUrl(QUrl(self.data["url"]))

    def _loaded(self, ok):
        self.side.setText("" if ok else "Nem sikerült betölteni")

    def reload(self):
        if not self.loaded:
            return
        self.side.setText("Frissítés…")
        self.view.reload()

    # --- menü
    def _fill_menu(self):
        m = self.menu_btn.menu()
        m.clear()
        m.addAction("Frissítés", self.reload)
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
        m.addSeparator()
        m.addAction("Megnyitás a böngészőben",
                    lambda: QDesktopServices.openUrl(self.view.url() if self.loaded else QUrl(self.data["url"])))
        m.addAction("Vissza a kezdő címre", lambda: self.view.setUrl(QUrl(self.data["url"])))
        m.addSeparator()
        m.addAction("Kártya törlése", self._remove)

    def edit(self):
        r = ask_webcard(self.window(), self.data["url"], self.data["title"], "Weblap kártya módosítása")
        if r:
            self._set(url=r[0], title=r[1])

    def _remove(self):
        if confirm(self.window(), f"Törlöd a(z) „{self.data['title']}” weblap kártyát a Kezdőlapról?"):
            self.remove_requested.emit(self.data["id"])

    def shutdown(self):
        self.timer.stop()
        self.view.stop()


def _esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def ask_webcard(parent, url: str = "", title: str = "", caption: str = "Új weblap kártya"):
    """Cím és név bekérése. (url, név) vagy None."""
    dlg = QDialog(parent)
    dlg.setWindowTitle(caption)
    form = QFormLayout(dlg)
    info = QLabel("Egy weboldal a Kezdőlapon, pl. <b>portfolio.hu</b> vagy <b>hvg.hu</b>. "
                  "Szerkesztés módban a „Méret” gombbal szélesebbre vagy keskenyebbre állíthatod, "
                  "a kártya ⋯ menüjében pedig a magasságát és a nagyítást.")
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
        result.append((u, name_e.text().strip()[:60] or title_from_url(u)))
        dlg.accept()
    bb.accepted.connect(ok)
    bb.rejected.connect(dlg.reject)
    dlg.resize(460, dlg.sizeHint().height())
    dlg.exec()
    return result[0] if result else None


__all__ = [n for n in list(globals()) if not n.startswith("_")]
