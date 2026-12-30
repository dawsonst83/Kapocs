"""Fájltárhely-letöltő: Rapidgator és társai egy kis, beépített böngészőablakban.

Ezek a tárhelyek a captcha / várakozás után egyetlen kérésre érvényes linket adnak, ezért a Kapocs
saját letöltője (amely a linket újra elkéri) nem tudja letölteni őket. Itt az oldal a Kapocs saját
ablakában nyílik meg (címsor és fülek nélkül, nem böngészésre), a captchát te oldod meg, és amikor
a letöltés elindul, a böngészőmotor ugyanazzal a kéréssel tölti le – a Letöltések listájában.

Hirdetések: a reklám- és felugró-ablak-hálózatok kéréseit a profil el sem indítja, a kattintásra
nyíló új ablakokat pedig nem mutatja (ha ugyanarra a tárhelyre visznek, a saját ablakában nyitja meg).

Ha a letöltés megszakad, vagy a Kapocs újraindul, a félkész fájlt a saját letöltő próbálja folytatni
(HTTP Range, a tárhely sütijeivel). Prémium fióknál ez általában megy; ingyenesnél a link többnyire
lejár, akkor a fájl oldalát kell újra megnyitni.
"""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .letoltes_vezerlok import sorted_folder
from .letoltes import Download, SPENT_LINK_HTTP, safe_name, name_from_url, valid_url, web_download_name
from .nyelv import tr

from PyQt6.QtWebEngineCore import QWebEngineUrlRequestInterceptor, QWebEngineUrlRequestInfo
from PyQt6.QtNetwork import QNetworkCookie  # noqa: F401  (a sütik típusa)

PROFILE_NAME = "fajltarhely"
POPUP_KEEP_MS = 30000            # egy rejtett felugró oldal ennyi ideig adhat még letöltést

# Fájltárhelyek, amelyek egyszer használatos linket adnak (ugyanaz a lista, mint a Firefox-bővítmény
# szabalyok.js fájljában – ha bővül, mindkét helyen kell).
HOSTER_HOSTS = (
    "filejoker.net", "rapidgator.net", "rg.to", "nitroflare.com", "nitro.download", "katfile.com", "katfile.cloud",
    "turbobit.net", "turbobit.cc", "hitfile.net", "uploaded.net", "ul.to", "ddownload.com",
    "1fichier.com", "alfafile.net", "fikper.com", "filefox.cc", "hexupload.net", "uploadgig.com",
    "keep2share.cc", "k2s.cc", "fboom.me", "tezfiles.com", "filespace.com", "dropapk.to",
    "drop.download", "usersdrive.com", "clicknupload.click", "clicknupload.to", "mexa.sh",
    "wupfile.com", "uploadrar.com", "rosefile.net", "filestore.me", "daofile.com", "fastfile.cc",
)

# Reklám-, felugró- és követőhálózatok (csak a domain; az aldomainjeik is). Szándékosan rövid:
# a fájltárhelyeken ezek a gyakoriak. Bővíthető.
AD_HOSTS = (
    "doubleclick.net", "googlesyndication.com", "googleadservices.com", "adservice.google.com",
    "googletagservices.com", "google-analytics.com", "googletagmanager.com", "adnxs.com",
    "amazon-adsystem.com", "criteo.com", "criteo.net", "taboola.com", "outbrain.com",
    "popads.net", "popcash.net", "propellerads.com", "propellerclick.com", "adsterra.com",
    "adsterratech.com", "exoclick.com", "exosrv.com", "juicyads.com", "trafficjunky.net",
    "trafficstars.com", "tsyndicate.com", "hilltopads.net", "hilltopads.com", "clickadu.com",
    "adcash.com", "admaven.com", "ad-maven.com", "galaksion.com", "onclickads.net",
    "onclkds.com", "monetag.com", "a-ads.com", "richpush.co", "pushame.com", "evadav.com",
    "mgid.com", "revcontent.com", "zeropark.com", "plugrush.com", "ero-advertising.com",
    "adskeeper.com", "adspyglass.com", "bidvertiser.com", "yllix.com", "popmyads.com",
    "clickaine.com", "adxpansion.com", "pushground.com", "adtng.com", "realsrv.com",
    "highperformanceformat.com", "profitablecpmrate.com", "effectivecpmrate.com",
    "displayvertising.com", "dolohen.com", "acint.net", "scorecardresearch.com",
    "quantserve.com", "hotjar.com", "facebook.net", "yandex.ru", "mc.yandex.ru",
)


def host_of(url) -> str:
    try:
        u = url.host() if isinstance(url, QUrl) else urlsplit(str(url or "")).hostname or ""
    except ValueError:
        return ""
    return (u or "").lower().rstrip(".")


def _matches(host: str, domains) -> str:
    """A domain, amelyhez a host tartozik (önmaga vagy aldomain), különben ''."""
    for d in domains:
        if host == d or host.endswith("." + d):
            return d
    return ""


def is_hoster_url(url) -> bool:
    """Egy egyszer használatos linket adó fájltárhely oldala (http/https)?"""
    s = url.toString() if isinstance(url, QUrl) else str(url or "")
    return valid_url(s) and bool(_matches(host_of(s), HOSTER_HOSTS))


def is_ad_url(url) -> bool:
    return bool(_matches(host_of(url), AD_HOSTS))


def same_site(a, b) -> bool:
    """Ugyanaz a webhely (az utolsó két címke egyezik, pl. pr12.rapidgator.net ~ rapidgator.net)?"""
    ha, hb = host_of(a), host_of(b)
    if not ha or not hb:
        return False
    return ha.split(".")[-2:] == hb.split(".")[-2:]


# a fő keretben ezekre a végződésekre mutató link weboldal, nem fájl
WEB_EXTS = {"", ".htm", ".html", ".php", ".asp", ".aspx", ".jsp", ".cgi", ".shtml"}


def allowed_navigation(url, nav_type, is_main_frame, start_url) -> bool:
    """A fő keret a tárhelyen marad (a rotáló reklám-átirányítások nem viszik el a fájl oldaláról).
    Kivétel: a szerver saját átirányítása (pl. a fájl a CDN-en van), és a kattintás olyan linkre,
    amely fájlra mutat. A keretekben (reCAPTCHA, Turnstile) csak a reklámlistát tiltja."""
    if is_ad_url(url):
        return False
    if not is_main_frame:
        return True
    if same_site(url, start_url) or is_hoster_url(url):
        return True
    T = QWebEnginePage.NavigationType
    if nav_type == T.NavigationTypeRedirect:
        return True
    if nav_type == T.NavigationTypeLinkClicked:
        path = url.path() if isinstance(url, QUrl) else urlsplit(str(url)).path
        return os.path.splitext(path.rstrip("/"))[1].lower() not in WEB_EXTS
    return False


# ---------------------------------------------------------------- a profil
class AdBlocker(QWebEngineUrlRequestInterceptor):
    """A reklámhálózatok kéréseit le sem küldi. Számolja, mennyit fogott meg."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.blocked = 0

    def interceptRequest(self, info: QWebEngineUrlRequestInfo):
        if is_ad_url(info.requestUrl()):
            info.block(True)
            self.blocked += 1


class _Session(QObject):
    """A közös, tartós profil (bejelentkezés, prémium fiók megmarad), a sütik nyilvántartása a
    folytatáshoz, és a letöltések szétosztása a nyitott ablakok között."""

    def __init__(self):
        super().__init__()
        prof = QWebEngineProfile(PROFILE_NAME)          # szülő nélkül, mint a többi profil: a QApplication
        # szülőként a lebontáskor a még élő oldalak előtt törölné (összeomlás kilépéskor)
        prof.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        prof.setHttpUserAgent(re.sub(r"\s*QtWebEngine/\S+", "", prof.httpUserAgent()))
        s = prof.settings()
        W = QWebEngineSettings.WebAttribute
        s.setAttribute(W.JavascriptCanOpenWindows, True)      # a tárhelyek gombjai így működnek
        s.setAttribute(W.PlaybackRequiresUserGesture, True)
        s.setAttribute(W.ScreenCaptureEnabled, False)
        self.blocker = AdBlocker(self)
        prof.setUrlRequestInterceptor(self.blocker)
        self.cookies = {}                                       # (domain, név, útvonal) -> dict
        store = prof.cookieStore()
        store.cookieAdded.connect(self._cookie_added)
        store.cookieRemoved.connect(self._cookie_removed)
        store.loadAllCookies()
        prof.downloadRequested.connect(self._download_requested)
        self.profile = prof
        self.windows = []

    def _cookie_added(self, c):
        try:
            name = bytes(c.name()).decode("utf-8", "replace")
            value = bytes(c.value()).decode("utf-8", "replace")
        except (TypeError, ValueError):
            return
        domain = c.domain()
        self.cookies[(domain, name, c.path())] = dict(
            name=name, value=value, domain=domain.lstrip("."), path=c.path() or "/",
            secure=c.isSecure(), hostOnly=not domain.startswith("."))

    def _cookie_removed(self, c):
        name = bytes(c.name()).decode("utf-8", "replace")
        self.cookies.pop((c.domain(), name, c.path()), None)

    def cookies_for(self, url: str) -> list:
        h = host_of(url)
        out = []
        for c in self.cookies.values():
            d = c["domain"].lower()
            if h == d or (not c["hostOnly"] and h.endswith("." + d)):
                out.append(dict(c))
        return out[:300]

    def _download_requested(self, req):
        page = req.page()
        for w in list(self.windows):
            if w.owns(page, req.url()):
                w.take_download(req)
                return
        req.cancel()                    # nem nyitott ablakból (pl. egy elfelejtett reklámoldal): nem kell


_SESSION = []


def session() -> _Session:
    if not _SESSION:
        _SESSION.append(_Session())
    return _SESSION[0]


def shutdown_session():
    """Kilépéskor: előbb a nyitott ablakok (és oldalaik), aztán a profil – fordítva a QtWebEngine
    figyelmeztet („Release of profile requested but WebEnginePage still not deleted”), és
    kilépéskor össze is omolhat."""
    if not _SESSION:
        return
    from PyQt6 import sip
    s = _SESSION.pop()
    for w in list(s.windows):
        if not sip.isdeleted(w):
            sip.delete(w)
    s.windows.clear()
    if not sip.isdeleted(s.profile):
        sip.delete(s.profile)


# ---------------------------------------------------------------- a letöltés
# A böngészőmotor letöltés közben átmeneti néven ír (a Qt WebEngine „.download”, a Chromium régebben
# „.crdownload” végződéssel), és csak a végén nevezi át a kért névre.
TEMP_SUFFIXES = ("", ".download", ".crdownload")


class WebDownload(Download):
    """A böngészőmotor tölti le (ugyanazzal a kéréssel, amit a captcha után kapott). Ha ez megszakad,
    vagy a Kapocs újraindul, a rendes letöltőként folytatja a .part fájlt (HTTP Range)."""

    FIELDS = Download.FIELDS + ("page",)

    def __init__(self, mgr, **kw):
        super().__init__(mgr, **kw)
        self.page = str(kw.get("page") or "")
        self.req = None
        self.source = self.source or "fájltárhely"

    def to_dict(self) -> dict:
        d = super().to_dict()
        d["web"] = True
        return d

    # --- a böngészőmotor letöltése
    def attach(self, req):
        """Átveszi a QWebEngineDownloadRequest-et: a .part fájlba tölt, a mappa a Kapocs letöltési mappája."""
        name = web_download_name(req)
        self.folder = sorted_folder(self.folder, name)
        os.makedirs(self.folder, exist_ok=True)
        self.path = self.mgr.reserve_path(self.folder, name)
        self.name = os.path.basename(self.path)
        self.url = req.url().toString()
        req.setDownloadDirectory(self.folder)
        req.setDownloadFileName(os.path.basename(self.part))
        self.req = req
        req.receivedBytesChanged.connect(self._progress)
        req.totalBytesChanged.connect(self._progress)
        req.stateChanged.connect(self._state_changed)
        self.state, self.error = "running", ""
        self.done, self.total = 0, max(0, int(req.totalBytes()))
        self._samples.clear()
        self._samples.append((time.monotonic(), 0))
        req.accept()
        if len(self.mgr.running()) >= self.mgr.max_parallel:
            req.pause()
            self.state = "queued"
        self._emit(True)

    def _progress(self, *_):
        r = self.req
        if r is None:
            return
        self.done = max(0, int(r.receivedBytes()))
        self.total = max(0, int(r.totalBytes()))
        if self._mark is None and self.done:
            try:
                st = os.stat(self._temp_file())
                self._mark = (st.st_dev, st.st_ino)
            except OSError:
                pass
        now = time.monotonic()
        self._samples.append((now, self.done))
        t0, d0 = self._samples[0]
        if now - t0 > 0.5:
            self.speed = (self.done - d0) / (now - t0)
        self._emit()

    def _state_changed(self, st):
        S = QWebEngineDownloadRequest.DownloadState
        r = self.req
        if r is None or st in (S.DownloadRequested, S.DownloadInProgress):
            return
        self.req = None
        self.speed = 0.0
        if st == S.DownloadCompleted:
            self.done = max(self.done, int(r.receivedBytes()))
            self._complete()
            return
        if st == S.DownloadCancelled or self.state == "cancelled":
            return
        # megszakadt (hálózat, a szerver bontotta): a félkész fájlt a rendes letöltő folytatja
        why = r.interruptReasonString() or "megszakadt"
        self._adopt_temp()
        self.done = max(0, int(r.receivedBytes()))
        try:
            if self.done and os.path.getsize(self.part) == 0:
                os.remove(self.part)                    # a böngészőmotor üres helyfoglalója
        except OSError:
            pass
        self._find_part()                               # a félkész fájlt átnevezték a meghajtón
        self.done = os.path.getsize(self.part) if os.path.exists(self.part) else 0
        if self.total and self.done == self.total:      # minden megjött, csak a neve változott
            self._complete()
            return
        self.note = f"A böngésző letöltése megszakadt ({why}), a Kapocs folytatja."
        self.state = "queued"
        self.mgr.schedule()
        self._emit(True)

    # --- kezelés: amíg a böngészőmotor tölt, azt vezéreljük, utána a rendes letöltőt
    def start(self):
        if self.req is not None:
            if self.state == "queued":
                self.state, self.error = "running", ""
                self.req.resume()
                self._samples.clear()
                self._samples.append((time.monotonic(), self.done))
                self._emit(True)
            return
        super().start()

    def pause(self):
        if self.req is not None:
            if self.state in ("running", "queued"):
                self.req.pause()
                self.state, self.speed = "paused", 0.0
                self.mgr.schedule()
                self._emit(True)
            return
        super().pause()

    def resume_(self):
        if self.req is not None:
            if self.state == "paused":
                self.state = "queued"
                self.mgr.schedule()
                self._emit(True)
            return
        super().resume_()

    def cancel(self):
        if self.req is not None:
            r, self.req = self.req, None
            self.state = "cancelled"
            r.cancel()
            self._remove_part()
            return
        super().cancel()

    def html_means_error(self) -> bool:
        return True                             # a tárhely fájl helyett weboldalt küld: lejárt a link

    def shutdown(self):
        """Kilépéskor: a böngészőmotor letöltését leállítja, a félkész fájlt megtartja (a következő
        indításkor a rendes letöltő folytatja). A Chromium a megszakított letöltés fájlját törli,
        ezért előtte egy hard link fogja meg (helyet nem foglal), utána visszakerül .part néven."""
        r = self.req
        if r is None:
            return
        was_paused = self.state == "paused"
        r.pause()
        keep = self.part + ".megtart"
        src = self._temp_file()
        try:
            if os.path.lexists(keep):
                os.remove(keep)
            if src:
                try:
                    os.link(src, keep)              # ext4, btrfs: helyet sem foglal
                except OSError:
                    os.replace(src, keep)           # FAT / exFAT / SMB: nincs hard link – átnevezés
        except OSError:
            keep = ""
        self.req = None
        r.cancel()
        try:
            if keep and os.path.exists(keep):
                os.replace(keep, self.part)
        except OSError:
            pass
        self._adopt_temp()
        self.done = os.path.getsize(self.part) if os.path.exists(self.part) else 0
        self.speed = 0.0
        self.state = "paused" if was_paused else "queued"

    def _temp_file(self) -> str:
        """A böngészőmotor félkész fájlja (bármelyik néven), vagy ''."""
        return next((self.part + x for x in TEMP_SUFFIXES if os.path.exists(self.part + x)), "")

    def _adopt_temp(self):
        """Ha a félkész fájl átmeneti néven maradt, .part néven veszi át (a rendes letöltő ezt folytatja)."""
        src = self._temp_file()
        if src and src != self.part:
            try:
                os.replace(src, self.part)
            except OSError:
                pass

    def spent_link_hint(self, status: int) -> str:
        if status in SPENT_LINK_HTTP or status == 200:
            return (tr(". A fájltárhely linkje lejárt (ingyenes letöltésnél ez a szokásos): "
                    "nyisd meg újra a fájl oldalát (⋯ → Fájltárhely-oldal megnyitása)"))
        return ""


# ---------------------------------------------------------------- az ablak
class _PopupPage(QWebEnginePage):
    """Kattintásra nyíló új ablak: sosem jelenik meg. Ha ugyanarra a tárhelyre visz, a fő ablakban
    nyílik meg; ha reklám, eldobjuk; különben rejtve még kaphat letöltést (pl. a letöltés gombja
    új lapon indítja a fájlt), aztán 30 mp múlva megszűnik."""

    def __init__(self, win, profile):
        super().__init__(profile, win)
        self.win = win
        self.setAudioMuted(True)
        self.urlChanged.connect(self._first_url)
        self.loadFinished.connect(self._loaded)
        QTimer.singleShot(POPUP_KEEP_MS, self._drop)

    def _first_url(self, url):
        if url.toString() in ("", "about:blank"):
            return                                  # window.open("") – a valódi címet még megkapja
        self.urlChanged.disconnect(self._first_url)
        if url.scheme() not in ("http", "https") or is_ad_url(url):
            self.win.popup_blocked()
            QTimer.singleShot(0, self._drop)
        elif not same_site(url, self.win.start_url):
            self.win.popup_blocked()            # ismeretlen oldal: rejtve marad, nem mutatjuk

    def _loaded(self, ok):
        """Csak a ténylegesen betöltött (HTML) tárhely-oldal kerül a fő ablakba. Ha letöltés indult
        belőle, azt a rejtett oldal adja át (a fő ablak nem kéri el újra: a link egyszer használatos)."""
        if ok and self in self.win.popups and same_site(self.url(), self.win.start_url):
            self.win.view.setUrl(self.url())
            self._drop()

    def _drop(self):
        if self in self.win.popups:
            self.win.popups.remove(self)
            self.deleteLater()


class _HosterPage(QWebEnginePage):
    def __init__(self, win, profile, view):
        super().__init__(profile, view)             # a nézeté (mint a Kapocs többi böngészőjében):
        self.win = win                              # a nézettel együtt, előtte szűnik meg

    def createWindow(self, _type):
        p = _PopupPage(self.win, self.profile())
        self.win.popups.append(p)
        return p

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if not allowed_navigation(url, nav_type, is_main_frame, self.win.start_url):
            self.win.popup_blocked()
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)


class HosterWindow(QDialog):
    """A fájltárhely oldala egy kis ablakban. Amikor letöltés indul, átadja a Kapocsnak és bezárul."""
    own_frame = True                                         # weboldalt mutat: a rendszer keretében marad

    def __init__(self, mgr, url: str, folder: str = "", parent=None):
        super().__init__(parent)
        self.mgr, self.start_url, self.folder = mgr, url, folder
        self.popups = []
        self.blocked = 0
        self.taken = None
        self.setWindowTitle(f"{host_of(url)} – letöltés előkészítése · {APP_NAME}")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.resize(960, 700)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        bar = QHBoxLayout()
        bar.setContentsMargins(10, 6, 10, 6)
        self.lock = QLabel()
        self.lock.setPixmap(lucide_icon("lock", "#16A34A", 32).pixmap(16, 16))
        bar.addWidget(self.lock)
        self.addr = QLabel(host_of(url))
        self.addr.setTextFormat(Qt.TextFormat.PlainText)
        self.addr.setStyleSheet("color: palette(placeholder-text);")
        bar.addWidget(self.addr, 1)
        self.back_btn = QToolButton()
        self.back_btn.setIcon(lucide_icon("arrow-left", "#5D6166", 40))
        self.back_btn.setToolTip("Vissza")
        self.back_btn.setAutoRaise(True)
        bar.addWidget(self.back_btn)
        self.reload_btn = QToolButton()
        self.reload_btn.setIcon(lucide_icon("refresh-cw", "#5D6166", 40))
        self.reload_btn.setToolTip("Frissítés")
        self.reload_btn.setAutoRaise(True)
        bar.addWidget(self.reload_btn)
        lay.addLayout(bar)

        self.view = QWebEngineView(self)
        prof = session().profile
        self.view.setPage(_HosterPage(self, prof, self.view))
        self.back_btn.clicked.connect(self.view.back)
        self.reload_btn.clicked.connect(self.view.reload)
        self.view.urlChanged.connect(self._url_changed)
        lay.addWidget(self.view, 1)

        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setContentsMargins(10, 6, 10, 6)
        self.info.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(self.info)
        self._update_info()

        session().windows.append(self)
        self.view.setUrl(QUrl(url))

    def _url_changed(self, url):
        self.addr.setText(host_of(url) or url.toString())
        https = url.scheme() == "https"
        self.lock.setPixmap(lucide_icon("lock" if https else "triangle-alert",
                                        "#16A34A" if https else "#D97706", 32).pixmap(16, 16))

    def popup_blocked(self):
        self.blocked += 1
        self._update_info()

    def _update_info(self):
        t = "Kattints a letöltésre, oldd meg a captchát. Ha a letöltés elindul, az ablak bezárul, " \
            "és a Kapocs Letöltések listájában folytatódik."
        if self.blocked:
            t += tr(f"  ·  {self.blocked} felugró ablak letiltva")
        self.info.setText(t)

    def owns(self, page, url) -> bool:
        if page is None:
            return False
        if page is self.view.page():
            return True
        return page in self.popups and not is_ad_url(url)

    def take_download(self, req):
        if self.taken is not None:              # dupla kattintás: már átvettük, ez fölösleges
            req.cancel()
            return
        item = WebDownload(self.mgr, url=req.url().toString(), folder=self.folder,
                           referrer=self.view.url().toString(), page=self.start_url,
                           ua=session().profile.httpUserAgent(), source="fájltárhely")
        item.attach(req)
        # a fájl gyakran egy másik (al)domainről jön: a fájl oldalának sütijei is kellenek a folytatáshoz
        both = {(c["domain"], c["name"], c["path"]): c for c in session().cookies_for(self.start_url)}
        both.update({(c["domain"], c["name"], c["path"]): c for c in session().cookies_for(item.url)})
        item.cookies = list(both.values())[:300]
        self.taken = item
        self.mgr.add_item(item)
        QTimer.singleShot(300, self.close)

    def closeEvent(self, e):
        if self in session().windows:
            session().windows.remove(self)
        try:
            self.view.urlChanged.disconnect(self._url_changed)
        except TypeError:
            pass
        self.view.stop()                            # ne töltsön tovább, miközben lebontjuk
        for p in self.popups:
            p.deleteLater()
        self.popups = []
        super().closeEvent(e)


def open_hoster_window(mgr, url: str, folder: str = "", parent=None) -> HosterWindow:
    w = HosterWindow(mgr, url, folder, parent)
    w.show()
    w.raise_()
    w.activateWindow()
    return w
