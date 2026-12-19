"""Messenger: a szolgáltatások (weboldalak) és a beágyazott böngészőlap."""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403

# ================================================================ szolgáltatás (Messenger)
class Service:
    def __init__(self, key, name, url, domains, color, letter=None, glyph=None, ua=None,
                 inline=(), landing=(), login_url=""):
        self.key, self.name, self.url, self.domains = key, name, url, domains
        self.inline = tuple(inline)            # ezekre a felugró ablak helyett a fő nézet vált át
        self.landing = tuple(landing)          # ide érve (reklámoldal) a belépés (login_url) jön helyette
        self.login_url = login_url
        self.ua = ua                     # "firefox": Firefoxként mutatkozik be (Google-bejelentkezés)
        # saját színes csempe: a Messenger buborékkal, a Gmail borítékkal, a többi a kezdőbetűjével
        self.icon = (mac_tile_icon(None, color, letter=letter) if letter else
                     mac_tile_icon(glyph or "message-circle", color,
                                   fallback=lambda: draw_service_icon(color)))
        self.count = 0
        self.announced = None if key == "gmail" else 0    # ennyi olvasatlanról szólt már a Kapocs
        self.unread = 0                        # az értesítéshez számító olvasatlanok (Gmailnél csak a beérkezők)
        self.last_web_note = 0.0               # az oldal saját értesítésének ideje (monotonic)
        self.profile = None
        self.view = None
        self.glass = None                      # átlátszó háttér és saját stílus (csevego_uveg.py)
        self.button = None

    def allowed(self, url: QUrl) -> bool:
        h = url.host().lower()
        return any(h == d or h.endswith("." + d) for d in self.domains)

    def is_external(self, url: QUrl) -> bool:
        return redirect_target(url) is not None or not self.allowed(url)

    def opens_inline(self, url: QUrl) -> bool:
        """Felugró ablak helyett a fő nézetben nyíljon-e (pl. a Gmail bejelentkezése). A Gmail
        „megnyitás új ablakban” (view=…) írás- és olvasóablaka maradhat külön."""
        h = url.host().lower()
        if not any(h == d or h.endswith("." + d) for d in self.inline):
            return False
        return "view=" not in url.query()

    def is_landing(self, url: QUrl) -> bool:
        h = url.host().lower()
        return bool(self.login_url) and any(h == d or h.endswith("." + d) for d in self.landing)


# ================================================================ Viber (csak asztali program van)
VIBER_COLOR = "#7360F2"


def viber_command():
    """A gépre telepített Viber indító parancsa, vagy None."""
    for c in ("viber", "Viber"):
        if shutil.which(c):
            return [shutil.which(c)]
    for p in ("/opt/viber/Viber", "/usr/bin/viber"):
        if os.access(p, os.X_OK):
            return [p]
    if shutil.which("flatpak"):
        try:
            r = subprocess.run(["flatpak", "info", "com.viber.Viber"], capture_output=True, timeout=5)
            if r.returncode == 0:
                return ["flatpak", "run", "com.viber.Viber"]
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def viber_install_hint() -> str:
    lines = ["A Vibernek nincs webes változata, ezért külön programként kell telepíteni:", ""]
    lines.append("• Flatpakkal (minden rendszeren):\n    flatpak install flathub com.viber.Viber")
    if shutil.which("apt-get"):
        lines.append("• Ubuntu / Linux Mint: a viber.com-ról letöltött .deb csomag:\n"
                     "    sudo apt install ./viber.deb")
    if shutil.which("pacman"):
        lines.append("• CachyOS: Flatpakkal (fent), vagy az AUR-ból:  paru -S viber")
    lines.append("\nTelepítés után a Kapocs bal sávjában lévő Viber ikon elindítja.")
    return "\n".join(lines)


def launch_viber(parent=None) -> bool:
    cmd = viber_command()
    if cmd:
        r = QProcess.startDetached(cmd[0], cmd[1:])
        if r[0] if isinstance(r, tuple) else r:
            return True
    QMessageBox.information(parent, "Viber", viber_install_hint())
    return False


class Page(QWebEnginePage):
    def __init__(self, svc: Service, ctrl, parent=None):
        super().__init__(svc.profile, parent)
        self.svc, self.ctrl = svc, ctrl
        ctrl.pages.add(self)
        self.destroyed.connect(lambda _=None, p=self: ctrl.pages.discard(p))
        if QWebEnginePermission is not None and hasattr(self, "permissionRequested"):
            self.permissionRequested.connect(self._on_permission)
        else:
            self.featurePermissionRequested.connect(self._on_feature)

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        from .biztonsag import allowed_address
        if is_main_frame and not allowed_address(url, getattr(self.ctrl, "settings", None)):
            return False
        if is_main_frame and hasattr(self.ctrl, "allow_notifications"):
            # más címre lépve (pl. bejelentkezéskor) a Qt elfelejti az engedélyt: minden betöltés előtt újra kell
            self.ctrl.allow_notifications(self.svc)
        if is_main_frame and self.svc.is_landing(url):
            login = QUrl(self.svc.login_url)
            QTimer.singleShot(0, lambda: self.setUrl(login))     # a reklámoldal helyett a belépés
            return False
        if (nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked
                and self.svc.is_external(url)):
            open_external(url)
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def createWindow(self, _type):
        return self.ctrl.new_popup_page(self.svc)

    def _approve_permission(self, origin, permission_name):
        if not self.svc.allowed(origin) or origin.scheme() != "https":
            return False
        if permission_name == "Notifications":       # erről a Beállítások → Üzenetküldés kapcsolója dönt
            return self.ctrl.opt("notifications", True)
        return QMessageBox.question(
            QApplication.activeWindow(), "Webhelyengedély",
            f"Engedélyezed a következő hozzáférést?\n{origin.toDisplayString()}\n{permission_name}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes

    def _on_permission(self, perm):
        T = QWebEnginePermission.PermissionType
        ok = {getattr(T, n) for n in PERMISSION_NAMES if hasattr(T, n)}
        if perm.permissionType() in ok and self._approve_permission(perm.origin(), perm.permissionType().name):
            perm.grant()
        else:
            perm.deny()

    def _on_feature(self, origin, feature):
        F = QWebEnginePage.Feature
        P = QWebEnginePage.PermissionPolicy
        ok = {getattr(F, n) for n in PERMISSION_NAMES if hasattr(F, n)}
        policy = (P.PermissionGrantedByUser
                  if feature in ok and self._approve_permission(origin, feature.name)
                  else P.PermissionDeniedByUser)
        self.setFeaturePermission(origin, feature, policy)


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
