"""Webhelyek kis ikonjai (favicon) a gyorsítótárból: a webkártyák könyvjelzősávja és gombjai használják."""
import hashlib
import os
from urllib.parse import urlsplit

from PyQt6.QtCore import QObject, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap

COLORS = ("#3B6FD4", "#0F8F83", "#B4532A", "#7A4CC2", "#B03A6E", "#4C7A1F", "#A0721A", "#4A5B78")


class _Bus(QObject):
    changed = pyqtSignal(str)


_bus = []


def bus():
    if not _bus:
        _bus.append(_Bus())
    return _bus[0]


def host(url) -> str:
    try:
        name = (urlsplit(str(url)).hostname or "").lower()
    except ValueError:
        return ""
    return name[4:] if name.startswith("www.") else name


def _path(name):
    root = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(root, "kapocs", "webikonok", hashlib.sha256(name.encode()).hexdigest()[:24] + ".png")


def save(url, icon: QIcon):
    """Az oldal saját ikonjának megjegyzése."""
    name = host(url)
    if not name or icon.isNull():
        return
    pixmap = icon.pixmap(32, 32)
    if pixmap.isNull():
        return
    path = _path(name)
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    except OSError:
        return
    if pixmap.save(path, "PNG"):
        bus().changed.emit(name)


def cached(url) -> QIcon:
    name = host(url)
    path = _path(name) if name else ""
    if path and os.path.isfile(path):
        pixmap = QPixmap(path)
        if not pixmap.isNull():
            return QIcon(pixmap)
    return QIcon()


def letter_icon(text, seed="", letter="") -> QIcon:
    """Amíg nincs mentett ikon: színes négyzet a név kezdőbetűjével (vagy a megadott jellel)."""
    letter = letter or next((c for c in text if c.isalnum()), "•").upper()
    number = int(hashlib.sha256((seed or text).encode()).hexdigest()[:8], 16)
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(COLORS[number % len(COLORS)]))
    p.drawRoundedRect(QRectF(4, 4, 56, 56), 14, 14)
    font = QFont()
    font.setPixelSize(36 if len(letter) == 1 else 28)
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor("white"))
    p.drawText(QRectF(4, 4, 56, 56), Qt.AlignmentFlag.AlignCenter, letter)
    p.end()
    return QIcon(pixmap)


def icon_for(url, title="", letter="") -> QIcon:
    icon = cached(url)
    return icon if not icon.isNull() else letter_icon(title or host(url), host(url), letter)
