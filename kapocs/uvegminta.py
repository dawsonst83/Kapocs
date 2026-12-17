"""Minta az oldalak üvegéhez a Beállításokban: két valódi Kezdőlap-kártya kicsiben, a tényleges háttér előtt.
Ugyanaz a stílus és ugyanaz a rajzoló dolgozik benne, mint a Kezdőlapon, ezért pontosan azt mutatja."""
import os
import threading

from PyQt6.QtCore import QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QImageReader, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QWidget

from .common import mac_tile_icon
from .elemek import paint_theme
from .kezdolap_elemek import HCard, big_label, home_style

TILES = (("house", "#F7931E"), ("download", "#6366F1"), ("folder", "#E8437F"), ("smartphone", "#0EA5E9"))


class PageSample(QWidget):
    _found = pyqtSignal(str)                             # háttérszálból: az asztal háttérképének útvonala

    def __init__(self, parent=None, desktop=False):
        """desktop: szabad asztali mód, ahol minden oldal mögött az asztal háttérképe van."""
        super().__init__(parent)
        self.desktop = desktop
        self.theme, self.wallpaper = "", None            # wallpaper: None, amíg nem kérdeztük le
        self.picture, self.path = None, ""
        self.want_wallpaper = desktop
        self.setFixedHeight(150)
        self.setMinimumWidth(380)
        self.setMaximumWidth(560)
        self.setAccessibleName("Minta az oldalak üvegéről")
        self.setToolTip("Így néznek ki a kártyák a most beállított üveggel és színekkel")
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 16, 16, 16)
        row.setSpacing(12)
        memory = HCard("Memória", "memory-stick")
        memory.side.setText("15%")
        big = big_label()
        big.setText("9,1 GB")
        memory.lay.addWidget(big)
        memory.lay.addWidget(self._muted("62,3 GB összesen"))
        downloads = HCard("Letöltések", "download")
        downloads.lay.addWidget(QLabel("film.mkv"))
        downloads.lay.addWidget(self._muted("42% · 11,2 MB/s"))
        tiles = QHBoxLayout()
        tiles.setSpacing(6)
        self.tiles = [QLabel() for _ in TILES]
        for label in self.tiles:
            tiles.addWidget(label)
        tiles.addStretch(1)
        downloads.lay.addLayout(tiles)
        for card in (memory, downloads):
            card.lay.setContentsMargins(14, 10, 14, 10)
            card.lay.setSpacing(2)
            row.addWidget(card, 1)
        self._found.connect(self._wallpaper_found)
        if desktop:
            self._look_up()

    def sizeHint(self):
        return QSize(480, 150)

    @staticmethod
    def _muted(text):
        label = QLabel(text)
        label.setProperty("muted", True)
        return label

    # --- háttér
    def set_background(self, mode, theme, image):
        """Ablakos módban a választott háttér; szabad asztali módban mindig az asztal képe."""
        self.theme = theme
        self.want_wallpaper = self.desktop or mode == "wallpaper"
        if self.want_wallpaper:
            self._look_up()
            self._load(self.wallpaper or "")
        else:
            self._load(image if mode == "image" else "")
        self.update()

    def _look_up(self):
        """A háttérkép útvonalát külön szál kérdezi le, mert a Plasma válasza késhet."""
        if self.wallpaper is not None:
            return
        self.wallpaper = ""

        def work():
            from .ablak import kde_wallpaper
            path = kde_wallpaper() or ""
            try:
                self._found.emit(path)
            except RuntimeError:                         # közben bezárták a Beállításokat
                pass
        threading.Thread(target=work, name="kapocs-minta", daemon=True).start()

    def _wallpaper_found(self, path):
        self.wallpaper = path
        if self.want_wallpaper:
            self._load(path)
            self.update()

    def _load(self, path):
        if path == self.path:
            return
        self.path, self.picture = path, None
        if path and os.path.isfile(path):
            reader = QImageReader(path)
            reader.setAutoTransform(True)
            size = reader.size()
            if size.isValid():                           # elég kicsiben betölteni
                reader.setScaledSize(size.scaled(1120, 630, Qt.AspectRatioMode.KeepAspectRatioByExpanding))
            picture = QPixmap.fromImage(reader.read())
            self.picture = None if picture.isNull() else picture

    # --- kinézet
    def refresh(self, glass=True):
        """A most beállított üveg, színek és ikonstílus."""
        theme = "" if self.want_wallpaper or self.picture is not None else self.theme
        self.setStyleSheet(home_style(glass, theme=theme))
        for label, (glyph, color) in zip(self.tiles, TILES):
            label.setPixmap(mac_tile_icon(glyph, color).pixmap(28, 28))
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 10, 10)
        p.setClipPath(path)
        if self.picture is not None:
            size = self.picture.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding)
            p.drawPixmap((self.width() - size.width()) // 2, (self.height() - size.height()) // 2,
                         size.width(), size.height(), self.picture)
        else:
            paint_theme(p, self.width(), self.height(), self.theme)
        p.end()
