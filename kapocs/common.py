"""Közös alapok: importok, beállítás-konstansok, segédfüggvények, ikonok."""

from . import folyekony_uveg as _liquid
from . import memoria as _memoria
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
APP_VERSION = "3.6.0"
APP_AUTHORS = "Pezo"
APP_PLATFORM = "CachyOS + KDE Plasma"          # erre a rendszerre készült (Kezdőlap fejléce, Névjegy)
AUTOSTART_FILE = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                              "autostart", f"{APP_ID}.desktop")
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


def visible_name(name: str) -> str:
    """Idegentől kapott fájl vagy mappa neve, a kezdő pontok helyett „_” jellel. Rejtett név (pl. .bash_profile)
    a saját mappába mentve bejelentkezéskor magától lefuthatna."""
    return "_" + name.lstrip(".") if name.startswith(".") else name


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


KDE_URLS = "application/x-kde4-urilist"


def local_paths_from_mime(md):
    """A húzott vagy másolt helyi fájlok. A Dolphin a rendszer portálján át adja őket, és ha az nem válaszol, a
    szokásos lista üres: olyankor a KDE saját listája kell."""
    if md is None or not (md.hasUrls() or md.hasFormat(KDE_URLS)):
        return []
    urls = md.urls()
    if not urls and md.hasFormat(KDE_URLS):
        urls = [QUrl.fromEncoded(line) for line in bytes(md.data(KDE_URLS)).split()]
    return [u.toLocalFile() for u in urls if u.isLocalFile()]


# ---------------------------------------------------------------- világos / sötét mód
_LOOK = {"dark": False}


def set_desktop_prism(enabled):
    _LOOK["desktop_prism"] = bool(enabled)


def set_prism_ink(light=None):
    _LOOK["prism_light"] = light


def desktop_prism():
    return _LOOK.get("desktop_prism", False)


def prism_stops():
    # A fejléc, az oldalsáv és a középső üveglap ugyanazt a fedést használja.
    alpha = round(255 * (100 - glass_clear()) / 100)
    colors = ((53, 32, 99), (18, 22, 43), (16, 61, 83)) if is_dark() else (
        (227, 215, 255), (250, 245, 255), (186, 239, 251))
    return [(pos, QColor(*rgb, alpha)) for pos, rgb in zip((0., .52, 1.), colors)]


def prism_css():
    stops = ", ".join(f"stop:{pos} rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})"
                      for pos, c in prism_stops())
    return f"qlineargradient(x1:0,y1:0,x2:1,y2:1,{stops})"


def is_dark() -> bool:
    """Igaz, ha a Kapocs épp sötét módban van (a vezérlő állítja be: apply_look)."""
    return _LOOK["dark"]


def on_dark() -> bool:
    """Világos betű kell-e: sötét témában, vagy ha a világos téma átlátszó üvege sötét háttérkép előtt van."""
    if desktop_prism() and _LOOK.get("prism_light") is not None:
        return _LOOK["prism_light"]
    return _LOOK["dark"] or _CRYSTAL["light"]


# A csillogó üveg (csillogas.py) állapota; a főablak számolja ki (MainWindow.apply_glass).
# strength: 0–1; light: világos-e rajta a betű; fill: a kártyák színe; framed: az oldalak egy közös üvegkeretben
# vannak-e (asztali mód)
_CRYSTAL = {"strength": 0.0, "light": False, "fill": None, "framed": False}


def built_page(window, name):
    """A főablak egy oldala, ha már elkészült, különben None (a ritkábbak az első megnyitáskor készülnek)."""
    built = getattr(window, "built", None)
    return built(name) if built is not None else getattr(window, name, None)


def set_crystal(strength=0.0, light=False, fill=None, framed=False):
    _CRYSTAL.update(strength=strength, light=bool(light), fill=fill, framed=bool(framed))


def crystal() -> dict:
    return dict(_CRYSTAL)


def crystal_fill(color):
    """Egy különálló üvegfelület (kártya, fejléc, sáv) színe: a csillogó üvegé, ha világos betű van rajta."""
    return QColor(_CRYSTAL["fill"]) if _CRYSTAL["light"] else color


def paint_crystal(widget, rect=None, radius: float = 14, inner=False) -> bool:
    """A csillogó perem és fények; hamis, ha most nem ilyen az üveg."""
    if _CRYSTAL["strength"] <= 0:
        return False
    from PyQt6.QtCore import QRectF
    from .csillogas import paint
    p = QPainter(widget)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    paint(p, QRectF(widget.rect()) if rect is None else rect, radius,
          _CRYSTAL["strength"] * (0.5 if inner else 1), _CRYSTAL["light"], inner)
    p.end()
    return True


def set_dark(flag: bool):
    _LOOK["dark"] = bool(flag)


HEADER_ICON, HEADER_BUTTON = 24, 38    # a fejléc jobb felső ikonjai és gombjaik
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
GLASS_CLEAR_DESKTOP = 50    # szabad asztali módban a prizma üveg 0%-nál teljesen tömör lap volna
CLEAR_ONCE_KEY = "glass/desktop_clear_once"
_CLEAR = {"value": GLASS_CLEAR_DEFAULT}


def set_glass_clear(value):
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = GLASS_CLEAR_DEFAULT
    _CLEAR["value"] = max(0, min(100, value))


def glass_clear() -> int:
    return _CLEAR["value"]


def clear_desktop_once(settings):
    """Szabad asztali módban egyszer áttetszőre állítja a 0%-on maradt üveget. A 0%-ot a Beállítások mentése is kiírta,
    ezért nem látszik, hogy választották-e; aki utána visszaállítja, annál úgy marad."""
    if settings.contains(CLEAR_ONCE_KEY) or not settings.value("glass/desktop_prism", True, type=bool):
        return
    settings.setValue(CLEAR_ONCE_KEY, True)
    if str(settings.value(GLASS_CLEAR_KEY, GLASS_CLEAR_DEFAULT)) == "0":
        settings.setValue(GLASS_CLEAR_KEY, GLASS_CLEAR_DESKTOP)


# Az oldalak saját színei (Beállítások → Üveghatás); üresen a téma színei érvényesek
PAGE_KEYS = {"text": "glass/page_text", "icon": "glass/page_icon", "tint": "glass/page_tint",
             "strength": "glass/page_strength"}
PAGE_DEFAULTS = {"text": "", "icon": "", "tint": "", "strength": 50}
_PAGE = dict(PAGE_DEFAULTS)


def set_page_look(text="", icon="", tint="", strength=50):
    for key, value in (("text", text), ("icon", icon), ("tint", tint)):
        color = QColor(str(value)) if str(value or "").startswith("#") else QColor()
        _PAGE[key] = color.name() if color.isValid() else ""
    try:
        _PAGE["strength"] = max(0, min(100, int(strength)))
    except (TypeError, ValueError):
        _PAGE["strength"] = PAGE_DEFAULTS["strength"]


def page_look() -> dict:
    return dict(_PAGE)


# „Ugyanez az üveg a többi oldalon is”: a másolás üvegének színe, betű- és ikonszíne az egész programban
PAGE_PANE_KEY = "glass/page_pane"
_PANE = {}


def set_page_pane(look):
    """look: dict(name, strength, text, icon) vagy None, ha az oldalaknak saját üvege van."""
    _PANE.clear()
    _PANE.update(look or {})


def page_pane() -> dict:
    return dict(_PANE)


def page_ink() -> str:
    """Az oldalak betűszíne: a választott vagy a háttérhez igazodó; "" ha a téma színe érvényes."""
    if desktop_prism():
        return "#f5f7ff" if on_dark() else "#15213e"
    return own_ink() or ("#F6F9FC" if _CRYSTAL["light"] else "")


def own_ink() -> str:
    """A Beállításokban választott betűszín."""
    return _PAGE["text"] or _PANE.get("text", "")


def load_page_look(settings):
    from .uveglap import page_pane_of
    set_page_look(**{key: settings.value(name, PAGE_DEFAULTS[key]) for key, name in PAGE_KEYS.items()})
    set_page_pane(page_pane_of(settings) if settings.value(PAGE_PANE_KEY, False, type=bool) else None)


def _pane_color(rgb, alpha: int, solid=False, least=0) -> QColor:
    """Az üveglap egyik (füstös) színe a választott árnyalattal, az oldalak árnyalat- és átlátszóság-csúszkájával."""
    from .uveglap import tinted
    c = tinted(QColor(*rgb), (_PANE["name"], _PANE["strength"]))
    shade = glass_shade()
    goal, k = ((16, 20, 26), (shade - 50) / 50 * 0.6) if shade > 50 else ((255, 255, 255), (50 - shade) / 50 * 0.5)
    full = max(alpha, 228)
    return QColor(*(round(a + (b - a) * k) for a, b in zip((c.red(), c.green(), c.blue()), goal)),
                  full if solid else max(min(least, full), round(full * (100 - glass_clear()) / 100)))


def pane_css() -> str:
    """Egy kártya háttere ugyanabból az üvegből, mint a másolás ablaka."""
    stops = []
    for at, rgb in ((0, (182, 197, 203)), (0.3, (171, 186, 194)), (0.7, (157, 173, 181)), (1, (144, 161, 169))):
        c = _pane_color(rgb, 240)
        stops.append(f"stop:{at} rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})")
    return f"qlineargradient(x1:0.35, y1:0, x2:0.65, y2:1, {', '.join(stops)})"


def page_text(default: str, alpha: int = 255) -> str:
    """Az oldalak betűszíne stíluslaphoz; alpha: a halványabb feliratoknak. Beállítás nélkül a default."""
    if not page_ink():
        return default
    c = QColor(page_ink())
    return c.name() if alpha == 255 else f"rgba({c.red()},{c.green()},{c.blue()},{alpha})"


def page_icon(default: str) -> str:
    if desktop_prism():
        return "#d9efff" if on_dark() else "#283965"
    return _PAGE["icon"] or _PANE.get("icon") or ("#EAF1F6" if _CRYSTAL["light"] else default)


def _page_tinted(color: QColor, dark: bool) -> QColor:
    """Az üveg a választott színnel: sötét témában mély, világosban halvány árnyalat, hogy a szöveg olvasható maradjon."""
    if not _PAGE["tint"] or not _PAGE["strength"]:
        return color
    own = QColor(_PAGE["tint"])
    goal = QColor.fromHsl(max(0, own.hslHue()), own.hslSaturation(), 62 if dark else 208)
    k = 0.8 * _PAGE["strength"] / 100
    return QColor(*(round(a + (b - a) * k) for a, b in ((color.red(), goal.red()), (color.green(), goal.green()),
                                                        (color.blue(), goal.blue()))), color.alpha())


# Világos témában sötét a betű: ha az üveg mögött az asztal vagy egy kép van (ami sötét is lehet), az üveg
# ennyire világos marad fekete háttér fölött is, különben a feliratok olvashatatlanok lennének.
LIGHT_GLASS_MIN = 163
_BACKDROP = {"any": False}


def set_any_backdrop(flag: bool):
    """Igaz, ha az üveg mögött nem a Kapocs saját színes háttere van, hanem az asztal vagy egy kép."""
    _BACKDROP["any"] = bool(flag)


def glass_color(r: int, g: int, b: int, a: int, dark: bool = None, solid: bool = False, least: int = 0) -> QColor:
    """Egy üvegszín a beállított árnyalattal és átlátszósággal. Az árnyalat skálája úgy korlátos, hogy a
    szöveg olvasható maradjon. solid: más tartalom fölé nyíló felület, ezt az átlátszóság nem érinti.
    least: ennyi fedés mindig marad (apró szövegű listák alatt)."""
    dark = on_dark() if dark is None else dark
    if desktop_prism() and not solid:
        return prism_stops()[1][1]
    if _PANE:
        return _pane_color((182, 197, 203) if r + g + b > 135 else (144, 161, 169), a, solid, least)
    color = _page_tinted(_shaded(r, g, b, a, dark), dark)
    if not solid:
        full = color.alpha()
        color.setAlpha(max(min(least, full), round(full * (100 - glass_clear()) / 100)))
        if _BACKDROP["any"] and not dark and not (page_ink() and QColor(page_ink()).lightness() > 128):
            tone = max(1, round((color.red() + color.green() + color.blue()) / 3))
            least = LIGHT_GLASS_MIN if _CRYSTAL["fill"] is None else _CRYSTAL["fill"].alpha()
            color.setAlpha(max(color.alpha(), min(255, round(255 * least / tone))))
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
_svg_cache = _memoria.PictureCache(16 * _memoria.MB)


def lucide_pixmap(name: str, px: int, color: str = "#232629", width: float = 2.0, *, raw=False):
    """Egy Lucide ikon adott méretben és színben; None, ha nem rajzolható."""
    liquid = not raw and uses_glass_tiles()
    key = (name, px, color, width, icon_style() if liquid else None)
    if key in _svg_cache:
        return _svg_cache[key]
    pm = None
    try:
        with open(os.path.join(ICON_DIR, name + ".svg"), encoding="utf-8") as f:
            svg = f.read()
        # A kitöltött állapotjelzéseknél a kért szín jelentést hordoz.
        if liquid and 'fill="currentColor"' not in svg:
            mark = lucide_pixmap(name, max(128, px), "#ffffff", max(width, 2.2), raw=True)
            pm = _icon_tile(mark, name, color, px) if mark else None
            _svg_cache[key] = pm
            return pm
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


def header_icon(name: str, color: str, px: int) -> QIcon:
    """A fejléc üveggombján elég egyetlen, kontrasztos vonalrajz."""
    if not uses_glass_tiles():
        return lucide_icon(name, color, px)
    ink = "#FFFFFF" if on_dark() else "#102F46"
    pm = lucide_pixmap(name, px, ink, 2.2, raw=True)
    return QIcon(pm) if pm is not None else QIcon()


def badge_lucide(name: str, bg: str, shape: str = "circle", fallback=None) -> QIcon:
    """Színes kör vagy lekerekített négyzet, benne fehér Lucide jellel (a bal sávhoz)."""
    if uses_glass_tiles():
        return mac_tile_icon(name, bg, fallback=fallback)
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


# Az ikoncsempék stílusa (Beállítások → Üveghatás → Megjelenés)
ICON_STYLE_KEY = "glass/icon_style"
DEFAULT_ICON_STYLE = "pastel"
PASTEL_STYLES = ("pastel", "porcelain", "porcelain_glass", "crystal", "midnight")
ICON_STYLES = (("pastel", "Pasztell üveg"), ("porcelain", "Porcelán"),
               ("porcelain_glass", "Porcelán üvegmappával"), ("crystal", "Kristályüveg"), ("midnight", "Éjféli üveg"),
               ("liquid", "Folyékony üveg"), ("color", "Színes"), ("glass", "Üveg, egyszínű"), ("tinted", "Üveg, színes"))
_ICON_STYLE = {"value": DEFAULT_ICON_STYLE}
_tile_cache = {}
_tile_args = {}                 # ikon (cacheKey) → a csempe adatai: stílusváltáskor ebből rajzolható újra
_tile_done = set()              # ezeken már rajta van a stílus (pl. számjelvénnyel)
_wrapped = {}


def set_icon_style(value):
    _ICON_STYLE["value"] = value if value in dict(ICON_STYLES) else "color"


def icon_style() -> str:
    return _ICON_STYLE["value"]


def uses_glass_tiles():
    return icon_style() == "liquid" or icon_style() in PASTEL_STYLES


def _icon_tile(mark, name, color, px, letter=None, *, logo=False):
    tint = _liquid.shade(name, color)
    if icon_style() in PASTEL_STYLES:
        from .pasztell_uveg import tile
        return tile(mark, tint, px, letter, name=name, logo=logo, style=icon_style())
    return _liquid.tile(mark, tint, px, letter, logo=logo)


def liquid_icon(icon):
    """A két áttetsző stílus a külső ikonokat is üvegcsempére teszi."""
    return styled_icon(icon) if uses_glass_tiles() else icon


def styled_icon(icon: QIcon) -> QIcon:
    """Egy kész ikon a most beállított stílusban: a csempék újrarajzolva, a programok saját ikonja egyszínű
    üvegnél fehéren, üvegcsempére téve."""
    key = icon.cacheKey()
    if key in _tile_args:
        return mac_tile_icon(*_tile_args[key])
    if icon.isNull() or key in _tile_done or (icon_style() != "glass" and not uses_glass_tiles()):
        return icon
    cached = (key, icon_style(), page_icon("#ffffff"), is_dark())
    if cached not in _wrapped:
        if len(_wrapped) > 300:                          # a meghajtók ikonja időnként újra készül
            _wrapped.clear()
        if uses_glass_tiles():
            mark = icon.pixmap(128, 128)
            _wrapped[cached] = QIcon(_icon_tile(mark, "", "#56b9dc", 160, logo=True))
            _tile_done.add(_wrapped[cached].cacheKey())
            return _wrapped[cached]
        pm, p = _canvas()
        _glass_tile(p, 4, 2, 56)
        p.drawPixmap(15, 13, _one_color(icon.pixmap(34, 34), page_icon("#ffffff")))
        p.end()
        _wrapped[cached] = QIcon(pm)
    return _wrapped[cached]


_RIM = {"on": False}


def set_glass_rim(flag: bool):
    """Egyszínű üvegnél a kártyák pereme is megcsillan, mint az ikonoké."""
    _RIM["on"] = bool(flag)


def paint_bar_rim(widget, rect):
    """A fejléc és az oldalsáv pereme gyenge csillogásnál is látszik."""
    from PyQt6.QtGui import QLinearGradient
    if rect.width() < 8 or rect.height() < 8:
        return
    p = QPainter(widget)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    edge = QLinearGradient(rect.topLeft(), rect.bottomRight())
    edge.setColorAt(0, QColor(255, 255, 255, 238))
    edge.setColorAt(.45, QColor(183, 234, 255, 135))
    edge.setColorAt(.74, QColor(100, 189, 225, 160))
    edge.setColorAt(1, QColor(235, 255, 255, 225))
    p.setPen(QPen(QColor(192, 239, 255, 38), 3))
    p.drawRoundedRect(rect.adjusted(2.5, 2.5, -2.5, -2.5), 11.5, 11.5)
    if widget.underMouse() and getattr(widget, "follow_light", False):
        from PyQt6.QtGui import QCursor, QRadialGradient
        glow = QRadialGradient(widget.mapFromGlobal(QCursor.pos()).toPointF(), 106)
        glow.setColorAt(0, QColor(241, 255, 255, 240))
        glow.setColorAt(1, QColor(90, 231, 255, 0))
        p.setPen(QPen(glow, 4))
        p.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 12, 12)
    p.setPen(QPen(edge, 1.5))
    p.drawRoundedRect(rect.adjusted(.9, .9, -.9, -.9), 13.1, 13.1)
    p.end()


def paint_glass_rim(widget, radius: float = 14, inner=False):
    """Vékony üvegperem: két átellenes sarkán megtörik a fény, a bal felső sarokból halvány fény ömlik be.
    Világos témában, átlátszó üvegnél a csillogó perem. inner: egy másik üveglapon belüli kártya."""
    if paint_crystal(widget, radius=radius, inner=inner) or not _RIM["on"]:
        return
    from PyQt6.QtCore import QPointF, QRectF
    from PyQt6.QtGui import QLinearGradient, QPainterPath, QRadialGradient
    r = QRectF(widget.rect()).adjusted(0.9, 0.9, -0.9, -0.9)
    p = QPainter(widget)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    reach = min(260.0, max(r.width(), r.height()))
    for corner, alpha in ((r.topLeft(), 34), (r.bottomRight(), 20)):
        glow = QRadialGradient(corner, reach)
        glow.setColorAt(0, QColor(255, 255, 255, alpha))
        glow.setColorAt(1, QColor(255, 255, 255, 0))
        p.fillPath(path, glow)
    p.setBrush(Qt.BrushStyle.NoBrush)
    if _PANE:                                            # vastag, halvány belső perem, mint a másolás lapjain
        p.setPen(QPen(QColor(255, 255, 255, 30), 7))
        p.drawRoundedRect(r.adjusted(3.5, 3.5, -3.5, -3.5), radius - 3, radius - 3)
    edge = QLinearGradient(r.topLeft(), QPointF(r.right(), r.bottom()))
    for at, alpha in ((0, 250), (0.16, 150), (0.5, 62), (0.84, 130), (1, 235)):
        edge.setColorAt(at, QColor(255, 255, 255, alpha))
    p.setPen(QPen(edge, 1.7))
    p.drawPath(path)
    p.end()


_tab_icons = {}


TAB_ACTIVE, TAB_ACTIVE_INK = "#12B5C4", "#06262B"      # az aktív fül a grafikonok türkize, sötét felirattal


def tab_ink(checked=False) -> str:
    """Egy fejlécfül feliratának és egyszínű ikonjának színe."""
    if uses_glass_tiles():
        return "#ffffff" if checked or on_dark() else "#102f46"
    return TAB_ACTIVE_INK if checked else page_icon("#FFFFFF" if on_dark() else "#2B323A")


def paint_glass_tab(p, rect, checked=False, hover=False):
    """Egy fejlécfül háttere: az aktív türkiz, a többi teljesen átlátszó, csak vékony üvegpereme van."""
    from PyQt6.QtCore import QPointF, QRectF
    from PyQt6.QtGui import QLinearGradient, QPainterPath
    r = QRectF(rect).adjusted(0.9, 0.9, -0.9, -0.9)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(r, 9, 9)
    if uses_glass_tiles():
        p.fillPath(path, _liquid.tab_surface(on_dark(), checked, hover))
    elif checked:
        p.fillPath(path, QColor(TAB_ACTIVE))
    elif hover:
        p.fillPath(path, QColor(255, 255, 255, 40 if on_dark() else 110))
    edge = QLinearGradient(r.topLeft(), QPointF(r.right(), r.bottom()))
    for at, alpha in ((0, 235), (0.3, 120), (0.55, 70), (0.8, 120), (1, 215)):
        edge.setColorAt(at, QColor(255, 255, 255, alpha))
    p.setPen(QPen(edge, 1.5))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)


def one_color_icon(icon: QIcon, size: int, color: str = "") -> QPixmap:
    """Egy program vagy weblap ikonja egyetlen színnel, mint az egyszínű üvegcsempéken."""
    color = color or page_icon("#ffffff")
    key = (icon.cacheKey(), size, color)
    if key not in _tab_icons:
        if len(_tab_icons) > 200:
            _tab_icons.clear()
        _tab_icons[key] = _one_color(icon.pixmap(size, size), color)
    return _tab_icons[key]


def _one_color(pm: QPixmap, color: str) -> QPixmap:
    """Az ikon egyetlen színnel: a világosabb részei teltebbek, így a rajzolata megmarad."""
    from PyQt6.QtGui import QImage
    img = pm.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    own = QColor(color)
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            if c.alpha():
                light = (c.red() * 30 + c.green() * 59 + c.blue() * 11) / 25500
                img.setPixelColor(x, y, QColor(own.red(), own.green(), own.blue(),
                                               round(c.alpha() * (0.35 + 0.65 * light))))
    out = QPixmap.fromImage(img)
    out.setDevicePixelRatio(pm.devicePixelRatio())
    return out


def _glass_tile(p, x, y, sz):
    """Áttetsző, füstös üveglap vékony, sarkosan megcsillanó peremmel."""
    from PyQt6.QtCore import QPointF
    from PyQt6.QtGui import QLinearGradient, QRadialGradient
    path = squircle_path(x, y, sz)
    body = QLinearGradient(QPointF(x, y), QPointF(x, y + sz))
    body.setColorAt(0, QColor(16, 20, 26, 70 if is_dark() else 150))
    body.setColorAt(1, QColor(16, 20, 26, 110 if is_dark() else 185))
    p.fillPath(path, body)
    for cx, cy, size, alpha in ((x + sz * 0.22, y + sz * 0.1, 0.75, 70), (x + sz * 0.85, y + sz, 0.6, 46)):
        glow = QRadialGradient(QPointF(cx, cy), sz * size)
        glow.setColorAt(0, QColor(255, 255, 255, alpha))
        glow.setColorAt(1, QColor(255, 255, 255, 0))
        p.fillPath(path, glow)
    edge = QLinearGradient(QPointF(x, y), QPointF(x + sz, y + sz))
    for at, alpha in ((0, 235), (0.3, 120), (0.55, 60), (0.8, 120), (1, 215)):
        edge.setColorAt(at, QColor(255, 255, 255, alpha))
    p.setPen(QPen(edge, 1.7))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(squircle_path(x + 0.9, y + 0.9, sz - 1.8))


def _faded_glyph(pm: QPixmap) -> QPixmap:
    """A jel felül telt, lefelé kissé áttűnik, mint a fényt áteresztő üvegen."""
    from PyQt6.QtCore import QPointF
    from PyQt6.QtGui import QLinearGradient
    out = QPixmap(pm)
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    fade = QLinearGradient(QPointF(0, 0), QPointF(0, out.height()))
    fade.setColorAt(0, QColor(0, 0, 0, 255))
    fade.setColorAt(0.45, QColor(0, 0, 0, 250))
    fade.setColorAt(1, QColor(0, 0, 0, 165))
    p.fillRect(out.rect(), fade)
    p.end()
    return out


def _mono_tile(glyph: QPixmap, letter: str) -> QIcon:
    if glyph is None:
        glyph = QPixmap(56, 56)
        glyph.fill(Qt.GlobalColor.transparent)
        q = QPainter(glyph)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = QFont()
        f.setBold(True)
        f.setPixelSize(30)
        q.setFont(f)
        q.setPen(QColor(page_icon("#ffffff")))
        q.drawText(glyph.rect(), Qt.AlignmentFlag.AlignCenter, (letter or "?")[:2])
        q.end()
    pm, p = _canvas()
    _glass_tile(p, 4, 2, 56)
    p.drawPixmap(4 + (56 - glyph.width()) // 2, 2 + (56 - glyph.height()) // 2, _faded_glyph(glyph))
    p.end()
    return QIcon(pm)


def mac_tile_icon(glyph: str = None, color: str = "#0A7CFF", letter: str = None, fallback=None,
                  glass: bool = None) -> QIcon:
    """Modern, Mac-stílusú csempe: színátmenet, finom árnyék és fény, fehér jel vagy betű.
    Üveg módban áttetsző, színezett „üveglap” fényes peremmel."""
    style = icon_style()
    if uses_glass_tiles() and glass is None:
        key = (style, glyph, color, letter)
        if key not in _tile_cache:
            mark = lucide_pixmap(glyph, 160, "#ffffff", 1.75 if style in PASTEL_STYLES else 2.2, raw=True) if glyph else None
            if mark is None and not letter:
                return fallback() if fallback else QIcon()
            icon = QIcon(_icon_tile(mark, glyph or "", color, 192, letter))
            _tile_cache[key] = icon
            _tile_args[icon.cacheKey()] = (glyph, color, letter)
        return _tile_cache[key]
    mono = glass is None and style == "glass"
    glass = style == "tinted" if glass is None else glass
    key = (glyph, color, (letter or "")[:2], bool(glass)) + ((page_icon("#ffffff"), is_dark()) if mono else ())
    if key in _tile_cache:                               # a bal sáv 3 mp-enként újraépül: ne rajzolja újra
        return _tile_cache[key]
    from PyQt6.QtGui import QLinearGradient
    from PyQt6.QtCore import QPointF
    pm_glyph = lucide_pixmap(glyph, 34, page_icon("#ffffff") if mono else "#FFFFFF", 2.1, raw=True) if glyph else None
    if glyph and pm_glyph is None and letter is None:
        return fallback() if fallback else QIcon()
    if mono:
        icon = _tile_cache[key] = _mono_tile(pm_glyph, letter)
        _tile_args[icon.cacheKey()] = (glyph, color, letter)
        return icon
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
    _tile_args[icon.cacheKey()] = (glyph, color, letter)
    return icon


def badge_icon(base: QIcon, count: int) -> QIcon:
    if not count:
        return base
    pm = styled_icon(base).pixmap(64, 64)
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
    icon = QIcon(pm)
    if len(_tile_done) > 2000:
        _tile_done.clear()
    _tile_done.add(icon.cacheKey())
    return icon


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
