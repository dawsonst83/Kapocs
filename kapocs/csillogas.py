"""Csillogó üveg (Beállítások → Üveghatás → Üveg átlátszósága).

Minél átlátszóbb az üveg, annál kevesebb rajta a fehér réteg, és annál erősebb a fényes, fehér perem.
A feliratok azért maradnak olvashatók, mert a betű színe a háttérhez igazodik: sötét vagy élénk háttérkép előtt
fehér (és egy leheletnyi füst kerül alá), világos előtt sötét. A choose() dönt, a paint() rajzol."""
import json
import math
import os
import threading

from PyQt6.QtCore import QFileSystemWatcher, QObject, QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QImage, QImageReader, QLinearGradient, QPainter, QPainterPath, QPen, \
    QPixmap

from .memoria import MB, PictureCache

LIGHT_INK, DARK_INK = "#F6F9FC", "#1F2933"
SMOKE, MILK = (0, 0, 0), (255, 255, 255)         # tiszta fekete füst: csak sötétít, nem színez
FLIP = 0.6                      # e fölött az átlátszóság fölött válthat a betű fehérre
WANTED = 5.0                    # ennyi kontraszt kell a feliratoknak (4,5 a szokásos alsó határ)
SAMPLE = QSize(48, 27)


# ---------------------------------------------------------------- milyen legyen az üveg
def _lum(rgb) -> float:
    r, g, b = (c / 255 / 12.92 if c / 255 <= 0.03928 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(one, other) -> float:
    a, b = sorted((_lum(one), _lum(other)))
    return (b + 0.05) / (a + 0.05)


def samples_of(image: QImage, veil=0) -> list:
    """A háttér színei kicsiben. veil: ennyi fehér fátyol van rajta (a Kapocs saját ablakában)."""
    if image is None or image.isNull():
        return []
    small = image.scaled(SAMPLE, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    small = small.convertToFormat(QImage.Format.Format_RGB32)
    k = veil / 255
    return [tuple(c + (255 - c) * k for c in (q.red(), q.green(), q.blue()))
            for q in (small.pixelColor(x, y) for y in range(small.height()) for x in range(small.width()))]


def _needed(samples, ink, layer, low, high):
    """A legkisebb fedés, amivel a felirat a háttér 98%-án olvasható; None, ha a legnagyobb is kevés."""
    for alpha in range(low, high + 1, 6):
        k = alpha / 255
        seen = sorted(contrast([c + (l - c) * k for c, l in zip(s, layer)], ink) for s in samples)
        if seen[len(seen) // 50] >= WANTED:
            return alpha
    return None


_rgb = lambda color: QColor(color).getRgb()[:3]


def choose(samples, clear: int, own_ink: str = "", full: int = 163) -> tuple:
    """(világos-e a betű, az üveg színe) – az üveg None, ha nincs mihez igazodni: marad az eddigi.
    own_ink: a Beállításokban választott betűszín; full: a fehér réteg, ha az üveg alig átlátszó."""
    k = max(0, min(100, clear)) / 100
    if not samples or not k:
        return False, None
    smoke = _needed(samples, _rgb(own_ink or LIGHT_INK), SMOKE, 80, 200)
    milk = _needed(samples, _rgb(own_ink or DARK_INK), MILK, 64, full)
    if own_ink:
        light = QColor(own_ink).lightness() > 128
    elif smoke is None or milk is None:
        light = milk is None and smoke is not None
    else:
        more = (smoke - 80) - (milk - 64)
        light = more < 0 if abs(more) > 18 else sum(map(_lum, samples)) / len(samples) < 0.3
    if light:
        if k <= FLIP:
            return False, None
        return True, QColor(*SMOKE, round((smoke or 200) + (1 - k) / (1 - FLIP) * 40))
    least = milk or full
    return False, QColor(*MILK, round(full + (least - full) * k))


def _samples_file():
    return os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "kapocs", "hatterszinek.json")


def _picture_id(path):
    stat = os.stat(path)
    return [path, stat.st_size, stat.st_mtime_ns]


def load_samples() -> list:
    """A háttérkép legutóbb kiszámolt színei. Így az ablak induláskor rögtön a végleges színeivel jelenik meg."""
    try:
        with open(_samples_file(), encoding="utf-8") as f:
            data = json.load(f)
        if data["id"] != _picture_id(data["id"][0]):
            return []
        return [(float(r), float(g), float(b)) for r, g, b in data["samples"]]
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return []


def save_samples(path, samples):
    """A háttérszál hívja; a hiánya csak lassabb indulást jelent."""
    if not samples or samples == load_samples():
        return
    target = _samples_file()
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target + ".uj", "w", encoding="utf-8") as f:
            json.dump({"id": _picture_id(path), "samples": samples}, f)
        os.replace(target + ".uj", target)
    except OSError:
        pass


def plasma_config():
    folder = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(folder, "plasma-org.kde.plasma.desktop-appletsrc")


class Backdrop(QObject):
    """Az asztal háttérképének színei. Külön szál olvassa be, mert a Plasma válasza késhet."""
    changed = pyqtSignal()
    _found = pyqtSignal(str, object)

    def __init__(self, wallpaper, parent=None):
        super().__init__(parent)
        self.wallpaper, self.path, self.samples, self.busy = wallpaper, None, [], False
        self._found.connect(self._set)
        self.config = plasma_config()
        self.require_path = self.pending = self.replaced = False
        self.watcher = QFileSystemWatcher(self)              # ide írja a Plasma, ha másik háttérképet választasz
        self.settle = QTimer(self, singleShot=True, interval=1500)
        self.settle.timeout.connect(self.look_up)
        self.watcher.fileChanged.connect(self._modified)
        self.watcher.directoryChanged.connect(self._created)

    def _modified(self, path):
        if path == self.path:
            self.replaced = True
        self.settle.start()

    def _created(self, folder):
        if os.path.isfile(self.config):
            self.watcher.removePath(folder)
            self.settle.start()

    def get(self) -> list:
        if self.path is None:
            if not self.samples:
                self.samples = load_samples()    # a legutóbbi háttérképé; a look_up ellenőrzi, hogy még az-e
            if not self.busy:
                self.look_up()
        return self.samples

    def look_up(self):
        if self.busy:
            self.pending = True
            return
        self.busy = True
        if not os.path.exists(self.config) and not self.watcher.directories():
            self.watcher.addPath(os.path.dirname(self.config))
        if os.path.exists(self.config) and self.config not in self.watcher.files():
            self.watcher.addPath(self.config)

        def work():
            path, samples = "", []
            try:
                path = self.wallpaper() or ""
                if path:
                    reader = QImageReader(path)
                    size = reader.size()
                    if size.isValid():
                        reader.setScaledSize(size.scaled(192, 108, Qt.AspectRatioMode.KeepAspectRatioByExpanding))
                    samples = samples_of(reader.read())
                    save_samples(path, samples)
            finally:
                try:
                    self._found.emit(path, samples)
                except RuntimeError:                         # közben bezárták az ablakot
                    pass
        threading.Thread(target=work, name="kapocs-hatter", daemon=True).start()

    def _set(self, path, samples):
        self.busy = False
        if self.pending:
            self.pending = False
            self.look_up()
            return
        news = samples != self.samples or self.replaced or ((self.require_path or self.path is not None) and self.path != path)
        self.replaced = False
        if self.path and self.path != path and self.path in self.watcher.files():
            self.watcher.removePath(self.path)
        if path and path not in self.watcher.files():
            self.watcher.addPath(path)
        self.path, self.samples = path, samples
        if news:
            self.changed.emit()


# ---------------------------------------------------------------- rajzolás
RAINBOW = ((0, "#ffffff"), (1, "#ffffff"))      # a perem tiszta fehér, nincs rajta szín
RIM = 0.5                       # a fénylő fehér perem erőssége (1: teljes)
_cache = PictureCache(32 * MB)


def _soft(image, k):
    """Elmosás: kicsinyítés, majd sima nagyítás."""
    smooth = Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
    return image.scaled(max(1, image.width() // k), max(1, image.height() // k), *smooth).scaled(image.size(), *smooth)


def _rainbow(w, h):
    g = QLinearGradient(0, 0, w, h)
    for at, color in RAINBOW:
        g.setColorAt(at, QColor(color))
    return QBrush(g)


def _rim(w, h, radius) -> QImage:
    """A világító perem (csak a széle látszik)."""
    out = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(0)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), radius, radius)
    brush = _rainbow(w, h)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setClipPath(shape)
    for width, k, alpha in ((9, 5, 0.6), (4, 2, 0.75)):
        glow = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        glow.fill(0)
        q = QPainter(glow)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setPen(QPen(brush, width))
        q.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), radius, radius)
        q.end()
        p.setOpacity(alpha)
        p.drawImage(0, 0, _soft(glow, k))
    p.setOpacity(1)
    p.setClipping(False)
    p.setPen(QPen(brush, 1.6))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(0.9, 0.9, w - 1.8, h - 1.8), radius - 0.5, radius - 0.5)
    p.end()
    return out


def _pane(w, h, radius, light, inner) -> QPixmap:
    """Egy w × h méretű (valódi képpont) üveglap fényei; a kitöltést a stíluslap adja."""
    out = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(0)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), radius, radius)
    p.setClipPath(shape)
    p.setPen(Qt.PenStyle.NoPen)
    p.setClipping(False)
    p.setOpacity(RIM)
    p.drawImage(0, 0, _rim(w, h, radius))
    p.setOpacity(1)
    if not inner:                                            # a lámpa tükröződése a sarokban
        shine = QImage(round(radius * 2), round(radius * 2), QImage.Format.Format_ARGB32_Premultiplied)
        shine.fill(0)
        q = QPainter(shine)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setPen(Qt.PenStyle.NoPen)
        q.setBrush(QColor(255, 255, 255))
        q.translate(radius * 0.62, radius * 0.58)
        q.rotate(-40)
        q.drawEllipse(QPointF(0, 0), radius * 0.36, radius * 0.14)
        q.end()
        p.drawImage(0, 0, _soft(shine, 2))
    p.end()
    return QPixmap.fromImage(out)


def _corner(radius) -> int:
    """Ekkora sarokban fér el minden, ami nem ismétlődik: a lekerekítés, a tükröződés és a perem derengése."""
    return math.ceil((max(2 * radius, radius + 20) + 4) / 10) * 10


def _paint_frame(painter, left, top, w, h, radius, light, inner):
    """A lap közepe üres, a széle végig egyforma: elég egy kis kép, abból a négy sarok és a négy megnyújtott él."""
    m = _corner(radius)
    side = 2 * m + 20
    key = ("keret", radius, light, inner)
    picture = _cache.get(key)
    if picture is None:
        picture = _cache[key] = _pane(side, side, radius, light, inner)
    for x, wide, sx, sw in ((0, m, 0, m), (m, w - 2 * m, m, 20), (w - m, m, side - m, m)):
        for y, high, sy, sh in ((0, m, 0, m), (m, h - 2 * m, m, 20), (h - m, m, side - m, m)):
            if (sx, sy) != (m, m) and wide > 0 and high > 0:
                painter.drawPixmap(QRectF(left + x, top + y, wide, high), picture, QRectF(sx, sy, sw, sh))


def paint(painter: QPainter, rect: QRectF, radius: float, strength: float, light: bool, inner=False):
    """Egy üveglap fényei a rect helyére. A nagy lapok közös, kis képből rajzolódnak; a kicsik méretenként egyszer
    készülnek el, utána csak a kész kép kerül ki."""
    ratio = painter.device().devicePixelRatioF()
    w, h = round(rect.width() * ratio), round(rect.height() * ratio)
    if w < 8 or h < 8 or strength <= 0:
        return
    move = painter.transform()
    straight = (move.m11(), move.m22(), move.m12(), move.m21()) == (1, 1, 0, 0) and move.isAffine()      # csak eltolás
    if ratio == 1 and straight and min(w, h) >= 2 * _corner(radius):
        # egész képpontra, ahogyan a Qt az egyben lévő képet is teszi: különben az élek elmosódnának
        left = math.floor(rect.x() + move.dx() + 0.5) - move.dx()
        top = math.floor(rect.y() + move.dy() + 0.5) - move.dy()
        painter.save()
        painter.setOpacity(min(1.0, strength))
        _paint_frame(painter, left, top, w, h, radius, light, inner)
        painter.restore()
        return
    key = (w, h, round(radius * ratio), light, inner)
    picture = _cache.get(key)
    if picture is None:
        picture = _pane(w, h, min(radius * ratio, w / 2, h / 2), light, inner)
        picture.setDevicePixelRatio(ratio)
        _cache[key] = picture
    painter.save()
    painter.setOpacity(min(1.0, strength))
    painter.drawPixmap(rect.topLeft(), picture)
    painter.restore()
