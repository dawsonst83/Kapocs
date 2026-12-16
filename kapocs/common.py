"""Közös alapok: importok, beállítás-konstansok, segédfüggvények, ikonok."""

import hashlib
import html as _html_mod
import http.client
import io
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, urlsplit, parse_qs, quote

from PyQt6 import sip
from PyQt6.QtCore import (Qt, QUrl, QSize, QSettings, QStandardPaths, QProcess,
                          QProcessEnvironment, QObject, QTimer, pyqtSignal, QFile, QMimeData,
                          QByteArray)
from PyQt6.QtGui import (QIcon, QPixmap, QPainter, QColor, QFont, QPolygon, QPen,
                         QDesktopServices, QKeySequence, QShortcut, QAction, QFileSystemModel)
from PyQt6.QtCore import QPoint
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (QApplication, QMainWindow, QSystemTrayIcon, QMenu,
                             QWidget, QHBoxLayout, QVBoxLayout, QStackedWidget,
                             QToolButton, QButtonGroup, QFrame, QScrollArea,
                             QMessageBox, QDialog, QDialogButtonBox, QCheckBox,
                             QGroupBox, QSpinBox, QLabel, QProgressBar, QStyle,
                             QLineEdit, QPushButton, QFileDialog, QInputDialog,
                             QListWidget, QListWidgetItem, QFormLayout, QTabWidget,
                             QTreeView, QListView, QAbstractItemView)
from PyQt6.QtWebEngineCore import (QWebEngineProfile, QWebEnginePage,
                                   QWebEngineSettings, QWebEngineDownloadRequest)
from PyQt6.QtWebEngineWidgets import QWebEngineView

try:  # Qt 6.8+
    from PyQt6.QtWebEngineCore import QWebEnginePermission
except ImportError:
    QWebEnginePermission = None

APP_ID = "kapocs"
APP_NAME = "Kapocs"
APP_VERSION = "3.2.5"
APP_AUTHORS = "Pezo"
APP_PLATFORM = "CachyOS + KDE Plasma"          # erre a rendszerre készült (Kezdőlap fejléce, Névjegy)
AUTOSTART_FILE = os.path.expanduser(f"~/.config/autostart/{APP_ID}.desktop")
DATA_DIR = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"),
                        APP_ID)

# Szolgáltatások: a "domains" listán kívüli linkek a rendes böngészőben nyílnak meg,
# és csak ezek az oldalak kaphatnak értesítési / mikrofon / kamera engedélyt.
# Csevegők, amelyek a Kapocs ablakában futnak (webes változatuk van). Beállítások → Üzenetküldés:
# amelyik be van kapcsolva, saját ikont kap a bal sávban, saját tartós bejelentkezéssel.
SERVICE_CATALOG = [
    dict(key="messenger", name="Messenger", url="https://www.facebook.com/messages/",
         domains=("facebook.com", "messenger.com", "fbcdn.net"), color="#0a7cff",
         desc="Facebook Messenger"),
    dict(key="gmail", name="Gmail", url="https://mail.google.com/mail/u/0/#inbox",
         domains=("google.com", "gstatic.com", "googleusercontent.com", "googleapis.com"),
         color="#EA4335", glyph="mail", ua="firefox",
         # a bejelentkezés és a levelek a Kapocs ablakában maradnak, ne külön ablakban nyíljanak
         inline=("accounts.google.com", "mail.google.com"),
         # bejelentkezés nélkül a Google a reklámoldalára (workspace.google.com) visz: helyette a belépés
         landing=("workspace.google.com",),
         login_url="https://accounts.google.com/ServiceLogin?service=mail&passive=true"
                   "&continue=https%3A%2F%2Fmail.google.com%2Fmail%2Fu%2F0%2F",
         desc="Levelek olvasása, írása és megválaszolása (bejelentkezés a Google-fiókoddal)"),
    dict(key="whatsapp", name="WhatsApp", url="https://web.whatsapp.com/",
         domains=("whatsapp.com", "whatsapp.net"), color="#1FA855", letter="W",
         desc="Párosítás: a telefonon WhatsApp → Társított eszközök → QR-kód"),
    dict(key="telegram", name="Telegram", url="https://web.telegram.org/a/",
         domains=("telegram.org", "t.me"), color="#229ED9", letter="T",
         desc="Bejelentkezés QR-kóddal vagy telefonszámmal"),
    dict(key="gmessages", name="Google Üzenetek", url="https://messages.google.com/web/",
         domains=("messages.google.com", "google.com", "gstatic.com"), color="#1A73E8", letter="G",
         ua="firefox",                     # a Google-fiókos párosításnál a Google is tiltja a QtWebEngine-t
         desc="Az androidos telefonod SMS-ei: olvasás és válasz (telefonon: Üzenetek → Eszközpárosítás)"),
    dict(key="discord", name="Discord", url="https://discord.com/app",
         domains=("discord.com", "discordapp.com", "discord.gg", "discordapp.net"), color="#5865F2",
         letter="D", desc="Szerverek, csoportok, hanghívás"),
    dict(key="instagram", name="Instagram", url="https://www.instagram.com/direct/inbox/",
         domains=("instagram.com", "cdninstagram.com"), color="#D6336C", letter="I",
         desc="Instagram üzenetek (Direct)"),
    dict(key="teams", name="Teams", url="https://teams.microsoft.com/",
         domains=("microsoft.com", "microsoftonline.com", "live.com", "office.com", "skype.com"),
         color="#5B5FC7", letter="Te", desc="Microsoft Teams (munkahelyi vagy otthoni fiók)"),
    dict(key="slack", name="Slack", url="https://app.slack.com/client",
         domains=("slack.com", "slack-edge.com"), color="#4A154B", letter="S",
         desc="Munkahelyi csevegő"),
]
DEFAULT_SERVICES = ("messenger", "gmail")


def firefox_user_agent(today=None) -> str:
    """Egy friss Firefox bemutatkozása. A Google a beágyazott Chromiumot („QtWebEngine”) nem engedi
    bejelentkezni („This browser or app may not be secure”), a Firefoxot igen. A verziószám a dátumból
    jön (a Firefox négyhetente ad ki újat; a 140-es 2025. június 24-én jelent meg), hogy ne legyen
    gyanúsan régi."""
    from datetime import date as _date
    today = today or _date.today()
    ver = 140 + max(0, (today - _date(2025, 6, 24)).days // 28)
    return f"Mozilla/5.0 (X11; Linux x86_64; rv:{ver}.0) Gecko/20100101 Firefox/{ver}.0"


# Firefoxként bemutatkozó profilban a Chromium saját jelei is eltűnnek (a navigator.userAgentData)
HIDE_CHROMIUM_JS = ("try { Object.defineProperty(Navigator.prototype, 'userAgentData', "
                    "{ get: () => undefined, configurable: true }); } catch (e) {}")


def make_firefox_profile(prof):
    """A profil Firefoxként mutatkozik be: fejléc, navigator.userAgent, és a Chromium-jelek
    (Client Hints fejlécek, navigator.userAgentData) nélkül."""
    from PyQt6.QtWebEngineCore import QWebEngineScript
    prof.setHttpUserAgent(firefox_user_agent())
    hints = prof.clientHints() if hasattr(prof, "clientHints") else None     # Qt 6.8+
    if hints is not None:
        hints.setAllClientHintsEnabled(False)
    sc = QWebEngineScript()
    sc.setName("kapocs-firefox")
    sc.setSourceCode(HIDE_CHROMIUM_JS)
    sc.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
    sc.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    sc.setRunsOnSubFrames(True)
    prof.scripts().insert(sc)
NEW_SERVICES = (("gmail", "services/gmail_added"),)    # frissítéskor egyszer bekapcsoljuk (kikapcsolható)


def add_new_services(settings):
    """Az új verzióval érkező szolgáltatás egyszer bekapcsol a meglévő beállítás mellé is; ha valaki
    utána kikapcsolja, úgy marad."""
    for key, flag in NEW_SERVICES:
        if settings.value(flag, False, type=bool):
            continue
        settings.setValue(flag, True)
        raw = settings.value("services/enabled", None)
        if raw is None:
            continue                                   # alapbeállítás: a DEFAULT_SERVICES-ben benne van
        keys = [k for k in str(raw).split(",") if k]
        if key not in keys:
            settings.setValue("services/enabled", ",".join(keys + [key]))


def enabled_service_keys(settings) -> list:
    raw = settings.value("services/enabled", None)
    keys = (str(raw).split(",") if raw is not None else list(DEFAULT_SERVICES))
    known = {d["key"] for d in SERVICE_CATALOG}
    return [k for k in keys if k in known]


def enabled_services(settings) -> list:
    """A bekapcsolt csevegők a katalógus sorrendjében (a Service() paramétereivel)."""
    on = set(enabled_service_keys(settings))
    return [{k: v for k, v in d.items() if k != "desc"} for d in SERVICE_CATALOG if d["key"] in on]


SERVICES = [{k: v for k, v in d.items() if k != "desc"} for d in SERVICE_CATALOG[:1]]  # régi név

PERMISSION_NAMES = ("Notifications", "MediaAudioCapture", "MediaVideoCapture",
                    "MediaAudioVideoCapture", "DesktopVideoCapture",
                    "DesktopAudioVideoCapture")


# ================================================================ általános segédek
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


def open_external(url: QUrl) -> bool:
    real = redirect_target(url) or url
    return real.scheme() in ("http", "https", "mailto") and QDesktopServices.openUrl(real)


def parse_unread(title: str) -> int:
    m = (re.search(r"\((\d+)\)", title or "")
         or re.search(r"(\d+)\s*(?:unread|olvasatlan)", title or "", re.I))
    return int(m.group(1)) if m else 0


def human_size(n) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024
    return f"{n:.1f} TB"


def human_time(sec) -> str:
    sec = int(max(0, sec))
    if sec < 60:
        return f"{sec} mp"
    if sec < 3600:
        return f"{sec // 60} perc {sec % 60} mp"
    return f"{sec // 3600} óra {(sec % 3600) // 60} perc"


def clock_time(sec) -> str:
    """Időtartam órára, percre, másodpercre: 00:03:20."""
    sec = int(max(0, sec))
    return f"{sec // 3600:02d}:{(sec % 3600) // 60:02d}:{sec % 60:02d}"


def downloads_dir() -> str:
    try:
        d = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
    except Exception:
        d = ""
    return d or os.path.expanduser("~")


def open_file(path: str) -> bool:
    """Fájl vagy mappa megnyitása az alapértelmezett programmal, kérdés nélkül. A Qt saját
    megnyitója KDE-n az asztali portálon át minden alkalommal programválasztót mutatna; az
    xdg-open (KDE-n kde-open) a beállított alapértelmezett programot indítja."""
    for cmd in (["xdg-open", path], ["gio", "open", path]):
        if shutil.which(cmd[0]):
            res = QProcess.startDetached(cmd[0], cmd[1:])
            if (res[0] if isinstance(res, tuple) else bool(res)):
                return True
    return QDesktopServices.openUrl(QUrl.fromLocalFile(path))


def open_file_checked(path: str, parent, on_failure):
    """Próbálja a következő megnyitót is, ha az előző hibával lépett ki."""
    commands = iter((("xdg-open", [path]), ("gio", ["open", path])))
    errors = []

    def next_opener():
        for program, args in commands:
            executable = shutil.which(program)
            if executable:
                break
        else:
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
                on_failure("\n".join(errors))
            return

        process = QProcess(parent)

        def finish(message):
            process.deleteLater()
            if message is not None:
                errors.append(f"{program}: {message}")
                next_opener()

        def exited(code, status):
            if code == 0 and status == QProcess.ExitStatus.NormalExit:
                finish(None)
            else:
                detail = bytes(process.readAllStandardError()).decode(errors="replace").strip()
                finish(detail or process.errorString())

        def failed_to_start(error):
            if error == QProcess.ProcessError.FailedToStart:
                finish(process.errorString())

        process.finished.connect(exited)
        process.errorOccurred.connect(failed_to_start)
        process.start(executable, args)

    next_opener()


def save_dir() -> str:
    """A kapott fájlok mappája (Beállítások → Mentési mappa); alapból a Letöltések."""
    d = str(QSettings(APP_ID, APP_ID).value("save/dir", "") or "").strip()
    if d:
        d = os.path.expanduser(d)
        if os.path.isdir(d):
            return d                     # lehúzott meghajtó / törölt mappa: inkább a Letöltések
    return downloads_dir()


def plain_html(text: str) -> str:
    """Idegentől kapott szöveg üzenetablakba: szó szerint látszik, formázás és hivatkozás nélkül."""
    return "<span style='white-space:pre-wrap'>" + _html_mod.escape(str(text)).replace("\n", "<br>") + "</span>"


class LimitedServer(ThreadingHTTPServer):
    """Helyi webszerver felső határral: sok nyitva tartott kapcsolat ne foglalhassa le a gépet."""
    daemon_threads = True
    allow_reuse_address = True
    MAX_OPEN, MAX_PER_PEER = 64, 24

    def __init__(self, *args, **kwargs):
        self._open, self._open_lock = {}, threading.Lock()
        super().__init__(*args, **kwargs)

    def handle_error(self, request, client_address):
        pass                                   # megszakadt kapcsolatok: nem kell zaj

    def process_request(self, request, client_address):
        ip = client_address[0]
        with self._open_lock:
            full = sum(self._open.values()) >= self.MAX_OPEN or self._open.get(ip, 0) >= self.MAX_PER_PEER
            if not full:
                self._open[ip] = self._open.get(ip, 0) + 1
        if full:
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self._open_lock:
                left = self._open.get(client_address[0], 1) - 1
                if left > 0:
                    self._open[client_address[0]] = left
                else:
                    self._open.pop(client_address[0], None)


def protect_settings(settings, data_dir=None):
    """A beállításfájlt (PIN, naptárcím, jelszavak) és az adatmappát csak a tulajdonosa olvashassa."""
    try:
        if os.path.isdir(data_dir or DATA_DIR):
            os.chmod(data_dir or DATA_DIR, 0o700)
    except OSError:
        pass
    try:
        settings.sync()
        if os.path.isfile(settings.fileName()):
            os.chmod(settings.fileName(), 0o600)
    except OSError:
        pass


def short_path(path: str) -> str:
    """Rövid, emberi alak: a Letöltések neve, vagy ~/… a saját mappán belül."""
    path = os.path.normpath(path)
    if path == os.path.normpath(downloads_dir()):
        return "Letöltések"
    home = os.path.expanduser("~")
    if path == home or path.startswith(home + os.sep):
        return "~" + path[len(home):]
    return path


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


def local_paths_from_mime(md):
    if md is None or not md.hasUrls():
        return []
    return [u.toLocalFile() for u in md.urls() if u.isLocalFile()]


# ---------------------------------------------------------------- világos / sötét mód
_LOOK = {"dark": False}


def is_dark() -> bool:
    """Igaz, ha a Kapocs épp sötét módban van (a vezérlő állítja be: apply_look)."""
    return _LOOK["dark"]


def set_dark(flag: bool):
    _LOOK["dark"] = bool(flag)


GAP = 8                     # hézag két üvegfelület között, valamint fent és lent
FRAME = 7                   # az üvegkeret szélessége a benne lévő oldal körül


# ---------------------------------------------------------------- az üveg árnyalata
GLASS_SHADE_KEY = "glass/shade"
GLASS_SHADE_DEFAULT = 50
_SHADE = {"value": GLASS_SHADE_DEFAULT}


def set_glass_shade(value):
    """0: világos, 50: eredeti, 100: sötét üveg."""
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = GLASS_SHADE_DEFAULT
    _SHADE["value"] = max(0, min(100, value))


def glass_shade() -> int:
    return _SHADE["value"]


# az üveg átlátszósága: 0 = a megszokott üveg, 100 = teljesen átlátszó, csak a keret marad
GLASS_CLEAR_KEY = "glass/clear"
GLASS_CLEAR_DEFAULT = 0
_CLEAR = {"value": GLASS_CLEAR_DEFAULT}


def set_glass_clear(value):
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = GLASS_CLEAR_DEFAULT
    _CLEAR["value"] = max(0, min(100, value))


def glass_clear() -> int:
    return _CLEAR["value"]


def glass_color(r: int, g: int, b: int, a: int, dark: bool = None, solid: bool = False, least: int = 0) -> QColor:
    """Egy üvegszín a beállított árnyalattal és átlátszósággal. Az árnyalat skálája úgy korlátos, hogy a
    szöveg olvasható maradjon. solid: más tartalom fölé nyíló felület, ezt az átlátszóság nem érinti.
    least: ennyi fedés mindig marad (apró szövegű listák alatt)."""
    color = _shaded(r, g, b, a, dark)
    if not solid:
        full = color.alpha()
        color.setAlpha(max(min(least, full), round(full * (100 - glass_clear()) / 100)))
    return color


def _shaded(r: int, g: int, b: int, a: int, dark: bool = None) -> QColor:
    value = glass_shade()
    if dark is None:
        dark = is_dark()
    amount = abs(value - 50) / 50
    if value == 50:
        return QColor(r, g, b, a)
    if dark:
        target, limit, alpha = ((104, 114, 132), 0.60, 225) if value < 50 else ((3, 5, 9), 0.85, 240)
    else:
        target, limit, alpha = ((255, 255, 255), 1.0, 245) if value < 50 else ((86, 94, 110), 0.42, 225)
    t = amount * limit
    r, g, b = (round(c + (goal - c) * t) for c, goal in zip((r, g, b), target))
    return QColor(r, g, b, round(a + max(0, alpha - a) * amount))


LIST_COVER = 102            # 40%: ennyi fedés marad a listák alatt teljesen átlátszó üvegnél is


def glass_css(r: int, g: int, b: int, a: int, dark: bool = None, least: int = 0) -> str:
    c = glass_color(r, g, b, a, dark, least=least)
    return f"rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})"


# ---------------------------------------------------------------- átviteli előzmények
class _HistoryBus(QObject):
    changed = pyqtSignal()


_history_bus = []


def history_bus() -> "_HistoryBus":
    """Jelzés a Kezdőlapnak, ha új átvitel került az előzményekbe."""
    if not _history_bus:
        _history_bus.append(_HistoryBus())
    return _history_bus[0]


def load_history() -> list:
    try:
        v = json.loads(str(QSettings(APP_ID, APP_ID).value("history", "[]") or "[]"))
        return v if isinstance(v, list) else []
    except ValueError:
        return []


def record_transfer(kind: str, direction: str, name: str, peer: str, path: str = ""):
    """Egy kész átvitel az előzményekbe (legfeljebb 30). kind: kozeli/tavoli, direction: in/out."""
    h = load_history()
    h.insert(0, dict(t=time.time(), kind=kind, dir=direction, name=name[:200],
                     peer=peer[:80], path=path or ""))
    _save_history(h)


def _save_history(h: list):
    QSettings(APP_ID, APP_ID).setValue("history", json.dumps(h[:30], ensure_ascii=False))
    try:
        history_bus().changed.emit()
    except RuntimeError:
        pass


def remove_history(t: float):
    """Egy tétel kivétele az előzményekből (az időbélyege alapján). A fájlhoz nem nyúl."""
    _save_history([h for h in load_history() if h.get("t") != t])


def clear_history():
    """Az összes átvitel törlése az előzményekből. A fájlokhoz nem nyúl."""
    _save_history([])


# ---------------------------------------------------------------- ikonok
def _canvas():
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    return pm, p


def draw_service_icon(color: str) -> QIcon:
    pm, p = _canvas()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(2, 2, 60, 60)
    p.setBrush(QColor("white"))
    p.drawRoundedRect(15, 18, 34, 22, 8, 8)
    p.drawPolygon(QPolygon([QPoint(22, 38), QPoint(32, 38), QPoint(20, 48)]))
    p.end()
    return QIcon(pm)


def draw_remote_icon() -> QIcon:
    """Földgömb: küldés messzire."""
    pm, p = _canvas()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#0F766E"))
    p.drawEllipse(2, 2, 60, 60)
    pen = QPen(QColor("white"))
    pen.setWidth(4)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(14, 14, 36, 36)
    p.drawEllipse(24, 14, 16, 36)
    p.drawLine(14, 32, 50, 32)
    p.end()
    return QIcon(pm)


def draw_nearby_icon() -> QIcon:
    """Rádióhullámok: közeli eszközök."""
    pm, p = _canvas()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#7C3AED"))
    p.drawEllipse(2, 2, 60, 60)
    p.setBrush(QColor("white"))
    p.drawEllipse(27, 40, 10, 10)
    pen = QPen(QColor("white"))
    pen.setWidth(5)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(20, 28, 24, 24, 45 * 16, 90 * 16)
    p.drawArc(11, 18, 42, 42, 45 * 16, 90 * 16)
    p.end()
    return QIcon(pm)


def draw_gear_icon() -> QIcon:
    """Kis szürke fogaskerék: beállítások."""
    pm, p = _canvas()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#6B7280"))
    p.translate(32, 32)
    for _ in range(8):
        p.drawRoundedRect(-6, -29, 12, 14, 3, 3)
        p.rotate(45)
    p.drawEllipse(-20, -20, 40, 40)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
    p.drawEllipse(-8, -8, 16, 16)
    p.end()
    return QIcon(pm)



# ---------------------------------------------------------------- Lucide ikonok
# Modern vonalas ikonok (lucide.dev, ISC licenc) a kapocs/ikonok mappában.
ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ikonok")
try:
    from PyQt6.QtSvg import QSvgRenderer
except ImportError:                       # qt6-svg nélkül: a régi, rajzolt ikonok maradnak
    QSvgRenderer = None
_svg_cache = {}


def lucide_pixmap(name: str, px: int, color: str = "#232629", width: float = 2.0):
    """Egy Lucide ikon adott méretben és színben; None, ha nem rajzolható."""
    key = (name, px, color, width)
    if key in _svg_cache:
        return _svg_cache[key]
    pm = None
    try:
        with open(os.path.join(ICON_DIR, name + ".svg"), encoding="utf-8") as f:
            svg = f.read()
        svg = (svg.replace('stroke="currentColor"', f'stroke="{color}"')
               .replace('fill="currentColor"', f'fill="{color}"'))        # a pöttyös ikonoknál
        svg = re.sub(r'stroke-width="[\d.]+"', f'stroke-width="{width}"', svg, count=1)
        data = svg.encode()
        if QSvgRenderer is not None:
            r = QSvgRenderer(QByteArray(data))
            if r.isValid():
                pm = QPixmap(px, px)
                pm.fill(Qt.GlobalColor.transparent)
                p = QPainter(pm)
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                r.render(p)
                p.end()
        if pm is None:
            cand = QPixmap()
            if cand.loadFromData(data, "SVG"):
                pm = cand.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
    except OSError:
        pm = None
    _svg_cache[key] = pm
    return pm


def lucide_icon(name: str, color: str = "#232629", px: int = 48, width: float = 2.0) -> QIcon:
    pm = lucide_pixmap(name, px, color, width)
    return QIcon(pm) if pm is not None else QIcon()


def badge_lucide(name: str, bg: str, shape: str = "circle", fallback=None) -> QIcon:
    """Színes kör vagy lekerekített négyzet, benne fehér Lucide jellel (a bal sávhoz)."""
    glyph = lucide_pixmap(name, 34, "#FFFFFF", 2.2)
    if glyph is None:
        return fallback() if fallback else QIcon()
    pm, p = _canvas()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(bg))
    if shape == "circle":
        p.drawEllipse(2, 2, 60, 60)
    else:
        p.drawRoundedRect(4, 4, 56, 56, 14, 14)
    p.drawPixmap(15, 15, glyph)
    p.end()
    return QIcon(pm)


def squircle_path(x: float, y: float, size: float, n: float = 5.0, steps: int = 96):
    """Mac-szerű „squircle” (szuperellipszis) körvonal."""
    import math
    from PyQt6.QtGui import QPainterPath
    from PyQt6.QtCore import QPointF
    path, r = QPainterPath(), size / 2
    cx, cy = x + r, y + r
    for i in range(steps + 1):
        t = 2 * math.pi * i / steps
        c, sn = math.cos(t), math.sin(t)
        pt = QPointF(cx + r * math.copysign(abs(c) ** (2 / n), c),
                     cy + r * math.copysign(abs(sn) ** (2 / n), sn))
        path.moveTo(pt) if i == 0 else path.lineTo(pt)
    path.closeSubpath()
    return path


GLASS_ICONS = [False]         # üveg csempék: kipróbálva, a sima változat maradt


_tile_cache = {}


def mac_tile_icon(glyph: str = None, color: str = "#0A7CFF", letter: str = None, fallback=None,
                  glass: bool = None) -> QIcon:
    """Modern, Mac-stílusú csempe: színátmenet, finom árnyék és fény, fehér jel vagy betű.
    Üveg módban áttetsző, színezett „üveglap” fényes peremmel."""
    if glass is None:
        glass = GLASS_ICONS[0]
    key = (glyph, color, (letter or "")[:2], bool(glass))
    if key in _tile_cache:                               # a bal sáv 3 mp-enként újraépül: ne rajzolja újra
        return _tile_cache[key]
    from PyQt6.QtGui import QLinearGradient
    from PyQt6.QtCore import QPointF
    pm_glyph = lucide_pixmap(glyph, 34, "#FFFFFF", 2.1) if glyph else None
    if glyph and pm_glyph is None and letter is None:
        return fallback() if fallback else QIcon()
    base = QColor(color)
    pm, p = _canvas()
    x, y, sz = 4, 2, 56
    for dy, a in ((4, 20), (2, 30)):                     # lágy árnyék alul
        p.fillPath(squircle_path(x, y + dy, sz), QColor(0, 0, 0, a))
    g = QLinearGradient(QPointF(0, y), QPointF(0, y + sz))
    top, bottom = base.lighter(135), base.darker(110)
    if glass:
        top.setAlpha(150)
        bottom.setAlpha(205)
    g.setColorAt(0, top)
    g.setColorAt(1, bottom)
    path = squircle_path(x, y, sz)
    p.fillPath(path, g)
    hl = QLinearGradient(QPointF(0, y), QPointF(0, y + sz * 0.55))
    hl.setColorAt(0, QColor(255, 255, 255, 120 if glass else 70))
    hl.setColorAt(1, QColor(255, 255, 255, 0))
    p.fillPath(path, hl)
    if glass:                                             # fényes üvegperem
        edge = QLinearGradient(QPointF(0, y), QPointF(0, y + sz))
        edge.setColorAt(0, QColor(255, 255, 255, 230))
        edge.setColorAt(0.5, QColor(255, 255, 255, 60))
        edge.setColorAt(1, QColor(255, 255, 255, 150))
        p.setPen(QPen(edge, 1.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(squircle_path(x + 0.8, y + 0.8, sz - 1.6))
    if pm_glyph is not None:
        p.drawPixmap(x + (sz - 34) // 2, y + (sz - 34) // 2, pm_glyph)
    else:
        f = QFont()
        f.setBold(True)
        f.setPixelSize(30)
        p.setFont(f)
        p.setPen(QColor("white"))
        from PyQt6.QtCore import QRect
        p.drawText(QRect(x, y, sz, sz), Qt.AlignmentFlag.AlignCenter, (letter or "?")[:2])
    p.end()
    icon = QIcon(pm)
    _tile_cache[key] = icon
    return icon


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


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
