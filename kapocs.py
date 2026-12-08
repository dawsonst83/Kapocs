#!/usr/bin/env python3
"""
Kapocs – csevegés és fájlküldés egy ablakban, Linuxra.
Created by Pezo & Claude

Csak hivatalos Arch/CachyOS csomagokat használ:
    sudo pacman -S --needed python-pyqt6 python-pyqt6-webengine magic-wormhole openssl

Az ablak bal szélén három ikon van:
  1. Messenger – a Facebook Messenger saját ablakban
       - tartós bejelentkezés (saját, elkülönített böngészőprofil)
       - asztali értesítések; rákattintva a megfelelő csevegés nyílik meg
       - olvasatlan üzenetek száma a tálcaikonon
       - külső linkek a rendes böngésződben nyílnak meg
       - mikrofon/kamera hívásokhoz – csak a saját szolgáltatás oldalai kaphatják meg
  2. Távoli küldés – Magic Wormhole: fájl vagy mappa bárhová, interneten is,
       titkosítva, méretkorlát nélkül. A küldő kap egy kódot
       (pl. 7-crossover-clockwork), a fogadó ezt írja be a saját Kapocsában.
  3. Közeli eszközök – LocalSend-kompatibilis küldés és fogadás a közös wifin
       (telefonok, gépek a LocalSend appal vagy egy másik Kapoccsal), kód nélkül,
       titkosított (HTTPS) kapcsolaton. A tűzfalon az 53317-es TCP/UDP port kell.

Egyéb: bezáráskor a tálcára kerül (kilépés: tálcaikon menü vagy Ctrl+Q),
Beállítások: Ctrl+, – billentyűk: Ctrl+R / F5 újratöltés, Ctrl +/-/0 nagyítás,
Ctrl+Shift+K fájl küldése, Ctrl+Shift+F fogadás kóddal, Ctrl+Shift+L közeli
eszközök, F1 névjegy.
Indítás a háttérben (pl. automatikus indításhoz):  kapocs --hidden
"""
import hashlib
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
                          QProcessEnvironment, QObject, QTimer, pyqtSignal, QFile, QMimeData)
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
APP_VERSION = "1.4"
APP_AUTHORS = "Pezo & Claude"
AUTOSTART_FILE = os.path.expanduser(f"~/.config/autostart/{APP_ID}.desktop")
DATA_DIR = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"),
                        APP_ID)

# Szolgáltatások: a "domains" listán kívüli linkek a rendes böngészőben nyílnak meg,
# és csak ezek az oldalak kaphatnak értesítési / mikrofon / kamera engedélyt.
SERVICES = [
    dict(key="messenger", name="Messenger",
         url="https://www.facebook.com/messages/",
         domains=("facebook.com", "messenger.com"),
         color="#0a7cff"),
    # További szolgáltatás ide vehető fel ugyanígy; mindegyik kap egy ikont a bal sávon.
]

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


def open_external(url: QUrl):
    real = redirect_target(url) or url
    if real.scheme() in ("http", "https", "mailto"):
        QDesktopServices.openUrl(real)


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


def downloads_dir() -> str:
    try:
        d = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
    except Exception:
        d = ""
    return d or os.path.expanduser("~")


def save_dir() -> str:
    """A kapott fájlok mappája (Beállítások → Mentési mappa); alapból a Letöltések."""
    d = str(QSettings(APP_ID, APP_ID).value("save/dir", "") or "").strip()
    return os.path.expanduser(d) if d else downloads_dir()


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


# ---------------------------------------------------------------- meghajtók
_SKIP_FS = {"tmpfs", "devtmpfs", "overlay", "squashfs", "proc", "sysfs", "efivarfs", "ramfs",
            "autofs", "devpts", "cgroup", "cgroup2", "securityfs", "pstore", "bpf", "tracefs",
            "debugfs", "configfs", "fusectl", "mqueue", "hugetlbfs", "nsfs", "binfmt_misc",
            "fuse.portal", "fuse.gvfsd-fuse", "fuse.xdg-document-portal", "zram"}
_SKIP_PREFIX = ("/boot", "/efi", "/snap", "/var", "/tmp", "/run/user", "/proc", "/sys", "/dev",
                "/srv", "/opt", "/root", "/usr", "/home")
HOME_KEY = "~"


class Drive:
    """Egy meghajtó (vagy a saját mappa) a bal sávhoz és a fájlkezelőhöz."""
    def __init__(self, key, path, label, mounted=True, total=0, free=0):
        self.key, self.path, self.label, self.mounted = key, path, label, mounted
        self.total, self.free = total, free

    @property
    def letter(self) -> str:
        for ch in self.label:
            if ch.isalnum():
                return ch.upper()
        return "?"

    def describe(self) -> str:
        if not self.mounted:
            return f"{self.label} – nincs csatolva ({self.path})"
        extra = f"  •  {human_size(self.free)} szabad / {human_size(self.total)}" if self.total else ""
        return f"{self.label}  –  {self.path}{extra}"


def mounted_drives() -> list:
    """A csatolt, valódi meghajtók (rendszer és külsők); a btrfs-alkötetek egybe számítva."""
    from PyQt6.QtCore import QStorageInfo
    home = os.path.expanduser("~")
    try:
        hs = os.statvfs(home)
        home_total, home_free = hs.f_blocks * hs.f_frsize, hs.f_bavail * hs.f_frsize
    except OSError:
        home_total = home_free = 0
    out = [Drive(HOME_KEY, home, "Saját mappa", True, home_total, home_free)]
    seen = {}
    for st in QStorageInfo.mountedVolumes():
        try:
            if not (st.isValid() and st.isReady()):
                continue
            root = st.rootPath()
            fs = bytes(st.fileSystemType()).decode(errors="ignore")
            dev = bytes(st.device()).decode(errors="ignore")
        except Exception:
            continue
        if fs in _SKIP_FS or fs.startswith("fuse.") and "gvfs" in fs:
            continue
        if root != "/" and root.startswith(_SKIP_PREFIX):
            continue
        prev = seen.get(dev)
        if prev is not None and len(prev.path) <= len(root):
            continue                       # ugyanaz az eszköz rövidebb úton már megvan
        name = (st.name() or "").strip()
        label = ("Rendszer" if root == "/" else name or os.path.basename(root.rstrip("/")) or root)
        d = Drive(root, root, label, True, st.bytesTotal(), st.bytesAvailable())
        if prev is not None:
            out.remove(prev)
        seen[dev] = d
        out.append(d)
    return out


def drive_color(key: str) -> str:
    pal = ("#2563EB", "#DC2626", "#D97706", "#059669", "#DB2777", "#0891B2", "#65A30D", "#9333EA")
    return pal[int(hashlib.md5(key.encode()).hexdigest(), 16) % len(pal)]


def draw_drive_icon(letter: str, color: str, home=False) -> QIcon:
    """Lekerekített négyzet nagy betűvel (a kör alakú ikonoktól jól elüt)."""
    pm, p = _canvas()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(4, 4, 56, 56, 14, 14)
    if home:
        p.setBrush(QColor("white"))
        p.drawPolygon(QPolygon([QPoint(32, 14), QPoint(50, 30), QPoint(14, 30)]))
        p.drawRect(19, 30, 26, 19)
        p.setBrush(QColor(color))
        p.drawRect(28, 37, 8, 12)
    else:
        f = QFont()
        f.setBold(True)
        f.setPixelSize(36)
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, letter)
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


# ================================================================ LocalSend – protokoll (Qt nélkül)
# Leírás: https://github.com/localsend/protocol  (v2)
LS_PORT = 53317
LS_GROUP = "224.0.0.167"
LS_VERSION = "2.1"
LS_API = "/api/localsend/v2"
LS_CHUNK = 256 * 1024
LS_ACCEPT_TIMEOUT = 60          # ennyi mp-ig vár a felhasználó döntésére


class _Abort(Exception):
    pass


def safe_parts(name):
    """A küldő által megadott fájlnévből biztonságos útvonal-darabok (nincs '..', nincs abszolút út)."""
    parts = []
    for p in re.split(r"[\\/]+", str(name or "")):
        p = re.sub(r"[\x00-\x1f]", "", p).strip()
        if p in ("", ".", ".."):
            continue
        parts.append(p[:200])
    return parts or None


def ensure_cert(directory: str):
    """Saját, önaláírt tanúsítvány a HTTPS-hez (egyszer jön létre). (cert, kulcs, ujjlenyomat) vagy None."""
    crt = os.path.join(directory, "cert.pem")
    key = os.path.join(directory, "key.pem")
    try:
        if not (os.path.exists(crt) and os.path.exists(key)):
            if not shutil.which("openssl"):
                return None
            os.makedirs(directory, mode=0o700, exist_ok=True)
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                            "-keyout", key, "-out", crt, "-days", "3650",
                            "-subj", "/CN=Kapocs"],
                           check=True, capture_output=True, timeout=60)
            os.chmod(key, 0o600)
        with open(crt, encoding="ascii") as f:
            der = ssl.PEM_cert_to_DER_cert(f.read())
        return crt, key, hashlib.sha256(der).hexdigest().upper()
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def local_ipv4():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))     # nem küld semmit, csak útvonalat választ
        ip = s.getsockname()[0]
        return None if ip.startswith("127.") else ip
    except OSError:
        return None
    finally:
        s.close()


class LSDevice:
    def __init__(self, info: dict, ip: str):
        info = info if isinstance(info, dict) else {}
        self.ip = ip
        self.alias = str(info.get("alias") or ip)[:80]
        self.version = str(info.get("version") or "")
        self.model = str(info.get("deviceModel") or "")[:80]
        self.type = str(info.get("deviceType") or "desktop")
        self.fingerprint = str(info.get("fingerprint") or ip)
        try:
            self.port = int(info.get("port") or LS_PORT)
        except (TypeError, ValueError):
            self.port = LS_PORT
        proto = info.get("protocol")
        self.protocol = proto if proto in ("http", "https") else "https"
        self.last_seen = time.time()

    def describe(self) -> str:
        kind = {"mobile": "telefon", "desktop": "számítógép", "web": "böngésző",
                "headless": "eszköz", "server": "szerver"}.get(self.type, "eszköz")
        return f"{self.model or kind}  •  {self.ip}"


def ls_connection(dev: LSDevice, timeout: float):
    if dev.protocol == "https":
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE          # a LocalSend önaláírt tanúsítványokat használ
        return http.client.HTTPSConnection(dev.ip, dev.port, timeout=timeout, context=ctx)
    return http.client.HTTPConnection(dev.ip, dev.port, timeout=timeout)


def ls_http_json(dev, method, path, obj=None, timeout=5.0):
    """Egy JSON kérés; (státusz, válasz-JSON) vagy (None, None), ha nem érhető el."""
    conn = ls_connection(dev, timeout)
    try:
        body = json.dumps(obj).encode() if obj is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        data = resp.read(2 * 1024 * 1024)
        try:
            parsed = json.loads(data.decode("utf-8")) if data else None
        except (ValueError, UnicodeDecodeError):
            parsed = None
        return resp.status, parsed
    except (OSError, http.client.HTTPException, ssl.SSLError):
        return None, None
    finally:
        conn.close()


def _file_item(full: str, name: str) -> dict:
    st = os.stat(full)
    return dict(name=name, size=st.st_size,
                type=mimetypes.guess_type(full)[0] or "application/octet-stream",
                open=lambda full=full: open(full, "rb"),
                metadata={"modified": datetime.fromtimestamp(st.st_mtime, timezone.utc)
                          .isoformat().replace("+00:00", "Z")})


def ls_items_from_paths(paths) -> list:
    """Fájlok és mappák listájából küldhető elemek; a mappák a relatív útvonalukkal mennek."""
    items = []
    for p in paths:
        p = os.path.abspath(p)
        if os.path.isdir(p):
            base = os.path.basename(os.path.normpath(p)) or "mappa"
            for root, dirs, files in os.walk(p):
                dirs.sort()
                for fn in sorted(files):
                    full = os.path.join(root, fn)
                    if os.path.isfile(full):
                        rel = os.path.relpath(full, p).replace(os.sep, "/")
                        items.append(_file_item(full, f"{base}/{rel}"))
        elif os.path.isfile(p):
            items.append(_file_item(p, os.path.basename(p)))
    return items


def ls_text_item(text: str) -> dict:
    data = text.encode("utf-8")
    return dict(name=f"{uuid.uuid4().hex[:8]}.txt", size=len(data), type="text/plain",
                preview=text, open=lambda: io.BytesIO(data))


class LSRequest:
    """Bejövő küldési kérés, amiről a felhasználó dönt."""
    def __init__(self, sender: LSDevice, items: list):
        self.sender, self.items = sender, items
        self.total = sum(i["size"] for i in items)
        self.accepted = False
        self.trust = False              # a felhasználó bepipálta: „mindig fogadd el”
        self.verified = False           # a küldő tanúsítványa egyezik az ujjlenyomatával
        self.event = threading.Event()


class LSSession:
    def __init__(self, sid, ip, sender, items, tmp):
        self.sid, self.ip, self.sender, self.tmp = sid, ip, sender, tmp
        self.items = {i["key"]: i for i in items}
        self.tokens = {}
        self.total = sum(i["size"] for i in items)
        self.done = set()
        self.done_bytes = {}
        self.results = []
        self.top_map = {}
        self.activity = time.time()
        self.started = time.time()
        self.last_emit = 0.0
        self.closed = False
        self.cancelled = False

    def received(self) -> int:
        return sum(self.done_bytes.values())


class _LSServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        pass                                   # megszakadt kapcsolatok: nem kell zaj


class _LSHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Kapocs"

    def setup(self):
        self.request.settimeout(60)
        if isinstance(self.request, ssl.SSLSocket):
            self.request.do_handshake()
        super().setup()

    def log_message(self, *args):
        pass

    def _reply(self, code, obj=None):
        body = json.dumps(obj).encode() if obj is not None else b""
        self.send_response(code)
        if obj is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _json_body(self, limit):
        n = int(self.headers.get("Content-Length") or 0)
        if n < 0 or n > limit:
            raise ValueError("túl nagy kérés")
        return json.loads(self.rfile.read(n).decode("utf-8")) if n else {}

    def do_GET(self):
        path = urlsplit(self.path).path.rstrip("/")
        if path.endswith("/info") and "/api/localsend/" in path:
            self._reply(200, self.server.core.info(full=False))
        else:
            self._reply(404)

    def do_POST(self):
        core = self.server.core
        u = urlsplit(self.path)
        path = u.path.rstrip("/")
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        ip = self.client_address[0]
        try:
            if path.endswith("/register") and "/api/localsend/" in path:
                core._add_device(self._json_body(64 * 1024), ip)
                self._reply(200, core.info(full=False))
            elif path == LS_API + "/prepare-upload":
                code, obj = core._prepare(self._json_body(4 * 1024 * 1024), ip, q.get("pin"))
                self._reply(code, obj)
            elif path == LS_API + "/upload":
                code = core._upload(self, q, ip)
                if code != 200:
                    self.close_connection = True
                self._reply(code)
            elif path == LS_API + "/cancel":
                core._cancel_remote(q.get("sessionId"), ip)
                self._reply(200)
            else:
                self._reply(404)
        except (ValueError, KeyError, TypeError, AttributeError):
            self.close_connection = True
            self._reply(400)


class LocalSendCore:
    """LocalSend v2 kompatibilis küldő/fogadó. A felület felé az `events` objektumon
    keresztül jelez (device, devices_cleared, status, incoming, text, recv_started,
    recv_progress, recv_done, scan_done); ezek másik szálról hívódnak."""

    def __init__(self, alias, download_dir, data_dir, events, port=LS_PORT,
                 multicast=True, force_http=False):
        self.alias = alias
        self.download_dir = download_dir
        self.data_dir = data_dir
        self.ev = events
        self.port = port
        self.multicast = multicast
        self.force_http = force_http
        self.devices = {}
        self.lock = threading.RLock()
        self.session = None
        self.pending = False
        self.running = False
        self.httpd = None
        self.udp = None
        self.protocol = "http"
        self.fingerprint = uuid.uuid4().hex
        self.server_ok = False
        self.trusted = set()            # megbízható eszközök ujjlenyomatai (nagybetűvel)

    # --- adatok rólunk
    def info(self, full=True) -> dict:
        d = dict(alias=self.alias, version=LS_VERSION, deviceModel="Linux",
                 deviceType="desktop", fingerprint=self.fingerprint, download=False)
        if full:
            d.update(port=self.port, protocol=self.protocol)
        return d

    # --- indítás / leállítás
    def start(self):
        self.running = True
        cert = None if self.force_http else ensure_cert(os.path.join(self.data_dir, "localsend"))
        if cert:
            self.protocol, self.fingerprint = "https", cert[2]
        try:
            srv = _LSServer(("0.0.0.0", self.port), _LSHandler)
            srv.core = self
            if cert:
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                ctx.load_cert_chain(cert[0], cert[1])
                srv.socket = ctx.wrap_socket(srv.socket, server_side=True,
                                             do_handshake_on_connect=False)
            self.httpd = srv
            threading.Thread(target=srv.serve_forever, name="ls-http", daemon=True).start()
            self.server_ok = True
            self.ev.status("Fogadásra kész" + (" (titkosított kapcsolat)" if cert else ""))
        except OSError as e:
            self.server_ok = False
            busy = getattr(e, "errno", None) == 98
            self.ev.status("⚠ Az 53317-es port foglalt – fut a LocalSend program is? "
                           "Amíg az fut, ide nem érkezhet fájl." if busy
                           else f"⚠ A fogadás nem indult el: {e}")
        if self.multicast:
            threading.Thread(target=self._udp_loop, name="ls-udp", daemon=True).start()
            self.announce()

    def stop(self):
        self.running = False
        s = self.session
        if s:
            s.cancelled = True
            self._close_session(s, False, "A program leállt.")
        if self.httpd:
            try:
                self.httpd.shutdown()
                self.httpd.server_close()
            except OSError:
                pass
            self.httpd = None
        if self.udp:
            try:
                self.udp.close()
            except OSError:
                pass
            self.udp = None

    # --- eszközkeresés
    def _add_device(self, info, ip):
        if not isinstance(info, dict) or info.get("fingerprint") == self.fingerprint:
            return None
        dev = LSDevice(info, ip)
        with self.lock:
            self.devices[dev.fingerprint] = dev
        self.ev.device(dev)
        return dev

    def _udp_loop(self):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                except OSError:
                    pass
            sock.bind(("", LS_PORT))
            mreq = struct.pack("4s4s", socket.inet_aton(LS_GROUP), socket.inet_aton("0.0.0.0"))
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
            sock.settimeout(1.0)
        except OSError as e:
            self.ev.status(f"⚠ Az automatikus eszközkeresés nem indult el ({e}). "
                           "A „Keresés újra” gomb a hálózat végigpróbálásával még működhet.")
            return
        self.udp = sock
        while self.running:
            try:
                data, addr = sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                msg = json.loads(data.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue
            dev = self._add_device(msg, addr[0])
            if dev and (msg.get("announce") or msg.get("announcement")):
                threading.Thread(target=self._answer, args=(dev,), daemon=True).start()

    def _answer(self, dev):
        st, _ = ls_http_json(dev, "POST", LS_API + "/register", self.info(), timeout=3)
        if st is None:
            self._send_udp(False)

    def _send_udp(self, announce: bool):
        msg = dict(self.info(), announce=announce, announcement=announce)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        try:
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
            s.sendto(json.dumps(msg).encode(), (LS_GROUP, LS_PORT))
        except OSError:
            pass
        finally:
            s.close()

    def announce(self):
        def run():
            for delay in (0, 0.6, 2.0):
                time.sleep(delay)
                if not self.running:
                    return
                self._send_udp(True)
        threading.Thread(target=run, daemon=True).start()

    def refresh(self):
        """Lista törlése, újra bejelentkezés; ha 3 mp alatt senki sem jelentkezik, végigpróbálja a hálózatot."""
        with self.lock:
            self.devices.clear()
        self.ev.devices_cleared()
        if self.multicast:
            self.announce()

        def later():
            time.sleep(3 if self.multicast else 0)
            if self.running and not self.devices:
                self._scan()
            self.ev.scan_done()
        threading.Thread(target=later, daemon=True).start()

    def _scan(self):
        ip = local_ipv4()
        if not ip:
            return
        base = ip.rsplit(".", 1)[0]
        targets = [f"{base}.{i}" for i in range(1, 255) if f"{base}.{i}" != ip]

        def probe(target):
            for proto in ("https", "http"):
                if not self.running:
                    return
                dev = LSDevice({"protocol": proto, "port": LS_PORT}, target)
                st, obj = ls_http_json(dev, "POST", LS_API + "/register", self.info(), timeout=1.5)
                if st == 200 and isinstance(obj, dict):
                    self._add_device(dict(obj, protocol=proto, port=LS_PORT), target)
                    return
                if st is not None:
                    return
        with ThreadPoolExecutor(max_workers=48) as ex:
            list(ex.map(probe, targets))

    # --- fogadás
    def _verify_sender(self, sender: LSDevice, ip: str) -> bool:
        """Visszakapcsolódik a küldő saját HTTPS-szerverére (arra az IP-re, ahonnan a kérés
        jött), és megnézi, hogy a tanúsítványa tényleg a bemondott ujjlenyomatú-e.
        Így egy másik eszköz nem adhatja ki magát a te telefonodnak."""
        fp = str(sender.fingerprint or "").upper()
        if sender.protocol != "https" or not re.fullmatch(r"[0-9A-F]{64}", fp):
            return False
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        try:
            with socket.create_connection((ip, sender.port), timeout=3) as raw:
                with ctx.wrap_socket(raw) as tls:
                    der = tls.getpeercert(binary_form=True)
        except (OSError, ssl.SSLError):
            return False
        return bool(der) and secrets.compare_digest(hashlib.sha256(der).hexdigest().upper(), fp)

    def _prepare(self, body, ip, pin):
        info = body.get("info") or {}
        files = body.get("files")
        if not isinstance(files, dict) or not files:
            return 400, None
        sender = self._add_device(info, ip) or LSDevice(info, ip)
        with self.lock:
            s = self.session
            if self.pending:
                return 409, None
            if s and not s.closed:
                if time.time() - s.activity < 300:
                    return 409, None
                self._close_session(s, False, "Megszakadt (időtúllépés).")
            self.pending = True
        try:
            items = []
            for key, f in files.items():
                if not isinstance(f, dict):
                    return 400, None
                size = int(f.get("size") or 0)
                if size < 0:
                    return 400, None
                parts = safe_parts(f.get("fileName")) or [f"fajl-{len(items) + 1}"]
                items.append(dict(key=str(key), name="/".join(parts), parts=parts, size=size,
                                  type=str(f.get("fileType") or ""), preview=f.get("preview"),
                                  sha256=f.get("sha256"), metadata=f.get("metadata")))
            # Szöveges üzenet: a tartalma a preview-ban jön, fájlt nem kell átvinni.
            if (len(items) == 1 and items[0]["type"].startswith("text/")
                    and isinstance(items[0]["preview"], str) and items[0]["preview"]):
                self.ev.text(sender, items[0]["preview"])
                return 204, None
            req = LSRequest(sender, items)
            req.verified = self._verify_sender(sender, ip)
            auto = req.verified and str(sender.fingerprint).upper() in self.trusted
            if not auto and not self.ev.incoming(req):
                return 403, None
            if req.trust and req.verified:
                self.trusted.add(str(sender.fingerprint).upper())
                self.ev.trust_added(sender)
            try:
                os.makedirs(self.download_dir, exist_ok=True)
                tmp = tempfile.mkdtemp(prefix=".kapocs-kozeli-", dir=self.download_dir)
            except OSError:
                return 500, None
            s = LSSession(uuid.uuid4().hex, ip, sender, items, tmp)
            s.tokens = {i["key"]: secrets.token_hex(16) for i in items}
            with self.lock:
                self.session = s
        finally:
            with self.lock:
                self.pending = False
        self.ev.recv_started(s)
        return 200, {"sessionId": s.sid, "files": s.tokens}

    def _body_chunks(self, handler, length):
        if length is not None:
            left = length
            while left > 0:
                chunk = handler.rfile.read(min(LS_CHUNK, left))
                if not chunk:
                    raise _Abort()
                left -= len(chunk)
                yield chunk
            return
        # Transfer-Encoding: chunked
        while True:
            line = handler.rfile.readline(1024)
            if not line:
                raise _Abort()
            n = int(line.split(b";")[0].strip() or b"0", 16)
            if n == 0:
                handler.rfile.readline(1024)
                return
            left = n
            while left > 0:
                chunk = handler.rfile.read(min(LS_CHUNK, left))
                if not chunk:
                    raise _Abort()
                left -= len(chunk)
                yield chunk
            handler.rfile.readline(1024)

    def _upload(self, handler, q, ip):
        sid, fid, tok = q.get("sessionId"), q.get("fileId"), q.get("token")
        if not (sid and fid and tok):
            return 400
        with self.lock:
            s = self.session
        if not s or s.closed:
            return 403
        if s.sid != sid:
            return 409
        if s.ip != ip or s.tokens.get(fid) != tok or fid in s.done or fid not in s.items:
            return 403
        item = s.items[fid]
        cl = handler.headers.get("Content-Length")
        if cl is None and "chunked" not in (handler.headers.get("Transfer-Encoding") or "").lower():
            return 400
        length = int(cl) if cl is not None else None
        part = os.path.join(s.tmp, "resz-" + uuid.uuid4().hex)
        h = hashlib.sha256() if item.get("sha256") else None
        written = 0
        try:
            with open(part, "wb") as out:
                for chunk in self._body_chunks(handler, length):
                    if s.cancelled or s.closed or not self.running:
                        raise _Abort()
                    out.write(chunk)
                    if h:
                        h.update(chunk)
                    written += len(chunk)
                    s.done_bytes[fid] = written
                    now = time.time()
                    s.activity = now
                    if now - s.last_emit > 0.2:
                        s.last_emit = now
                        self.ev.recv_progress(s)
        except (_Abort, OSError, ValueError):
            try:
                os.remove(part)
            except OSError:
                pass
            return 500
        if length is not None and written != length:
            os.remove(part)
            return 400
        if h and h.hexdigest().lower() != str(item["sha256"]).lower():
            os.remove(part)
            return 422
        try:
            final = self._place(s, item, part)
        except OSError:
            return 500
        with self.lock:
            s.done.add(fid)
            s.results.append(final)
            complete = len(s.done) == len(s.items)
        self.ev.recv_progress(s)
        if complete:
            self._close_session(s, True, "")
        return 200

    def _place(self, s, item, part):
        parts = item["parts"]
        top = parts[0]
        with self.lock:
            if top not in s.top_map:
                s.top_map[top] = os.path.basename(unique_path(self.download_dir, top))
            name = s.top_map[top]
        final = os.path.join(self.download_dir, name, *parts[1:])
        os.makedirs(os.path.dirname(final), exist_ok=True)
        if os.path.lexists(final):
            final = unique_path(os.path.dirname(final), os.path.basename(final))
        os.replace(part, final)
        mod = (item.get("metadata") or {}).get("modified") if isinstance(item.get("metadata"), dict) else None
        if mod:
            try:
                ts = datetime.fromisoformat(str(mod).replace("Z", "+00:00")).timestamp()
                os.utime(final, (ts, ts))
            except (ValueError, OSError, OverflowError):
                pass
        return final

    def _close_session(self, s, ok, msg):
        with self.lock:
            if s.closed:
                return
            s.closed = True
            if self.session is s:
                self.session = None
        shutil.rmtree(s.tmp, ignore_errors=True)
        self.ev.recv_done(s, ok, msg)

    def _cancel_remote(self, sid, ip):
        s = self.session
        if s and s.sid == sid and s.ip == ip:
            s.cancelled = True
            self._close_session(s, False, "A küldő megszakította.")

    def cancel_incoming(self):
        s = self.session
        if s:
            s.cancelled = True
            self._close_session(s, False, "Megszakítottad.")


class LSSendJob:
    """Küldés egy eszközre. Az `events` objektum: state(str), progress(kész, összes),
    finished(ok, üzenet), need_pin(ismét) -> str|None. Másik szálon fut."""

    def __init__(self, core: LocalSendCore, dev: LSDevice, items: list, events):
        self.core, self.dev, self.items, self.ev = core, dev, items, events
        self.cancelled = False
        self.sid = None
        self._conn = None
        self.total = sum(i["size"] for i in items)

    def start(self):
        threading.Thread(target=self._run, name="ls-send", daemon=True).start()

    def cancel(self):
        self.cancelled = True
        conn = self._conn
        if conn is not None:
            try:
                conn.close()
            except OSError:
                pass

    def _send_cancel(self):
        if self.sid:
            ls_http_json(self.dev, "POST", f"{LS_API}/cancel?sessionId={quote(self.sid)}", timeout=3)

    def _run(self):
        try:
            ok, msg = self._do()
        except _Abort:
            self._send_cancel()
            ok, msg = False, "Megszakítva."
        except (OSError, http.client.HTTPException, ssl.SSLError) as e:
            if self.cancelled:
                self._send_cancel()
                ok, msg = False, "Megszakítva."
            else:
                ok, msg = False, ("A másik eszközön megszakították az átvitelt, "
                                  "vagy megszakadt a kapcsolat.")
        except Exception as e:                       # váratlan hiba se fagyassza le a kártyát
            ok, msg = False, f"Hiba: {e}"
        self.ev.finished(ok, msg)

    def _do(self):
        files, by_id = {}, {}
        for it in self.items:
            fid = uuid.uuid4().hex
            by_id[fid] = it
            files[fid] = {"id": fid, "fileName": it["name"], "size": it["size"],
                          "fileType": it["type"], "sha256": None,
                          "preview": it.get("preview"), "metadata": it.get("metadata")}
        self.ev.state("Várakozás, hogy a másik eszközön elfogadják…")
        pin, asked = None, False
        while True:
            if self.cancelled:
                raise _Abort()
            q = f"?pin={quote(pin)}" if pin else ""
            st, obj = ls_http_json(self.dev, "POST", LS_API + "/prepare-upload" + q,
                                   {"info": self.core.info(), "files": files},
                                   timeout=LS_ACCEPT_TIMEOUT + 60)
            if self.cancelled:
                raise _Abort()
            if st == 401:
                pin = self.ev.need_pin(asked)
                asked = True
                if not pin:
                    return False, "Mégse (PIN-kód kellett volna)."
                continue
            break
        if st is None:
            return False, "Az eszköz nem érhető el. Ugyanazon a wifin vagytok, és nyitva van rajta a LocalSend?"
        if st == 204:
            self.ev.progress(self.total, self.total)
            return True, "Kész – a másik eszköz megkapta."
        if st == 403:
            return False, "A másik eszközön elutasították."
        if st == 409:
            return False, "A másik eszköz épp egy másik átvitellel foglalt. Próbáld újra kicsit később."
        if st == 429:
            return False, "Túl sok próbálkozás. Várj egy kicsit."
        if st != 200 or not isinstance(obj, dict):
            return False, f"A másik eszköz hibát jelzett ({st})."
        self.sid = str(obj.get("sessionId") or "")
        tokens = obj.get("files") or {}
        if not tokens:
            self.ev.progress(self.total, self.total)
            return True, "Kész."
        done, last = 0, 0.0
        for fid, tok in tokens.items():
            it = by_id.get(fid)
            if it is None:
                continue
            self.ev.state(f"Küldés: {it['name']}")
            path = (f"{LS_API}/upload?sessionId={quote(self.sid)}&fileId={quote(fid)}"
                    f"&token={quote(str(tok))}")
            conn = ls_connection(self.dev, timeout=60)
            self._conn = conn
            try:
                conn.putrequest("POST", path)
                conn.putheader("Content-Type", "application/octet-stream")
                conn.putheader("Content-Length", str(it["size"]))
                conn.endheaders()
                left = it["size"]
                with it["open"]() as f:
                    while left > 0:
                        if self.cancelled:
                            raise _Abort()
                        chunk = f.read(min(LS_CHUNK, left))
                        if not chunk:
                            raise OSError("a fájl rövidebb lett küldés közben")
                        conn.send(chunk)
                        left -= len(chunk)
                        done += len(chunk)
                        now = time.time()
                        if now - last > 0.2:
                            last = now
                            self.ev.progress(done, self.total)
                resp = conn.getresponse()
                resp.read()
                status = resp.status
            finally:
                conn.close()
                self._conn = None
            if status != 200:
                return False, f"A másik eszköz hibát jelzett ({status})."
        self.ev.progress(self.total, self.total)
        return True, "Kész – a másik eszköz megkapta."


# ================================================================ szolgáltatás (Messenger)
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


# ================================================================ közös felületi elemek
def page_header(title: str, subtitle: str, lay: QVBoxLayout):
    t = QLabel(f"<h2 style='margin:0'>{title}</h2>")
    s = QLabel(subtitle)
    s.setWordWrap(True)
    s.setStyleSheet("color: palette(placeholder-text);")
    lay.addWidget(t)
    lay.addWidget(s)


def card_frame(w: QFrame):
    w.setFrameShape(QFrame.Shape.StyledPanel)
    w.setObjectName("card")
    w.setStyleSheet("QFrame#card { border: 1px solid palette(mid); border-radius: 8px; }")


class DropArea(QFrame):
    """Szaggatott keretes terület: ide lehet húzni, vagy rákattintva fájlt választani."""

    def __init__(self, text: str, on_drop, on_click=None, parent=None):
        super().__init__(parent)
        self.on_drop, self.on_click = on_drop, on_click
        self.setAcceptDrops(True)
        self.setMinimumHeight(110)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setObjectName("drop")
        self._style(False)
        lay = QVBoxLayout(self)
        lbl = QLabel(text)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setWordWrap(True)
        lay.addWidget(lbl)

    def _style(self, hot: bool):
        color = "palette(highlight)" if hot else "palette(mid)"
        self.setStyleSheet(f"QFrame#drop {{ border: 2px dashed {color}; border-radius: 10px; }}")

    def mousePressEvent(self, event):
        if self.on_click and event.button() == Qt.MouseButton.LeftButton:
            self.on_click()

    def dragEnterEvent(self, event):
        if local_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
            self._style(True)
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if local_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._style(False)

    def dropEvent(self, event):
        self._style(False)
        paths = local_paths_from_mime(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self.on_drop(paths)


class CardList(QScrollArea):
    """Görgethető lista az átvitelek kártyáinak (a legújabb felül)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        self.box = QVBoxLayout(inner)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.addStretch(1)
        self.setWidget(inner)
        self.hide()

    def add(self, card):
        self.box.insertWidget(0, card)
        card.destroyed.connect(self._update)
        self.show()

    def _update(self, *_):
        QTimer.singleShot(0, lambda: self.setVisible(self.box.count() > 1)
                          if not sip.isdeleted(self) else None)

    def cards(self):
        out = []
        for i in range(self.box.count()):
            w = self.box.itemAt(i).widget()
            if w is not None and not sip.isdeleted(w):
                out.append(w)
        return out


class SideButton(QToolButton):
    """Bal sávos ikon. Ha `on_drop` meg van adva, fájlt is lehet rá húzni."""

    def __init__(self, icon: QIcon, tooltip: str, on_drop=None, parent=None):
        super().__init__(parent)
        self.on_drop = on_drop
        self.setCheckable(True)
        self.setAutoRaise(True)
        self.setIcon(icon)
        self.setIconSize(QSize(32, 32))
        self.setFixedSize(44, 44)
        self.setToolTip(tooltip)
        self.setAcceptDrops(on_drop is not None)

    def dragEnterEvent(self, event):
        if self.on_drop and local_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        paths = local_paths_from_mime(event.mimeData())
        if paths and self.on_drop:
            event.acceptProposedAction()
            self.on_drop(paths)


def confirm(parent, text: str) -> bool:
    ans = QMessageBox.question(parent, APP_NAME, text,
                               QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                               QMessageBox.StandardButton.No)
    return ans == QMessageBox.StandardButton.Yes


# ================================================================ Távoli küldés (Wormhole)
class TransferCard(QFrame):
    """Egy wormhole-küldés vagy -fogadás kártyája: futtatja a 'wormhole' programot."""

    def __init__(self, ctrl, exe: str, mode: str, path: str = None, code: str = None):
        super().__init__()
        card_frame(self)
        self.ctrl, self.exe, self.mode = ctrl, exe, mode
        self.path, self.code = path, code
        self.buf = ""
        self.lines = deque(maxlen=12)
        self.tmpdir = None
        self.results = []
        self.cancelled = False
        self.ended = False
        self.downloads = save_dir()
        name = os.path.basename(os.path.normpath(path)) if path else ""

        lay = QVBoxLayout(self)
        head = QHBoxLayout()
        self.title = QLabel(f"<b>📤 Küldés:</b> {name}" if mode == "send"
                            else f"<b>📥 Fogadás</b> – kód: {code}")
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
            args = ["send", self.path]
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
            what = "Mappa" if m.group(1) == "directory" else "Fájl"
            self.status.setText(f"{what} fogadása: {m.group(3).strip()}")
            self.detail.setText(m.group(2).replace("bytes", "bájt"))
            return
        if re.match(r"(Sending|Receiving)\s*\(", line):
            self.status.setText("Átvitel folyamatban…" if self.mode == "receive"
                                else "Küldés folyamatban… A másik fél elfogadta.")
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
        self.status.setText("Add meg ezt a kódot a másik félnek:")
        self.hint.setText(
            "A kód már a vágólapon van: illeszd be a Messengerbe (Ctrl+V), és küldd el.\n"
            "Ő a Kapocsban a „Távoli küldés” oldalon írja be a Fogadás mezőbe.\n"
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
                    dest = unique_path(self.downloads, entry)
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
        self.bar.setRange(0, 100)
        self.bar.setValue(100)
        self.code_row.hide()
        self.hint.hide()
        self.close_btn.setText("Eltávolítás")
        if self.mode == "send":
            name = os.path.basename(os.path.normpath(self.path))
            self.status.setText("✅ Kész! A másik fél megkapta.")
            self.detail.setText(name)
            self.ctrl.notify("Fájl elküldve", name)
        else:
            names = ", ".join(os.path.basename(p) for p in self.results)
            self.status.setText(f"✅ Megérkezett ide: {short_path(self.downloads)}")
            self.detail.setText(names)
            self.open_btn.show()
            self.ctrl.notify("Fájl megérkezett", names)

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
        self.close_btn.setText("Eltávolítás")

    def _cleanup(self):
        if self.tmpdir and os.path.isdir(self.tmpdir):
            shutil.rmtree(self.tmpdir, ignore_errors=True)
        self.tmpdir = None

    def open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.downloads))

    # --- megszakítás / eltávolítás
    def running(self) -> bool:
        return self.proc.state() != QProcess.ProcessState.NotRunning and not self.ended

    def abort(self):
        self.cancelled = True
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


class RemotePage(QWidget):
    def __init__(self, ctrl, parent=None):
        super().__init__(parent)
        self.ctrl = ctrl
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        page_header("🌍 Távoli küldés",
                    "Fájl vagy mappa bárhová, interneten keresztül is – titkosítva, "
                    "méretkorlát nélkül. A másik fél egy kódot kap, azt írja be a saját Kapocsában.",
                    lay)

        self.warn = QLabel()
        self.warn.setWordWrap(True)
        self.warn.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.warn.setStyleSheet("color: #b45309;")
        lay.addWidget(self.warn)

        top = QHBoxLayout()
        send_box = QGroupBox("Küldés")
        sv = QVBoxLayout(send_box)
        self.drop = DropArea("📂  Húzd ide a fájlt vagy mappát\nvagy kattints a kiválasztáshoz",
                             on_drop=self._dropped, on_click=lambda: ctrl.send_path())
        sv.addWidget(self.drop)
        row = QHBoxLayout()
        b1 = QPushButton("Fájl kiválasztása…")
        b1.clicked.connect(lambda: ctrl.send_path())
        b2 = QPushButton("Mappa kiválasztása…")
        b2.clicked.connect(lambda: ctrl.send_path(folder=True))
        row.addWidget(b1)
        row.addWidget(b2)
        sv.addLayout(row)
        top.addWidget(send_box, 1)

        recv_box = QGroupBox("Fogadás")
        rv = QVBoxLayout(recv_box)
        rv.addWidget(QLabel("A kapott kód:"))
        self.code = QLineEdit()
        self.code.setPlaceholderText("például 7-crossover-clockwork")
        self.code.returnPressed.connect(self.receive)
        rv.addWidget(self.code)
        self.recv_btn = QPushButton("📥  Fogadás")
        self.recv_btn.clicked.connect(self.receive)
        rv.addWidget(self.recv_btn)
        self.code_err = QLabel()
        self.code_err.setWordWrap(True)
        self.code_err.setStyleSheet("color: #dc2626;")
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
        lay.addStretch(0)
        self.send_box, self.recv_box = send_box, recv_box
        self.refresh_state()

    def refresh_state(self):
        ok = bool(find_wormhole())
        self.warn.setVisible(not ok)
        self.warn.setText("⚠ A távoli küldéshez telepíteni kell a magic-wormhole csomagot. "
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

    def receive(self):
        code = extract_code(self.code.text())
        if not code:
            self.code_err.setText("Ez nem tűnik érvényes kódnak. Egy számmal kezdődik, utána "
                                  "kötőjellel elválasztott angol szavak jönnek.")
            self.code_err.show()
            return
        self.code_err.hide()
        self.code.clear()
        self.ctrl.start_receive(code)

    def prefill(self):
        if not self.code.text().strip():
            code = extract_code(QApplication.clipboard().text())
            if code:
                self.code.setText(code)

    def focus_receive(self):
        self.prefill()
        self.code.setFocus()
        self.code.selectAll()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_state()
        self.prefill()


# ================================================================ Közeli eszközök (LocalSend)
class LSBridge(QObject):
    """A LocalSend mag (másik szálak) és a felület összekötése Qt-jelzésekkel."""
    sig_device = pyqtSignal(object)
    sig_cleared = pyqtSignal()
    sig_status = pyqtSignal(str)
    sig_incoming = pyqtSignal(object)
    sig_text = pyqtSignal(object, str)
    sig_recv_started = pyqtSignal(object)
    sig_recv_progress = pyqtSignal(object)
    sig_recv_done = pyqtSignal(object, bool, str)
    sig_scan_done = pyqtSignal()
    sig_trust_added = pyqtSignal(object)

    def _emit(self, sig, *args):
        try:
            sig.emit(*args)
        except RuntimeError:          # kilépés közben a felület már törlődhetett
            pass

    def device(self, dev): self._emit(self.sig_device, dev)
    def devices_cleared(self): self._emit(self.sig_cleared)
    def status(self, text): self._emit(self.sig_status, text)
    def text(self, sender, text): self._emit(self.sig_text, sender, text)
    def recv_started(self, s): self._emit(self.sig_recv_started, s)
    def recv_progress(self, s): self._emit(self.sig_recv_progress, s)
    def recv_done(self, s, ok, msg): self._emit(self.sig_recv_done, s, ok, msg)
    def scan_done(self): self._emit(self.sig_scan_done)
    def trust_added(self, dev): self._emit(self.sig_trust_added, dev)

    def incoming(self, req) -> bool:
        self._emit(self.sig_incoming, req)
        req.event.wait(LS_ACCEPT_TIMEOUT + 5)
        return req.accepted


class PinRequest:
    def __init__(self, retry):
        self.retry, self.value, self.event = retry, None, threading.Event()


class LocalCard(QFrame):
    """Egy közeli küldés vagy fogadás kártyája. Küldésnél ez az LSSendJob eseménykezelője is."""
    sig_progress = pyqtSignal(object, object)
    sig_state = pyqtSignal(str)
    sig_finished = pyqtSignal(bool, str)
    sig_pin = pyqtSignal(object)

    def __init__(self, ctrl, mode: str, peer: str, summary: str, total: int):
        super().__init__()
        card_frame(self)
        self.ctrl, self.mode, self.total = ctrl, mode, total
        self.dest = save_dir()
        self.job = None
        self.session = None
        self.results = []
        self.ended = False
        self.t0 = time.time()

        lay = QVBoxLayout(self)
        head = QHBoxLayout()
        arrow = "📤 Küldés →" if mode == "send" else "📥 Fogadás ←"
        title = QLabel(f"<b>{arrow} {peer}</b>")
        title.setTextFormat(Qt.TextFormat.RichText)
        head.addWidget(title, 1)
        self.open_btn = QPushButton("Mappa megnyitása")
        self.open_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.dest)))
        self.open_btn.hide()
        self.close_btn = QPushButton("Mégse")
        self.close_btn.clicked.connect(self.remove)
        head.addWidget(self.open_btn)
        head.addWidget(self.close_btn)
        lay.addLayout(head)
        self.summary = QLabel(summary)
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)
        self.status = QLabel("Előkészítés…")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        lay.addWidget(self.bar)
        self.detail = QLabel()
        self.detail.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(self.detail)

        self.sig_progress.connect(self.on_progress)
        self.sig_state.connect(self.status.setText)
        self.sig_finished.connect(self.on_finished)
        self.sig_pin.connect(self._ask_pin)

    # --- LSSendJob események (másik szálról hívódnak)
    def _emit(self, sig, *args):
        try:
            sig.emit(*args)
        except RuntimeError:
            pass

    def progress(self, done, total): self._emit(self.sig_progress, done, total)
    def state(self, text): self._emit(self.sig_state, text)
    def finished(self, ok, msg): self._emit(self.sig_finished, ok, msg)

    def need_pin(self, retry):
        req = PinRequest(retry)
        self._emit(self.sig_pin, req)
        req.event.wait(300)
        return req.value

    def _ask_pin(self, req):
        text, ok = QInputDialog.getText(
            self.window(), APP_NAME,
            ("Hibás PIN-kód. Próbáld újra:" if req.retry
             else "A másik eszköz PIN-kódot kér. Add meg:"),
            QLineEdit.EchoMode.Normal, "")
        req.value = text.strip() if ok and text.strip() else None
        req.event.set()

    # --- megjelenítés
    def on_progress(self, done, total):
        total = total or self.total or 1
        if self.bar.maximum() == 0:
            self.bar.setRange(0, 1000)
            self.t0 = time.time()
        self.bar.setValue(int(1000 * min(done, total) / total))
        el = max(time.time() - self.t0, 0.001)
        speed = done / el
        txt = f"{human_size(done)} / {human_size(total)}"
        if done and done < total and el > 1:
            txt += f"  •  {human_size(speed)}/s  •  még kb. {human_time((total - done) / max(speed, 1))}"
        self.detail.setText(txt)

    def on_finished(self, ok, msg):
        if self.ended:
            return
        self.ended = True
        self.close_btn.setText("Eltávolítás")
        self.bar.setRange(0, 1000)
        if ok:
            self.bar.setValue(1000)
            if self.mode == "send":
                self.status.setText("✅ " + (msg or "Kész!"))
                self.ctrl.notify("Elküldve", self.summary.text())
            else:
                names = ", ".join(os.path.basename(p) for p in self.results[:5])
                if len(self.results) > 5:
                    names += f" … (+{len(self.results) - 5})"
                self.status.setText(f"✅ Megérkezett ide: {short_path(self.dest)}")
                self.detail.setText(names)
                self.open_btn.show()
                self.ctrl.notify("Fájl megérkezett", names)
        else:
            self.bar.setValue(0)
            self.status.setText("❌ " + msg)

    def running(self) -> bool:
        return not self.ended

    def abort(self):
        if self.ended:
            return
        if self.job is not None:
            self.job.cancel()
        elif self.session is not None and self.ctrl.ls_core is not None:
            self.ctrl.ls_core.cancel_incoming()
        self.on_finished(False, "Megszakítva.")

    def remove(self):
        if self.running() and not confirm(self.window(), "Megszakítod az átvitelt?"):
            return
        self.abort()
        self.deleteLater()


class DeviceList(QListWidget):
    """Eszközlista; egy eszközre közvetlenül rá lehet húzni a fájlokat."""

    def __init__(self, on_drop, parent=None):
        super().__init__(parent)
        self.on_drop = on_drop
        self.setAcceptDrops(True)
        self.setIconSize(QSize(36, 36))
        self.setSpacing(3)
        self.setMinimumHeight(150)

    def _item_at(self, event):
        return self.itemAt(event.position().toPoint())

    def dragEnterEvent(self, event):
        if local_paths_from_mime(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        item = self._item_at(event)
        if item is not None and local_paths_from_mime(event.mimeData()):
            self.setCurrentItem(item)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        item = self._item_at(event)
        paths = local_paths_from_mime(event.mimeData())
        if item is not None and paths:
            event.acceptProposedAction()
            self.on_drop(item.data(Qt.ItemDataRole.UserRole), paths)


class NearbyPage(QWidget):
    def __init__(self, ctrl, parent=None):
        super().__init__(parent)
        self.ctrl = ctrl
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(10)
        page_header("📡 Közeli eszközök",
                    "Küldés és fogadás a közös wifin lévő telefonokkal és gépekkel, kód nélkül, "
                    "titkosítva. A másik eszközön a LocalSend app (vagy egy másik Kapocs) "
                    "legyen megnyitva.", lay)

        row = QHBoxLayout()
        self.me = QLabel()
        self.me.setTextFormat(Qt.TextFormat.RichText)
        row.addWidget(self.me)
        row.addStretch(1)
        self.refresh_btn = QPushButton("🔄  Keresés újra")
        self.refresh_btn.clicked.connect(self.refresh)
        row.addWidget(self.refresh_btn)
        lay.addLayout(row)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(self.status)

        self.list = DeviceList(on_drop=self._drop_on_device)
        self.list.itemSelectionChanged.connect(self._update_buttons)
        self.list.itemDoubleClicked.connect(lambda _i: self.send_files())
        lay.addWidget(self.list, 2)
        self.empty = QLabel("Keresés… Ha nem jelenik meg semmi: nyisd meg a LocalSendet a másik "
                            "eszközön, és nézd meg, hogy ugyanazon a wifin vagytok-e.")
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(self.empty)

        btns = QHBoxLayout()
        self.b_files = QPushButton("📄  Fájlok küldése…")
        self.b_files.clicked.connect(self.send_files)
        self.b_folder = QPushButton("📁  Mappa küldése…")
        self.b_folder.clicked.connect(self.send_folder)
        self.b_text = QPushButton("💬  Szöveg küldése…")
        self.b_text.clicked.connect(self.send_text)
        for b in (self.b_files, self.b_folder, self.b_text):
            btns.addWidget(b)
        btns.addStretch(1)
        lay.addLayout(btns)
        tip = QLabel("Tipp: a fájlokat közvetlenül egy eszközre is ráhúzhatod a listában. "
                     "A kapott fájlok mentési helye a Beállításokban (Ctrl+,) állítható.")
        tip.setWordWrap(True)
        tip.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(tip)

        self.cards = CardList()
        lay.addWidget(self.cards, 3)
        self.set_alias(ctrl.ls_alias())
        self._update_buttons()

    def set_alias(self, alias):
        self.me.setText(f"Ez a gép így látszik: <b>{alias}</b>")

    def set_status(self, text):
        self.status.setText(text)

    def _icon_for(self, dev):
        names = (("smartphone", "phone", "pda") if dev.type == "mobile"
                 else ("computer", "computer-laptop", "video-display"))
        for n in names:
            ic = QIcon.fromTheme(n)
            if not ic.isNull():
                return ic
        sp = (QStyle.StandardPixmap.SP_DriveNetIcon if dev.type == "mobile"
              else QStyle.StandardPixmap.SP_ComputerIcon)
        return self.style().standardIcon(sp)

    def add_device(self, dev):
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == dev.fingerprint:
                it.setText(f"{dev.alias}\n{dev.describe()}")
                return
        it = QListWidgetItem(self._icon_for(dev), f"{dev.alias}\n{dev.describe()}")
        it.setData(Qt.ItemDataRole.UserRole, dev.fingerprint)
        self.list.addItem(it)
        self.empty.hide()
        if self.list.count() == 1:
            self.list.setCurrentItem(it)
        self._update_buttons()

    def clear_devices(self):
        self.list.clear()
        self.empty.show()
        self._update_buttons()

    def refresh(self):
        if self.ctrl.ls_core is None:
            return
        self.refresh_btn.setEnabled(False)
        self.empty.setText("Keresés…")
        self.ctrl.ls_core.refresh()

    def scan_done(self):
        self.refresh_btn.setEnabled(True)
        self.empty.setText("Nem található eszköz. Nyisd meg a LocalSendet a másik eszközön, "
                           "nézd meg, hogy ugyanazon a wifin vagytok-e, és hogy a tűzfal "
                           "engedi-e az 53317-es portot.")

    def selected_device(self):
        it = self.list.currentItem()
        core = self.ctrl.ls_core
        if it is None or core is None:
            return None
        return core.devices.get(it.data(Qt.ItemDataRole.UserRole))

    def _update_buttons(self):
        ok = self.list.currentItem() is not None and self.ctrl.ls_core is not None
        for b in (self.b_files, self.b_folder, self.b_text):
            b.setEnabled(ok)

    def _drop_on_device(self, fingerprint, paths):
        core = self.ctrl.ls_core
        dev = core.devices.get(fingerprint) if core else None
        if dev:
            self.ctrl.send_nearby(dev, paths)

    def send_files(self):
        dev = self.selected_device()
        if not dev:
            return
        paths, _ = QFileDialog.getOpenFileNames(self.window(), f"Fájlok küldése: {dev.alias}",
                                                os.path.expanduser("~"))
        if paths:
            self.ctrl.send_nearby(dev, paths)

    def send_folder(self):
        dev = self.selected_device()
        if not dev:
            return
        path = QFileDialog.getExistingDirectory(self.window(), f"Mappa küldése: {dev.alias}",
                                                os.path.expanduser("~"))
        if path:
            self.ctrl.send_nearby(dev, [path])

    def send_text(self):
        dev = self.selected_device()
        if not dev:
            return
        text, ok = QInputDialog.getMultiLineText(self.window(), f"Szöveg küldése: {dev.alias}",
                                                 "Az üzenet (például egy link vagy jegyzet):")
        if ok and text.strip():
            self.ctrl.send_nearby(dev, None, text=text)


# ================================================================ fájlkezelő
class FileOps(QObject):
    """Másolás/áthelyezés a háttérben, hogy a nagy fájloknál se fagyjon le az ablak."""
    sig_progress = pyqtSignal(str)
    sig_done = pyqtSignal(str)

    def run(self, paths, dest, move):
        threading.Thread(target=self._work, args=(list(paths), dest, move), daemon=True).start()

    def _emit(self, sig, text):
        try:
            sig.emit(text)
        except RuntimeError:
            pass

    def _work(self, paths, dest, move):
        verb = "Áthelyezés" if move else "Másolás"
        errors = 0
        for n, src in enumerate(paths, 1):
            self._emit(self.sig_progress, f"{verb}… ({n}/{len(paths)}) {os.path.basename(src)}")
            try:
                src_n = os.path.normpath(src)
                if os.path.normpath(dest) == src_n or os.path.normpath(dest).startswith(src_n + os.sep):
                    errors += 1                 # mappát önmagába nem lehet
                    continue
                target = unique_path(dest, os.path.basename(src_n))
                if move and os.path.dirname(src_n) == os.path.normpath(dest):
                    continue                    # ugyanoda áthelyezés: nincs teendő
                if move:
                    shutil.move(src_n, target)
                elif os.path.isdir(src_n) and not os.path.islink(src_n):
                    shutil.copytree(src_n, target, symlinks=True)
                else:
                    shutil.copy2(src_n, target, follow_symlinks=False)
            except (OSError, shutil.Error):
                errors += 1
        self._emit(self.sig_done, f"⚠ {verb}: {errors} elem nem sikerült." if errors
                   else f"✅ {verb} kész ({len(paths)} elem).")


class HuFileModel(QFileSystemModel):
    """Magyar oszlopfejlécek és méretek."""
    HEADERS = ("Név", "Méret", "Típus", "Módosítva")

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if (orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole
                and 0 <= section < len(self.HEADERS)):
            return self.HEADERS[section]
        return super().headerData(section, orientation, role)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and index.column() in (1, 3):
            if index.column() == 1:
                return "" if self.isDir(index) else human_size(self.size(index))
            return self.lastModified(index).toString("yyyy.MM.dd. HH:mm")
        if role == Qt.ItemDataRole.DecorationRole and index.column() == 0:
            ic = super().data(index, role)
            if isinstance(ic, QIcon) and not ic.isNull() and ic.availableSizes():
                return ic
            if not hasattr(self, "_fallback"):
                st = QApplication.style()
                self._fallback = (QIcon.fromTheme("folder", st.standardIcon(QStyle.StandardPixmap.SP_DirIcon)),
                                  QIcon.fromTheme("text-x-generic", st.standardIcon(QStyle.StandardPixmap.SP_FileIcon)))
            return self._fallback[0 if self.isDir(index) else 1]
        if role == Qt.ItemDataRole.TextAlignmentRole and index.column() == 1:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        return super().data(index, role)


def move_to_trash(path: str) -> bool:
    try:
        r = QFile.moveToTrash(path)
        if (r[0] if isinstance(r, tuple) else r):
            return True
    except Exception:
        pass
    gio = shutil.which("gio")
    if gio:
        return subprocess.run([gio, "trash", path], capture_output=True).returncode == 0
    return False


class FilesPage(QWidget):
    """Egyszerű fájlkezelő: böngészés, megnyitás, küldés, másolás, átnevezés, kuka."""

    def __init__(self, ctrl, parent=None):
        super().__init__(parent)
        self.ctrl = ctrl
        self.drive = None
        self.history, self.future = [], []
        self.cut_mode = False
        self.ops = FileOps()
        self.ops.sig_progress.connect(self._set_status)
        self.ops.sig_done.connect(self._ops_done)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 10)
        lay.setSpacing(8)

        top = QHBoxLayout()
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.RichText)
        f = self.title.font()
        f.setPointSizeF(f.pointSizeF() * 1.35)
        self.title.setFont(f)
        top.addWidget(self.title)
        top.addStretch(1)
        self.free = QLabel()
        self.free.setStyleSheet("color: palette(placeholder-text);")
        top.addWidget(self.free)
        lay.addLayout(top)

        bar = QHBoxLayout()
        st = self.style()

        def tbtn(sp, theme, tip, fn):
            b = QToolButton()
            b.setIcon(QIcon.fromTheme(theme, st.standardIcon(sp)))
            b.setToolTip(tip)
            b.setAutoRaise(True)
            b.clicked.connect(fn)
            bar.addWidget(b)
            return b
        SP = QStyle.StandardPixmap
        self.b_back = tbtn(SP.SP_ArrowBack, "go-previous", "Vissza (Alt+Bal)", self.back)
        self.b_fwd = tbtn(SP.SP_ArrowForward, "go-next", "Előre (Alt+Jobb)", self.forward)
        self.b_up = tbtn(SP.SP_ArrowUp, "go-up", "Fel egy szintet (Backspace)", self.up)
        self.path = QLineEdit()
        self.path.setToolTip("Írj be egy útvonalat, és nyomj Entert")
        self.path.returnPressed.connect(lambda: self.go(os.path.expanduser(self.path.text().strip())))
        bar.addWidget(self.path, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍 Szűrés ebben a mappában…")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(240)
        self.search.textChanged.connect(self._filter)
        bar.addWidget(self.search)
        self.b_icons = tbtn(SP.SP_FileDialogContentsView, "view-list-icons",
                            "Ikonok nézet (Ctrl + görgő: ikonméret)", lambda: self.set_mode("icons"))
        self.b_details = tbtn(SP.SP_FileDialogDetailedView, "view-list-details",
                              "Részletek nézet", lambda: self.set_mode("details"))
        for b in (self.b_icons, self.b_details):
            b.setCheckable(True)
        tbtn(SP.SP_FileDialogNewFolder, "folder-new", "Új mappa (Ctrl+Shift+N)", self.new_folder)
        self.b_hidden = QToolButton()
        self.b_hidden.setText("👁")
        self.b_hidden.setCheckable(True)
        self.b_hidden.setAutoRaise(True)
        self.b_hidden.setToolTip("Rejtett fájlok mutatása (Ctrl+H)")
        self.b_hidden.setChecked(ctrl.opt("files_hidden", False))
        self.b_hidden.toggled.connect(self._toggle_hidden)
        bar.addWidget(self.b_hidden)
        tbtn(SP.SP_DirOpenIcon, "system-file-manager", "Megnyitás a rendszer fájlkezelőjében (Dolphin)",
             lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.current())))
        lay.addLayout(bar)

        self.model = HuFileModel(self)
        self.model.setReadOnly(True)
        self.model.setNameFilterDisables(False)
        self._apply_hidden()
        # két nézet ugyanazon az adaton: részletes lista és ikonok (mint a Dolphinban)
        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.tree.setRootIsDecorated(False)
        self.tree.setItemsExpandable(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(True)
        hdr = self.tree.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, hdr.ResizeMode.Stretch)
        for c, w in ((1, 100), (2, 150), (3, 150)):
            hdr.resizeSection(c, w)

        self.icons = QListView()
        self.icons.setModel(self.model)
        self.icons.setViewMode(QListView.ViewMode.IconMode)
        self.icons.setResizeMode(QListView.ResizeMode.Adjust)
        self.icons.setMovement(QListView.Movement.Static)
        self.icons.setWordWrap(True)
        self.icons.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.icons.setUniformItemSizes(True)
        self.icons.setSpacing(6)
        self.icons.viewport().installEventFilter(self)
        self._set_icon_size(int(ctrl.settings.value("files/icon_size", 64)))

        for v in (self.tree, self.icons):
            v.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
            v.setDragEnabled(True)
            v.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
            v.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            v.customContextMenuRequested.connect(self._menu)
            v.activated.connect(self._activated)
            v.selectionModel().selectionChanged.connect(lambda *_: self._update_status())
        self.model.directoryLoaded.connect(lambda _p: self._update_status())
        self.views = QStackedWidget()
        self.views.addWidget(self.tree)
        self.views.addWidget(self.icons)
        lay.addWidget(self.views, 1)
        self.view = self.tree

        self.status = QLabel()
        self.status.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(self.status)

        def key(keys, fn):
            for k in keys:
                for v in (self.tree, self.icons):
                    QShortcut(QKeySequence(k), v, activated=fn,
                              context=Qt.ShortcutContext.WidgetShortcut)
        key(["Backspace", "Alt+Up"], self.up)
        key(["Alt+Left"], self.back)
        key(["Alt+Right"], self.forward)
        key(["F2"], self.rename)
        key(["Delete"], self.delete_key)
        key(["Shift+Delete"], self.delete_forever)
        key(["Ctrl+C"], lambda: self.copy(False))
        key(["Ctrl+X"], lambda: self.copy(True))
        key(["Ctrl+V"], self.paste)
        key(["Ctrl+Shift+N"], self.new_folder)
        QShortcut(QKeySequence("Ctrl+H"), self, activated=self.b_hidden.toggle,
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Ctrl+L"), self, activated=self._focus_path,
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._update_nav()
        self.set_mode(str(ctrl.settings.value("files/view", "icons")))

    # --- nézet: ikonok / részletek
    def set_mode(self, mode):
        mode = "details" if mode == "details" else "icons"
        new = self.icons if mode == "icons" else self.tree
        root = self.view.rootIndex()
        self.view = new
        new.setRootIndex(root)
        self.views.setCurrentWidget(new)
        self.b_icons.setChecked(mode == "icons")
        self.b_details.setChecked(mode == "details")
        self.ctrl.settings.setValue("files/view", mode)
        new.setFocus()
        self._update_status()

    def _set_icon_size(self, px):
        px = max(32, min(192, px))
        self.icons.setIconSize(QSize(px, px))
        self.icons.setGridSize(QSize(px + 64, px + 48))
        self.ctrl.settings.setValue("files/icon_size", px)

    def eventFilter(self, obj, event):
        # Ctrl + egérgörgő az ikonnézetben: ikonméret (mint a Dolphinban)
        if (obj is self.icons.viewport() and event.type() == event.Type.Wheel
                and event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            step = 16 if event.angleDelta().y() > 0 else -16
            self._set_icon_size(self.icons.iconSize().width() + step)
            return True
        return super().eventFilter(obj, event)

    # --- navigáció
    def current(self) -> str:
        return self.model.rootPath() or os.path.expanduser("~")

    def open_drive(self, drive: Drive, path: str = None):
        self.drive = drive
        self.title.setText(f"<b>{drive.label}</b>")
        target = path if path and os.path.isdir(path) and self._inside(path) else drive.path
        self.history.clear()
        self.future.clear()
        self.go(target, remember=False)
        self._update_free()

    def _inside(self, path):
        if self.drive is None:
            return True
        root = os.path.normpath(self.drive.path)
        p = os.path.normpath(path)
        return root == "/" or p == root or p.startswith(root + os.sep)

    def go(self, path: str, remember=True):
        if not path or not os.path.isdir(path):
            self._set_status(f"⚠ Nem található mappa: {path}")
            self.path.setText(self.current())
            return
        path = os.path.normpath(path)
        if remember and self.model.rootPath() and path != self.current():
            self.history.append(self.current())
            self.future.clear()
        self.search.clear()
        idx = self.model.setRootPath(path)
        for v in (self.tree, self.icons):
            v.clearSelection()
            v.setRootIndex(idx)
            v.scrollToTop()
        self.path.setText(path)
        self.view.setFocus()
        self._update_nav()
        self._update_status()
        if self.drive is not None:
            self.ctrl.settings.setValue(f"files/last/{self.drive.key}", path)

    def back(self):
        if self.history:
            self.future.append(self.current())
            self.go(self.history.pop(), remember=False)

    def forward(self):
        if self.future:
            self.history.append(self.current())
            self.go(self.future.pop(), remember=False)

    def up(self):
        cur = self.current()
        parent = os.path.dirname(cur.rstrip(os.sep)) or os.sep
        if parent != cur:
            self.go(parent)
            idx = self.model.index(cur)
            if idx.isValid():
                self.view.setCurrentIndex(idx)

    def refresh(self):
        self.go(self.current(), remember=False)
        self._update_free()

    def _update_nav(self):
        self.b_back.setEnabled(bool(self.history))
        self.b_fwd.setEnabled(bool(self.future))
        self.b_up.setEnabled(self.current().rstrip(os.sep) != "")

    def _focus_path(self):
        self.path.setFocus()
        self.path.selectAll()

    def _activated(self, idx):
        p = self.model.filePath(idx)
        if os.path.isdir(p):
            self.go(p)
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(p))

    # --- szűrés, rejtett fájlok
    def _filter(self, text):
        text = text.strip()
        self.model.setNameFilters([f"*{text}*"] if text else [])

    def _apply_hidden(self):
        from PyQt6.QtCore import QDir
        F = QDir.Filter
        flt = F.AllEntries | F.NoDotAndDotDot | F.AllDirs
        if self.b_hidden.isChecked():
            flt |= F.Hidden
        self.model.setFilter(flt)

    def _toggle_hidden(self, on):
        self.ctrl.settings.setValue("opt/files_hidden", on)
        self._apply_hidden()

    # --- kijelölés, állapotsor
    def selected(self) -> list:
        rows = [i for i in self.view.selectionModel().selectedIndexes() if i.column() == 0]
        return list(dict.fromkeys(self.model.filePath(i) for i in rows))

    def _update_status(self):
        n = self.model.rowCount(self.view.rootIndex())
        sel = self.selected()
        txt = f"{n} elem"
        if sel:
            size = sum(os.path.getsize(p) for p in sel if os.path.isfile(p))
            txt += f"  •  kijelölve: {len(sel)}" + (f" ({human_size(size)})" if size else "")
        self.status.setText(txt)

    def _set_status(self, text):
        self.status.setText(text)

    def _ops_done(self, text):
        self.status.setText(text)
        self._update_free()
        QTimer.singleShot(5000, self._update_status)

    def _update_free(self):
        try:
            s = os.statvfs(self.current())
            self.free.setText(f"{human_size(s.f_bavail * s.f_frsize)} szabad "
                              f"/ {human_size(s.f_blocks * s.f_frsize)}")
        except OSError:
            self.free.setText("")

    # --- műveletek
    def new_folder(self):
        name, ok = QInputDialog.getText(self.window(), "Új mappa", "Az új mappa neve:",
                                        QLineEdit.EchoMode.Normal, "Új mappa")
        name = name.strip() if ok else ""
        if not name:
            return
        target = unique_path(self.current(), name.replace("/", "-"))
        try:
            os.makedirs(target)
        except OSError as e:
            QMessageBox.warning(self.window(), APP_NAME, f"Nem sikerült létrehozni:\n{e}")

    def rename(self):
        sel = self.selected()
        if len(sel) != 1:
            return
        old = sel[0]
        name, ok = QInputDialog.getText(self.window(), "Átnevezés", "Új név:",
                                        QLineEdit.EchoMode.Normal, os.path.basename(old))
        name = name.strip() if ok else ""
        if not name or name == os.path.basename(old):
            return
        new = os.path.join(os.path.dirname(old), name.replace("/", "-"))
        if os.path.lexists(new):
            QMessageBox.warning(self.window(), APP_NAME, "Már van ilyen nevű elem.")
            return
        try:
            os.rename(old, new)
        except OSError as e:
            QMessageBox.warning(self.window(), APP_NAME, f"Nem sikerült átnevezni:\n{e}")

    def delete_key(self):
        """Del: alapból végleges törlés; kukába csak, ha a Beállításokban be van kapcsolva."""
        if self.ctrl.opt("files_trash", False):
            self.trash()
        else:
            self.delete_forever()

    def trash(self):
        sel = self.selected()
        if not sel:
            return
        what = os.path.basename(sel[0]) if len(sel) == 1 else f"{len(sel)} elem"
        if not confirm(self.window(), f"Kukába teszed: {what}?"):
            return
        bad = [p for p in sel if not move_to_trash(p)]
        if not bad:
            self._set_status(f"🗑 Kukába téve: {what}")
            return
        names = "\n".join("• " + os.path.basename(p) for p in bad[:10])
        if len(bad) > 10:
            names += f"\n…és még {len(bad) - 10}"
        box = QMessageBox(self.window())
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(APP_NAME)
        box.setText("Ezen a meghajtón nem lehet kukába tenni (nincs kuka, vagy nincs hozzá jog).")
        box.setInformativeText(f"{names}\n\nVéglegesen törlöd őket? Ez NEM vonható vissza.")
        yes = box.addButton("Végleges törlés", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Mégse", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() == yes:
            self._delete_paths(bad)

    def delete_forever(self):
        sel = self.selected()
        if not sel:
            return
        what = os.path.basename(sel[0]) if len(sel) == 1 else f"{len(sel)} elem"
        box = QMessageBox(self.window())
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(APP_NAME)
        box.setText(f"Véglegesen törlöd: <b>{what}</b>?")
        box.setInformativeText("Nem kerül a kukába, és NEM vonható vissza.")
        yes = box.addButton("Végleges törlés", QMessageBox.ButtonRole.DestructiveRole)
        no = box.addButton("Mégse", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(no)
        box.exec()
        if box.clickedButton() == yes:
            self._delete_paths(sel)

    def _delete_paths(self, paths):
        bad = []
        for p in paths:
            try:
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p)
                else:
                    os.remove(p)
            except OSError as e:
                bad.append(f"{os.path.basename(p)}: {e.strerror or e}")
        if bad:
            QMessageBox.warning(self.window(), APP_NAME,
                                "Ezeket nem sikerült törölni:\n" + "\n".join(bad[:10]))
        else:
            self._set_status(f"❌ Véglegesen törölve: {len(paths)} elem")

    def copy(self, cut):
        sel = self.selected()
        if not sel:
            return
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(p) for p in sel])
        # a Dolphin/KDE is így jelzi a kivágást
        md.setData("application/x-kde-cutselection", b"1" if cut else b"0")
        QApplication.clipboard().setMimeData(md)
        self.cut_mode = cut
        self._set_status(("✂ Kivágva: " if cut else "📋 Másolva: ") + f"{len(sel)} elem")

    def paste(self):
        md = QApplication.clipboard().mimeData()
        paths = local_paths_from_mime(md)
        if not paths:
            return
        cut = bytes(md.data("application/x-kde-cutselection")) == b"1"
        self.ops.run(paths, self.current(), cut)
        if cut:
            QApplication.clipboard().clear()

    def send_remote(self, paths):
        for p in paths:
            self.ctrl.send_path(p)

    def _menu(self, pos):
        idx = self.view.indexAt(pos)
        if idx.isValid() and not self.view.selectionModel().isSelected(idx):
            self.view.setCurrentIndex(idx)
        sel = self.selected() if idx.isValid() else []
        m = QMenu(self)
        if sel:
            if len(sel) == 1:
                m.addAction("Megnyitás", lambda: self._activated(self.model.index(sel[0])))
            if self.ctrl.ls_core is not None:
                sub = m.addMenu(self.ctrl.nearby_icon, "Küldés közeli eszközre")
                devs = sorted(self.ctrl.ls_core.devices.values(), key=lambda d: d.alias.lower())
                for dev in devs:
                    sub.addAction(f"{dev.alias}  ({dev.model or dev.type})",
                                  lambda d=dev: self.ctrl.send_nearby(d, sel))
                if not devs:
                    a = sub.addAction("Nincs látható eszköz – nyisd meg a LocalSendet")
                    a.setEnabled(False)
            if find_wormhole():
                m.addAction(self.ctrl.remote_icon, "Küldés távolra (kóddal)",
                            lambda: self.send_remote(sel))
            m.addSeparator()
            m.addAction("Másolás\tCtrl+C", lambda: self.copy(False))
            m.addAction("Kivágás\tCtrl+X", lambda: self.copy(True))
        a = m.addAction("Beillesztés ide\tCtrl+V", self.paste)
        a.setEnabled(bool(local_paths_from_mime(QApplication.clipboard().mimeData())))
        m.addSeparator()
        if len(sel) == 1:
            m.addAction("Átnevezés\tF2", self.rename)
        if sel:
            use_trash = self.ctrl.opt("files_trash", False)
            if use_trash:
                m.addAction(QIcon.fromTheme("user-trash"), "Kukába\tDel", self.trash)
            m.addAction(QIcon.fromTheme("edit-delete"),
                        "Végleges törlés\tShift+Del" if use_trash else "Törlés\tDel",
                        self.delete_forever)
            m.addAction("Elérési út másolása",
                        lambda: QApplication.clipboard().setText("\n".join(sel)))
        m.addAction("Új mappa…", self.new_folder)
        m.addAction("Megnyitás a Dolphinban",
                    lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(
                        sel[0] if len(sel) == 1 and os.path.isdir(sel[0]) else self.current())))
        m.exec(self.view.viewport().mapToGlobal(pos))


def drive_icon_for(drive: Drive) -> QIcon:
    return draw_drive_icon(drive.letter, drive_color(drive.key), home=drive.key == HOME_KEY)


# ================================================================ főablak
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

        n = len(ctrl.services)
        for i, svc in enumerate(ctrl.services):
            btn = SideButton(svc.icon, f"{svc.name}  (Ctrl+{i + 1})", parent=side)
            self.group.addButton(btn, i)
            col.addWidget(btn)
            svc.button = btn

            view = QWebEngineView(self.stack)
            page = Page(svc, ctrl, view)
            view.setPage(page)
            page.titleChanged.connect(lambda t, s=svc: ctrl.on_title(s, t))
            view.setZoomFactor(float(self.settings.value(f"zoom/{svc.key}", ctrl.default_zoom())))
            view.load(QUrl(svc.url))
            svc.view = view
            self.stack.addWidget(view)

        sep = QFrame(side)
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setFrameShadow(QFrame.Shadow.Sunken)
        col.addWidget(sep)
        self.sep = sep

        self.remote_page = RemotePage(ctrl)
        self.remote_index = self.stack.addWidget(self.remote_page)
        self.remote_btn = SideButton(
            ctrl.remote_icon,
            "Távoli küldés – bárhová, kóddal  (Ctrl+Shift+K / Ctrl+Shift+F)\n"
            "Ide húzott fájlt vagy mappát azonnal küld.",
            on_drop=self.remote_page._dropped, parent=side)
        self.group.addButton(self.remote_btn, self.remote_index)
        col.addWidget(self.remote_btn)

        self.nearby_page = NearbyPage(ctrl)
        self.nearby_index = self.stack.addWidget(self.nearby_page)
        self.nearby_btn = SideButton(
            ctrl.nearby_icon, "Közeli eszközök – küldés és fogadás a közös wifin  (Ctrl+Shift+L)",
            parent=side)
        self.group.addButton(self.nearby_btn, self.nearby_index)
        col.addWidget(self.nearby_btn)

        # meghajtók: betűs ikonok (Beállítások → Meghajtók fülön választhatók ki)
        self.files_page = FilesPage(ctrl)
        self.files_index = self.stack.addWidget(self.files_page)
        self.sep2 = QFrame(side)
        self.sep2.setFrameShape(QFrame.Shape.HLine)
        self.sep2.setFrameShadow(QFrame.Shadow.Sunken)
        col.addWidget(self.sep2)
        self.drive_box = QWidget(side)
        self.drive_col = QVBoxLayout(self.drive_box)
        self.drive_col.setContentsMargins(0, 0, 0, 0)
        self.drive_col.setSpacing(8)
        col.addWidget(self.drive_box)
        self.drive_ids = {}             # gombazonosító -> Drive
        self.drive_sig = None
        col.addStretch(1)

        self.gear_btn = SideButton(ctrl.gear_icon, "Beállítások  (Ctrl+,)", parent=side)
        self.gear_btn.setCheckable(False)
        self.gear_btn.setIconSize(QSize(26, 26))
        self.gear_btn.clicked.connect(lambda: ctrl.show_settings(self.current_tab()))
        col.addWidget(self.gear_btn, 0, Qt.AlignmentFlag.AlignHCenter)

        line = QFrame(central)
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)

        self.side, self.side_line = side, line
        row.addWidget(side)
        row.addWidget(line)
        row.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.group.idClicked.connect(self.select)
        self.update_sidebar()
        last = int(self.settings.value("last", 0))
        if last == self.files_index:
            key = self.settings.value("files/last_drive", "")
            last = next((i for i, d in self.drive_ids.items() if d.key == key), 0)
        self.select(last)
        self.drive_timer = QTimer(self)
        self.drive_timer.timeout.connect(self.rebuild_drives)
        self.drive_timer.start(3000)      # pendrive be/ki: pár mp-en belül megjelenik/eltűnik

        geo = self.settings.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        else:
            self.resize(1150, 780)

        def sc(keys, fn):
            for k in keys:
                QShortcut(QKeySequence(k), self, activated=fn)
        sc(["Ctrl+R", "F5"], self.reload)
        sc(["Ctrl+Q"], ctrl.quit)
        sc(["F1"], ctrl.show_about)
        sc(["Ctrl+,"], lambda: ctrl.show_settings(self.current_tab()))
        sc(["Ctrl++", "Ctrl+="], lambda: self.zoom(0.1))
        sc(["Ctrl+-"], lambda: self.zoom(-0.1))
        sc(["Ctrl+0"], lambda: self.zoom(None))
        sc(["Ctrl+Shift+K"], lambda: ctrl.send_path())
        sc(["Ctrl+Shift+F"], ctrl.show_remote_receive)
        sc(["Ctrl+Shift+L"], lambda: ctrl.show_window(self.nearby_index))
        for i in range(n):
            sc([f"Ctrl+{i + 1}"], lambda i=i: self.select(i))

    def update_sidebar(self):
        want_remote = self.ctrl.opt("show_remote", True)
        want_nearby = self.ctrl.opt("show_nearby", True)
        self.remote_btn.setVisible(want_remote)
        self.nearby_btn.setVisible(want_nearby)
        # A sáv mindig látszik: alul ott a fogaskerék (beállítások).
        self.sep.setVisible(want_remote or want_nearby)
        self.rebuild_drives(force=True)
        idx = self.stack.currentIndex()
        if ((idx == self.remote_index and not want_remote)
                or (idx == self.nearby_index and not want_nearby)):
            self.select(0)

    def current_tab(self) -> str:
        """Melyik beállításfül illik az éppen nyitott oldalhoz."""
        i = self.stack.currentIndex()
        return {self.remote_index: "remote", self.nearby_index: "nearby",
                self.files_index: "drives"}.get(i, "messenger")

    def rebuild_drives(self, force=False):
        """A kiválasztott és éppen csatolt meghajtók gombjai a sávban."""
        wanted = self.ctrl.selected_drive_keys()
        drives = [d for d in mounted_drives() if d.key in wanted] if wanted else []
        sig = [(d.key, d.label) for d in drives]
        if sig == self.drive_sig and not force:
            return
        self.drive_sig = sig
        cur_key = (self.files_page.drive.key if self.stack.currentIndex() == self.files_index
                   and self.files_page.drive else None)
        for i in list(self.drive_ids):
            btn = self.group.button(i)
            if btn is not None:
                self.group.removeButton(btn)
                btn.deleteLater()
        self.drive_ids.clear()
        for n, d in enumerate(drives):
            btn = SideButton(drive_icon_for(d), d.describe(), on_drop=lambda paths, d=d: self._drop_on_drive(d, paths),
                             parent=self.drive_box)
            self.group.addButton(btn, 1000 + n)
            self.drive_col.addWidget(btn)
            self.drive_ids[1000 + n] = d
            if d.key == cur_key:
                btn.setChecked(True)
                self.files_page.drive = d
        self.sep2.setVisible(bool(drives))
        if cur_key is not None and not any(d.key == cur_key for d in drives):
            self.select(0)                   # a megnyitott meghajtót kihúzták

    def _drop_on_drive(self, drive, paths):
        """Meghajtó-ikonra húzott fájlok: másolás a meghajtó gyökerébe (kérdés után)."""
        if not confirm(self, f"Átmásolod ide: {drive.label} ({drive.path})?\n"
                             + "\n".join("• " + os.path.basename(p) for p in paths[:8])):
            return
        self.files_page.ops.run(paths, drive.path, False)

    def current_service(self):
        i = self.stack.currentIndex()
        return self.ctrl.services[i] if 0 <= i < len(self.ctrl.services) else None

    def select(self, index: int):
        if index in self.drive_ids:
            d = self.drive_ids[index]
            fp = self.files_page
            if self.stack.currentIndex() == self.files_index and fp.drive and fp.drive.key == d.key:
                fp.go(d.path)                # ugyanarra az ikonra kattintva: a meghajtó gyökere
            else:
                fp.open_drive(d, self.settings.value(f"files/last/{d.key}", ""))
            self.stack.setCurrentIndex(self.files_index)
            self.group.button(index).setChecked(True)
            self.settings.setValue("last", self.files_index)
            self.settings.setValue("files/last_drive", d.key)
            return
        valid = list(range(len(self.ctrl.services)))
        if self.ctrl.opt("show_remote", True):
            valid.append(self.remote_index)
        if self.ctrl.opt("show_nearby", True):
            valid.append(self.nearby_index)
        if index not in valid:
            index = 0
        self.stack.setCurrentIndex(index)
        btn = self.group.button(index)
        if btn is not None:
            btn.setChecked(True)
        svc = self.current_service()
        if svc is not None:
            svc.view.setFocus()
        self.settings.setValue("last", index)

    def reload(self):
        if self.stack.currentIndex() == self.files_index:
            self.files_page.refresh()
            return
        svc = self.current_service()
        if svc is not None:
            svc.view.reload()

    def zoom(self, delta):
        svc = self.current_service()
        if svc is None:
            return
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


# ================================================================ beállítások
class SettingsDialog(QDialog):
    TABS = ("general", "messenger", "remote", "nearby", "drives")

    def __init__(self, ctrl, parent=None, tab: str = None):
        super().__init__(parent)
        self.ctrl = ctrl
        self.setWindowTitle(f"Beállítások – {APP_NAME}")
        self.setWindowIcon(ctrl.app_icon)
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        has_tray = ctrl.tray is not None
        no_tray_tip = "A rendszeren nem érhető el tálca (óra melletti ikonok)."
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)

        def new_tab(icon, title):
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(12, 12, 12, 12)
            self.tabs.addTab(w, icon, title)
            return v

        # ---------------------------------------------------- Általános
        t = new_tab(QIcon.fromTheme("configure", ctrl.gear_icon), "Általános")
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
        t.addWidget(box)

        box = QGroupBox("Ablak")
        v = QVBoxLayout(box)
        self.close_to_tray = QCheckBox("A bezárás gomb a tálcára tegye (ne lépjen ki)")
        self.close_to_tray.setChecked(ctrl.opt("close_to_tray", True))
        self.close_to_tray.setEnabled(has_tray)
        if not has_tray:
            self.close_to_tray.setToolTip(no_tray_tip)
        v.addWidget(self.close_to_tray)
        self.badge = QCheckBox("Olvasatlan üzenetek száma a tálcaikonon")
        self.badge.setChecked(ctrl.opt("badge", True))
        self.badge.setEnabled(has_tray)
        v.addWidget(self.badge)
        t.addWidget(box)

        box = QGroupBox("Kapott fájlok helye")
        v = QVBoxLayout(box)
        note = QLabel("Ide kerül minden kapott fájl: közeli és távoli küldés, Messenger-letöltések.")
        note.setWordWrap(True)
        v.addWidget(note)
        row = QHBoxLayout()
        self.save_dir = QLineEdit(save_dir())
        self.save_dir.setReadOnly(True)
        row.addWidget(self.save_dir, 1)
        browse = QPushButton("Tallózás…")
        browse.clicked.connect(self._browse_dir)
        row.addWidget(browse)
        reset = QPushButton("Letöltések")
        reset.setToolTip("Vissza az alapértelmezett Letöltések mappára")
        reset.clicked.connect(lambda: self.save_dir.setText(downloads_dir()))
        row.addWidget(reset)
        v.addLayout(row)
        t.addWidget(box)
        t.addStretch(1)

        # ---------------------------------------------------- Messenger
        names = " / ".join(s.name for s in ctrl.services) or "Messenger"
        t = new_tab(ctrl.services[0].icon if ctrl.services else QIcon(), names)
        box = QGroupBox("Értesítések")
        v = QVBoxLayout(box)
        self.notify = QCheckBox("Asztali értesítés új üzenetnél")
        self.preview = QCheckBox("Látszódjon a feladó és az üzenet szövege")
        self.notify.setChecked(ctrl.opt("notifications", True))
        self.preview.setChecked(ctrl.opt("notif_preview", True))
        self.notify.toggled.connect(self.preview.setEnabled)
        self.preview.setEnabled(self.notify.isChecked())
        v.addWidget(self.notify)
        v.addWidget(self.preview)
        t.addWidget(box)
        box = QGroupBox("Megjelenés")
        v = QVBoxLayout(box)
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
        tip = QLabel("Menet közben: Ctrl + / Ctrl − / Ctrl 0")
        tip.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(tip)
        t.addWidget(box)
        t.addStretch(1)

        # ---------------------------------------------------- Távoli küldés
        t = new_tab(ctrl.remote_icon, "Távoli küldés")
        box = QGroupBox("Távoli küldés (Magic Wormhole)")
        v = QVBoxLayout(box)
        self.show_remote = QCheckBox("🌍 Távoli küldés ikon a bal oldali sávban")
        self.show_remote.setChecked(ctrl.opt("show_remote", True))
        v.addWidget(self.show_remote)
        info = QLabel("Fájl vagy mappa bárhová, interneten keresztül, kóddal. "
                      "A másik gépen is Kapocs (vagy más Wormhole program) kell.")
        info.setWordWrap(True)
        info.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(info)
        if not find_wormhole():
            w = QLabel("⚠ hiányzik a magic-wormhole csomag: " + wormhole_install_hint())
            w.setWordWrap(True)
            w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            v.addWidget(w)
        t.addWidget(box)
        t.addStretch(1)

        # ---------------------------------------------------- Közeli eszközök
        t = new_tab(ctrl.nearby_icon, "Közeli eszközök")
        box = QGroupBox("Közeli eszközök (LocalSend-kompatibilis)")
        v = QVBoxLayout(box)
        self.show_nearby = QCheckBox("📡 Közeli eszközök ikon a bal oldali sávban\n"
                                     "    – ha be van kapcsolva, a háttérben fogadja is a küldéseket")
        self.show_nearby.setChecked(ctrl.opt("show_nearby", True))
        v.addWidget(self.show_nearby)
        form = QFormLayout()
        self.alias = QLineEdit(ctrl.ls_alias())
        self.alias.setMaxLength(40)
        form.addRow("Ez a gép ezen a néven látszik:", self.alias)
        v.addLayout(form)
        t.addWidget(box)

        box = QGroupBox("Megbízható eszközök – ezektől kérdés nélkül fogadja a fájlokat")
        v = QVBoxLayout(box)
        self.trusted = dict(ctrl.trusted_devices())
        self.trusted_list = QListWidget()
        self.trusted_list.setMinimumHeight(80)
        for fp, name in self.trusted.items():
            it = QListWidgetItem(name)
            it.setData(Qt.ItemDataRole.UserRole, fp)
            it.setToolTip("Ujjlenyomat: " + fp)
            self.trusted_list.addItem(it)
        v.addWidget(self.trusted_list)
        row = QHBoxLayout()
        hint = QLabel("Új eszközt a fájlfogadáskor jelölhetsz meg („mindig fogadd el”).")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(placeholder-text);")
        row.addWidget(hint, 1)
        self.untrust_btn = QPushButton("Eltávolítás")
        self.untrust_btn.clicked.connect(self._untrust)
        self.untrust_btn.setEnabled(False)
        self.trusted_list.itemSelectionChanged.connect(
            lambda: self.untrust_btn.setEnabled(self.trusted_list.currentItem() is not None))
        row.addWidget(self.untrust_btn)
        v.addLayout(row)
        t.addWidget(box, 1)

        # ---------------------------------------------------- Meghajtók
        t = new_tab(draw_drive_icon("S", "#2563EB"), "Meghajtók")
        box = QGroupBox("Melyik meghajtó kapjon ikont a bal oldali sávban?")
        v = QVBoxLayout(box)
        self.drive_list = QListWidget()
        self.drive_list.setIconSize(QSize(28, 28))
        chosen = ctrl.selected_drive_keys()
        drives = mounted_drives()
        known = {d.key for d in drives}
        drives += [Drive(k, k, os.path.basename(k.rstrip("/")) or k, False)
                   for k in chosen if k not in known]
        for d in drives:
            it = QListWidgetItem(drive_icon_for(d), d.describe())
            it.setData(Qt.ItemDataRole.UserRole, d.key)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if d.key in chosen else Qt.CheckState.Unchecked)
            self.drive_list.addItem(it)
        v.addWidget(self.drive_list)
        hint = QLabel("A pipált meghajtó ikonja csak akkor látszik, ha csatolva van – egy pendrive "
                      "kihúzás után eltűnik, visszadugva magától visszajön. Az ikonra kattintva "
                      "megnyílik a fájlkezelő; az ikonra húzott fájlokat oda másolja.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(hint)
        t.addWidget(box, 1)
        box = QGroupBox("Törlés a fájlkezelőben")
        v = QVBoxLayout(box)
        self.files_trash = QCheckBox("A Del gomb a kukába tegye (kikapcsolva: végleges törlés, rákérdezéssel)")
        self.files_trash.setChecked(ctrl.opt("files_trash", False))
        v.addWidget(self.files_trash)
        t.addWidget(box)

        if tab in self.TABS:
            self.tabs.setCurrentIndex(self.TABS.index(tab))

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Mentés")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Mégse")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _browse_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Hova kerüljenek a kapott fájlok?",
                                             self.save_dir.text() or downloads_dir())
        if d:
            self.save_dir.setText(d)

    def _untrust(self):
        it = self.trusted_list.currentItem()
        if it is not None:
            self.trusted.pop(it.data(Qt.ItemDataRole.UserRole), None)
            self.trusted_list.takeItem(self.trusted_list.row(it))

    def save(self):
        st = self.ctrl.settings
        d = os.path.normpath(self.save_dir.text().strip() or downloads_dir())
        st.setValue("save/dir", "" if d == os.path.normpath(downloads_dir()) else d)
        self.ctrl.save_dir_changed()
        self.ctrl.set_trusted_devices(self.trusted)
        keys = [self.drive_list.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(self.drive_list.count())
                if self.drive_list.item(i).checkState() == Qt.CheckState.Checked]
        st.setValue("files/drives", json.dumps(keys, ensure_ascii=False))
        st.setValue("opt/files_trash", self.files_trash.isChecked())
        st.setValue("opt/start_hidden", self.hidden.isChecked())
        st.setValue("opt/close_to_tray", self.close_to_tray.isChecked())
        st.setValue("opt/notifications", self.notify.isChecked())
        st.setValue("opt/notif_preview", self.preview.isChecked())
        st.setValue("opt/badge", self.badge.isChecked())
        st.setValue("opt/show_remote", self.show_remote.isChecked())
        st.setValue("opt/show_nearby", self.show_nearby.isChecked())
        alias = self.alias.text().strip()
        if alias and alias != self.ctrl.ls_alias():
            st.setValue("ls/alias", alias)
            self.ctrl.alias_changed(alias)
        if self.show_nearby.isChecked():
            self.ctrl.start_nearby()
        else:
            self.ctrl.stop_nearby()
        self.ctrl.window.update_sidebar()
        old_zoom = self.ctrl.default_zoom()
        new_zoom = self.zoom.value() / 100
        st.setValue("opt/default_zoom", new_zoom)
        if abs(new_zoom - old_zoom) > 0.001:
            for svc in self.ctrl.services:
                svc.view.setZoomFactor(new_zoom)
                st.setValue(f"zoom/{svc.key}", new_zoom)
        self.ctrl.set_autostart(self.autostart.isChecked(), self.hidden.isChecked())


# ================================================================ vezérlő
class Controller:
    def __init__(self, app: QApplication):
        self.app = app
        self.quitting = False
        self.pages, self.pending, self.popups = set(), set(), set()
        self.last_notification = None
        self.settings = QSettings(APP_ID, APP_ID)
        self.services = [Service(**d) for d in SERVICES]
        self.ls_core = None
        self.ls_bridge = LSBridge()
        self.recv_cards = {}             # LocalSend munkamenet-azonosító -> kártya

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
        self.remote_icon = draw_remote_icon()
        self.nearby_icon = draw_nearby_icon()
        self.gear_icon = draw_gear_icon()

        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(self.app_icon)
            self.tray.setToolTip(APP_NAME)
            menu = QMenu()
            act = QAction("Megnyitás", menu)
            act.triggered.connect(lambda: self.show_window())
            menu.addAction(act)
            if len(self.services) > 1:
                menu.addSeparator()
                for i, svc in enumerate(self.services):
                    a = QAction(svc.icon, svc.name, menu)
                    a.triggered.connect(lambda _=False, i=i: self.show_window(i))
                    menu.addAction(a)
            menu.addSeparator()
            self.tray_remote = QAction(self.remote_icon, "Távoli küldés", menu)
            self.tray_remote.triggered.connect(
                lambda: self.show_window(self.window.remote_index))
            menu.addAction(self.tray_remote)
            self.tray_nearby = QAction(self.nearby_icon, "Közeli eszközök", menu)
            self.tray_nearby.triggered.connect(
                lambda: self.show_window(self.window.nearby_index))
            menu.addAction(self.tray_nearby)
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
            menu.aboutToShow.connect(self._update_tray_menu)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(self.on_tray_activated)
            self.tray.messageClicked.connect(self.on_message_clicked)
            self.tray.show()

        b = self.ls_bridge
        b.sig_device.connect(lambda d: self.window.nearby_page.add_device(d))
        b.sig_cleared.connect(lambda: self.window.nearby_page.clear_devices())
        b.sig_status.connect(lambda t: self.window.nearby_page.set_status(t))
        b.sig_scan_done.connect(lambda: self.window.nearby_page.scan_done())
        b.sig_incoming.connect(self.on_ls_incoming)
        b.sig_text.connect(self.on_ls_text)
        b.sig_recv_started.connect(self.on_ls_recv_started)
        b.sig_recv_progress.connect(self.on_ls_recv_progress)
        b.sig_recv_done.connect(self.on_ls_recv_done)
        b.sig_trust_added.connect(self.on_ls_trust_added)

        self.window = MainWindow(self)
        if self.opt("show_nearby", True):
            self.start_nearby()

    def _update_tray_menu(self):
        self.tray_remote.setVisible(self.opt("show_remote", True))
        self.tray_nearby.setVisible(self.opt("show_nearby", True))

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

    def notify(self, title, body):
        """Fájlküldési értesítés – csak ha az ablak nincs előtérben."""
        if not (self.window.isVisible() and self.window.isActiveWindow()):
            self.last_notification = None
            self._notify(title, body, self.app_icon, 6000)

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

    # --- böngészős letöltések
    def on_download(self, dl: QWebEngineDownloadRequest):
        dl.setDownloadDirectory(save_dir())
        dl.accept()

        def done():
            if dl.state() == QWebEngineDownloadRequest.DownloadState.DownloadCompleted:
                self._notify("Letöltés kész", dl.downloadFileName(), self.app_icon, 4000)
        dl.isFinishedChanged.connect(done)

    # --- távoli küldés (Magic Wormhole)
    def _dialog_parent(self):
        return self.window if self.window.isVisible() else None

    def _wormhole(self):
        exe = find_wormhole()
        if not exe:
            QMessageBox.warning(
                self._dialog_parent(), APP_NAME,
                "A távoli küldéshez telepíteni kell a magic-wormhole csomagot.\n\n"
                f"Terminálban:\n{wormhole_install_hint()}\n\n"
                "(vagy futtasd újra a Kapocs telepítőjét: bash install.sh)")
        return exe

    def send_path(self, path: str = None, folder: bool = False):
        self.show_window(self.window.remote_index)
        exe = self._wormhole()
        if not exe:
            return
        if not path:
            home = os.path.expanduser("~")
            if folder:
                path = QFileDialog.getExistingDirectory(self.window, "Melyik mappát küldöd?", home)
            else:
                path, _ = QFileDialog.getOpenFileName(self.window, "Melyik fájlt küldöd?", home)
        if not path:
            return
        if not os.path.exists(path):
            QMessageBox.warning(self.window, APP_NAME, f"Nem található:\n{path}")
            return
        card = TransferCard(self, exe, "send", path=path)
        self.window.remote_page.cards.add(card)
        card.start()

    def start_receive(self, code: str):
        exe = self._wormhole()
        if not exe:
            return
        card = TransferCard(self, exe, "receive", code=code)
        self.window.remote_page.cards.add(card)
        card.start()

    def show_remote_receive(self):
        self.show_window(self.window.remote_index)
        self.window.remote_page.focus_receive()

    # --- közeli eszközök (LocalSend)
    def ls_alias(self) -> str:
        default = (socket.gethostname() or "Kapocs").split(".")[0]
        return str(self.settings.value("ls/alias", default))[:40] or "Kapocs"

    def alias_changed(self, alias):
        self.window.nearby_page.set_alias(alias)
        if self.ls_core is not None:
            self.ls_core.alias = alias
            self.ls_core.announce()

    def start_nearby(self):
        if self.ls_core is not None:
            return
        self.ls_core = LocalSendCore(self.ls_alias(), save_dir(), DATA_DIR, self.ls_bridge)
        self.ls_core.trusted = set(self.trusted_devices())
        self.ls_core.start()
        self.window.nearby_page.clear_devices()
        self.window.nearby_page.refresh()
        self.window.nearby_page._update_buttons()

    def stop_nearby(self):
        if self.ls_core is None:
            return
        for card in self.window.nearby_page.cards.cards():
            card.abort()
        self.ls_core.stop()
        self.ls_core = None
        self.window.nearby_page.clear_devices()
        self.window.nearby_page.set_status("Kikapcsolva.")

    def send_nearby(self, dev, paths, text=None):
        if self.ls_core is None:
            return
        self.show_window(self.window.nearby_index)
        if text is not None:
            items = [ls_text_item(text)]
            summary = "💬 " + (text if len(text) <= 80 else text[:77] + "…")
        else:
            items = ls_items_from_paths(paths)
            if not items:
                QMessageBox.information(self.window, APP_NAME, "Nincs küldhető fájl (üres mappa?).")
                return
            first = os.path.basename(os.path.normpath(paths[0]))
            n = len(items)
            summary = (f"{first}" if n == 1 and len(paths) == 1 and os.path.isfile(paths[0])
                       else f"{first} és még {len(paths) - 1}" if len(paths) > 1
                       else f"{first} ({n} fájl)")
        total = sum(i["size"] for i in items)
        card = LocalCard(self, "send", dev.alias,
                         summary + (f"  –  {human_size(total)}" if text is None else ""), total)
        job = LSSendJob(self.ls_core, dev, items, card)
        card.job = job
        self.window.nearby_page.cards.add(card)
        job.start()

    def on_ls_incoming(self, req: LSRequest):
        """Valaki küldeni szeretne – megkérdezzük a felhasználót."""
        names = [i["name"] for i in req.items]
        shown = "\n".join("•  " + n for n in names[:8])
        if len(names) > 8:
            shown += f"\n…és még {len(names) - 8} fájl"
        self.notify("Fájl érkezik", f"{req.sender.alias} fájlt szeretne küldeni")
        self.show_window(self.window.nearby_index)
        box = QMessageBox(self.window)
        box.setWindowTitle(f"Fájl érkezik – {APP_NAME}")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(f"<b>{req.sender.alias}</b> ({req.sender.describe()}) "
                    f"fájlt szeretne küldeni neked:")
        box.setInformativeText(f"{shown}\n\nÖsszesen: {len(names)} fájl, {human_size(req.total)}\n"
                               f"Ide kerülnek: {short_path(save_dir())}")
        trust = None
        if req.verified:
            trust = QCheckBox("Ettől az eszköztől mindig fogadd el, kérdés nélkül")
            box.setCheckBox(trust)
        yes = box.addButton("Elfogadás", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Elutasítás", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(yes)
        timer = QTimer(box)
        timer.setSingleShot(True)
        timer.timeout.connect(box.reject)
        timer.start(LS_ACCEPT_TIMEOUT * 1000)
        box.exec()
        req.accepted = box.clickedButton() == yes
        req.trust = req.accepted and trust is not None and trust.isChecked()
        req.event.set()

    # --- megbízható eszközök: {ujjlenyomat: név}
    def trusted_devices(self) -> dict:
        try:
            d = json.loads(str(self.settings.value("ls/trusted", "{}") or "{}"))
            return {str(k).upper(): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
        except ValueError:
            return {}

    def set_trusted_devices(self, d: dict):
        self.settings.setValue("ls/trusted", json.dumps(d, ensure_ascii=False))
        if self.ls_core is not None:
            self.ls_core.trusted = set(d)

    def on_ls_trust_added(self, dev):
        d = self.trusted_devices()
        d[str(dev.fingerprint).upper()] = f"{dev.alias} ({dev.model or dev.type})"
        self.set_trusted_devices(d)

    def selected_drive_keys(self) -> list:
        try:
            v = json.loads(str(self.settings.value("files/drives", "[]") or "[]"))
            return [str(k) for k in v] if isinstance(v, list) else []
        except ValueError:
            return []

    def save_dir_changed(self):
        if self.ls_core is not None:
            self.ls_core.download_dir = save_dir()

    def on_ls_text(self, sender, text):
        self.notify("Üzenet érkezett", f"{sender.alias}: {text[:80]}")
        self.show_window(self.window.nearby_index)
        box = QMessageBox(self.window)
        box.setWindowTitle(f"Üzenet – {APP_NAME}")
        box.setText(f"<b>{sender.alias}</b> üzenete:")
        box.setInformativeText(text)
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        copy = box.addButton("Másolás", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Bezárás", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() == copy:
            QApplication.clipboard().setText(text)

    def on_ls_recv_started(self, s):
        names = [i["name"] for i in s.items.values()]
        tops = []
        for n in names:
            t = n.split("/")[0]
            if t not in tops:
                tops.append(t)
        summary = tops[0] if len(tops) == 1 else f"{tops[0]} és még {len(tops) - 1}"
        if len(names) > 1:
            summary += f" ({len(names)} fájl)"
        card = LocalCard(self, "receive", s.sender.alias, f"{summary}  –  {human_size(s.total)}",
                         s.total)
        card.session = s
        card.status.setText("Fogadás…")
        self.recv_cards[s.sid] = card
        self.window.nearby_page.cards.add(card)

    def on_ls_recv_progress(self, s):
        card = self.recv_cards.get(s.sid)
        if card is not None and not sip.isdeleted(card):
            card.on_progress(s.received(), s.total)

    def on_ls_recv_done(self, s, ok, msg):
        card = self.recv_cards.pop(s.sid, None)
        if card is not None and not sip.isdeleted(card):
            card.results = list(s.results)
            card.on_finished(ok, msg)

    # --- felugró ablakot kérő linkek és hívásablakok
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

    def show_settings(self, tab: str = None):
        parent = self._dialog_parent()
        dlg = SettingsDialog(self, parent, tab)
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
            self._dialog_parent(),
            f"Névjegy – {APP_NAME}",
            f"<h3>{APP_NAME} {APP_VERSION}</h3>"
            f"<p>{names} és fájlküldés egy ablakban.</p>"
            "<p>🌍 Távoli küldés: Magic Wormhole<br>"
            "📡 Közeli eszközök: LocalSend-kompatibilis</p>"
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

    def _busy_cards(self):
        cards = self.window.remote_page.cards.cards() + self.window.nearby_page.cards.cards()
        return [c for c in cards if c.running()]

    def quit(self):
        if self.quitting:
            return
        if self._busy_cards() and not confirm(
                self._dialog_parent(),
                "Fájlátvitel van folyamatban. Kilépéskor megszakad.\nBiztosan kilépsz?"):
            return
        self.quitting = True
        self.window.settings.setValue("geometry", self.window.saveGeometry())
        self.app.quit()

    def shutdown(self):
        """Az oldalakat a profilok előtt kell törölni, különben a QtWebEngine figyelmeztet."""
        if self.tray is not None:
            self.tray.hide()
        for card in self.window.remote_page.cards.cards() + self.window.nearby_page.cards.cards():
            card.abort()
        if self.ls_core is not None:
            self.ls_core.stop()
            self.ls_core = None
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
