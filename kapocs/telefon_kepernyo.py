"""Telefon és tablet oldal: az Androidos telefon képernyője a gépen, külön ablakban (scrcpy), USB-n vagy wifin.
A telefont az adb éri el; ehhez a telefonon a hibakeresést a felhasználó kapcsolja be, és ő hagyja jóvá a gépet."""
from .kezdolap import *  # noqa: F401,F403
from .nyelv import tr
from .programok import read_os_release, system_family
from PyQt6.QtWidgets import QComboBox

USED_KEY = "phone/screen_used"                       # egyszer már talált telefont: ezután magától keres
PACKAGES = ("scrcpy", "android-tools")
QUALITY = (("Eredeti", 0), ("Full HD", 1920), ("Kisebb (gyengébb wifihez)", 1280))
ADDRESS = re.compile(r"(?!-)[A-Za-z0-9.\-]{1,253}:\d{1,5}")

HELP = ("<b>Beállítás a telefonon (egyszer kell):</b><br>"
        "1. Beállítások → A telefonról → koppints hétszer a <b>Build szám</b> sorra.<br>"
        "2. A Fejlesztői beállításokban kapcsold be az <b>USB-hibakeresést</b>.<br>"
        "3. Dugd be USB-vel, és a telefonon engedélyezd ezt a gépet. Kábel nélkül (Android 11-től): "
        "kapcsold be a <b>Vezeték nélküli hibakeresést</b>, és nyomd meg itt a „Párosítás wifin…” gombot.<br>"
        "A hibakeresés széles hozzáférést ad a telefonhoz: csak a saját gépedet engedélyezd, és kapcsold ki, "
        "ha nem használod.")


def parse_devices(text: str) -> list:
    """Az „adb devices -l” kimenete: [{serial, state, name, wifi}]."""
    out = []
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) < 2 or line.startswith(("List of", "*")):
            continue
        serial, state = parts[0], parts[1]
        if state == "no" or state not in ("device", "unauthorized", "offline", "recovery", "authorizing"):
            state = "unauthorized" if state == "no" else state       # „no permissions”
        model = next((p[6:].replace("_", " ") for p in parts if p.startswith("model:")), "")
        wifi = "._adb-tls-connect" in serial or bool(ADDRESS.fullmatch(serial))
        out.append(dict(serial=serial, state=state, name=model or "Telefon", wifi=wifi))
    return out


def screen_command(serial, title, size=0, audio=True, dark=False, record="") -> list:
    cmd = ["scrcpy", f"--serial={serial}", f"--window-title={title}", "--stay-awake"]
    if size:
        cmd.append(f"--max-size={size}")
    if not audio:
        cmd.append("--no-audio")
    if dark:
        cmd.append("--turn-screen-off")
    if record:
        cmd.append(f"--record={record}")
    return cmd


def run_adb(args, text=None, timeout=20):
    """(sikerült, kimenet). A párosító kód a bemeneten megy át, hogy ne látszódjon a folyamatok listájában."""
    try:
        r = subprocess.run(["adb", *args], input=text, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, "A telefon nem válaszolt időben."
    except OSError as e:
        return False, str(e)
    return r.returncode == 0, (r.stdout + r.stderr).strip()


def pair_and_connect(pair, code, connect, run=run_adb) -> str:
    """Wifis párosítás. Üres szöveg: sikerült; különben a hiba."""
    if pair:
        ok, out = run(["pair", pair], code + "\n", 30)
        if not ok or "successfully paired" not in out.lower():
            return "A párosítás nem sikerült. Ellenőrizd a címet és a kódot: a kód csak addig él, amíg a telefonon látszik."
    if connect:
        ok, out = run(["connect", connect])
        if not ok or "connected to" not in out.lower():
            return "A csatlakozás nem sikerült. A telefon ugyanazon a wifin legyen, és a csatlakozási cím nem azonos a párosítással."
    return ""


class PairDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Telefon párosítása wifin")
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        info = QLabel("A telefonon: Fejlesztői beállítások → <b>Vezeték nélküli hibakeresés</b>. A telefon és a gép "
                      "ugyanazon a wifin legyen.<br><br>"
                      "• A fő oldalon lévő IP-cím és port a <b>csatlakozási cím</b>.<br>"
                      "• Az <b>Eszköz párosítása kóddal</b> pontnál másik port és egy 6 jegyű kód látszik: az a "
                      "<b>párosítási cím</b> és a kód.<br><br>"
                      "Párosítani egyszer kell. Később elég a csatlakozási cím, ha a telefon magától nem jelenik meg.")
        info.setWordWrap(True)
        lay.addWidget(info)
        form = QFormLayout()
        self.pair, self.code, self.connect_to = QLineEdit(), QLineEdit(), QLineEdit()
        self.pair.setPlaceholderText("pl. 192.168.1.20:37123 (már párosított telefonnál üres)")
        self.code.setPlaceholderText("6 számjegy")
        self.code.setMaxLength(6)
        self.connect_to.setPlaceholderText("pl. 192.168.1.20:41234")
        form.addRow("Párosítási cím:", self.pair)
        form.addRow("Kód:", self.code)
        form.addRow("Csatlakozási cím:", self.connect_to)
        lay.addLayout(form)
        self.error = QLabel()
        self.error.setWordWrap(True)
        lay.addWidget(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Csatlakozás")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Mégse")
        buttons.accepted.connect(self._check)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def values(self):
        return self.pair.text().strip(), self.code.text().strip(), self.connect_to.text().strip()

    def _check(self):
        pair, code, connect = self.values()
        if not pair and not connect:
            self.error.setText("⚠ Add meg legalább az egyik címet.")
        elif any(a and not ADDRESS.fullmatch(a) for a in (pair, connect)):
            self.error.setText("⚠ A cím formája: IP-cím, kettőspont, port. Például 192.168.1.20:37123")
        elif pair and not re.fullmatch(r"[0-9]{6}", code):
            self.error.setText("⚠ A párosításhoz a telefonon látható 6 jegyű kód kell.")
        else:
            self.accept()


class ScreenCard(HCard):
    _devices = pyqtSignal(list, str)
    _paired = pyqtSignal(str)

    def __init__(self, ctrl, parent=None):
        super().__init__(parent=parent)
        self.ctrl, self.devices, self.looking = ctrl, [], False
        self.proc, self.installer, self.output, self.stopping = None, None, "", False
        self.lay.setSpacing(8)
        self.state = QLabel()
        self.state.setWordWrap(True)
        self.lay.addWidget(self.state)

        self.install_btn = QPushButton("Telepítés")
        self.install_btn.setToolTip("Az scrcpy és az android-tools csomag a hivatalos tárolóból (jelszót kér)")
        self.install_btn.clicked.connect(self.install)
        self.lay.addWidget(self.install_btn, 0, Qt.AlignmentFlag.AlignLeft)

        self.body = QWidget()
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.choice = QComboBox()
        self.choice.setAccessibleName("Telefon")
        self.choice.setMinimumWidth(220)
        self.choice.currentIndexChanged.connect(lambda _i: self._sync())
        row.addWidget(self.choice)
        self.start_btn = QPushButton("Telefon képernyője")
        self.start_btn.clicked.connect(lambda: self.stop() if self.proc is not None else self.start())
        row.addWidget(self.start_btn)
        self.find_btn = QPushButton("Keresés")
        self.find_btn.clicked.connect(self.find)
        row.addWidget(self.find_btn)
        self.pair_btn = QPushButton("Párosítás wifin…")
        self.pair_btn.clicked.connect(self.pair)
        row.addWidget(self.pair_btn)
        row.addStretch(1)
        body.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Képminőség:"))
        self.quality = QComboBox()
        for label, size in QUALITY:
            self.quality.addItem(label, size)
        row.addWidget(self.quality)
        self.audio = QCheckBox("Hang a gépen")
        self.audio.setToolTip("Android 11-től. Régebbi telefonnál a kép hang nélkül jön.")
        self.dark = QCheckBox("A telefon kijelzője legyen sötét")
        self.record = QCheckBox("Felvétel")
        self.record.setToolTip("A képernyőről MP4-videó készül a kapott fájlok mappájába")
        st = ctrl.settings
        self.audio.setChecked(st.value("phone/screen_audio", True, type=bool))
        self.dark.setChecked(st.value("phone/screen_dark", False, type=bool))
        self.quality.setCurrentIndex(max(0, self.quality.findData(st.value("phone/screen_size", 0, type=int))))
        for box in (self.audio, self.dark, self.record):
            row.addWidget(box)
        row.addStretch(1)
        body.addLayout(row)
        self.lay.addWidget(self.body)
        self.help = QLabel(HELP)
        self.help.setWordWrap(True)
        self.help.setProperty("muted", True)
        self.lay.addWidget(self.help)

        self._devices.connect(self._found)
        self._paired.connect(self._pair_done)
        self.timer = QTimer(self, interval=5000)
        self.timer.timeout.connect(self._poll)
        self.message = ""
        self._sync()

    # --- állapot
    @staticmethod
    def installed() -> bool:
        return bool(shutil.which("scrcpy") and shutil.which("adb"))

    def showEvent(self, e):
        super().showEvent(e)
        self._sync()
        self._poll()
        self.timer.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.timer.stop()

    def _poll(self):
        """Az első sikeres keresésig nem indít adb-t magától."""
        if self.installed() and self.ctrl.settings.value(USED_KEY, False, type=bool) and self.proc is None:
            self._look()

    def current(self):
        return next((d for d in self.devices if d["serial"] == self.choice.currentData()), None)

    def _sync(self):
        here, running, device = self.installed(), self.proc is not None, self.current()
        self.body.setVisible(here)
        self.install_btn.setVisible(not here)
        self.install_btn.setEnabled(self.installer is None)
        self.choice.setVisible(bool(self.devices))
        self.choice.setEnabled(not running)
        self.start_btn.setText("Bezárás" if running else "Telefon képernyője")
        self.start_btn.setEnabled(running or (device is not None and device["state"] == "device"))
        self.help.setVisible(not any(d["state"] == "device" for d in self.devices))
        if not here:
            text = ("Telepítés…" if self.installer is not None else "Az Androidos telefonod képe egy külön ablakban, egérrel és "
                    "billentyűzettel vezérelve. Ehhez az scrcpy és az android-tools csomag kell. A telefonra nem kell alkalmazás.")
        elif running:
            text = "A telefon képe külön ablakban látszik. Fájlt is húzhatsz rá."
        elif device is None:
            text = "Nincs csatlakozó telefon. Dugd be USB-vel vagy párosítsd wifin, aztán nyomd meg a Keresés gombot."
        elif device["state"] == "device":
            text = f"✓ {device['name']} csatlakozik ({'wifi' if device['wifi'] else 'USB'})."
        elif device["state"] in ("unauthorized", "authorizing"):
            text = f"{device['name']}: engedélyezd ezt a gépet a telefonon megjelenő kérdésnél."
        else:
            text = f"{device['name']}: most nem elérhető. Húzd ki és dugd be újra, vagy kapcsold ki-be a hibakeresést."
        self.state.setText(plain_html(text + (f"\n⚠ {self.message}" if self.message else "")))

    # --- telefonok keresése
    def find(self):
        self.message = ""
        self.find_btn.setText("Keresés…")
        self._look()

    def _look(self):
        if self.looking:
            return
        self.looking = True

        def work():
            ok, out = run_adb(["devices", "-l"])
            found = parse_devices(out) if ok else []
            try:
                self._devices.emit(found, "" if ok else out[-200:])
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _found(self, devices, error):
        self.looking = False
        self.find_btn.setText("Keresés")
        if error:
            self.message = error
        if devices and not self.ctrl.settings.value(USED_KEY, False, type=bool):
            self.ctrl.settings.setValue(USED_KEY, True)
        if devices != self.devices:
            before = self.choice.currentData()
            self.devices = devices
            self.choice.blockSignals(True)
            self.choice.clear()
            for d in devices:
                self.choice.addItem(f"{d['name']} · {'wifi' if d['wifi'] else 'USB'}", d["serial"])
            ready = next((i for i, d in enumerate(devices) if d["state"] == "device"), 0)
            index = self.choice.findData(before)
            self.choice.setCurrentIndex(index if index >= 0 and devices[index]["state"] == "device" else ready)
            self.choice.blockSignals(False)
        self._sync()

    def pair(self):
        dialog = PairDialog(self.window())
        if dialog.exec() == QDialog.DialogCode.Accepted:
            values = dialog.values()
            self.pair_btn.setEnabled(False)
            self.pair_btn.setText("Csatlakozás…")

            def work():
                error = pair_and_connect(*values)            # percekig is tarthat, közben törlődhet az oldal
                try:
                    self._paired.emit(error)
                except RuntimeError:
                    pass
            threading.Thread(target=work, daemon=True).start()
        dialog.deleteLater()

    def _pair_done(self, error):
        self.pair_btn.setEnabled(True)
        self.pair_btn.setText("Párosítás wifin…")
        self.message = error
        self._sync()
        self._look()

    # --- indítás, leállítás
    def start(self):
        device = self.current()
        if device is None or self.proc is not None:
            return
        st, record = self.ctrl.settings, ""
        st.setValue("phone/screen_audio", self.audio.isChecked())
        st.setValue("phone/screen_dark", self.dark.isChecked())
        st.setValue("phone/screen_size", self.quality.currentData())
        if self.record.isChecked():
            folder = save_dir()
            os.makedirs(folder, exist_ok=True)
            record = unique_path(folder, f"Telefon képernyője {datetime.now():%Y-%m-%d %H.%M.%S}.mp4")
        cmd = screen_command(device["serial"], device["name"], self.quality.currentData(), self.audio.isChecked(),
                             self.dark.isChecked(), record)
        self.message, self.output, self.stopping = "", "", False
        self.proc = proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyRead.connect(lambda: self._read(proc))
        proc.finished.connect(lambda code, _status: self._ended(proc, code, record))
        proc.errorOccurred.connect(lambda e: self._ended(proc, 1, record) if e == QProcess.ProcessError.FailedToStart else None)
        proc.start(cmd[0], cmd[1:])
        self._sync()

    def _read(self, proc):
        self.output = (self.output + bytes(proc.readAll()).decode("utf-8", "replace"))[-4000:]

    def _ended(self, proc, code, record):
        if proc is not self.proc:
            return
        self.proc = None
        proc.deleteLater()
        if code and not self.stopping:
            lines = [ln.split("ERROR:", 1)[1].strip() for ln in self.output.splitlines() if "ERROR:" in ln]
            self.message = tr("A telefon képernyője bezárult") + (f": {lines[-1][:200]}" if lines else
                                                              tr(", mert megszakadt a kapcsolat."))
        if record and os.path.exists(record) and os.path.getsize(record):
            self.ctrl.notify("Elkészült a felvétel", os.path.basename(record))
        self._sync()

    def stop(self, wait=False):
        proc = self.proc
        if proc is None:
            return
        self.stopping = True
        proc.terminate()
        if wait and not proc.waitForFinished(3000):
            proc.kill()
            proc.waitForFinished(1000)

    # --- telepítés
    def install(self):
        if system_family(read_os_release()) != "arch" or not shutil.which("pkexec"):
            QMessageBox.information(self.window(), APP_NAME, tr("Telepítsd terminálból:\n\nsudo pacman -S ")
                                    + " ".join(PACKAGES))
            return
        self.message, self.output = "", ""
        self.installer = proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyRead.connect(lambda: self._read(proc))

        def done(code, _status=None):
            if self.installer is not proc:
                return
            self.installer = None
            proc.deleteLater()
            if code in (126, 127):
                self.message = "A jelszókérést megszakítottad."
            elif code:
                self.message = "A telepítés nem sikerült: " + (self.output.strip().splitlines() or [tr("ismeretlen hiba")])[-1][:200]
            self._sync()
        proc.finished.connect(done)
        proc.errorOccurred.connect(lambda e: done(1) if e == QProcess.ProcessError.FailedToStart else None)
        proc.start("pkexec", ["pacman", "-S", "--noconfirm", "--needed", *PACKAGES])
        self._sync()
