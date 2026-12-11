"""Kisebb másolat küldéshez: egy 10–15 MB-os telefonos fotóból vagy képernyőképből néhány száz KB-os JPG.

A hosszabbik oldal legfeljebb MAX_SIDE pixel (Full HD), JPG-minőség QUALITY. A telefonos képek
elforgatását (EXIF-irány) alkalmazza, az EXIF-adatokat (helyadat, készülék) viszont nem írja ki – a
QImage nem viszi át őket. Csak Qt (QImage), külső csomag nélkül; háttérszálon is hívható.
"""
import os

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QImage, QImageReader, QColor, QPainter

MAX_SIDE = 1920
QUALITY = 85
SHRINK_EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".avif", ".bmp", ".tif", ".tiff"}
SUFFIX = " (kicsi)"


def can_shrink(path: str) -> bool:
    return os.path.isfile(path) and os.path.splitext(path)[1].lower() in SHRINK_EXT


def small_path(path: str) -> str:
    """kép.png → kép (kicsi).jpg; ha már van ilyen, kép (kicsi 2).jpg …"""
    folder, name = os.path.split(path)
    stem = os.path.splitext(name)[0]
    cand, n = os.path.join(folder, f"{stem}{SUFFIX}.jpg"), 2
    while os.path.exists(cand):
        cand, n = os.path.join(folder, f"{stem} (kicsi {n}).jpg"), n + 1
    return cand


def shrink_image(path: str, max_side: int = MAX_SIDE, quality: int = QUALITY) -> str:
    """Elkészíti a kisebb JPG-másolatot; az útját adja vissza. ValueError, ha nem sikerül."""
    r = QImageReader(path)
    r.setAutoTransform(True)                     # a telefon „álló” képe álljon
    sz = r.size()
    if sz.isValid() and max(sz.width(), sz.height()) > max_side:
        scale = max_side / max(sz.width(), sz.height())
        r.setScaledSize(QSize(max(1, round(sz.width() * scale)), max(1, round(sz.height() * scale))))
    img = r.read()
    if img.isNull():
        raise ValueError(f"nem olvasható kép: {os.path.basename(path)} ({r.errorString()})")
    if max(img.width(), img.height()) > max_side:        # ha az olvasó nem tudott kicsinyítve olvasni
        img = img.scaled(max_side, max_side, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    if img.hasAlphaChannel():                    # a JPG-nek nincs átlátszósága: fehér háttér
        flat = QImage(img.size(), QImage.Format.Format_RGB32)
        flat.fill(QColor("white"))
        p = QPainter(flat)
        p.drawImage(0, 0, img)
        p.end()
        img = flat
    out = small_path(path)
    if not img.save(out, "JPG", quality):
        raise ValueError(f"nem sikerült menteni: {out}")
    return out
