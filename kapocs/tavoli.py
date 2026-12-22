"""Fájlküldés neten (Magic Wormhole): segédek, átviteli kártya, oldal."""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .messenger import *  # noqa: F401,F403
from .localsend import *  # noqa: F401,F403
from .elo_beszelgetes import LiveChat

# ================================================================ Magic Wormhole – segédek
# A wormhole-kód formája: szám-szó-szó (pl. 7-crossover-clockwork), néha több szóval.
WORMHOLE_CODE_RE = re.compile(r"\d+(?:-[a-z]+){2,}")
INSTALL_HINT = {
    "pacman": "sudo pacman -S --needed magic-wormhole",
    "apt-get": "sudo apt-get install magic-wormhole",
    "dnf": "sudo dnf install magic-wormhole",
    "zypper": "sudo zypper install python3-magic-wormhole",
}


def find_wormhole():
    return shutil.which("wormhole") or shutil.which("magic-wormhole")


def wormhole_install_hint() -> str:
    for tool, cmd in INSTALL_HINT.items():
        if shutil.which(tool):
            return cmd
    return "telepítsd a magic-wormhole csomagot"


def extract_code(text: str):
    """A beírt/beillesztett szövegből kiveszi a kódot.
    Elfogadja a szóközös formát és a teljes 'wormhole receive 7-...' parancsot is."""
    text = re.sub(r"\s+", "-", (text or "").strip().lower())
    m = WORMHOLE_CODE_RE.search(text)
    return m.group(0) if m else None


PROGRESS_RE = re.compile(r"(\d{1,3})%\|")
PROGRESS_DETAIL_RE = re.compile(
    r"\|\s*([\d.]+\s*[kKMGTP]?i?B?)\s*/\s*([\d.]+\s*[kKMGTP]?i?B?)\s*"
    r"\[([^<\]]*)<([^,\]]*),?\s*([^\]]*)\]")


def parse_progress(segment: str):
    """A wormhole (tqdm) folyamatsorából: (százalék, részletek szövege) vagy None."""
    m = PROGRESS_RE.search(segment or "")
    if not m:
        return None
    pct = min(100, int(m.group(1)))
    detail = ""
    d = PROGRESS_DETAIL_RE.search(segment)
    if d:
        done, total, _elapsed, remaining, rate = (x.strip() for x in d.groups())
        detail = f"{done} / {total}"
        if rate and "?" not in rate:
            detail += f"  •  {rate}"
        if remaining and "?" not in remaining:
            detail += f"  •  még kb. {remaining}"
    return pct, detail


def friendly_error(output: str) -> str:
    low = (output or "").lower()
    rules = [
        (("wrongpassword", "wrong password", "key confirmation failed"),
         "Hibás kód. Ellenőrizd, hogy pontosan írtad-e be, és hogy a küldő ablaka még nyitva van-e."),
        (("serverconnectionerror", "could not connect", "connection refused",
          "dns lookup failed", "name or service not known", "network is unreachable"),
         "Nem sikerült kapcsolódni a közvetítő szerverhez. Van internetkapcsolat?"),
        (("insufficient free", "not enough free", "no space left"),
         "Nincs elég szabad hely a lemezen."),
        (("rejected", "transfer declined", "refused"),
         "A másik fél elutasította vagy megszakította az átvitelt."),
        (("lonelyerror", "nameplate", "crowded", "already been used", "not found"),
         "A kód már nem érvényes (lejárt vagy már felhasználták). Kérj új kódot a küldőtől."),
        (("connection lost", "connectionlost", "connection was closed", "transit"),
         "Megszakadt a kapcsolat a két gép között."),
    ]
    for keys, msg in rules:
        if any(k in low for k in keys):
            return msg
    return "Az átvitel nem sikerült."



# ================================================================ Fájlküldés neten (Wormhole)
class TransferCard(QFrame):
    """Egy wormhole-küldés vagy -fogadás kártyája: futtatja a 'wormhole' programot."""

    code_ready = pyqtSignal(str)
    code_closed = pyqtSignal()
    files_received = pyqtSignal(list)

    def __init__(self, ctrl, exe: str, mode: str, path: str = None, code: str = None, *, chat=False):
        super().__init__()
        card_frame(self)
        self.ctrl, self.exe, self.mode = ctrl, exe, mode
        self.path, self.code = path, code
        self.chat = chat
        self.buf = ""
        self.lines = deque(maxlen=12)
        self.tmpdir = None
        self.results = []
        self.cancelled = False
        self.transferring = False
        self.ended = False
        self.downloads = save_dir()
        name = os.path.basename(os.path.normpath(path)) if path else ""

        lay = QVBoxLayout(self)
        head = QHBoxLayout()
        esc = lambda t: (str(t or "").replace("&", "&amp;").replace("<", "&lt;")   # noqa: E731
                         .replace(">", "&gt;"))                     # a fájlnévben lehet & vagy <
        self.title = QLabel(f"<b>📤 Küldés:</b> {esc(name)}" if mode == "send"
                            else "<b>📥 Fogadás</b>" if chat else f"<b>📥 Fogadás</b> – kód: {esc(code)}")
        self.title.setTextFormat(Qt.TextFormat.RichText)
        head.addWidget(self.title, 1)
        self.open_btn = QPushButton("Mappa megnyitása")
        self.open_btn.clicked.connect(self.open_folder)
        self.open_btn.hide()
        self.close_btn = QPushButton("Mégse")
        self.close_btn.clicked.connect(self.remove)
        head.addWidget(self.open_btn)
        head.addWidget(self.close_btn)
        lay.addLayout(head)

        self.status = QLabel()
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

        self.code_row = QWidget()
        row = QHBoxLayout(self.code_row)
        row.setContentsMargins(0, 0, 0, 0)
        self.code_edit = QLineEdit()
        self.code_edit.setReadOnly(True)
        cf = QFont("monospace")
        cf.setStyleHint(QFont.StyleHint.Monospace)
        cf.setPointSizeF(max(self.font().pointSizeF(), 10) * 1.5)
        cf.setBold(True)
        self.code_edit.setFont(cf)
        self.code_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        copy_btn = QPushButton("Másolás")
        copy_btn.clicked.connect(self.copy_code)
        row.addWidget(self.code_edit, 1)
        row.addWidget(copy_btn)
        self.code_row.hide()
        lay.addWidget(self.code_row)

        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.hide()
        lay.addWidget(self.hint)

        self.bar = QProgressBar()
        self.bar.setRange(0, 0)          # amíg nincs adat: „dolgozik” animáció
        lay.addWidget(self.bar)

        self.detail = QLabel()
        self.detail.setWordWrap(True)
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.detail.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(self.detail)

        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        self.proc.setProcessEnvironment(env)
        self.proc.readyReadStandardOutput.connect(self._read)
        self.proc.started.connect(self.proc.closeWriteChannel)   # ne várjon billentyűre
        self.proc.finished.connect(self._finished)
        self.proc.errorOccurred.connect(self._error)

    # --- indítás
    def start(self):
        if self.mode == "send":
            self.status.setText("Kód kérése…")
            self.detail.setText(self.path)
            args = ["send", os.path.abspath(self.path)]      # „-” kezdetű név se legyen kapcsoló
        else:
            try:
                # A fogadás egy rejtett ideiglenes mappába megy a mentési mappa alatt,
                # így semmit nem ír felül; a végén innen kerül a helyére.
                os.makedirs(self.downloads, exist_ok=True)
                self.tmpdir = tempfile.mkdtemp(prefix=".kapocs-fogadas-", dir=self.downloads)
            except OSError as e:
                self._fail(f"Nem sikerült mappát létrehozni itt: {short_path(self.downloads)}: {e}")
                return
            self.proc.setWorkingDirectory(self.tmpdir)
            self.status.setText("Kapcsolódás a küldőhöz…")
            args = ["receive", "--accept-file", self.code]
        self.proc.start(self.exe, args)

    # --- kimenet feldolgozása
    def _read(self):
        data = bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        self.buf += data
        parts = re.split(r"[\r\n]", self.buf)
        self.buf = parts.pop()          # az utolsó darab még félbe lehet
        for line in parts:
            self._line(line.strip())
        self._progress(self.buf)

    def _line(self, line: str):
        if not line:
            return
        if not PROGRESS_RE.search(line):
            self.lines.append(line)
        m = re.search(r"Wormhole code is:\s*(\S+)", line)
        if m and self.mode == "send":
            self.show_code(m.group(1))
            return
        m = re.search(r"Receiving (file|directory)\s*\(([^)]*)\)\s*into:\s*(.+)", line)
        if m:
            self.transferring = True
            what = "Mappa" if m.group(1) == "directory" else "Fájl"
            self.status.setText(f"{what} fogadása: {m.group(3).strip()}")
            self.detail.setText(m.group(2).replace("bytes", "bájt"))
            return
        if re.match(r"(Sending|Receiving)\s*\(", line):
            self.transferring = True
            self.status.setText("Átvitel folyamatban…" if self.mode == "receive"
                                else "Küldés folyamatban… A másik fél elfogadta.")
            self.code_row.hide()
            self.code_closed.emit()
            self.hint.hide()
            return
        if "waiting for confirmation" in line.lower():
            self.status.setText("Elküldve, várakozás a visszaigazolásra…")
        self._progress(line)

    def _progress(self, segment: str):
        res = parse_progress(segment)
        if res is None:
            return
        pct, detail = res
        if self.bar.maximum() == 0:
            self.bar.setRange(0, 100)
        self.bar.setValue(pct)
        if detail:
            self.detail.setText(detail)

    def show_code(self, code: str):
        self.code = code
        if self.chat:
            self.status.setText("Várakozás a fájl fogadására…")
            self.code_ready.emit(code)
            return
        self.code_edit.setStyleSheet("background:#7543cf;color:white;font-weight:600;border-radius:5px;padding:4px;")
        self.code_edit.setText(code)
        self.code_row.show()
        self.code_ready.emit(code)
        QApplication.clipboard().setText(code)
        self.status.setText("Add meg ezt a kódot a másik félnek:")
        self.hint.setText(
            "A kód már a vágólapon van: illeszd be a Messengerbe (Ctrl+V), és küldd el.\n"
            "Ő a Kapocsban a Fájlküldés oldal Internet részén írja be a Fogadás mezőbe.\n"
            "Ne zárd be ezt a kártyát, amíg az átvitel tart.")
        self.hint.show()

    def copy_code(self):
        if self.code:
            QApplication.clipboard().setText(self.code)

    # --- befejezés
    def _finished(self, exit_code, exit_status):
        if self.ended:
            return
        self._read()
        if self.buf.strip():
            self._line(self.buf.strip())
            self.buf = ""
        if self.cancelled:
            self._cleanup()
            return
        ok = exit_status == QProcess.ExitStatus.NormalExit and exit_code == 0
        if ok and self.mode == "receive":
            try:
                for entry in sorted(os.listdir(self.tmpdir)):
                    dest = unique_path(self.downloads, visible_name(entry))      # rejtett név ne maradjon
                    shutil.move(os.path.join(self.tmpdir, entry), dest)
                    self.results.append(dest)
            except OSError as e:
                self._fail(f"A fájl megérkezett, de nem sikerült ide tenni: {short_path(self.downloads)}: {e}")
                return
            self._cleanup()
            if not self.results:
                self._fail("Nem érkezett fájl.")
                return
        if ok:
            self._succeed()
        else:
            self._fail(friendly_error("\n".join(self.lines)))

    def _error(self, err):
        if err == QProcess.ProcessError.FailedToStart:
            self._fail("Nem sikerült elindítani a wormhole programot. "
                       f"Telepítsd: {wormhole_install_hint()}")

    def _succeed(self):
        self.ended = True
        self.code_closed.emit()
        self.bar.setRange(0, 100)
        self.bar.setValue(100)
        self.code_row.hide()
        self.hint.hide()
        self.close_btn.setText("Eltávolítás")
        if self.mode == "send":
            name = os.path.basename(os.path.normpath(self.path))
            self.status.setText("✅ Kész! A másik fél megkapta.")
            self.detail.setText(name)
            if not self.chat:
                self.ctrl.notify("Fájl elküldve", name)
                record_transfer("tavoli", "out", name, "kóddal", self.path)
        else:
            names = ", ".join(os.path.basename(p) for p in self.results)
            self.status.setText(f"✅ Megérkezett ide: {short_path(self.downloads)}")
            self.detail.setText(names)
            self.open_btn.show()
            if self.chat:
                self.ctrl.notify("Fájl megérkezett", names)
                scanner = getattr(self.ctrl, "scanner", None)
                if scanner is None:
                    self.files_received.emit(self.results)
                else:
                    from PyQt6 import sip
                    def checked(ok, path):
                        if ok and not sip.isdeleted(self):
                            self.files_received.emit([path])
                    for path in self.results:
                        scanner.submit(path, callback=lambda ok, path=path: checked(ok, path))
                return
            self.ctrl.notify("Fájl megérkezett", names)
            if hasattr(self.ctrl, "scanner"):
                for path in self.results:
                    self.ctrl.scanner.submit(path)
            if self.results:
                extra = f" (+{len(self.results) - 1})" if len(self.results) > 1 else ""
                record_transfer("tavoli", "in", os.path.basename(self.results[0]) + extra,
                                "kóddal", self.results[0])

    def _fail(self, message: str):
        self.ended = True
        self.code_closed.emit()
        self._cleanup()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.code_row.hide()
        self.hint.hide()
        self.status.setText("❌ " + message)
        self.ctrl.notify("A fájlküldés nem sikerült" if self.mode == "send" else "A fájl fogadása nem sikerült",
                         message)
        tech = "\n".join(list(self.lines)[-3:])
        self.detail.setText(f"Részletek:\n{tech}" if tech and not self.chat else "")
        self.close_btn.setText("Eltávolítás")

    def _cleanup(self):
        if self.tmpdir and os.path.isdir(self.tmpdir):
            shutil.rmtree(self.tmpdir, ignore_errors=True)
        self.tmpdir = None

    def open_folder(self):
        """Mint a Letöltéseknél: a Kapocs fájlkezelőjében, az első fogadott elem kijelölve;
        ha az nem megy, a Dolphinban kijelölve; végül csak a mappa."""
        first = self.results[0] if self.results else ""
        if first and os.path.exists(first):
            win = getattr(self.ctrl, "window", None)
            if win is not None and hasattr(win, "show_in_files") and win.show_in_files(first):
                return
            if QProcess.startDetached("dolphin", ["--select", first]):
                return
        open_file(self.downloads)

    # --- megszakítás / eltávolítás
    def running(self) -> bool:
        return self.proc.state() != QProcess.ProcessState.NotRunning and not self.ended

    def abort(self):
        self.cancelled = True
        self.code_closed.emit()
        if self.proc.state() != QProcess.ProcessState.NotRunning:
            self.proc.terminate()
            if not self.proc.waitForFinished(2000):
                self.proc.kill()
                self.proc.waitForFinished(1000)
        self._cleanup()

    def remove(self):
        if self.running() and not confirm(self.window(), "Megszakítod az átvitelt?"):
            return
        self.abort()
        self.deleteLater()


class RemotePage(QFrame):
    def paintEvent(self, e):
        super().paintEvent(e)
        if not crystal()["framed"]:                  # asztali módban az oldal kerete csillog
            paint_crystal(self)

    def __init__(self, ctrl, parent=None):
        super().__init__(parent)
        self.setObjectName("hcard")
        self.ctrl = ctrl
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        from .atvitel_stilus import section, accent, send_style, themed
        self.setStyleSheet(send_style())
        section(self, "Internet",
                    "Fájl vagy mappa bárhová, interneten keresztül is – titkosítva, "
                    "méretkorlát nélkül. A másik fél egy kódot kap, azt írja be a saját Kapocsában.",
                    lay)

        self.warn = QLabel()
        self.warn.setWordWrap(True)
        self.warn.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        themed(self.warn, "color: #b45309;")
        lay.addWidget(self.warn)

        top = QHBoxLayout()
        send_box = QGroupBox("Küldés")
        send_box.setObjectName("outgoing")
        sv = QVBoxLayout(send_box)
        self.drop = DropArea("📂  Húzd ide a fájlt vagy mappát\nvagy kattints a kiválasztáshoz",
                             on_drop=self._dropped, on_click=lambda: ctrl.send_path())
        self.drop.setMinimumHeight(60)
        row = QHBoxLayout()
        b1 = QPushButton("Fájl kiválasztása…")
        b1.clicked.connect(lambda: ctrl.send_path())
        b2 = QPushButton("Mappa kiválasztása…")
        b2.clicked.connect(lambda: ctrl.send_path(folder=True))
        accent(b1, "blue")
        accent(b2, "orange")
        row.addWidget(b1)
        row.addWidget(self.drop, 1)
        row.addWidget(b2)
        sv.addLayout(row)
        self.out_codes = QVBoxLayout()
        sv.addLayout(self.out_codes)
        top.addWidget(send_box, 1)

        recv_box = QGroupBox("Fogadás")
        recv_box.setObjectName("incoming")
        rv = QVBoxLayout(recv_box)
        rv.addWidget(QLabel("A kapott kód:"))
        self.code = QLineEdit()
        self.code.setPlaceholderText("például 7-crossover-clockwork")
        self.code.returnPressed.connect(self.receive)
        entry = QHBoxLayout()
        entry.addWidget(self.code, 1)
        self.paste_btn = QPushButton("Beillesztés")
        self.paste_btn.clicked.connect(self._paste_code)
        entry.addWidget(self.paste_btn)
        rv.addLayout(entry)
        self.recv_btn = QPushButton("📥  Fogadás")
        self.recv_btn.clicked.connect(self.receive)
        accent(self.recv_btn, "aqua")
        rv.addWidget(self.recv_btn)
        self.code_err = QLabel()
        self.code_err.setWordWrap(True)
        themed(self.code_err, "color: #dc2626;")
        self.code_err.hide()
        rv.addWidget(self.code_err)
        tip = QLabel("Tipp: ha kimásolod a kódot a Messengerből, magától beíródik ide.")
        tip.setWordWrap(True)
        tip.setStyleSheet("color: palette(placeholder-text);")
        rv.addWidget(tip)
        rv.addStretch(1)
        top.addWidget(recv_box, 1)
        lay.addLayout(top)

        self.cards = CardList()
        lay.addWidget(self.cards, 1)
        self.chat = LiveChat(ctrl, TransferCard, find_wormhole)
        lay.addWidget(self.chat, 2)
        self.send_box, self.recv_box = send_box, recv_box
        self.refresh_state()

    def refresh_state(self):
        ok = bool(find_wormhole())
        self.warn.setVisible(not ok)
        self.warn.setText("⚠ A fájlküldéshez neten telepíteni kell a magic-wormhole csomagot. "
                          f"Terminálban:  {wormhole_install_hint()}")
        self.send_box.setEnabled(ok)
        self.recv_box.setEnabled(ok)

    def _dropped(self, paths):
        if len(paths) > 1:
            QMessageBox.information(self.window(), APP_NAME,
                                    "Távolra egyszerre egy fájlt vagy egy mappát lehet küldeni.\n"
                                    "Több fájlhoz tedd őket egy mappába, és azt húzd ide.")
            return
        self.ctrl.send_path(paths[0])

    def add_sender(self, card):
        self.cards.add(card)
        code_panel = QWidget()
        line = QHBoxLayout(code_panel)
        line.setContentsMargins(0, 0, 0, 0)
        line.addStretch()
        name = os.path.basename(card.path)
        label = QLabel("Küldési kód:")
        label.setToolTip(plain_html(name))
        line.addWidget(label)
        code = QLineEdit()
        code.setReadOnly(True)
        code.setToolTip(plain_html(name))
        code.setMaximumWidth(240)
        code.setStyleSheet("background:#7543cf;color:white;font-weight:600;")
        line.addWidget(code)
        copy = QPushButton("Másolás")
        copy.clicked.connect(card.copy_code)
        line.addWidget(copy)
        line.addStretch()
        self.out_codes.addWidget(code_panel)
        code_panel.hide()
        card.code_ready.connect(code.setText)
        card.code_ready.connect(code_panel.show)
        card.code_closed.connect(code_panel.hide)
        card.destroyed.connect(code_panel.deleteLater)

    def _paste_code(self):
        text = QApplication.clipboard().text().strip()
        self.code.setText(extract_code(text) or text)
        self.code_err.hide()
        self.code.setFocus()

    def receive(self):
        code = extract_code(self.code.text())
        if not code:
            self.code_err.setText("Ez nem tűnik érvényes kódnak. Egy számmal kezdődik, utána "
                                  "kötőjellel elválasztott angol szavak jönnek.")
            self.code_err.show()
            return
        self.code_err.hide()
        self.code.clear()
        self._used_code = code                  # a vágólapról ne kerüljön vissza a már felhasznált kód
        self.ctrl.start_receive(code)

    def prefill(self):
        if not self.code.text().strip():
            code = extract_code(QApplication.clipboard().text())
            if code and code != getattr(self, "_used_code", None):
                self.code.setText(code)

    def focus_receive(self):
        self.prefill()
        self.code.setFocus()
        self.code.selectAll()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_state()
        self.prefill()


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
