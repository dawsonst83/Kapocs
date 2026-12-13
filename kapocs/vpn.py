"""Kizárólag az elkülönített Kapocs-ablak használja a WireGuard kapcsolatot."""
from pathlib import Path
from .common import *  # noqa: F401,F403
from .vpn_worker import read_profile

PROFILE_KEY = "vpn/wireguard_path"


def check(path):
    if not path:
        return "Válassz WireGuard .conf fájlt."
    if not shutil.which("bwrap"):
        return "Hiányzik a bubblewrap csomag."
    try:
        read_profile(path)
    except OSError:
        return "A fájl nem olvasható. Válaszd ki újra."
    except Exception:
        return "Hibás vagy nem támogatott profil. IPv4-es WireGuard-profil kell DNS-sel és teljes útvonallal."
    return ""


def settings_tab(layout, settings):
    def note(text):
        label = QLabel(text)
        label.setWordWrap(True)
        layout.addWidget(label)
        return label

    note("<h2>VPN a Kapocs böngészőjéhez</h2>")
    note("A webkártya VPN gombja külön ablakot nyit. Csak az abban megnyitott lapok és "
         "letöltések használják a VPN-t. A normál kártyák és a gép többi programja változatlanul működik.")
    note("<b>Kaspersky Premium</b> • My Kaspersky → VPN → Otthoni hálózat → "
         "Konfigurációs fájl létrehozása → WireGuard. Válassz országot, generálj kulcsokat, "
         "majd töltsd le a CONF fájlt. Tartsd saját, védett mappában.")
    links = QHBoxLayout()
    for title, url in (("My Kaspersky", "https://my.kaspersky.com/"),
                       ("Útmutató", "https://support.kaspersky.com/my-kaspersky/227551")):
        button = QPushButton(title)
        button.clicked.connect(lambda _, u=url: QDesktopServices.openUrl(QUrl(u)))
        links.addWidget(button)
    links.addStretch()
    layout.addLayout(links)
    field = QLineEdit(str(settings.value(PROFILE_KEY, "") or ""))
    field.setReadOnly(True)
    field.setPlaceholderText("Nincs kiválasztott profil")
    layout.addWidget(field)
    buttons = QHBoxLayout()
    layout.addLayout(buttons)
    status = note("")

    def refresh():
        status.setText(check(field.text()) or "A profil formátuma megfelelő. A szerverkapcsolatot a VPN-ablak próbálja ki.")

    def choose():
        path, _ = QFileDialog.getOpenFileName(field, "WireGuard-profil", str(Path.home()), "WireGuard (*.conf)")
        if path:
            error = check(path)
            if error:
                QMessageBox.warning(field, "VPN", error)
                return
            field.setText(path)
            refresh()

    for title, action in (("Fájl kiválasztása…", choose), ("Ellenőrzés", refresh),
                          ("Elfelejtés", field.clear)):
        button = QPushButton(title)
        button.clicked.connect(action)
        buttons.addWidget(button)
    buttons.addStretch()
    field.textChanged.connect(refresh)
    refresh()
    note("A Mentés csak az elérési utat tárolja. Az Elfelejtés a fájlt nem törli. "
         "A Kaspersky profilja 24 óra inaktivitás után lejárhat. Ilyenkor készíts újat.")
    layout.addStretch()
    return field


def start(card):
    from .kezdolap_web import normalize_url
    path = str(card.settings.value(PROFILE_KEY, "") or "")
    error = check(path)
    if error:
        QMessageBox.information(card, "VPN beállítása", error + "\nBeállítások → VPN")
        window = card.window()
        if hasattr(window, "open_settings"):
            window.open_settings("vpn")
        return
    url = card.view.url().toString()
    url, accepted = QInputDialog.getText(card, "Külön VPN-ablak",
        "Melyik címet nyissam meg a VPN-en át?\nAz eredeti kártya továbbra is közvetlen kapcsolatot használ.",
        text=url if normalize_url(url) else "")
    if not accepted:
        return
    url = normalize_url(url)
    if not url or QUrl(url).userInfo():
        QMessageBox.warning(card, "VPN", "Érvényes webcímet adj meg felhasználónév és jelszó nélkül.")
        return
    window = card.window()
    if getattr(window, "vpn_process", None) is not None:
        QMessageBox.information(card, "VPN", "Már van nyitott VPN-ablak. Ott a + gombbal nyithatsz új lapot.")
        return
    window.vpn_process = proc = QProcess(window)
    proc.setStandardOutputFile(QProcess.nullDevice())
    proc.setStandardErrorFile(QProcess.nullDevice())

    def done(code, *_):
        window.vpn_process = None
        if code and window.isVisible() and not getattr(window.ctrl, "quitting", False):
            QMessageBox.warning(window, "VPN", "A külön böngésző leállt vagy nem indult el. "
                                "Ellenőrizd a profilt és a bubblewrap elérhetőségét. Nincs közvetlen tartalék kapcsolat.")
        proc.deleteLater()

    proc.finished.connect(done)
    proc.errorOccurred.connect(lambda error: done(1) if error == QProcess.ProcessError.FailedToStart else None)
    proc.start(sys.executable, [str(Path(__file__).with_name("vpn_worker.py")), "--launch"])
    proc.write((json.dumps([path, url]) + "\n").encode())
    proc.closeWriteChannel()


class VpnWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.downloads = set()

    def closeEvent(self, event):
        if self.downloads:
            answer = QMessageBox.question(
                self, "VPN-letöltés folyamatban",
                f"Még {len(self.downloads)} letöltés fut ebben a VPN-ablakban. "
                "Ha bezárod, ezek megszakadnak. Bezárod az ablakot?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        super().closeEvent(event)


def browser(url, proxy):
    from .kezdolap_web import WebCard, new_webcard
    from PyQt6.QtNetwork import QNetworkProxy
    from .vpn_worker import PORT
    app = QApplication(["Kapocs-VPN"])
    app.setApplicationName("Kapocs-VPN")
    tunnel = QNetworkProxy(QNetworkProxy.ProxyType.Socks5Proxy, "127.0.0.1", PORT)
    QNetworkProxy.setApplicationProxy(tunnel)
    window = VpnWindow()
    window.setWindowTitle("Kapocs • VPN • elkülönített böngészés")
    body = QWidget()
    layout = QVBoxLayout(body)
    status = QLabel("WireGuard • Kapcsolódás…")
    status.setWordWrap(True)
    layout.addWidget(status)
    profile = QWebEngineProfile(window)
    profile.settings().setAttribute(QWebEngineSettings.WebAttribute.WebRTCPublicInterfacesOnly, True)
    profile.settings().setUnknownUrlSchemePolicy(QWebEngineSettings.UnknownUrlSchemePolicy.DisallowUnknownUrlSchemes)
    card = WebCard(new_webcard(url, "VPN"), private_profile=profile)
    card.setMinimumHeight(260)
    card.setMaximumHeight(16777215)

    layout.addWidget(card, 1)
    window.setCentralWidget(body)
    window.resize(1150, 800)

    def report():
        view = card.view
        if not view:
            return
        status.setText(view.property("vpnStatus") or "WireGuard • Kapcsolódás…")

    def track(index):
        view = card.tabs.widget(index)
        if not view:
            return
        if not view.property("vpnTracked"):
            view.setProperty("vpnTracked", True)

            def state(text):
                view.setProperty("vpnStatus", text)
                report()

            view.loadStarted.connect(lambda: state("WireGuard • Kapcsolódás…"))
            view.loadFinished.connect(lambda ok: state(
                "WireGuard • Az oldal betöltődött az elkülönített ablakban." if ok else
                "Nem sikerült betölteni az oldalt. Ellenőrizd a címet és a VPN-profilt. "
                "24 óra inaktivitás után új Kaspersky-profilra lehet szükség."))
        report()

    card.tabs.currentChanged.connect(track)
    track(0)

    def download(req):
        name = os.path.basename(req.suggestedFileName()) or "letoltes"
        path, _ = QFileDialog.getSaveFileName(window, "Mentés VPN-en keresztül",
                                              str(Path(downloads_dir()) / name))
        if not path:
            req.cancel()
            return
        req.setDownloadDirectory(str(Path(path).parent))
        req.setDownloadFileName(Path(path).name)
        def finished():
            if req.isFinished():
                window.downloads.discard(req)
                window.statusBar().showMessage(
                    "Letöltés kész" if req.state() == req.DownloadState.DownloadCompleted
                    else "A letöltés megszakadt.")

        window.downloads.add(req)
        req.isFinishedChanged.connect(finished)
        req.accept()
        window.statusBar().showMessage("Letöltés VPN-en át • Tartsd nyitva az ablakot.")

    card.download_requested.connect(download)
    timer = QTimer(window)
    timer.timeout.connect(lambda: app.exit(3) if proxy.poll() is not None else None)
    timer.start(1000)
    window.show()
    code = app.exec()
    card.shutdown()
    sip.delete(card)
    return code
