#!/usr/bin/env python3
"""
Kapocs – a Facebook Messenger saját ablakban, Linuxra.
Created by Pezo & Claude

Csak hivatalos Arch/CachyOS csomagokat használ:
    sudo pacman -S --needed python-pyqt6 python-pyqt6-webengine magic-wormhole

Tudja:
  - tartós bejelentkezés (saját, elkülönített böngészőprofil)
  - asztali értesítések; rákattintva a megfelelő csevegés nyílik meg
  - ikon az óra mellett (tálca) az összes olvasatlan üzenet számával;
    bezáráskor ide kerül, kilépés a tálcaikon menüjéből vagy Ctrl+Q
  - külső linkek a rendes böngésződben nyílnak meg
  - letöltések a Letöltések mappába
  - mikrofon/kamera hívásokhoz – csak a saját szolgáltatás oldalai kaphatják meg
  - Beállítások ablak (tálcaikon menü vagy Ctrl+,): automatikus indítás,
    bezárás viselkedése, értesítések, számláló, alapértelmezett nagyítás
  - fájlátvitel két gép között (Magic Wormhole): fájl vagy mappa, méretkorlát
    nélkül, titkosítva, interneten és helyi hálózaton is. A küldő kap egy
    kódot (pl. 7-crossover-clockwork), a fogadó ezt írja be a saját Kapocsában.
    Elérhető az ablak bal szélén lévő gombról (ide fájlt is lehet húzni),
    a tálcaikon menüjéből, illetve Ctrl+Shift+K (küldés) / Ctrl+Shift+F (fogadás)
  - billentyűk: Ctrl+R / F5 újratöltés, Ctrl +/-/0 nagyítás, F1 névjegy
Indítás a háttérben (pl. automatikus indításhoz):  kapocs --hidden
"""
import os
import re
import shutil
import sys
import tempfile
from collections import deque
from urllib.parse import urlparse, parse_qs

from PyQt6 import sip
from PyQt6.QtCore import (Qt, QUrl, QSize, QSettings, QStandardPaths, QProcess,
                          QProcessEnvironment)
from PyQt6.QtGui import (QIcon, QPixmap, QPainter, QColor, QFont, QPolygon,
                         QDesktopServices, QKeySequence, QShortcut, QAction)
from PyQt6.QtCore import QPoint
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (QApplication, QMainWindow, QSystemTrayIcon, QMenu,
                             QWidget, QHBoxLayout, QVBoxLayout, QStackedWidget,
                             QToolButton, QButtonGroup, QFrame,
                             QMessageBox, QDialog, QDialogButtonBox, QCheckBox,
                             QGroupBox, QSpinBox, QLabel, QProgressBar,
                             QLineEdit, QPushButton, QFileDialog, QInputDialog)
from PyQt6.QtWebEngineCore import (QWebEngineProfile, QWebEnginePage,
                                   QWebEngineSettings, QWebEngineDownloadRequest)
from PyQt6.QtWebEngineWidgets import QWebEngineView

try:  # Qt 6.8+
    from PyQt6.QtWebEngineCore import QWebEnginePermission
except ImportError:
    QWebEnginePermission = None

APP_ID = "kapocs"
APP_NAME = "Kapocs"
APP_VERSION = "1.1"
APP_AUTHORS = "Pezo & Claude"
AUTOSTART_FILE = os.path.expanduser(f"~/.config/autostart/{APP_ID}.desktop")

# Szolgáltatások: a "domains" listán kívüli linkek a rendes böngészőben nyílnak meg,
# és csak ezek az oldalak kaphatnak értesítési / mikrofon / kamera engedélyt.
SERVICES = [
    dict(key="messenger", name="Messenger",
         url="https://www.facebook.com/messages/",
         domains=("facebook.com", "messenger.com"),
         color="#0a7cff"),
    # További szolgáltatás ide vehető fel ugyanígy; kettő vagy több esetén
    # automatikusan megjelenik a bal oldali váltósáv.
]

PERMISSION_NAMES = ("Notifications", "MediaAudioCapture", "MediaVideoCapture",
                    "MediaAudioVideoCapture", "DesktopVideoCapture",
                    "DesktopAudioVideoCapture")


# ---------------------------------------------------------------- segédfüggvények
def redirect_target(url: QUrl):
    """Átirányító linkekből (Facebook l.php, Google /url) kiveszi a valódi címet."""
    host = url.host().lower()
    query = parse_qs(urlparse(url.toString()).query)
    if host in ("l.facebook.com", "lm.facebook.com", "l.messenger.com"):
        key = "u"
    elif host in ("www.google.com", "google.com") and url.path() == "/url":
        key = "q" if "q" in query else "url"
    else:
        return None
    target = query.get(key)
    return QUrl(target[0]) if target else None


def open_external(url: QUrl):
    real = redirect_target(url) or url
    if real.scheme() in ("http", "https", "mailto"):
        QDesktopServices.openUrl(real)


def parse_unread(title: str) -> int:
    m = (re.search(r"\((\d+)\)", title or "")
         or re.search(r"(\d+)\s*(?:unread|olvasatlan)", title or "", re.I))
    return int(m.group(1)) if m else 0


def draw_service_icon(color: str) -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(2, 2, 60, 60)
    p.setBrush(QColor("white"))
    p.drawRoundedRect(15, 18, 34, 22, 8, 8)
    p.drawPolygon(QPolygon([QPoint(22, 38), QPoint(32, 38), QPoint(20, 48)]))
    p.end()
    return QIcon(pm)


def badge_icon(base: QIcon, count: int) -> QIcon:
    if not count:
        return base
    pm = base.pixmap(64, 64)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#e41e3f"))
    p.drawEllipse(30, 0, 34, 34)
    p.setPen(QColor("white"))
    f = QFont()
    f.setBold(True)
    f.setPixelSize(20 if count < 10 else 15)
    p.setFont(f)
    p.drawText(30, 0, 34, 34, Qt.AlignmentFlag.AlignCenter,
               str(count) if count < 100 else "99+")
    p.end()
    return QIcon(pm)


def load_app_icon() -> QIcon:
    """A Kapocs saját ikonja: a program mellől vagy a telepített ikonok közül."""
    here = os.path.dirname(os.path.realpath(sys.argv[0]))
    for path in (os.path.join(here, f"{APP_ID}.png"),
                 os.path.expanduser(f"~/.local/share/icons/hicolor/256x256/apps/{APP_ID}.png")):
        if os.path.exists(path):
            icon = QIcon(path)
            if not icon.isNull():
                return icon
    for name in (APP_ID, "internet-chat"):
        icon = QIcon.fromTheme(name)
        if not icon.isNull():
            return icon
    return draw_service_icon("#0F766E")


# ---------------------------------------------------------------- fájlátvitel – segédek
# A wormhole-kód formája: szám-szó-szó (pl. 7-crossover-clockwork), néha több szóval.
WORMHOLE_CODE_RE = re.compile(r"\d+(?:-[a-z]+){2,}")
WORMHOLE_INSTALL_HINT = {
    "pacman": "sudo pacman -S --needed magic-wormhole",
    "apt-get": "sudo apt-get install magic-wormhole",
    "dnf": "sudo dnf install magic-wormhole",
    "zypper": "sudo zypper install python3-magic-wormhole",
}


def find_wormhole():
    return shutil.which("wormhole") or shutil.which("magic-wormhole")


def wormhole_install_hint() -> str:
    for tool, cmd in WORMHOLE_INSTALL_HINT.items():
        if shutil.which(tool):
            return cmd
    return "telepítsd a magic-wormhole csomagot"


def extract_code(text: str):
    """A beírt/beillesztett szövegből kiveszi a kódot.
    Elfogadja a szóközös formát és a teljes 'wormhole receive 7-...' parancsot is."""
    text = re.sub(r"\s+", "-", (text or "").strip().lower())
    m = WORMHOLE_CODE_RE.search(text)
    return m.group(0) if m else None


def unique_path(folder: str, name: str) -> str:
    """Ha már létezik ilyen nevű fájl/mappa, 'név (1).kit', 'név (2).kit'… lesz belőle."""
    cand = os.path.join(folder, name)
    if not os.path.lexists(cand):
        return cand
    base, ext = os.path.splitext(name)
    if os.path.isdir(cand) or base == "":
        base, ext = name, ""
    i = 1
    while True:
        cand = os.path.join(folder, f"{base} ({i}){ext}")
        if not os.path.lexists(cand):
            return cand
        i += 1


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


def draw_transfer_icon() -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#0F766E"))
    p.drawEllipse(2, 2, 60, 60)
    p.setBrush(QColor("white"))
    # felfelé nyíl (küldés)
    p.drawPolygon(QPolygon([QPoint(22, 12), QPoint(34, 26), QPoint(10, 26)]))
    p.drawRect(18, 26, 8, 22)
    # lefelé nyíl (fogadás)
    p.drawPolygon(QPolygon([QPoint(42, 52), QPoint(30, 38), QPoint(54, 38)]))
    p.drawRect(38, 16, 8, 22)
    p.end()
    return QIcon(pm)


# ---------------------------------------------------------------- fájlátvitel – ablak
class TransferDialog(QDialog):
    """Egy küldés vagy fogadás: a 'wormhole' programot futtatja, és mutatja az állapotát."""

    def __init__(self, ctrl, exe: str, mode: str, path: str = None, code: str = None):
        super().__init__(None)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.ctrl, self.exe, self.mode = ctrl, exe, mode
        self.path, self.code = path, code
        self.buf = ""
        self.lines = deque(maxlen=12)
        self.tmpdir = None
        self.results = []
        self.cancelled = False
        self.ended = False
        self.downloads = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DownloadLocation) or os.path.expanduser("~")
        name = os.path.basename(os.path.normpath(path)) if path else ""

        self.setWindowTitle(f"Küldés: {name} – {APP_NAME}" if mode == "send"
                            else f"Fájl fogadása – {APP_NAME}")
        self.setWindowIcon(ctrl.app_icon)
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)

        self.status = QLabel()
        self.status.setWordWrap(True)
        f = self.status.font()
        if f.pointSizeF() > 0:
            f.setPointSizeF(f.pointSizeF() * 1.1)
        f.setBold(True)
        self.status.setFont(f)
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
        lay.addWidget(self.detail)

        btns = QHBoxLayout()
        btns.addStretch(1)
        self.open_btn = QPushButton("Mappa megnyitása")
        self.open_btn.clicked.connect(self.open_folder)
        self.open_btn.hide()
        self.close_btn = QPushButton("Mégse")
        self.close_btn.clicked.connect(self.close)
        btns.addWidget(self.open_btn)
        btns.addWidget(self.close_btn)
        lay.addLayout(btns)

        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        self.proc.setProcessEnvironment(env)
        self.proc.readyReadStandardOutput.connect(self._read)
        self.proc.started.connect(self.proc.closeWriteChannel)   # ne várjon billentyűre
        self.proc.finished.connect(self._finished)
        self.proc.errorOccurred.connect(self._error)

        ctrl.transfers.add(self)
        self.destroyed.connect(lambda _=None, d=self: ctrl.transfers.discard(d))

    # --- indítás
    def start(self):
        if self.mode == "send":
            self.status.setText("Kód kérése…")
            self.detail.setText(self.path)
            args = ["send", self.path]
        else:
            try:
                # A fogadás egy rejtett ideiglenes mappába megy a Letöltések alatt,
                # így semmit nem ír felül; a végén innen kerül a helyére.
                os.makedirs(self.downloads, exist_ok=True)
                self.tmpdir = tempfile.mkdtemp(prefix=".kapocs-fogadas-", dir=self.downloads)
            except OSError as e:
                self._fail(f"Nem sikerült mappát létrehozni a Letöltések alatt: {e}")
                self.show()
                return
            self.proc.setWorkingDirectory(self.tmpdir)
            self.status.setText("Kapcsolódás a küldőhöz…")
            self.detail.setText(f"Kód: {self.code}")
            args = ["receive", "--accept-file", self.code]
        self.show()
        self.raise_()
        self.activateWindow()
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
            what = "Mappa" if m.group(1) == "directory" else "Fájl"
            self.status.setText(f"{what} fogadása: {m.group(3).strip()}")
            self.detail.setText(m.group(2).replace("bytes", "bájt"))
            return
        if re.match(r"(Sending|Receiving)\s*\(", line):
            self.status.setText("Átvitel folyamatban…" if self.mode == "receive"
                                else "Küldés folyamatban… A tesód elfogadta.")
            self.code_row.hide()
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
        self.code_edit.setText(code)
        self.code_row.show()
        QApplication.clipboard().setText(code)
        self.status.setText("Add meg ezt a kódot a tesódnak:")
        self.hint.setText(
            "A kód már a vágólapon van: illeszd be a Messengerbe (Ctrl+V), és küldd el neki.\n"
            "Ő a Kapocsban a „Fájl fogadása” gombbal írja be (vagy másolja ki és nyomja meg).\n"
            "Ezt az ablakot hagyd nyitva, amíg az átvitel tart.")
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
                    dest = unique_path(self.downloads, entry)
                    shutil.move(os.path.join(self.tmpdir, entry), dest)
                    self.results.append(dest)
            except OSError as e:
                self._fail(f"A fájl megérkezett, de nem sikerült a Letöltések mappába tenni: {e}")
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
        self.bar.setRange(0, 100)
        self.bar.setValue(100)
        self.code_row.hide()
        self.hint.hide()
        self.close_btn.setText("Bezárás")
        if self.mode == "send":
            name = os.path.basename(os.path.normpath(self.path))
            self.status.setText("✅ Kész! A tesód megkapta.")
            self.detail.setText(name)
            self.ctrl._notify("Fájl elküldve", name, self.ctrl.app_icon, 5000)
        else:
            names = ", ".join(os.path.basename(p) for p in self.results)
            self.status.setText("✅ Megérkezett a Letöltések mappába.")
            self.detail.setText(names)
            self.open_btn.show()
            self.ctrl._notify("Fájl megérkezett", names, self.ctrl.app_icon, 6000)

    def _fail(self, message: str):
        self.ended = True
        self._cleanup()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.code_row.hide()
        self.hint.hide()
        self.status.setText("❌ " + message)
        tech = "\n".join(list(self.lines)[-3:])
        self.detail.setText(f"Részletek:\n{tech}" if tech else "")
        self.close_btn.setText("Bezárás")

    def _cleanup(self):
        if self.tmpdir and os.path.isdir(self.tmpdir):
            shutil.rmtree(self.tmpdir, ignore_errors=True)
        self.tmpdir = None

    def open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.downloads))

    # --- bezárás / megszakítás
    def running(self) -> bool:
        return self.proc.state() != QProcess.ProcessState.NotRunning

    def abort(self):
        self.cancelled = True
        if self.running():
            self.proc.terminate()
            if not self.proc.waitForFinished(2000):
                self.proc.kill()
                self.proc.waitForFinished(1000)
        self._cleanup()

    def reject(self):        # Esc
        self.close()

    def closeEvent(self, event):
        if self.running() and not self.ended:
            ans = QMessageBox.question(
                self, APP_NAME, "Megszakítod az átvitelt?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if ans != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self.abort()
        event.accept()


class TransferButton(QToolButton):
    """Az ablak bal szélén lévő gomb: kattintásra menü, ráhúzott fájlt/mappát elküld."""

    def __init__(self, ctrl, parent=None):
        super().__init__(parent)
        self.ctrl = ctrl
        self.setAcceptDrops(True)
        self.setAutoRaise(True)
        self.setIcon(ctrl.transfer_icon)
        self.setIconSize(QSize(32, 32))
        self.setFixedSize(44, 44)
        self.setToolTip("Fájlátvitel\nKattints a küldéshez/fogadáshoz,\n"
                        "vagy húzz ide egy fájlt vagy mappát a küldéshez.")
        self.setMenu(ctrl.make_transfer_menu(self))
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.setStyleSheet("QToolButton::menu-indicator { image: none; }")

    @staticmethod
    def _local_paths(event):
        md = event.mimeData()
        if not md.hasUrls():
            return []
        return [u.toLocalFile() for u in md.urls() if u.isLocalFile()]

    def dragEnterEvent(self, event):
        if self._local_paths(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        paths = self._local_paths(event)
        if not paths:
            return
        event.acceptProposedAction()
        if len(paths) > 1:
            QMessageBox.information(
                self.window(), APP_NAME,
                "Egyszerre egy fájlt vagy egy mappát lehet küldeni.\n"
                "Több fájlhoz tedd őket egy mappába, és azt húzd ide.")
            return
        self.ctrl.send_path(paths[0])


# ---------------------------------------------------------------- szolgáltatás
class Service:
    def __init__(self, key, name, url, domains, color):
        self.key, self.name, self.url, self.domains = key, name, url, domains
        self.icon = draw_service_icon(color)
        self.count = 0
        self.profile = None
        self.view = None
        self.button = None

    def allowed(self, url: QUrl) -> bool:
        h = url.host().lower()
        return any(h == d or h.endswith("." + d) for d in self.domains)

    def is_external(self, url: QUrl) -> bool:
        return redirect_target(url) is not None or not self.allowed(url)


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
        if (nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked
                and self.svc.is_external(url)):
            open_external(url)
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)

    def createWindow(self, _type):
        return self.ctrl.new_popup_page(self.svc)

    def _on_permission(self, perm):
        T = QWebEnginePermission.PermissionType
        ok = {getattr(T, n) for n in PERMISSION_NAMES if hasattr(T, n)}
        if self.svc.allowed(perm.origin()) and perm.permissionType() in ok:
            perm.grant()
        else:
            perm.deny()

    def _on_feature(self, origin, feature):
        F = QWebEnginePage.Feature
        P = QWebEnginePage.PermissionPolicy
        ok = {getattr(F, n) for n in PERMISSION_NAMES if hasattr(F, n)}
        policy = (P.PermissionGrantedByUser
                  if self.svc.allowed(origin) and feature in ok
                  else P.PermissionDeniedByUser)
        self.setFeaturePermission(origin, feature, policy)


# ---------------------------------------------------------------- főablak
class MainWindow(QMainWindow):
    def __init__(self, ctrl):
        super().__init__()
        self.ctrl = ctrl
        self.settings = QSettings(APP_ID, APP_ID)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(ctrl.app_icon)

        central = QWidget(self)
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        side = QWidget(central)
        side.setFixedWidth(58)
        col = QVBoxLayout(side)
        col.setContentsMargins(7, 10, 7, 10)
        col.setSpacing(8)

        self.stack = QStackedWidget(central)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)

        for i, svc in enumerate(ctrl.services):
            btn = QToolButton(side)
            btn.setCheckable(True)
            btn.setAutoRaise(True)
            btn.setIcon(svc.icon)
            btn.setIconSize(QSize(32, 32))
            btn.setFixedSize(44, 44)
            btn.setToolTip(f"{svc.name}  (Ctrl+{i + 1})")
            self.group.addButton(btn, i)
            col.addWidget(btn)
            btn.setVisible(len(ctrl.services) > 1)   # egy szolgáltatásnál nem kell váltó
            svc.button = btn

            view = QWebEngineView(self.stack)
            page = Page(svc, ctrl, view)
            view.setPage(page)
            page.titleChanged.connect(lambda t, s=svc: ctrl.on_title(s, t))
            view.setZoomFactor(float(self.settings.value(f"zoom/{svc.key}", ctrl.default_zoom())))
            view.load(QUrl(svc.url))
            svc.view = view
            self.stack.addWidget(view)
        col.addStretch(1)
        self.transfer_btn = TransferButton(ctrl, side)   # fájlátvitel gomb alul
        col.addWidget(self.transfer_btn)

        line = QFrame(central)
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)

        self.side, self.side_line = side, line
        self.update_sidebar()
        row.addWidget(side)
        row.addWidget(line)
        row.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.group.idClicked.connect(self.select)
        self.select(int(self.settings.value("last", 0)))

        geo = self.settings.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        else:
            self.resize(1150, 780)

        def sc(keys, fn):
            for k in keys:
                QShortcut(QKeySequence(k), self, activated=fn)
        sc(["Ctrl+R", "F5"], lambda: self.current().view.reload())
        sc(["Ctrl+Q"], ctrl.quit)
        sc(["F1"], ctrl.show_about)
        sc(["Ctrl+,"], ctrl.show_settings)
        sc(["Ctrl++", "Ctrl+="], lambda: self.zoom(0.1))
        sc(["Ctrl+-"], lambda: self.zoom(-0.1))
        sc(["Ctrl+0"], lambda: self.zoom(None))
        sc(["Ctrl+Shift+K"], lambda: ctrl.send_path())
        sc(["Ctrl+Shift+F"], ctrl.receive_file)
        for i in range(len(ctrl.services)):
            sc([f"Ctrl+{i + 1}"], lambda i=i: self.select(i))

    def update_sidebar(self):
        """A bal sáv akkor látszik, ha több szolgáltatás van, vagy kell a fájlátvitel gomb."""
        want_btn = self.ctrl.opt("transfer_button", True)
        self.transfer_btn.setVisible(want_btn)
        show = len(self.ctrl.services) > 1 or want_btn
        self.side.setVisible(show)
        self.side_line.setVisible(show)

    def current(self) -> Service:
        return self.ctrl.services[self.stack.currentIndex()]

    def select(self, index: int):
        if not 0 <= index < len(self.ctrl.services):
            index = 0
        self.stack.setCurrentIndex(index)
        self.ctrl.services[index].button.setChecked(True)
        self.ctrl.services[index].view.setFocus()
        self.settings.setValue("last", index)

    def zoom(self, delta):
        svc = self.current()
        z = (self.ctrl.default_zoom() if delta is None
             else min(3.0, max(0.3, svc.view.zoomFactor() + delta)))
        svc.view.setZoomFactor(z)
        self.settings.setValue(f"zoom/{svc.key}", z)

    def closeEvent(self, event):
        self.settings.setValue("geometry", self.saveGeometry())
        if (self.ctrl.tray is not None and not self.ctrl.quitting
                and self.ctrl.opt("close_to_tray", True)):
            event.ignore()
            self.hide()
        else:
            self.ctrl.quit()
            if self.ctrl.quitting:
                event.accept()
            else:                       # a kilépést visszavonta (futó átvitel miatt)
                event.ignore()


# ---------------------------------------------------------------- beállítások
class SettingsDialog(QDialog):
    def __init__(self, ctrl, parent=None):
        super().__init__(parent)
        self.ctrl = ctrl
        self.setWindowTitle(f"Beállítások – {APP_NAME}")
        self.setWindowIcon(ctrl.app_icon)
        lay = QVBoxLayout(self)
        has_tray = ctrl.tray is not None
        no_tray_tip = "A rendszeren nem érhető el tálca (óra melletti ikonok)."

        box = QGroupBox("Indítás")
        v = QVBoxLayout(box)
        self.autostart = QCheckBox("Induljon el bejelentkezéskor")
        self.hidden = QCheckBox("Ilyenkor ablak nélkül, csak a tálcán induljon")
        self.autostart.setChecked(os.path.exists(AUTOSTART_FILE))
        self.hidden.setChecked(ctrl.opt("start_hidden", True))
        self.autostart.toggled.connect(lambda on: self.hidden.setEnabled(on and has_tray))
        self.hidden.setEnabled(self.autostart.isChecked() and has_tray)
        v.addWidget(self.autostart)
        v.addWidget(self.hidden)
        lay.addWidget(box)

        box = QGroupBox("Ablak")
        v = QVBoxLayout(box)
        self.close_to_tray = QCheckBox("A bezárás gomb a tálcára tegye (ne lépjen ki)")
        self.close_to_tray.setChecked(ctrl.opt("close_to_tray", True))
        self.close_to_tray.setEnabled(has_tray)
        if not has_tray:
            self.close_to_tray.setToolTip(no_tray_tip)
        v.addWidget(self.close_to_tray)
        row = QHBoxLayout()
        row.addWidget(QLabel("Alapértelmezett nagyítás:"))
        self.zoom = QSpinBox()
        self.zoom.setRange(30, 300)
        self.zoom.setSingleStep(10)
        self.zoom.setSuffix(" %")
        self.zoom.setValue(round(ctrl.default_zoom() * 100))
        row.addWidget(self.zoom)
        row.addStretch(1)
        v.addLayout(row)
        lay.addWidget(box)

        box = QGroupBox("Értesítések")
        v = QVBoxLayout(box)
        self.notify = QCheckBox("Asztali értesítés új üzenetnél")
        self.preview = QCheckBox("Látszódjon a feladó és az üzenet szövege")
        self.badge = QCheckBox("Olvasatlan üzenetek száma a tálcaikonon")
        self.notify.setChecked(ctrl.opt("notifications", True))
        self.preview.setChecked(ctrl.opt("notif_preview", True))
        self.badge.setChecked(ctrl.opt("badge", True))
        self.notify.toggled.connect(self.preview.setEnabled)
        self.preview.setEnabled(self.notify.isChecked())
        self.badge.setEnabled(has_tray)
        for w in (self.notify, self.preview, self.badge):
            v.addWidget(w)
        lay.addWidget(box)

        box = QGroupBox("Fájlátvitel")
        v = QVBoxLayout(box)
        self.transfer_button = QCheckBox("Fájlátvitel gomb az ablak bal szélén")
        self.transfer_button.setChecked(ctrl.opt("transfer_button", True))
        v.addWidget(self.transfer_button)
        if find_wormhole():
            info = QLabel("Küldés: Ctrl+Shift+K  •  Fogadás: Ctrl+Shift+F\n"
                          "A kapott fájlok a Letöltések mappába kerülnek.")
        else:
            info = QLabel("⚠ A fájlátvitelhez hiányzik a magic-wormhole csomag:\n"
                          + wormhole_install_hint())
            info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        info.setWordWrap(True)
        v.addWidget(info)
        lay.addWidget(box)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Mentés")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Mégse")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def save(self):
        st = self.ctrl.settings
        st.setValue("opt/start_hidden", self.hidden.isChecked())
        st.setValue("opt/close_to_tray", self.close_to_tray.isChecked())
        st.setValue("opt/notifications", self.notify.isChecked())
        st.setValue("opt/notif_preview", self.preview.isChecked())
        st.setValue("opt/badge", self.badge.isChecked())
        st.setValue("opt/transfer_button", self.transfer_button.isChecked())
        self.ctrl.window.update_sidebar()
        old_zoom = self.ctrl.default_zoom()
        new_zoom = self.zoom.value() / 100
        st.setValue("opt/default_zoom", new_zoom)
        if abs(new_zoom - old_zoom) > 0.001:
            for svc in self.ctrl.services:
                svc.view.setZoomFactor(new_zoom)
                st.setValue(f"zoom/{svc.key}", new_zoom)
        self.ctrl.set_autostart(self.autostart.isChecked(), self.hidden.isChecked())


# ---------------------------------------------------------------- vezérlő
class Controller:
    def __init__(self, app: QApplication):
        self.app = app
        self.quitting = False
        self.pages, self.pending, self.popups = set(), set(), set()
        self.transfers = set()
        self.last_notification = None
        self.settings = QSettings(APP_ID, APP_ID)
        self.services = [Service(**d) for d in SERVICES]

        for svc in self.services:
            # Külön, tartós profil szolgáltatásonként:
            # ~/.local/share/kapocs/QtWebEngine/<név>
            prof = QWebEngineProfile(svc.key)
            prof.setPersistentCookiesPolicy(
                QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
            # Normál Chrome-ként mutatkozik be (a "QtWebEngine" jelölést egyes oldalak tiltják)
            prof.setHttpUserAgent(re.sub(r"\s*QtWebEngine/\S+", "", prof.httpUserAgent()))
            s = prof.settings()
            W = QWebEngineSettings.WebAttribute
            s.setAttribute(W.PlaybackRequiresUserGesture, False)
            s.setAttribute(W.ScreenCaptureEnabled, True)
            s.setAttribute(W.JavascriptCanPaste, True)
            s.setAttribute(W.JavascriptCanAccessClipboard, True)
            prof.downloadRequested.connect(self.on_download)
            prof.setNotificationPresenter(lambda n, s=svc: self.on_notification(s, n))
            svc.profile = prof

        self.app_icon = load_app_icon()
        self.transfer_icon = QIcon.fromTheme("document-send")
        if self.transfer_icon.isNull():
            self.transfer_icon = draw_transfer_icon()

        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(self.app_icon)
            self.tray.setToolTip(APP_NAME)
            menu = QMenu()
            act = QAction("Megnyitás", menu)
            act.triggered.connect(self.show_window)
            menu.addAction(act)
            if len(self.services) > 1:
                menu.addSeparator()
                for i, svc in enumerate(self.services):
                    a = QAction(svc.icon, svc.name, menu)
                    a.triggered.connect(lambda _=False, i=i: self.show_window(i))
                    menu.addAction(a)
            menu.addSeparator()
            self.add_transfer_actions(menu)
            menu.addSeparator()
            a = QAction("Beállítások…", menu)
            a.triggered.connect(self.show_settings)
            menu.addAction(a)
            a = QAction("Névjegy", menu)
            a.triggered.connect(self.show_about)
            menu.addAction(a)
            a = QAction("Kilépés", menu)
            a.triggered.connect(self.quit)
            menu.addAction(a)
            self.tray_menu = menu
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(self.on_tray_activated)
            self.tray.messageClicked.connect(self.on_message_clicked)
            self.tray.show()

        self.window = MainWindow(self)

    # --- olvasatlan számlálók
    def on_title(self, svc: Service, title: str):
        svc.count = parse_unread(title)
        self.refresh_counts()

    def refresh_counts(self):
        show = self.opt("badge", True)
        for svc in self.services:
            svc.button.setIcon(badge_icon(svc.icon, svc.count if show else 0))
            svc.button.setToolTip(
                f"{svc.name} – {svc.count} olvasatlan" if svc.count else svc.name)
        total = sum(s.count for s in self.services)
        icon = badge_icon(self.app_icon, total if show else 0)
        self.window.setWindowTitle(f"{APP_NAME} ({total})" if total else APP_NAME)
        self.window.setWindowIcon(icon)
        if self.tray is not None:
            self.tray.setIcon(icon)
            parts = [f"{s.name}: {s.count}" for s in self.services if s.count]
            self.tray.setToolTip(APP_NAME + (" – " + ", ".join(parts) if parts else ""))

    # --- értesítések
    def on_notification(self, svc: Service, notification):
        if not self.opt("notifications", True):
            return
        self.last_notification = (svc, notification)
        if self.opt("notif_preview", True):
            title = f"{svc.name} – {notification.title()}"
            body = notification.message()
        else:
            title, body = svc.name, "Új üzeneted érkezett"
        self._notify(title, body, svc.icon, 6000)
        notification.show()

    def _notify(self, title, body, icon, ms):
        if self.tray is not None and self.tray.supportsMessages():
            self.tray.showMessage(title, body, icon, ms)
        else:
            QProcess.startDetached("notify-send", ["-a", APP_NAME, title, body])

    def on_message_clicked(self):
        if self.last_notification is None:
            self.show_window()
            return
        svc, n = self.last_notification
        self.show_window(self.services.index(svc))
        try:
            n.click()
        except RuntimeError:
            pass

    # --- letöltések
    def on_download(self, dl: QWebEngineDownloadRequest):
        dl.setDownloadDirectory(QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DownloadLocation))
        dl.accept()

        def done():
            if dl.state() == QWebEngineDownloadRequest.DownloadState.DownloadCompleted:
                self._notify("Letöltés kész", dl.downloadFileName(), self.app_icon, 4000)
        dl.isFinishedChanged.connect(done)

    # --- fájlátvitel (Magic Wormhole)
    def add_transfer_actions(self, menu: QMenu):
        for text, fn in (("Fájl küldése…\tCtrl+Shift+K", lambda: self.send_path()),
                         ("Mappa küldése…", lambda: self.send_path(folder=True)),
                         ("Fájl fogadása…\tCtrl+Shift+F", self.receive_file)):
            a = QAction(text, menu)
            a.triggered.connect(lambda _=False, fn=fn: fn())
            menu.addAction(a)

    def make_transfer_menu(self, parent) -> QMenu:
        menu = QMenu(parent)
        self.add_transfer_actions(menu)
        return menu

    def _dialog_parent(self):
        return self.window if self.window.isVisible() else None

    def _wormhole(self):
        exe = find_wormhole()
        if not exe:
            QMessageBox.warning(
                self._dialog_parent(), APP_NAME,
                "A fájlátvitelhez telepíteni kell a magic-wormhole csomagot.\n\n"
                f"Terminálban:\n{wormhole_install_hint()}\n\n"
                "(vagy futtasd újra a Kapocs telepítőjét: bash install.sh)")
        return exe

    def send_path(self, path: str = None, folder: bool = False):
        exe = self._wormhole()
        if not exe:
            return
        if not path:
            home = os.path.expanduser("~")
            if folder:
                path = QFileDialog.getExistingDirectory(
                    self._dialog_parent(), "Melyik mappát küldöd?", home)
            else:
                path, _ = QFileDialog.getOpenFileName(
                    self._dialog_parent(), "Melyik fájlt küldöd?", home)
        if not path:
            return
        if not os.path.exists(path):
            QMessageBox.warning(self._dialog_parent(), APP_NAME, f"Nem található:\n{path}")
            return
        TransferDialog(self, exe, "send", path=path).start()

    def receive_file(self):
        exe = self._wormhole()
        if not exe:
            return
        # Ha a vágólapon kód van (pl. kimásoltad a Messengerből), előre beírjuk.
        text = extract_code(QApplication.clipboard().text()) or ""
        while True:
            text, ok = QInputDialog.getText(
                self._dialog_parent(), f"Fájl fogadása – {APP_NAME}",
                "Írd be a kódot, amit a küldőtől kaptál\n(például: 7-crossover-clockwork):",
                QLineEdit.EchoMode.Normal, text)
            if not ok:
                return
            code = extract_code(text)
            if code:
                break
            QMessageBox.warning(
                self._dialog_parent(), APP_NAME,
                "Ez nem tűnik érvényes kódnak.\n"
                "A kód egy számmal kezdődik, utána kötőjellel elválasztott angol szavak jönnek,\n"
                "például: 7-crossover-clockwork")
        TransferDialog(self, exe, "receive", code=code).start()

    # --- új ablakot kérő linkek és hívásablakok
    def new_popup_page(self, svc: Service):
        page = Page(svc, self)
        self.pending.add(page)

        def first_url(url: QUrl):
            if url.isEmpty() or url.scheme() == "about":
                return
            page.urlChanged.disconnect(first_url)
            self.pending.discard(page)
            if svc.is_external(url):
                open_external(url)
                page.deleteLater()
                return
            view = QWebEngineView()
            view.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            page.setParent(view)
            view.setPage(page)
            view.setWindowTitle(svc.name)
            view.setWindowIcon(svc.icon)
            view.resize(900, 700)
            page.windowCloseRequested.connect(view.close)
            page.titleChanged.connect(view.setWindowTitle)
            self.popups.add(view)
            view.destroyed.connect(lambda _=None, v=view: self.popups.discard(v))
            view.show()

        page.urlChanged.connect(first_url)
        return page

    # --- beállítások
    def opt(self, key, default):
        return self.settings.value(f"opt/{key}", default, type=bool)

    def default_zoom(self) -> float:
        return float(self.settings.value("opt/default_zoom", 1.0))

    def set_autostart(self, enabled: bool, hidden: bool):
        if not enabled:
            if os.path.exists(AUTOSTART_FILE):
                os.remove(AUTOSTART_FILE)
            return
        prog = os.path.realpath(sys.argv[0])
        exec_line = f'"{prog}"' if os.access(prog, os.X_OK) else f'"{sys.executable}" "{prog}"'
        if hidden:
            exec_line += " --hidden"
        os.makedirs(os.path.dirname(AUTOSTART_FILE), exist_ok=True)
        with open(AUTOSTART_FILE, "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\nType=Application\n"
                    f"Name={APP_NAME}\nExec={exec_line}\nIcon={APP_ID}\n"
                    f"Terminal=false\nStartupWMClass={APP_ID}\n"
                    "X-GNOME-Autostart-enabled=true\n")

    def show_settings(self):
        parent = self.window if self.window.isVisible() else None
        dlg = SettingsDialog(self, parent)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            try:
                dlg.save()
            except OSError as e:
                QMessageBox.warning(parent, APP_NAME,
                                    f"Nem sikerült menteni az automatikus indítást:\n{e}")
            self.refresh_counts()

    # --- névjegy
    def show_about(self):
        names = ", ".join(s.name for s in self.services)
        QMessageBox.about(
            self.window if self.window.isVisible() else None,
            f"Névjegy – {APP_NAME}",
            f"<h3>{APP_NAME} {APP_VERSION}</h3>"
            f"<p>{names} saját ablakban.</p>"
            "<p>Fájlátvitel: Magic Wormhole (titkosított, közvetlen küldés).</p>"
            f"<p><b>Created by {APP_AUTHORS}</b></p>")

    # --- ablakkezelés
    def on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.window.isVisible() and self.window.isActiveWindow():
                self.window.hide()
            else:
                self.show_window()

    def show_window(self, index=None):
        if index is not None:
            self.window.select(index)
        self.window.show()
        self.window.setWindowState(
            self.window.windowState() & ~Qt.WindowState.WindowMinimized)
        self.window.raise_()
        self.window.activateWindow()

    def quit(self):
        if self.quitting:
            return
        busy = [d for d in self.transfers if not sip.isdeleted(d) and d.running()]
        if busy:
            ans = QMessageBox.question(
                self._dialog_parent(), APP_NAME,
                "Fájlátvitel van folyamatban. Kilépéskor megszakad.\nBiztosan kilépsz?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if ans != QMessageBox.StandardButton.Yes:
                return
        self.quitting = True
        self.window.settings.setValue("geometry", self.window.saveGeometry())
        self.app.quit()

    def shutdown(self):
        """Az oldalakat a profilok előtt kell törölni, különben a QtWebEngine figyelmeztet."""
        if self.tray is not None:
            self.tray.hide()
        for d in list(self.transfers):      # futó átvitelek leállítása
            if not sip.isdeleted(d):
                d.abort()
                sip.delete(d)
        for obj in list(self.popups) + [self.window] + list(self.pending) + list(self.pages):
            if not sip.isdeleted(obj):
                sip.delete(obj)
        for svc in self.services:
            if svc.profile is not None and not sip.isdeleted(svc.profile):
                sip.delete(svc.profile)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_ID)
    app.setApplicationDisplayName(APP_NAME)
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)

    # Csak egy példány fusson: ha már fut, azt hozzuk előre
    sock = QLocalSocket()
    sock.connectToServer(APP_ID)
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.flush()
        sock.waitForBytesWritten(300)
        sock.disconnectFromServer()
        return 0

    ctrl = Controller(app)

    QLocalServer.removeServer(APP_ID)
    server = QLocalServer()
    server.listen(APP_ID)

    def on_connection():
        conn = server.nextPendingConnection()
        if conn is not None:
            conn.disconnectFromServer()
        ctrl.show_window()
    server.newConnection.connect(on_connection)

    if "--hidden" not in sys.argv or ctrl.tray is None:
        ctrl.show_window()

    code = app.exec()
    ctrl.shutdown()
    return code


if __name__ == "__main__":
    sys.exit(main())
