"""Csillogó üveg a világos témához (Beállítások → Üveghatás → Üveg átlátszósága).

Minél átlátszóbb az üveg, annál kevesebb rajta a fehér réteg, és annál erősebb a fényes, szivárványos perem.
A feliratok azért maradnak olvashatók, mert a betű színe a háttérhez igazodik: sötét vagy élénk háttérkép előtt
fehér (és egy leheletnyi füst kerül alá), világos előtt sötét. A choose() dönt, a paint() rajzol."""
import os
import threading
from collections import OrderedDict

from PyQt6.QtCore import QFileSystemWatcher, QObject, QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QImage, QImageReader, QLinearGradient, QPainter, QPainterPath, QPen, \
    QPixmap, QRadialGradient

LIGHT_INK, DARK_INK = "#F6F9FC", "#1F2933"
SMOKE, MILK = (20, 26, 38), (255, 255, 255)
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


class Backdrop(QObject):
    """Az asztal háttérképének színei. Külön szál olvassa be, mert a Plasma válasza késhet."""
    changed = pyqtSignal()
    _found = pyqtSignal(str, object)

    def __init__(self, wallpaper, parent=None):
        super().__init__(parent)
        self.wallpaper, self.path, self.samples, self.busy = wallpaper, None, [], False
        self._found.connect(self._set)
        self.config = os.path.expanduser("~/.config/plasma-org.kde.plasma.desktop-appletsrc")
        self.watcher = QFileSystemWatcher(self)              # ide írja a Plasma, ha másik háttérképet választasz
        self.settle = QTimer(self, singleShot=True, interval=1500)
        self.settle.timeout.connect(self.look_up)
        self.watcher.fileChanged.connect(lambda _p: self.settle.start())

    def get(self) -> list:
        if self.path is None:
            self.look_up()
        return self.samples

    def look_up(self):
        if self.busy:
            return
        self.busy = True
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
            finally:
                try:
                    self._found.emit(path, samples)
                except RuntimeError:                         # közben bezárták az ablakot
                    pass
        threading.Thread(target=work, name="kapocs-hatter", daemon=True).start()

    def _set(self, path, samples):
        self.busy = False
        news = samples != self.samples
        self.path, self.samples = path, samples
        if news:
            self.changed.emit()


# ---------------------------------------------------------------- rajzolás
RAINBOW = ((0, "#ffffff"), (0.12, "#7fd0ff"), (0.3, "#ffffff"), (0.48, "#fff3cf"), (0.66, "#ffffff"),
           (0.82, "#8fd0ff"), (1, "#d9ecff"))
RIM = 0.5                       # a fénylő fehér perem erőssége (1: teljes)
_cache, CACHE_BYTES = OrderedDict(), 48 * 1024 * 1024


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

    def spot(x, y, rx, ry, color, alpha):
        g = QRadialGradient(0, 0, 1)
        for at, part in ((0, 1), (0.5, 0.45), (1, 0)):
            c = QColor(color)
            c.setAlphaF(alpha * part)
            g.setColorAt(at, c)
        p.save()
        p.translate(x, y)
        p.scale(max(1, rx), max(1, ry))
        p.setBrush(g)
        p.drawEllipse(QPointF(0, 0), 1, 1)
        p.restore()

    if not inner:                                            # a színes fények a szélek mentén, a közepe tiszta
        r = radius / 14
        low, side, k = min(h * 0.3, 70 * r), min(w * 0.22, 150 * r), 1.0 if light else 1.25
        spot(0, h * 0.5, min(w * 0.1, 34 * r), h * 0.45, "#2a3038", 0.30 if light else 0.14)
        spot(w, h * 0.6, min(w * 0.1, 34 * r), h * 0.45, "#2a3038", 0.26 if light else 0.12)
        spot(w * 0.42, 0, w * 0.34, low * 0.42, "#ffeeb8", 0.42 * k)
        spot(w * 0.9, 0, side, low, "#8fe6a4", 0.42 * k)
        spot(w * 0.1, h, side, low, "#7ff0b8", 0.42 * k)
        spot(w * 0.62, h, w * 0.34, low * 0.6, "#b49bff", 0.55 * k)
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


def paint(painter: QPainter, rect: QRectF, radius: float, strength: float, light: bool, inner=False):
    """Egy üveglap fényei a rect helyére. Méretenként egyszer készül el, utána csak a kész képet teszi ki."""
    ratio = painter.device().devicePixelRatioF()
    w, h = round(rect.width() * ratio), round(rect.height() * ratio)
    if w < 8 or h < 8 or strength <= 0:
        return
    key = (w, h, round(radius * ratio), light, inner)
    picture = _cache.pop(key, None)
    if picture is None:
        picture = _pane(w, h, min(radius * ratio, w / 2, h / 2), light, inner)
        picture.setDevicePixelRatio(ratio)
    _cache[key] = picture                                    # a legutóbb használt a végére kerül
    while len(_cache) > 1 and sum(a[0] * a[1] * 4 for a in _cache) > CACHE_BYTES:
        _cache.popitem(last=False)
    painter.save()
    painter.setOpacity(min(1.0, strength))
    painter.drawPixmap(rect.topLeft(), picture)
    painter.restore()
