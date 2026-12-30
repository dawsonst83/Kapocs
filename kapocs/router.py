"""Router: a router (vagy más helyi eszköz) beállítófelülete a Kapocsban – saját oldal a bal sávban,
és kártyaként a Kezdőlapon is.

A routerek felülete gyakran
  • önaláírt tanúsítványt használ (HTTPS) – ezt a Kapocs csak helyi hálózati címnél, és csak egyszeri
    rákérdezés után fogadja el (a beállításokba jegyzi: router/trusted_certificates);
  • a böngésző saját jelszóablakát kéri (HTTP Basic) – ezt a Kapocs is megjeleníti; a jelszót csak
    a Kapocs futása alatt tartja meg, lemezre nem írja.
A router címét magától kitalálja: a gép alapértelmezett átjárója (/proc/net/route).
"""
import html
import ipaddress as _ip
import hashlib

from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .nyelv import tr

from PyQt6.QtNetwork import QAuthenticator  # noqa: E402,F401

TRUST_KEY = "router/trusted_certificates"
URL_KEY = "router/url"
ROUTER_COLOR = "#0EA5E9"


# ---------------------------------------------------------------- cím
def default_gateway(route_text: str = None) -> str:
    """A gép alapértelmezett átjárója (IPv4), pl. 192.168.1.1; "" ha nincs."""
    if route_text is None:
        try:
            with open("/proc/net/route", encoding="ascii", errors="replace") as f:
                route_text = f.read()
        except OSError:
            return ""
    best = None
    for ln in route_text.splitlines()[1:]:
        f = ln.split()
        if len(f) < 8 or f[1] != "00000000" or f[7] != "00000000":
            continue
        try:
            flags, metric = int(f[3], 16), int(f[6])
            gw = _ip.IPv4Address(int(f[2], 16).to_bytes(4, "little"))
        except ValueError:
            continue
        if not flags & 0x2 or gw.is_unspecified:              # RTF_GATEWAY
            continue
        if best is None or metric < best[0]:
            best = (metric, str(gw))
    return best[1] if best else ""


def router_url(settings=None) -> str:
    """A megjegyzett router-cím, vagy az átjáróból: http://192.168.1.1/"""
    st = settings or QSettings(APP_ID, APP_ID)
    saved = str(st.value(URL_KEY, "") or "")
    if saved:
        return saved
    gw = default_gateway()
    return f"http://{gw}/" if gw else ""


def download_master_url(host: str, port: int = 8081) -> str:
    """Az ASUS Download Master címe (alapból a router 8081-es portján)."""
    return f"http://{host}:{port}/"


def is_local_host(host: str) -> bool:
    """Helyi hálózati cím-e (csak ilyennél fogadjuk el az önaláírt tanúsítványt)."""
    h = str(host or "").strip("[]").lower().rstrip(".")
    if not h:
        return False
    try:
        a = _ip.ip_address(h)
        return a.is_private or a.is_link_local or a.is_loopback
    except ValueError:
        pass
    suffixes = ("local", "lan", "home", "localdomain", "home.arpa", "fritz.box", "router")
    return (h == "localhost" or "." not in h
            or any(h == x or h.endswith("." + x) for x in suffixes))


def trusted_certificates(settings):
    return settings.value(TRUST_KEY, {}, type=dict)


# ---------------------------------------------------------------- tanúsítvány és jelszóablak
def _ask_trust(parent, host: str, desc: str) -> bool:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Warning)
    box.setWindowTitle("Saját tanúsítvány")
    box.setText(f"A(z) {host} saját (önaláírt) tanúsítványt használ.")
    box.setInformativeText("Ez a routereknél és a NAS-oknál megszokott. Ha ez a te eszközöd a helyi "
                           "hálózaton, nyugodtan megbízhatsz benne; a Kapocs megjegyzi.\n\n"
                           f"(Részletek: {desc})")
    yes = box.addButton("Megbízom benne", QMessageBox.ButtonRole.AcceptRole)
    box.addButton("Mégse", QMessageBox.ButtonRole.RejectRole)
    box.exec()
    return box.clickedButton() is yes


def handle_certificate(page: QWebEnginePage, err, parent_fn=None, ask=_ask_trust, settings=None) -> bool:
    """Önaláírt tanúsítvány: helyi címnél (egyszeri kérdés után) elfogadja, máshol soha."""
    url = err.url()
    host = url.host()
    if not err.isOverridable() or not is_local_host(host):
        err.rejectCertificate()
        return False
    chain = err.certificateChain()
    if not chain or not (certificate := bytes(chain[0].toDer())):
        err.rejectCertificate()
        return False
    fingerprint = hashlib.sha256(certificate).hexdigest()
    endpoint = f"{host}:{url.port(443)}"
    st = settings or QSettings(APP_ID, APP_ID)
    pins = trusted_certificates(st)
    if pins.get(endpoint) == fingerprint:
        err.acceptCertificate()
        return True
    err.defer()
    details = f"{err.description()}\nSHA-256: {fingerprint}"
    ok = ask(parent_fn() if parent_fn else None, endpoint, details)
    if ok:
        pins[endpoint] = fingerprint
        st.setValue(TRUST_KEY, pins)
        err.acceptCertificate()
    else:
        err.rejectCertificate()
    return ok


def _ask_login(parent, host: str, realm: str):
    dlg = QDialog(parent)
    dlg.setWindowTitle(f"Bejelentkezés – {host}")
    form = QFormLayout(dlg)
    info = QLabel(tr(f"A(z) <b>{html.escape(host)}</b> felhasználónevet és jelszót kér")
                  + (f" ({html.escape(realm)})" if realm else "")
                  + tr(".<br>A router jelszava gyakran a router alján lévő matricán van."))
    info.setWordWrap(True)
    form.addRow(info)
    user = QLineEdit("admin")
    pw = QLineEdit()
    pw.setEchoMode(QLineEdit.EchoMode.Password)
    form.addRow("Felhasználó:", user)
    form.addRow("Jelszó:", pw)
    bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    form.addRow(bb)
    pw.setFocus()
    if dlg.exec() != QDialog.DialogCode.Accepted:
        return None
    return user.text(), pw.text()


def handle_auth(url: QUrl, auth, parent_fn=None, ask=_ask_login) -> bool:
    """A böngésző jelszóablaka (HTTP Basic / Digest). Ha nem tölti ki, a kérés megszakad.
    (A sikeres belépést a böngésző maga jegyzi meg a Kapocs futása alatt; lemezre nem kerül.)"""
    got = ask(parent_fn() if parent_fn else None, url.host(), auth.realm())
    if not got:
        return False
    auth.setUser(got[0])
    auth.setPassword(got[1])
    return True


def install_local_handlers(page: QWebEnginePage, parent_fn=None):
    """A lap fogadja el a helyi eszközök saját tanúsítványát, és mutassa a jelszóablakot."""
    page.certificateError.connect(lambda err: handle_certificate(page, err, parent_fn))
    page.authenticationRequired.connect(lambda url, auth: handle_auth(url, auth, parent_fn))


# ---------------------------------------------------------------- a Router oldal (bal sáv)
class RouterPage(QWidget):
    def __init__(self, ctrl, parent=None, profile=None):
        super().__init__(parent)
        self.ctrl = ctrl
        self.settings = ctrl.settings if ctrl is not None else QSettings(APP_ID, APP_ID)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(8)
        bar = QHBoxLayout()
        title = QLabel("<b>📶 Router</b>")
        f = title.font()
        f.setPointSizeF(f.pointSizeF() * 1.25)
        title.setFont(f)
        bar.addWidget(title)

        def tb(icon, tip, fn):
            b = QToolButton()
            b.setIcon(lucide_icon(icon, "#3B4350"))
            b.setIconSize(QSize(18, 18))
            b.setToolTip(tip)
            b.setAutoRaise(True)
            b.clicked.connect(fn)
            bar.addWidget(b)
            return b
        tb("arrow-left", "Vissza", lambda: self.view.back())
        tb("refresh-cw", "Frissítés", lambda: self.view.reload())
        tb("house", "A router kezdőoldala", self.open_home)
        self.addr = QLineEdit()
        self.addr.setPlaceholderText("A router címe, pl. 192.168.1.1")
        self.addr.setToolTip("A router címe. Üresen hagyva a Kapocs magától kitalálja (a gép átjárója).")
        self.addr.returnPressed.connect(self._addr_entered)
        bar.addWidget(self.addr, 1)
        find = QPushButton("Keresés")
        find.setToolTip("A router címének kitalálása (a gép alapértelmezett átjárója)")
        find.clicked.connect(self.detect)
        bar.addWidget(find)
        dm = QPushButton("Download Master")
        dm.setToolTip("Az ASUS routerek letöltője (a routerbe dugott USB-s meghajtóra tölt; "
                      "a routeren az USB alkalmazások között kell telepíteni)")
        dm.clicked.connect(self.open_download_master)
        bar.addWidget(dm)
        tb("globe", "Megnyitás a rendes böngészőben", lambda: QDesktopServices.openUrl(self.view.url()))
        lay.addLayout(bar)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(self.info)
        if profile is None:
            from .kezdolap_web import web_profile
            profile = web_profile("router")
        self.view = QWebEngineView(self)
        page = QWebEnginePage(profile, self.view)
        install_local_handlers(page, self.window)
        self.view.setPage(page)
        self.view.urlChanged.connect(lambda u: self.addr.setText(u.toString()))
        self.view.loadFinished.connect(self._loaded)
        lay.addWidget(self.view, 1)
        self.loaded = False

    def _home(self) -> str:
        return router_url(self.settings)

    def open_home(self):
        url = self._home()
        if not url:
            self.info.setText("Nem találom a routert: a gép nincs hálózaton, vagy írd be a címét fent.")
            return
        self.info.setText("Betöltés…")
        self.view.setUrl(QUrl(url))

    def open_download_master(self):
        """ASUS Download Master: a router saját letöltő-felülete (alapból a 8081-es porton)."""
        home = QUrl(self._home())
        host = home.host() or default_gateway()
        if not host:
            self.info.setText("Nem találom a routert. Írd be a címét fent.")
            return
        self.info.setText("Download Master betöltése… (ha nem jön be: a routeren az USB alkalmazás → Download "
                          "Master résznél telepítsd, és kell hozzá egy USB-s meghajtó a routerben)")
        self.view.setUrl(QUrl(download_master_url(host)))

    def detect(self):
        gw = default_gateway()
        if not gw:
            self.info.setText("Nem találom a routert (nincs alapértelmezett átjáró). Írd be a címét fent.")
            return
        self.settings.setValue(URL_KEY, "")
        self.open_home()

    def _addr_entered(self):
        t = self.addr.text().strip()
        if not t:
            self.settings.setValue(URL_KEY, "")
            self.open_home()
            return
        if "://" not in t:
            t = "http://" + t
        u = QUrl(t)
        if not u.isValid() or u.scheme() not in ("http", "https"):
            return
        if is_local_host(u.host()):
            self.settings.setValue(URL_KEY, f"{u.scheme()}://{u.authority()}/")   # ez lesz a kezdőoldal
        self.view.setUrl(u)

    def _loaded(self, ok):
        self.info.setText("" if ok else "Nem sikerült betölteni. Be van kapcsolva a router, és ugyanazon a "
                                        "hálózaton vagy? (Ha a cím https://, próbáld http://-vel is.)")

    def showEvent(self, e):
        super().showEvent(e)
        if not self.loaded:
            self.loaded = True
            self.open_home()


__all__ = [n for n in list(globals()) if not n.startswith("_")]
