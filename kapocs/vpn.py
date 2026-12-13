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


class Probe(QObject):
    """Egy egyszeri teszt a beállításokból vagy a már nyitott VPN-ablakon belül."""
    def __init__(self, label, button, field=None, controls=()):
        super().__init__(label)
        self.label, self.button, self.field = label, button, field
        self.controls = [button, *controls]
        self.proc = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        button.clicked.connect(self.run)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

    def show(self, text, color=""):
        self.label.setStyleSheet(f"font-weight: 600; color: {color};" if color else "")
        self.label.setText(text)

    def tick(self):
        elapsed = time.monotonic() - self.started
        if elapsed > 25:
            self.proc.kill()
            self.timer.stop()
            return
        self.show(f"● VPN-kapcsolat ellenőrzése…  {elapsed:.1f} mp")

    def run(self):
        if self.proc is not None:
            return
        if not shutil.which("curl"):
            self.show("● A kapcsolati próbához telepítsd a curl csomagot.", "#dc4545")
            return
        if self.field is not None:
            window = self.field.window()
            if getattr(window, "vpn_process", None) is not None:
                self.show("Már fut a VPN. Az elkülönített ablakban kattints az Újramérés gombra.")
                return
            error = check(self.field.text())
            if error:
                self.show("● " + error, "#dc4545")
                return
            if getattr(window, "vpn_check", None) is not None:
                return
            window.vpn_check = self
        for button in self.controls:
            button.setEnabled(False)
        self.started = time.monotonic()
        self.proc = proc = QProcess(self)
        proc.setStandardErrorFile(QProcess.nullDevice())
        proc.finished.connect(self.finish)
        proc.errorOccurred.connect(self.error)
        self.tick()
        self.timer.start(200)
        if self.field is None:
            from .vpn_probe import command
            from .vpn_worker import PORT
            args = command(PORT)
            proc.start(args[0], args[1:])
        else:
            proc.start(sys.executable, [str(Path(__file__).with_name("vpn_worker.py")), "--launch"])
            proc.write((json.dumps([self.field.text(), None]) + "\n").encode())
            proc.closeWriteChannel()

    def error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.finish(2)

    def finish(self, code, *_):
        from .vpn_probe import parse, country
        proc, self.proc = self.proc, None
        if proc is None:
            return
        self.timer.stop()
        if self.field is not None:
            self.field.window().vpn_check = None
        for button in self.controls:
            button.setEnabled(True)
        elapsed = time.monotonic() - self.started
        raw = bytes(proc.readAllStandardOutput())
        proc.deleteLater()
        try:
            if code:
                raise ValueError
            ip, loc, seconds = parse(raw)
        except ValueError:
            self.show(f"● Sikertelen VPN-próba ({elapsed:.1f} mp). A kapcsolat nem igazolható. "
                      "Ellenőrizd a hálózatot és a profil lejáratát. A mérőszolgáltatás is lehet elérhetetlen.",
                      "#dc4545")
            return
        caption = "Sikeres VPN-próba, a tesztkapcsolat lezárult" if self.field is not None else "VPN ellenőrizve"
        self.show(f"● {caption} • {time.strftime('%H:%M:%S')}\n"
                  f"Kilépő IP: {ip}   •   Ország: {country(loc)}   •   Kapcsolódás: {seconds:.2f} mp", "#169664")

    def cancel(self):
        if self.proc is not None:
            self.proc.kill()
            self.proc.waitForFinished(1000)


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
        status.setStyleSheet("")
        status.setText(check(field.text()) or "A profil formátuma megfelelő. Az élő próbához kattints az Ellenőrzés gombra.")

    def choose():
        path, _ = QFileDialog.getOpenFileName(field, "WireGuard-profil", str(Path.home()), "WireGuard (*.conf)")
        if path:
            error = check(path)
            if error:
                QMessageBox.warning(field, "VPN", error)
                return
            field.setText(path)
            refresh()

    choose_btn = QPushButton("Fájl kiválasztása…")
    choose_btn.clicked.connect(choose)
    test_btn = QPushButton("Ellenőrzés")
    forget = QPushButton("Elfelejtés")
    forget.clicked.connect(field.clear)
    for button in (choose_btn, test_btn, forget):
        buttons.addWidget(button)
    buttons.addStretch()
    field.probe = Probe(status, test_btn, field, (choose_btn, forget))
    note("A próba és a VPN-ablak megnyitása a VPN-en át lekéri a Cloudflare-től a kilépő IP-címet "
         "és annak becsült országát. Az idő a HTTPS-kapcsolat létrejöttéig tartó mérést jelzi.")
    field.textChanged.connect(refresh)
    refresh()
    note("A Mentés csak az elérési utat tárolja. Az Elfelejtés a fájlt nem törli. "
         "A Kaspersky profilja 24 óra inaktivitás után lejárhat. Ilyenkor készíts újat.")
    layout.addStretch()
    return field


def start(card):
    from .kezdolap_web import normalize_url
    if getattr(card.window(), "vpn_check", None) is not None:
        QMessageBox.information(card, "VPN", "Várd meg a folyamatban lévő VPN-próba végét.")
        return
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
    row = QHBoxLayout()
    result = QLabel()
    result.setWordWrap(True)
    again = QPushButton("Újramérés")
    row.addWidget(result, 1)
    row.addWidget(again)
    layout.addLayout(row)
    probe = Probe(result, again)
    status = QLabel("Oldal betöltése…")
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
        status.setText(view.property("vpnStatus") or "Oldal betöltése…")

    def track(index):
        view = card.tabs.widget(index)
        if not view:
            return
        if not view.property("vpnTracked"):
            view.setProperty("vpnTracked", True)

            def state(text):
                view.setProperty("vpnStatus", text)
                report()

            view.loadStarted.connect(lambda: state("Oldal betöltése…"))
            view.loadFinished.connect(lambda ok: state(
                "Az oldal betöltődött az elkülönített ablakban." if ok else
                "Nem sikerült betölteni az oldalt. Ellenőrizd a címet és a VPN-profilt. "
                "24 óra inaktivitás után új Kaspersky-profilra lehet szükség."))
        report()

    card.tabs.currentChanged.connect(track)
    track(0)

    def download(req):
        from .letoltes import web_download_name
        name = web_download_name(req)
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
    probe.run()
    code = app.exec()
    probe.cancel()
    card.shutdown()
    sip.delete(card)
    return code
