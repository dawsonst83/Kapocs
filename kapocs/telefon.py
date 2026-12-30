"""Telefon / tablet oldal (a bal sávban a meghajtók alatt): a KDE Connecttel párosított
eszközök állapota és műveletei, valamint a „Kapocs a telefon böngészőjében” bekapcsolása,
QR-kódja és a párosított böngészők."""
from .kezdolap import *  # noqa: F401,F403
from .web import *  # noqa: F401,F403
from .kdeconnect import *  # noqa: F401,F403
from .kuldes_valaszto import pick
from .nyelv import tr
from .telefon_kepernyo import ScreenCard
from .telefon_tailscale import TailscaleCard
from PyQt6.QtWidgets import QSlider  # noqa: E402


SFTP_WAIT_S = 20            # ennyi ideig várja a telefon tárhelyének csatolását
PHOTO_WAIT_S = 180          # ennyi ideig várja a telefonon készülő fotót


class MediaStrip(QFrame):
    """A telefonon szóló zene / podcast / videó: előadó – cím, előző / szünet / következő, hangerő."""

    def __init__(self, kdc, parent=None):
        super().__init__(parent)
        self.kdc, self.did = kdc, None
        self.setObjectName("mediastrip")
        self.setStyleSheet("#mediastrip { border: 1px solid rgba(127,127,127,70); border-radius: 8px; }")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)   # ne nyúljon meg
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(4)
        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        self.text.setMinimumWidth(40)
        self.text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lay.addWidget(self.text)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.buttons = {}
        for action, icon, tip in (("Previous", "chevron-left", "Előző"), ("PlayPause", "pause", "Szünet"),
                                  ("Next", "chevron-right", "Következő")):
            b = QToolButton()
            b.setIcon(lucide_icon(icon, "#5D6166", 40))
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, a=action: self._action(a))
            row.addWidget(b)
            self.buttons[action] = b
        row.addSpacing(10)
        vol = QLabel("🔊")
        row.addWidget(vol)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setToolTip("A telefon hangereje")
        self.volume.sliderReleased.connect(self._set_volume)
        row.addWidget(self.volume, 1)
        lay.addLayout(row)
        self.hide()

    def set(self, did, m):
        self.did = did
        if not m:
            self.hide()
            return
        who = " – ".join(t for t in (m.get("artist"), m.get("title")) if t)
        self.text.setText(f"🎵 {who}" + (f"  ·  {m['player']}" if m.get("player") else ""))
        self.text.setToolTip(plain_html(who))
        pp = self.buttons["PlayPause"]
        pp.setIcon(lucide_icon("pause" if m.get("playing") else "play", "#5D6166", 40))
        pp.setToolTip("Szünet" if m.get("playing") else "Lejátszás")
        has_vol = m.get("volume") is not None
        self.volume.setVisible(has_vol)
        if has_vol and not self.volume.isSliderDown():
            self.volume.blockSignals(True)
            self.volume.setValue(m["volume"])
            self.volume.blockSignals(False)
        self.show()

    def _action(self, a):
        if self.did:
            self.kdc.media_action(self.did, a)

    def _set_volume(self):
        if self.did:
            self.kdc.set_volume(self.did, self.volume.value())


def connection_text(device):
    addresses = ", ".join(device.get("addresses") or ())
    providers = ", ".join(device.get("connection_types") or ())
    if addresses:
        return tr(f"Cím: {addresses}") + (f" · {providers}" if providers else "")
    if description := device.get("connection_description"):
        return f"Kapcsolat: {description}"
    return f"Kapcsolat: {providers}" if providers else ""


class PhoneCard(HCard):
    """Egy KDE Connect-eszköz nagy kártyája."""
    def __init__(self, page, d, parent=None):
        super().__init__(d["name"], "tablet" if d.get("type") == "tablet" else "smartphone", parent)
        self.page, self.did, self.name = page, d["id"], d["name"]
        self.status = PhoneStatus(page.kdc, 5)
        self.lay.addWidget(self.status)
        self.connection = QLabel()
        self.connection.setTextFormat(Qt.TextFormat.PlainText)
        self.connection.setWordWrap(True)
        self.connection.setProperty("muted", True)
        self.connection.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lay.addWidget(self.connection)
        self.input_status = QLabel()
        self.lay.addWidget(self.input_status)
        self.media = MediaStrip(page.kdc)
        self.lay.addWidget(self.media)
        row = QHBoxLayout()
        for text, fn in (("🔔 Csörgetés", lambda: page.kdc.ring(self.did)),
                         ("Fájl küldése…", self.send_files),
                         ("Ping", lambda: page.kdc.ping(self.did))):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        self.files_btn = QPushButton("📂 Telefon fájljai")
        self.files_btn.setToolTip("A telefon tárhelye a Kapocs fájlkezelőjében (KDE Connect, SFTP)")
        self.files_btn.clicked.connect(self.open_files)
        row.addWidget(self.files_btn)
        self.photo_btn = QPushButton("📷 Fotó kérése")
        self.photo_btn.setToolTip("Megnyílik a telefon kamerája; az elkészült kép a Letöltések mappába érkezik")
        self.photo_btn.clicked.connect(self.request_photo)
        row.addWidget(self.photo_btn)
        row.addStretch(1)
        self.lay.addLayout(row)
        actions = QHBoxLayout()
        self.clipboard_btn = QPushButton("Vágólap küldése")
        self.clipboard_btn.clicked.connect(lambda: self._device_action("send_clipboard", "A vágólap küldése nem sikerült."))
        actions.addWidget(self.clipboard_btn)
        self.sms_btn = QPushButton("SMS-üzenetek")
        self.sms_btn.clicked.connect(lambda: self._device_action("open_sms", "Az SMS-alkalmazás megnyitása nem sikerült."))
        actions.addWidget(self.sms_btn)
        actions.addStretch(1)
        self.lay.addLayout(actions)
        self._wait = QTimer(self, interval=500)
        self._wait.timeout.connect(self._poll)
        self._job = None                   # ("sftp" | "photo", határidő, fájl)
        self.set(d)

    def set(self, d):
        self.status.set(d)
        if d.get("connectivity") and not self.status.net.text():
            self.status.net.setText("Mobilhálózat: nincs jel")
            self.status.net.show()
        address = connection_text(d)
        self.connection.setText(address)
        self.connection.setVisible(bool(address))
        self.input_status.setVisible("mousepad" in d)
        self.input_status.setText("Távoli bevitel aktív" if d.get("mousepad") else "Távoli bevitel nem aktív")
        self.clipboard_btn.setVisible(bool(d.get("clipboard")))
        self.sms_btn.setVisible(bool(d.get("sms")))
        self.media.set(self.did, d.get("media"))
        self.files_btn.setVisible(bool(d.get("sftp", True)))
        self.photo_btn.setVisible(bool(d.get("photo", True)))

    def _device_action(self, method, error):
        if not getattr(self.page.kdc, method)(self.did):
            QMessageBox.information(self.window(), APP_NAME, error)

    def send_files(self):
        paths = pick(self.page.ctrl, self.window(), "Fájlok küldése KDE Connecttel", "files")
        if paths:
            self.page.kdc.share(self.did, paths)

    # --- a telefon fájljai: csatolás, aztán a Kapocs fájlkezelője
    def open_files(self):
        st = self.page.kdc.sftp_status(self.did)
        if st["mounted"]:
            self._open_mounted(st)
            return
        self.page.kdc.sftp_mount(self.did)
        self._start("sftp", SFTP_WAIT_S, self.files_btn, "Csatolás…")

    def _open_mounted(self, st):
        root = st["point"]
        dirs = [p for p in st["dirs"] if os.path.isdir(p)]
        start = dirs[0] if dirs else root               # a belső tárhely (nem a csatolás gyökere)
        if not root or not os.path.isdir(start):
            QMessageBox.warning(self.window(), APP_NAME, "A telefon tárhelye nem érhető el.")
            return
        self.page.ctrl.window.open_folder(start, self.name, root=root, key=f"kdc:{self.did}")

    # --- fotó kérése
    def request_photo(self):
        folder = save_dir()
        os.makedirs(folder, exist_ok=True)
        path = unique_path(folder, f"Telefonfotó {datetime.now():%Y-%m-%d %H.%M.%S}.jpg")
        self.page.kdc.request_photo(self.did, path)
        self._start("photo", PHOTO_WAIT_S, self.photo_btn, "Várom a fotót…", path)

    # --- várakozás (csatolás / fotó)
    def _start(self, kind, secs, btn, text, path=""):
        self._job = (kind, time.monotonic() + secs, path, btn, btn.text(), -1)
        btn.setEnabled(False)
        btn.setText(text)
        self._wait.start()

    def _finish(self):
        kind, _t, _p, btn, label, _s = self._job
        btn.setEnabled(True)
        btn.setText(label)
        self._wait.stop()
        self._job = None

    def _poll(self):
        if self._job is None:
            self._wait.stop()
            return
        kind, deadline, path, btn, label, last = self._job
        if kind == "sftp":
            st = self.page.kdc.sftp_status(self.did)
            if st["mounted"]:
                self._finish()
                self._open_mounted(st)
            elif time.monotonic() > deadline:
                self._finish()
                QMessageBox.warning(self.window(), APP_NAME, tr("Nem sikerült elérni a telefon fájljait.")
                                    + (f"\n\n{st['error']}" if st["error"] else
                                       "\n\nEngedélyezd a telefonon a KDE Connect appban a "
                                       "„Fájlrendszer megosztása” bővítményt."))
            return
        size = os.path.getsize(path) if os.path.exists(path) else -1
        if size > 0 and size == last:                    # megjött, és már nem nő
            self._finish()
            ctrl = self.page.ctrl
            ctrl.notify("Megérkezett a fotó", os.path.basename(path))
            if not ctrl.window.show_in_files(path):           # a meghajtóján, kijelölve
                ctrl.window.open_folder(os.path.dirname(path), reveal=path)
        elif time.monotonic() > deadline:
            self._finish()
        else:
            self._job = (kind, deadline, path, btn, label, size)


class PhonePage(QWidget):
    def __init__(self, ctrl, parent=None):
        super().__init__(parent)
        self.ctrl = ctrl
        self.kdc = ctrl.kdc
        self.cards = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = self.scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        lay = self.lay = QVBoxLayout(body)
        lay.setContentsMargins(26, 20, 26, 24)
        lay.setSpacing(14)
        title = QLabel("Telefon és tablet")
        f = title.font()
        f.setPixelSize(26)
        f.setBold(True)
        title.setFont(f)
        lay.addWidget(title)

        # --- KDE Connect
        lay.addWidget(QLabel("<b>Telefonom (KDE Connect)</b>"))
        guide = QLabel("Érintőpad és billentyűzet: a KDE Connectben engedélyezd a távoli bevitelt a párosított telefonhoz, "
                       "majd a telefonon válaszd a Távoli bevitel funkciót.")
        guide.setWordWrap(True)
        lay.addWidget(guide)
        control = QPushButton("KDE Connect · beviteli bővítmények…")
        control.clicked.connect(self._input_settings)
        lay.addWidget(control, 0, Qt.AlignmentFlag.AlignLeft)
        sync = QPushButton("Telefon → gép · automatikus mappaszinkron…")
        sync.clicked.connect(self._sync_settings)
        lay.addWidget(sync, 0, Qt.AlignmentFlag.AlignLeft)
        self.kdc_row = QHBoxLayout()
        self.kdc_row.setSpacing(14)
        lay.addLayout(self.kdc_row)
        self.kdc_hint = HCard()
        self.kdc_hint.inner = True
        self.kdc_hint_text = QLabel()
        self.kdc_hint_text.setWordWrap(True)
        self.kdc_hint_text.setTextFormat(Qt.TextFormat.RichText)
        self.kdc_hint.lay.addWidget(self.kdc_hint_text)
        b = QPushButton("KDE Connect megnyitása")
        b.clicked.connect(self._open_kdc)
        self.kdc_hint.lay.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(self.kdc_hint)

        # --- képernyőkép a telefonra
        shot = QHBoxLayout()
        sb = QPushButton("📸  Képernyőkép a telefonra")
        sb.setToolTip("A teljes képernyőről készít képet, és elküldi a telefonra (KDE Connect / Fájlküldés wifin).\n"
                      "Gyorsbillentyűhöz:  kapocs --kepernyokep   (területhez: --kepernyokep-terulet)")
        sb.clicked.connect(lambda: ctrl.screenshot_to_phone(False))
        shot.addWidget(sb)
        rb = QPushButton("Terület kijelölése…")
        rb.clicked.connect(lambda: ctrl.screenshot_to_phone(True))
        shot.addWidget(rb)
        shot.addStretch(1)
        lay.addLayout(shot)

        # --- a telefon képernyője a gépen
        lay.addWidget(QLabel("<b>A telefon képernyője a gépen</b>"))
        self.screen_card = ScreenCard(ctrl)
        lay.addWidget(self.screen_card)

        # --- webes társoldal
        lay.addWidget(QLabel("<b>Kapocs a telefon böngészőjében</b>"))
        self.web_card = HCard()
        self.web_card.inner = True
        wl = self.web_card.lay
        self.web_on = QCheckBox("Bekapcsolva: a házi wifin (Tailscale-lel házon kívül is) elérhető a telefonról/tabletről")
        self.web_on.setChecked(ctrl.opt("web_enabled", False))
        self.web_on.toggled.connect(self._toggle_web)
        wl.addWidget(self.web_on)
        row = QHBoxLayout()
        row.setSpacing(18)
        self.qr = QLabel()
        self.qr.setFixedSize(200, 200)
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.qr)
        col = QVBoxLayout()
        self.web_text = QLabel()
        self.web_text.setWordWrap(True)
        self.web_text.setTextFormat(Qt.TextFormat.RichText)
        self.web_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        col.addWidget(self.web_text)
        brow = QHBoxLayout()
        self.new_pin_btn = QPushButton("Új PIN-kód")
        self.new_pin_btn.setToolTip("Új PIN – a már párosított eszközök ettől még működnek")
        self.new_pin_btn.clicked.connect(self._new_pin)
        brow.addWidget(self.new_pin_btn)
        self.away_btn = QPushButton("QR-kód házon kívülre")
        self.away_btn.setCheckable(True)
        self.away_btn.setToolTip("A QR-kód a Tailscale-címet mutassa: az otthon és úton is működik, "
                                 "ha a telefonon be van kapcsolva a Tailscale")
        self.away_btn.toggled.connect(lambda _on: self.refresh_web())
        brow.addWidget(self.away_btn)
        brow.addStretch(1)
        col.addLayout(brow)
        col.addStretch(1)
        row.addLayout(col, 1)
        wl.addLayout(row)
        wl.addWidget(QLabel("<b>Párosított böngészők</b>"))
        self.sess_list = QListWidget()
        self.sess_list.setMaximumHeight(130)
        self.sess_list.setStyleSheet("QListWidget { background: transparent; }")
        wl.addWidget(self.sess_list)
        permissions = QPushButton("Kijelölt böngésző jogosultságai…")
        permissions.clicked.connect(self._permissions)
        wl.addWidget(permissions, 0, Qt.AlignmentFlag.AlignLeft)
        b = QPushButton("Kijelölt eszköz eltávolítása")
        b.clicked.connect(self._remove_session)
        wl.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(self.web_card)

        # --- házon kívül (a porszívó szakaszát a főablak teszi ez alá)
        lay.addWidget(QLabel("<b>Tailscale – mihez férhet hozzá a telefon házon kívülről?</b>"))
        self.tailscale = TailscaleCard(ctrl)
        lay.addWidget(self.tailscale)
        lay.addStretch(1)

        self.setStyleSheet(home_style(ctrl.opt("glass", True), inner=True))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.timeout.connect(self._refresh_pin)
        self.refresh_web()

    def apply_style(self, glass):
        self.setStyleSheet(home_style(glass, inner=True))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.tailscale.fit_width(e.size().width())

    def showEvent(self, e):
        super().showEvent(e)
        self.refresh()
        self.refresh_web()
        self.timer.start(5000)

    def hideEvent(self, e):
        super().hideEvent(e)
        self.timer.stop()

    # --- KDE Connect
    def refresh(self):
        devs = self.kdc.devices()
        ids = {d["id"] for d in devs}
        for did in list(self.cards):
            if did not in ids:
                self.cards.pop(did).deleteLater()
        for d in devs:
            if d["id"] in self.cards:
                self.cards[d["id"]].set(d)
            else:
                c = PhoneCard(self, d)
                self.cards[d["id"]] = c
                self.kdc_row.addWidget(c, 1)
        if devs:
            self.kdc_hint.hide()
            return
        self.kdc_hint.show()
        if not KDEConnect.installed():
            self.kdc_hint_text.setText(
                "A KDE Connect a telefonodat köti össze a géppel: akku, értesítések, csörgetés, fájlok.<br>"
                "1. Gépen: <b>sudo pacman -S kdeconnect</b><br>"
                "2. Telefonon: a <b>KDE Connect</b> app (Google Play / App Store / F-Droid)<br>"
                "3. Párosítás: ugyanazon a wifin az appban koppints a gép nevére.")
        else:
            self.kdc_hint_text.setText(
                "Most nincs csatlakozott eszköz. Nyisd meg a KDE Connect appot a telefonon "
                "(ugyanazon a wifin), és ha még nincs párosítva, párosítsd a géppel.")

    def _sync_settings(self):
        from .telefon_szinkron import setup
        setup(self)

    def _input_settings(self):
        if not (shutil.which("systemsettings") and QProcess.startDetached("systemsettings", ["kcm_kdeconnect"])):
            self._open_kdc()

    def _open_kdc(self):
        for cmd in (["kdeconnect-app"], ["systemsettings", "kcm_kdeconnect"]):
            if shutil.which(cmd[0]) and QProcess.startDetached(cmd[0], cmd[1:]):
                return

    # --- webes társoldal
    def _toggle_web(self, on):
        self.ctrl.settings.setValue("opt/web_enabled", on)
        if on:
            err = self.ctrl.web.start()
            if err:
                QMessageBox.warning(self.window(), APP_NAME, err)
                self.web_on.setChecked(False)
        else:
            self.ctrl.web.stop()
        self.refresh_web()

    def _new_pin(self):
        self.ctrl.web.new_pin()
        self.refresh_web()

    def _refresh_pin(self):
        """Ha a kiírt PIN lejárt vagy felhasználták, az új PIN, a QR-kód és az eszközlista jelenik meg."""
        if self.ctrl.web.httpd is not None and self.ctrl.web.pin() != self.shown_pin:
            self.refresh_web()

    def refresh_web(self):
        on = self.ctrl.web.httpd is not None
        self.shown_pin = self.ctrl.web.pin() if on else ""
        self.new_pin_btn.setEnabled(on)
        away = self.ctrl.web.tailscale_url() if on else ""
        self.away_btn.setVisible(bool(away))
        if not on:
            self.qr.clear()
            self.qr.setText("")
            self.web_text.setText("Kapcsold be, és a telefonod vagy tableted böngészőjéből eléred a Kapocs "
                                  "Kezdőlapját, a pipálható listáidat, a gép fájljait (letöltés és feltöltés is), és egy kis "
                                  "távirányítót (zárolás, vágólap), és linkről letöltést indíthatsz a gépen. "
                                  "A házi wifin működik, PIN-kóddal; házon kívül a Tailscale programmal.")
        else:
            base = away if away and self.away_btn.isChecked() else lan_url(self.ctrl.web.port)
            url = self.ctrl.web.pair_url(base)
            pm = qr_pixmap(url, 196)
            if pm is not None:
                self.qr.setPixmap(pm)
            else:
                self.qr.setText("(QR-kódhoz:\nsudo pacman -S\npython-qrcode)")
            self.web_text.setText(
                tr(f"<b>1.</b> Olvasd be a QR-kódot a telefon kamerájával, vagy nyisd meg ezt a címet:<br>"
                f"<span style='font-size:15px'><b>{base}</b></span><br>"
                f"<b>2.</b> PIN-kód: <span style='font-size:20px;letter-spacing:3px'><b>{self.shown_pin}</b>"
                f"</span> (egy eszközhöz, {PIN_MINUTES} percig; utána magától újat mutat)<br><b>3.</b> A böngésző első alkalommal figyelmeztet, mert a Kapocs saját "
                f"tanúsítványt használ: „Speciális” → „Tovább a webhelyre”. Ez a saját hálózatodon rendben van.")
                + (tr(f"<br><b>Házon kívül:</b> {away} (a telefonon is fusson a Tailscale; ezen a címen "
                   f"egyszer külön párosítani kell). Hogy ott mihez férhet hozzá, lejjebb, a Tailscale részben állíthatod.") if away else
                   tr("<br><b>Házon kívül:</b> a Tailscale programmal érhető el, ha a gépen és a telefonon is fut.")))
        self.sess_list.clear()
        for key, s in sorted(self.ctrl.web.sessions().items(), key=lambda kv: -kv[1].get("last", 0)):
            last = datetime.fromtimestamp(s.get("last", 0))
            it = QListWidgetItem(tr(f"{s.get('name', 'Eszköz')}  ·  legutóbb: {last:%Y.%m.%d. %H:%M}"))
            it.setData(Qt.ItemDataRole.UserRole, key)
            self.sess_list.addItem(it)
        if not self.sess_list.count():
            it = QListWidgetItem(tr("Még nincs párosított eszköz."))
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.sess_list.addItem(it)

    def _permissions(self):
        from .kapocs_connect import edit
        item = self.sess_list.currentItem()
        if item and item.data(Qt.ItemDataRole.UserRole):
            edit(self, self.ctrl.web, item.data(Qt.ItemDataRole.UserRole))
        else:
            QMessageBox.information(self, APP_NAME, "Előbb jelölj ki egy párosított böngészőt.")

    def _remove_session(self):
        it = self.sess_list.currentItem()
        key = it.data(Qt.ItemDataRole.UserRole) if it else None
        if key:
            self.ctrl.web.logout(key)
            self.refresh_web()


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
