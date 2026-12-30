"""Csomagállapot a háttérben. A hitelesítést és a tranzakciót a terminál kezeli."""
import importlib
import json
from pathlib import Path
import shlex

from PyQt6.QtCore import Qt, QProcess, pyqtSignal
from PyQt6.QtWidgets import (QApplication, QComboBox, QDialog, QHBoxLayout, QLabel, QMessageBox,
                             QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)
from . import fuggosegek as deps, nyelv

from .nyelv import tr

PURPOSE = {
    "python": "Python futtatókörnyezet",
    "python-pyqt6": "Grafikus felület",
    "python-pyqt6-webengine": "Webkártyák",
    "qt6-svg": "SVG ikonok",
    "openssl": "Titkosított kapcsolatok",
    "clamav": "Vírusvédelem",
    "magic-wormhole": "Internetes fájlküldés",
    "pacman-contrib": "Frissítéskeresés",
    "7zip": "Archívumok",
    "python-qrcode": "QR-kódok",
    "iw": "Wi-Fi adatok",
    "ffmpegthumbnailer": "Videó-előnézet",
    "libtorrent-rasterbar": "Torrent",
    "yt-dlp": "Videóletöltés",
    "ffmpeg": "Médiaátalakítás",
    "rclone": "FTP és SFTP",
    "fuse3": "Távoli csatolás",
    "python-pynacl": "Fájlszéf",
    "udisks2": "Meghajtók",
    "konsole": "Terminál és csomagtelepítés",
    "clamui": "Víruskereső felület",
    "kdeconnect": "Telefonkapcsolat",
    "scrcpy": "Android-képernyő",
    "android-tools": "Android-eszközök",
    "kio-gdrive": "Google Drive",
    "kio-fuse": "KIO csatolás",
    "kwallet": "Jelszótárca",
    "kio": "KDE fájlkezelés",
    "polkit": "Jogosultságok",
    "spectacle": "Képernyőkép",
    "xdg-utils": "Alapértelmezett alkalmazások",
    "libnotify": "Értesítések",
    "libarchive": "Archívumkezelés",
    "pciutils": "PCI-eszközök",
    "bubblewrap": "Elkülönített futtatás",
    "curl": "Hálózati átvitel",
    "openssh": "SSH",
    "unrar": "RAR",
    "flatpak": "Flatpak",
    "firefox": "Külső böngésző",
    "tailscale": "Tailscale",
    "wireproxy": "VPN-proxy",
    "wireguard-tools": "WireGuard",
    "restic": "Restic mentés",
    "borg": "Borg mentés",
    "solaar": "Perifériák",
    "openrgb": "RGB",
    "coolercontrol": "Hűtés",
    "scx-scheds": "CPU-ütemezők",
    "scx-tools": "Ütemezővezérlés",
    "python-twisted": "Hálózati szolgáltatások",
    "poppler": "PDF-előnézet",
    "tesseract": "Szövegfelismerés",
    "tesseract-data-hun": "Magyar szövegfelismerés",
    "tesseract-data-eng": "Angol szövegfelismerés",
    "tesseract-data-deu": "Német szövegfelismerés",
    "pipewire-audio": "Élő tolmács: hang",
    "wireplumber": "Élő tolmács: hangútvonal",
    "mpv": "Élő tolmács: videók",
    "fd": "Gyors fájlkeresés",
    "kde-cli-tools": "Programok indítása",
    "gcc": "Asztali illesztő fordítása",
    "pkgconf": "Fordítási beállítások",
    "qt6-base": "Qt alapkönyvtár",
    "qt6-wayland": "Wayland",
    "layer-shell-qt": "Plasma asztali réteg",
}
HELPER = ["/usr/bin/python3", "-I", str(Path(deps.__file__).resolve())]
CHECK = Qt.CheckState.Checked
UNCHECK = Qt.CheckState.Unchecked


def terminal(names, antivirus):
    language = [] if nyelv.language == "hu" else ["/usr/bin/env", f"KAPOCS_NYELV={nyelv.language}"]
    command = language + HELPER + (["--antivirus"] if antivirus else []) + ["--selected", *deps.selected(names)]
    for exe, args in (("konsole", ["--separate", "-e"]), ("xterm", ["-e"]),
                      ("alacritty", ["-e"]), ("gnome-terminal", ["--wait", "--"])):
        path = Path("/usr/bin") / exe
        if path.is_file():
            return [str(path), *args, *command]
    raise RuntimeError(tr("Nincs támogatott terminál. Kézzel futtatható:\n") + shlex.join(command))


class Manager(QWidget):
    ready = pyqtSignal()

    def __init__(self, feature=()):
        super().__init__()
        self.feature = tuple(feature)
        self.data = None
        self.pending = []
        self.busy = False
        self.loaded = False
        self.automatic = False
        layout = QVBoxLayout(self)
        self.status = QLabel("Összetevők ellenőrzése…")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.status)
        top = QHBoxLayout()
        layout.addLayout(top)
        self.profile = QComboBox()
        for title, key in (("Minimális · alapcsomagok", "minimal"), ("Normál · asztali mód és általános eszközök", "normal"),
                           ("Teljes · minden kiegészítő", "full")):
            self.profile.addItem(tr(title), key)
        self.profile.setVisible(not feature)
        self.profile.currentIndexChanged.connect(self.mark)
        top.addWidget(self.profile, 1)
        self.scan_button = QPushButton("Újraellenőrzés")
        self.scan_button.setAutoDefault(False)
        self.scan_button.clicked.connect(self.scan)
        top.addWidget(self.scan_button)
        self.table = QTreeWidget()
        self.table.setRootIsDecorated(False)
        self.table.setHeaderLabels([tr(k) for k in ("Csomag", "Funkció", "Típus", "Állapot")])
        self.table.setMinimumHeight(260)
        self.table.setAlternatingRowColors(True)
        for i, size in enumerate((220, 235, 105)):
            self.table.setColumnWidth(i, size)
        layout.addWidget(self.table, 1)
        self.actions = []
        for label, slot in (("Kijelöltek telepítése", self.checked), ("Kötelezők és vírusvédelem javítása", self.core),
                            ("Minden elérhető telepítése", self.everything)):
            button = QPushButton(label)
            button.clicked.connect(slot)
            button.setAutoDefault(False)
            self.actions.append(button)
            layout.addWidget(button)
            if feature:
                break
        note = QLabel("A profil csak kijelöl. A telepítés külön jóváhagyással, a pacman tárolóiból történik. "
                      "A beállítások Mégse gombja a telepített csomagokat nem távolítja el.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.controls(False)

    def controls(self, busy):
        self.busy = busy
        self.scan_button.setEnabled(not busy)
        for widget in [self.table, self.profile, *self.actions]:
            widget.setEnabled(not busy and self.data is not None)

    def showEvent(self, event):
        super().showEvent(event)
        if not self.loaded:
            self.scan()

    def scan(self):
        if self.busy:
            return
        self.loaded = True
        self.status.setText("A telepített csomagok és a helyi tárolólista ellenőrzése…")
        self.run(HELPER + ["--status"], self.scanned)

    def run(self, args, callback):
        self.controls(True)
        proc = QProcess(QApplication.instance())
        proc.finished.connect(callback)
        proc.finished.connect(proc.deleteLater)
        proc.errorOccurred.connect(self.process_error)
        proc.start(args[0], args[1:])

    def process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.sender().deleteLater()
            self.pending = []
            self.controls(False)
            self.status.setText("A segédprogram nem indult el. Ellenőrizd a Python és a terminál telepítését.")

    def scanned(self, code, exit_status):
        proc = self.sender()
        try:
            if code or exit_status != QProcess.ExitStatus.NormalExit:
                raise ValueError(bytes(proc.readAllStandardError()).decode(errors="replace")[-500:])
            data = json.loads(bytes(proc.readAllStandardOutput()))
            if self.automatic:
                self.automatic = False
                if not (set(data["missing"]).intersection(deps.CORE) or data["database"] or data["timer"]):
                    self.window().deleteLater()
                    return
                self.window().open()
            self.render(data)
        except (ValueError, KeyError, TypeError) as error:
            if self.automatic:
                self.window().deleteLater()
                return
            self.data = None
            self.controls(False)
            self.status.setText(tr("Sikertelen ellenőrzés. ") + str(error))

    def render(self, data):
        missing, available = set(data["missing"]), set(data["available"])
        broken = data["database"] or data["timer"]
        self.table.clear()
        self.rows = {}
        order = sorted(self.feature or deps.ALL, key=lambda n: (n not in missing, n not in available))
        for name in order:
            absent = name in missing
            accessible = name in available
            state = "Telepítve"
            if absent:
                state = "Hiányzik" if accessible else "Nincs a tárolólistán"
            elif name == "clamav" and broken:
                state = "Hiányos védelem"
            kind = "Kötelező" if name in deps.CORE else "Asztali" if name in deps.DESKTOP else "Opcionális"
            row = QTreeWidgetItem(self.table, [name, tr(PURPOSE[name]), tr(kind), tr(state)])
            if absent and accessible:
                row.setCheckState(0, UNCHECK)
                self.rows[name] = row
            else:
                row.setFlags(row.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
        self.data = data
        self.controls(False)
        self.mark()
        scope = set(self.feature or deps.ALL)
        count = len(missing & scope)
        text = f"Hiányzó csomagok: {count} · telepíthető: {len(self.rows)}."
        if count and not available:
            text += tr(" A helyi tárolólista üres vagy nem olvasható.")
        if not self.feature and broken:
            text += tr(" ClamAV – ellenőrizendő: ") + ", ".join(label for label, flag in
                     ((tr("adatbázis"), data["database"]), (tr("napi frissítés"), data["timer"])) if flag) + "."
        if self.pending:
            left = set(self.pending) & missing
            text = ("Nem települt: " + ", ".join(sorted(left)) + ". " if left else tr("A kért csomagok telepítve. ")) + text
            self.pending = []
        self.status.setText(text)
        if self.feature and count == 0:
            self.ready.emit()

    def mark(self):
        if self.data is None:
            return
        wanted = self.feature or deps.PROFILES[self.profile.currentData()]
        for name, row in self.rows.items():
            row.setCheckState(0, CHECK if name in wanted else UNCHECK)

    def checked(self):
        self.request([name for name, row in self.rows.items() if row.checkState(0) == CHECK])

    def core(self):
        names = [name for name in deps.CORE if name in self.rows]
        fix = self.data["database"] or self.data["timer"]
        if fix and "clamav" not in names and "clamav" not in self.data["missing"]:
            names.append("clamav")
        self.request(names, fix and "clamav" in names)

    def everything(self):
        self.request(list(self.rows))

    def request(self, names, antivirus=False):
        if not names:
            QMessageBox.information(self, "Összetevők", "Nincs telepíthető csomag ebben a kijelölésben.")
            return
        try:
            args = terminal(names, antivirus)
        except RuntimeError as error:
            QMessageBox.warning(self, "Összetevők", str(error))
            return
        text = tr("Kért csomagok: ") + ", ".join(names)
        if antivirus:
            text += tr("\nA hiányzó vírusadatbázis letöltése és a napi frissítés engedélyezése is megtörténik.")
        text += tr("\n\nFolytatod a terminálban? A sudo jelszót kérhet. Teljes rendszerfrissítés nem indul.")
        if QMessageBox.question(self, "Telepítés", text, QMessageBox.StandardButton.Yes |
                                QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.pending = list(names)
        self.status.setText("A terminálban hagyd jóvá a műveletet. Bezárás után újra ellenőrzöm az állapotot.")
        self.run(args, self.installed)

    def installed(self, *_):
        self.controls(False)
        self.scan()


def dialog(parent, feature=()):
    window = QDialog(parent)
    window.setWindowTitle("Kapocs – Összetevők")
    window.resize(810, 540)
    layout = QVBoxLayout(window)
    panel = Manager(feature)
    layout.addWidget(panel)
    close = QPushButton("Bezárás")
    close.clicked.connect(window.reject)
    layout.addWidget(close)
    panel.ready.connect(window.accept)
    return window, panel


def open_manager(parent, automatic=False):
    window, panel = dialog(parent)
    window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    if parent is None:
        QApplication.instance().components_dialog = window
    if automatic:
        panel.automatic = True
        panel.scan()
    else:
        window.open()
    return window


def ensure(parent, feature, check):
    if check():
        return True
    window, _ = dialog(parent, feature)
    try:
        if not window.exec():
            return False
    finally:
        window.deleteLater()
    importlib.invalidate_caches()
    if check():
        return True
    QMessageBox.warning(parent, "Összetevők", "A csomag telepítve van, de a funkció nem elérhető. "
                        "Indítsd újra a Kapocsot, majd futtasd a diagnosztikát.")
    return False
