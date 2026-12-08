"""Közös alapok: importok, beállítás-konstansok, segédfüggvények, ikonok."""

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
APP_VERSION = "1.5"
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
