"""Csomagállapot a háttérben. A hitelesítést és a tranzakciót a terminál kezeli."""
import importlib
import json
from pathlib import Path
import shlex

from PyQt6.QtCore import Qt, QProcess, pyqtSignal, QTimer, QThreadPool, pyqtSlot
from PyQt6.QtWidgets import (QApplication, QComboBox, QDialog, QHBoxLayout, QLabel, QMessageBox,
                             QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)
from . import fuggosegek as deps, nyelv

from .nyelv import tr
from .tolmacs import modellek
from . import tarhely

PURPOSE = {
    "pipewire": "Élő tolmács: PipeWire parancsok",
    "libpulse": "Hangeszközök (pactl)",
    "networkmanager": "Hálózatkezelés (nmcli)",
    "grim": "Wayland képernyőkép",
    "slurp": "Képernyőterület kijelölése",
    "gtk3": "Alkalmazásindítás (gtk-launch)",
    "glib2": "Fájlműveletek (gio)",
    "systemsettings": "Plasma rendszerbeállítások",
    "util-linux": "Meghajtók és jogosultságok",
    "coreutils": "Rendszerparancsok",
    "systemd": "Rendszerszolgáltatások és napló",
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
    "avahi": "Helyi NAS és router keresése",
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


def terminal(names, antivirus, models=()):
    language = [] if nyelv.language == "hu" else ["/usr/bin/env", f"KAPOCS_NYELV={nyelv.language}"]
    command = language + HELPER + (["--antivirus"] if antivirus else [])
    if names:
        command += ["--selected", *deps.selected(names)]
    if models:
        command += ["--models", *models]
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
        self.space = None
        self.generation = 0
        self.estimate_id = 0
        self.actions = []
        self.storage = QLabel()
        self.storage.setTextFormat(Qt.TextFormat.PlainText)
        self.storage.setWordWrap(True)
        self.storage.setToolTip("A program és a Tolmács fájlmérete közös rendszercsomagok nélkül. "
                                "A pacman becslése a függőségeket is tartalmazza. A gyorsítótár csökkentheti a forgalmat.")
        self.storage.setVisible(not feature)
        layout.addWidget(self.storage)
        self.delay = QTimer(self, singleShot=True, interval=200)
        self.delay.timeout.connect(self.estimate)
        self.table.itemChanged.connect(self.selection_changed)
        for label, slot in (("Kijelöltek telepítése", self.checked), ("Kötelezők és vírusvédelem javítása", self.core),
                            ("Minden elérhető telepítése", self.everything)):
            button = QPushButton(label)
            button.clicked.connect(slot)
            button.setAutoDefault(False)
            self.actions.append(button)
            layout.addWidget(button)
            if feature:
                break
        if not feature:
            self.drop = QPushButton("Tolmács eltávolítása…")
            self.drop.setAutoDefault(False)
            self.drop.clicked.connect(self.remove_interpreter)
            layout.addWidget(self.drop)
        note = QLabel("A profil csak kijelöl. A telepítés külön jóváhagyással, a pacman tárolóiból és az AI-modellek külső forrásaiból történik. "
                      "A beállítások Mégse gombja a telepített csomagokat nem távolítja el.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.controls(False)

    def controls(self, busy):
        self.busy = busy
        if not self.feature:
            self.drop.setEnabled(bool(not busy and self.space and self.space["ai"]))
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
        if not self.feature:
            self.generation += 1
            self.space = None
            self.storage.setText("Tárhely ellenőrzése…")
            job = tarhely.Job(self.generation, tarhely.snapshot)
            job.signals.done.connect(self.space_ready)
            QThreadPool.globalInstance().start(job)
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
        ai_missing = set()
        if not self.feature:
            for model in modellek.MODELS:
                key = model.key
                state = modellek.state(key)
                supported = key != "cuda" or Path("/dev/nvidiactl").exists()
                label = {"kesz": "Telepítve", "regi": "Frissítendő", "": "Hiányzik"}[state]
                if not supported:
                    label = "Nincs aktív NVIDIA-meghajtó"
                row = QTreeWidgetItem(self.table, [model.title, tr(dict(modellek.GROUPS)[model.group]),
                                                   "AI", tr(label)])
                row.setToolTip(0, f"{model.size / 1e6:.0f} MB · {model.licence}")
                if supported and state != "kesz":
                    self.rows[key] = row
                    ai_missing.add(key)
        self.data = data
        self.controls(False)
        self.mark()
        self.selection_changed()
        scope = set(self.feature or deps.ALL)
        count = len(missing & scope)
        text = f"Hiányzó csomagok: {count} · hiányzó vagy régi AI-elemek: {len(ai_missing)} · telepíthető: {len(self.rows)}."
        if count and not available:
            text += tr(" A helyi tárolólista üres vagy nem olvasható.")
        if not self.feature and broken:
            text += tr(" ClamAV – ellenőrizendő: ") + ", ".join(label for label, flag in
                     ((tr("adatbázis"), data["database"]), (tr("napi frissítés"), data["timer"])) if flag) + "."
        if self.pending:
            left = set(self.pending) & (missing | ai_missing)
            text = ("Nem települt: " + ", ".join(sorted(left)) + ". " if left else tr("A kért összetevők telepítve. ")) + text
            self.pending = []
        if getattr(self, "removal_done", False):
            text = "A Tolmács letöltött összetevőit eltávolítottam. " + text
            self.removal_done = False
        self.status.setText(text)
        if self.feature and count == 0:
            self.ready.emit()

    def mark(self):
        if self.data is None:
            return
        wanted = self.feature or deps.PROFILES[self.profile.currentData()]
        if not self.feature and self.profile.currentData() == "full":
            wanted = set(wanted) | set(modellek.BY_KEY)
        for name, row in self.rows.items():
            row.setCheckState(0, CHECK if name in wanted else UNCHECK)

    def plan(self, names):
        models = [key for key in modellek.BY_KEY if key in names]
        packages = [name for name in names if name not in modellek.BY_KEY]
        if models and ("motor" in self.rows or "motor" in models):
            models = ["motor"] + [key for key in models if key != "motor"]
            # A motor cseréje a korábbi CUDA-kiegészítőt is érinti.
            if modellek.state("cuda") == "kesz" and Path("/dev/nvidiactl").exists():
                models.append("cuda")
        # A gépteszt a nagyobb, választható modellek előtt legyen használható.
        models.sort(key=lambda key: key not in modellek.BASIC)
        return packages, models

    @pyqtSlot(int, object, str)
    def space_ready(self, number, result, error):
        if number != self.generation:
            return
        self.space = result
        if error:
            self.storage.setText("A tárhely nem ellenőrizhető. " + error)
            return
        self.drop.setEnabled(bool(not self.busy and result["ai"]))
        self.selection_changed()

    def selection_changed(self, *_):
        self.estimate_id += 1
        if self.space and self.data is not None:
            self.delay.start()

    def estimate(self):
        if not self.space or self.busy:
            return
        packages, self.selected_models = self.plan([k for k, row in self.rows.items() if row.checkState(0) == CHECK])
        self.storage.setText(tarhely.summary(self.space, self.selected_models, None if packages else 0))
        if packages:
            job = tarhely.Job(self.estimate_id, tarhely.packages, packages)
            job.signals.done.connect(self.estimated)
            QThreadPool.globalInstance().start(job)

    @pyqtSlot(int, object, str)
    def estimated(self, number, result, error):
        if self.space and number == self.estimate_id:
            self.storage.setText(tarhely.summary(self.space, self.selected_models, result))

    def interpreter(self):
        for window in QApplication.topLevelWidgets():
            owner = getattr(getattr(window, "ctrl", None), "interpreter", None)
            if owner is not None:
                return owner

    def interpreter_busy(self):
        owner = self.interpreter()
        testing = any(getattr(getattr(window, "translation", None), "probe", None) is not None
                      for window in QApplication.topLevelWidgets())
        return testing or (owner and (owner.engine.running or owner.downloads.busy
                                      or owner.downloads.queue or owner.downloads.removing))

    def remove_interpreter(self):
        if self.interpreter_busy():
            QMessageBox.information(self, "Tolmács", "Előbb állítsd le a tolmácsolást, a géptesztet és a letöltéseket.")
            return
        text = ("Eltávolítod a Tolmács motorját, a gyorsítást, az összes modellt, hangot és félbemaradt letöltést? "
                f"Felszabadítható hely: kb. {tarhely.size(self.space['ai'])}.\n"
                "A beállítások, előzmények és rendszercsomagok megmaradnak. Az újbóli használathoz letöltés kell.")
        if QMessageBox.question(self, "Tolmács eltávolítása", text, QMessageBox.StandardButton.Yes |
                                QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        if self.interpreter_busy():
            return
        self.controls(True)
        self.status.setText("A Tolmács eltávolítása…")
        job = tarhely.Job(self.generation, modellek.remove_all)
        job.signals.done.connect(self.removed)
        QThreadPool.globalInstance().start(job)

    @pyqtSlot(int, object, str)
    def removed(self, number, result, error):
        if error:
            QMessageBox.warning(self, "Az eltávolítás nem teljes", error)
        owner = self.interpreter()
        if owner:
            owner.downloads.changed.emit()
            if owner.window is not None:
                owner.window.refresh_models()
        if not error:
            self.removal_done = True
        self.controls(False)
        self.scan()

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
            packages, models = self.plan(names)
            args = terminal(packages, antivirus, models)
        except RuntimeError as error:
            QMessageBox.warning(self, "Összetevők", str(error))
            return
        text = tr("Kért csomagok: ") + ", ".join(packages) if packages else ""
        if models:
            items = [modellek.BY_KEY[key] for key in models]
            text += "\nÉlő tolmács: " + ", ".join(item.title for item in items)
            text += f"\nBecsült külső letöltés: {sum(self.space["left"][item.key] if self.space else item.size for item in items) / 1e9:.2f} GB."
            text += f" Helyigény: kb. {sum(item.room for item in items) / 1e9:.2f} GB."
            if self.space:
                text += f" Szabad: {tarhely.size(self.space['free'])}."
                if sum(item.room for item in items) + 300_000_000 > self.space["free"]:
                    text += "\nFigyelem! Lehet, hogy nem lesz elég szabad hely."
            if "cuda" in models:
                text += "\nNVIDIA CUDA Toolkit EULA vonatkozik a gyorsításra."
        if antivirus:
            text += tr("\nA hiányzó vírusadatbázis letöltése és a napi frissítés engedélyezése is megtörténik.")
        text += tr("\n\nFolytatod a terminálban? A sudo jelszót kérhet. Teljes rendszerfrissítés nem indul.")
        if QMessageBox.question(self, "Telepítés", text, QMessageBox.StandardButton.Yes |
                                QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.pending = packages + models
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
