"""Fájlműveletek ikonjai és az üvegfelületek közös rajzolása."""
from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PyQt6.QtWidgets import QWidget

TEXT_KEY, ICON_KEY = "glass/text_color", "glass/icon_color"
INK_DEFAULT = "#ffffff"
PAIRS = (("Neon", "#ffffff", "#00f0ff"), ("Naplemente", "#ffe14d", "#ff5a36"), ("Trópusi", "#5dffd6", "#ff4fa3"),
         ("Láva", "#ffd000", "#ff3b1f"), ("Óceán", "#8ffbff", "#1a8cff"), ("Lime", "#eaff3b", "#37e04c"),
         ("Cukorka", "#ff9ae4", "#8a63ff"), ("Málna", "#ffffff", "#ff2d78"), ("Ultraibolya", "#ead6ff", "#a034ff"),
         ("Narancs és türkiz", "#ffa52b", "#00d6c9"),
         ("Fehér", "#ffffff", "#ffffff"), ("Ciánkék ikonok", "#ffffff", "#8ff3f5"), ("Arany", "#fff3d6", "#ffcf70"),
         ("Zöld", "#e9ffe9", "#a5f0b5"), ("Sötétkék", "#1d3a4a", "#1d3a4a"))     # (név, szöveg, ikon)
TINT_KEY, STRENGTH_KEY = "glass/pane_color", "glass/pane_strength"
CLEAR_KEY, CLEAR_DEFAULT = "glass/pane_clear", 0     # az üvegablakok átlátszósága: 0–100%
STRENGTH_DEFAULT = 50           # 0: füstös, 50: a lenti halvány színek, 100: élénk
TINTS = {                       # {név: (árnyalat, telítettség, fényerő)}; a füstös az eredeti üveg
    "Fekete": (205, 12, 0.38), "Füstös": None, "Kék": (212, 27, 0.96), "Jégkék": (198, 34, 1.04),
    "Türkiz": (182, 25, 0.95),
    "Menta": (160, 20, 1.0), "Zöld": (140, 17, 0.95), "Homok": (42, 26, 1.0), "Sárga": (47, 30, 0.95),
    "Narancs": (22, 28, 0.96), "Rózsa": (345, 24, 0.98), "Lila": (265, 20, 0.96)}
TINT_DEFAULT = "Fekete"
PAD = 12                        # ennyi hely kell a lap köré az árnyékának


class _Bus(QObject):
    changed = pyqtSignal()


_INK = {"text": INK_DEFAULT, "icon": INK_DEFAULT}
_bus = []


def ink_bus() -> _Bus:
    """Jelzés a nyitott ablakoknak, ha változott a szöveg vagy az ikonok színe."""
    if not _bus:
        _bus.append(_Bus())
    return _bus[0]


def _valid(value) -> str:
    color = QColor(str(value or ""))
    return color.name() if color.isValid() else INK_DEFAULT


def set_ink(text, icon):
    new = {"text": _valid(text), "icon": _valid(icon)}
    if new != _INK:
        _INK.update(new)
        ink_bus().changed.emit()


def load_ink(settings):
    set_ink(settings.value(TEXT_KEY, INK_DEFAULT), settings.value(ICON_KEY, INK_DEFAULT))
    set_tint(settings.value(TINT_KEY, TINT_DEFAULT), settings.value(STRENGTH_KEY, STRENGTH_DEFAULT))
    set_pane_clear(settings.value(CLEAR_KEY, CLEAR_DEFAULT))


def page_pane_of(settings) -> dict:
    """A mentett üveg az oldalakhoz (common.set_page_pane)."""
    glass = _valid_tint(settings.value(TINT_KEY, TINT_DEFAULT), settings.value(STRENGTH_KEY, STRENGTH_DEFAULT))
    return dict(name=glass["name"], strength=glass["strength"], text=_valid(settings.value(TEXT_KEY, INK_DEFAULT)),
                icon=_valid(settings.value(ICON_KEY, INK_DEFAULT)))


_TINT = {"name": TINT_DEFAULT, "strength": STRENGTH_DEFAULT}


def _valid_tint(name, strength):
    name = str(name or "")
    if name not in TINTS:                            # saját szín: #rrggbb
        name = QColor(name).name() if name.startswith("#") and QColor(name).isValid() else TINT_DEFAULT
    try:
        strength = max(0, min(100, int(strength)))
    except (TypeError, ValueError):
        strength = STRENGTH_DEFAULT
    return {"name": name, "strength": strength}


def set_tint(name, strength=STRENGTH_DEFAULT):
    """name: a TINTS egyik neve vagy #rrggbb."""
    new = _valid_tint(name, strength)
    if new != _TINT:
        _TINT.update(new)
        ink_bus().changed.emit()


def tint() -> tuple:
    return _TINT["name"], _TINT["strength"]


_CLEAR = {"value": CLEAR_DEFAULT}


def _valid_clear(value) -> int:
    try:
        return max(0, min(100, int(value)))
    except (TypeError, ValueError):
        return CLEAR_DEFAULT


def set_pane_clear(value):
    """A másolás, az áthelyezés és a törlés üvegének átlátszósága (0: tömör, 100: teljesen átlátszó)."""
    value = _valid_clear(value)
    if value != _CLEAR["value"]:
        _CLEAR["value"] = value
        ink_bus().changed.emit()


def pane_clear() -> int:
    return _CLEAR["value"]


def seen_through(alpha, least=0) -> int:
    """Egy fedés a beállított átlátszósággal. least: ennyi marad a végén is, hogy a feliratok olvashatók legyenek."""
    return round(alpha - max(0, alpha - least) * _CLEAR["value"] / 100)


def paint_sparkle(p, rect, radius):
    """Átlátszó üvegen a világító perem, mint az oldalak üvegén (csillogas.py)."""
    if _CLEAR["value"]:
        from .csillogas import paint
        paint(p, rect, radius, _CLEAR["value"] / 100, True)


def tinted(color, look=None) -> QColor:
    """Az üveg egyik eredeti (füstös) színe a beállított árnyalattal. A fehér fények fehérek maradnak.
    look: (név, erősség) a beállított helyett."""
    color = QColor(color)
    name, strength = look or tint()
    if color.red() >= 225 or not strength:
        return color
    if name in TINTS:
        look = TINTS[name]
        if look is None:
            return color
        hue, sat, dim = look
    else:
        own = QColor(name)
        hue, sat = max(0, own.hslHue()), min(28, own.hslSaturation())
        dim = 0.5 + 0.5 * min(1.0, own.lightness() / 110)
    k = min(1.0, strength / 50)
    sat = min(200, round(sat * (1 + max(0, strength - 50) / 50 * 3)))
    new = QColor.fromHsl(hue, sat, min(255, round(color.lightness() * dim)))
    return QColor(*(round(a + (b - a) * k) for a, b in ((color.red(), new.red()), (color.green(), new.green()),
                                                         (color.blue(), new.blue()))), color.alpha())


def text_ink() -> str:
    return _INK["text"]


def icon_ink() -> str:
    return _INK["icon"]


def faded(color, alpha) -> QColor:
    c = QColor(color)
    c.setAlpha(alpha)
    return c


def _gradient(x1, y1, x2, y2, stops):
    g = QLinearGradient(x1, y1, x2, y2)
    for at, color in stops:
        g.setColorAt(at, tinted(QColor(*color) if isinstance(color, tuple) else QColor(color)))
    return g


def _ring(p, rect, radius, brush, width):
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(brush, width))
    p.drawRoundedRect(rect, radius, radius)


def _shadow(p, rect, radius, size=9, strength=15, down=3):
    """Lágy árnyék: egymásra rajzolt, egyre nagyobb halvány lapok."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(30, 45, 55, strength))
    for grow in range(size, -1, -1):
        p.drawRoundedRect(rect.adjusted(-grow, down - grow, grow, down + grow), radius + grow, radius + grow)


def paint_backdrop(p, rect):
    """Az üvegkeret mögötti füstös háttér."""
    a = seen_through(255)
    p.fillRect(rect, _gradient(rect.width() * 0.4, 0, rect.width() * 0.6, rect.height(),
                               ((0, (143, 161, 170, a)), (1, (81, 99, 111, a)))))


def paint_frame(p, rect, radius=18):
    """A nagy üvegkeret, amelyben minden más van."""
    _shadow(p, rect, radius, 10, 9, 4)
    p.setPen(Qt.PenStyle.NoPen)
    a = seen_through(255, 135)
    p.setBrush(_gradient(0, rect.top(), 0, rect.bottom(), ((0, (154, 171, 179, a)), (1, (102, 121, 132, a)))))
    p.drawRoundedRect(rect, radius, radius)
    if _CLEAR["value"]:                              # átlátszó üvegen egy kis füst kell a betűk alá
        p.setBrush(QColor(14, 19, 28, round(95 * _CLEAR["value"] / 100)))
        p.drawRoundedRect(rect, radius, radius)
    _ring(p, rect.adjusted(3, 3, -3, -3), radius - 3, QColor(255, 255, 255, 22), 6)
    edge = _gradient(0, rect.top(), 0, rect.bottom(),
                     ((0, (255, 255, 255, 205)), (0.3, (255, 255, 255, 125)), (0.8, (255, 255, 255, 125)),
                      (1, (255, 255, 255, 220))))
    _ring(p, rect.adjusted(0.8, 0.8, -0.8, -0.8), radius, edge, 1.5)
    paint_sparkle(p, rect, radius)


def paint_glass(p, w, h, radius, alpha=255):
    """Egy üveglap a (0, 0) sarokba. alpha: ennyire fedi el, ami alatta van."""
    alpha = seen_through(alpha, min(alpha, 45))
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, w, h), radius, radius)
    body = _gradient(w * 0.35, 0, w * 0.65, h, [(at, (r, g, b, alpha)) for at, (r, g, b) in (
        (0, (182, 197, 203)), (0.3, (171, 186, 194)), (0.7, (157, 173, 181)), (1, (144, 161, 169)))])
    p.fillPath(path, body)
    wide = min(8.0, h / 5)
    _ring(p, QRectF(wide / 2, wide / 2, w - wide, h - wide), max(0, radius - wide / 2), QColor(255, 255, 255, 34), wide)
    _ring(p, QRectF(1, 1, w - 2, h - 2), radius,
          _gradient(0, 0, w * 0.6, h, ((0, (245, 252, 255, 242)), (0.35, (230, 240, 245, 165)),
                                       (0.7, (230, 240, 245, 165)), (1, (255, 255, 255, 255)))), 1.8)
    p.save()
    p.setClipPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    for x, y, size, a in ((w - radius * 0.45, h - radius * 0.45, 14, 178), (radius * 0.4, radius * 0.4, 11, 115)):
        glow = QRadialGradient(QPointF(x, y), size)
        glow.setColorAt(0, QColor(255, 255, 255, a))
        glow.setColorAt(1, QColor(255, 255, 255, 0))
        p.setBrush(glow)
        p.drawEllipse(QPointF(x, y), size, size)
    p.restore()
    paint_sparkle(p, QRectF(0, 0, w, h), radius)


def _sheet_icon(x, y, a, b):
    """Lap behajtott sarokkal: (körvonal, belső vonalak)."""
    r, f = b * 0.07, a * 0.32
    out, inner = QPainterPath(QPointF(x + r, y)), QPainterPath()
    out.lineTo(x + a - f, y)
    out.lineTo(x + a, y + f)
    out.lineTo(x + a, y + b - r)
    out.quadTo(x + a, y + b, x + a - r, y + b)
    out.lineTo(x + r, y + b)
    out.quadTo(x, y + b, x, y + b - r)
    out.lineTo(x, y + r)
    out.quadTo(x, y, x + r, y)
    out.closeSubpath()
    inner.moveTo(x + a - f, y)
    inner.lineTo(x + a - f, y + f)
    inner.lineTo(x + a, y + f)
    for down, to in ((0.48, 0.78), (0.63, 0.78), (0.78, 0.58)):
        inner.moveTo(x + a * 0.22, y + b * down)
        inner.lineTo(x + a * to, y + b * down)
    return out, inner


def _folder_icon(x, y, a, b):
    r = b * 0.07
    out, inner = QPainterPath(QPointF(x + r, y)), QPainterPath()
    out.lineTo(x + a * 0.36, y)
    out.lineTo(x + a * 0.47, y + b * 0.16)
    out.lineTo(x + a - r, y + b * 0.16)
    out.quadTo(x + a, y + b * 0.16, x + a, y + b * 0.16 + r)
    out.lineTo(x + a, y + b - r)
    out.quadTo(x + a, y + b, x + a - r, y + b)
    out.lineTo(x + r, y + b)
    out.quadTo(x, y + b, x, y + b - r)
    out.lineTo(x, y + r)
    out.quadTo(x, y, x + r, y)
    out.closeSubpath()
    inner.moveTo(x, y + b * 0.36)
    inner.lineTo(x + a, y + b * 0.36)
    return out, inner


def paint_label(p, w, h, name, folder=False, text=None, icon=None):
    """Az ikon és alatta a név, a beállított színekkel."""
    text, icon = text or text_ink(), icon or icon_ink()
    b = h * 0.5
    a = b * 1.25 if folder else b * 0.78
    out, inner = (_folder_icon if folder else _sheet_icon)((w - a) / 2, h * 0.13, a, b)
    width = max(1.6, h * 0.02)
    dim = 120 if QColor(icon).lightness() > 120 else 0             # sötét jel alá nem kell árnyék
    p.setBrush(Qt.BrushStyle.NoBrush)
    for color, w_pen, off in ((QColor(30, 45, 55, dim // 2), width + 2, 1.2), (QColor(30, 45, 55, dim), width, 1),
                              (QColor(icon), width, 0)):
        p.setPen(QPen(color, w_pen, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(out.translated(0, off))
        p.drawPath(inner.translated(0, off))
    p.fillPath(out, faded(icon, 50))
    font = QFont(p.font())
    font.setPixelSize(max(11, round(h * 0.11)))
    font.setWeight(QFont.Weight.DemiBold)
    p.setFont(font)
    name = p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideMiddle, round(w - 24))
    box = QRectF(8, h * 0.71, w - 16, h * 0.2)
    if QColor(text).lightness() > 120:
        p.setPen(QColor(30, 45, 55, 130))
        p.drawText(box.translated(0, 1), Qt.AlignmentFlag.AlignCenter, name)
    p.setPen(QColor(text))
    p.drawText(box, Qt.AlignmentFlag.AlignCenter, name)


def blank(w, h, dpr) -> QPixmap:
    pix = QPixmap(max(1, round(w * dpr)), max(1, round(h * dpr)))
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.GlobalColor.transparent)
    return pix


def pane_pixmap(w, h, dpr, name, folder=False, pad=PAD, text=None, icon=None) -> QPixmap:
    """Kész üveglap ikonnal és névvel; pad: üres hely körben, benne az árnyék."""
    pix = blank(w + 2 * pad, h + 2 * pad, dpr)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(pad, pad)
    radius = min(18.0, w * 0.055)
    if pad:
        _shadow(p, QRectF(1, 1, w - 2, h - 2), radius, pad - 5, 8, 2)
    paint_glass(p, w, h, radius)
    paint_label(p, w, h, name, folder, text, icon)
    p.end()
    return pix


def sample_pane(w, h, dpr, name, text, icon, glass, strength, clear=0) -> QPixmap:
    """Minta a még el nem mentett színekkel; a nyitott üvegablakokat nem változtatja meg."""
    saved, saved_clear = dict(_TINT), _CLEAR["value"]
    _TINT.update(_valid_tint(glass, strength))
    _CLEAR["value"] = _valid_clear(clear)
    try:
        pane = pane_pixmap(w, h, dpr, name, text=text, icon=icon)
    finally:
        _TINT.update(saved)
        _CLEAR["value"] = saved_clear
    if not _valid_clear(clear):
        return pane
    out = blank(w + 2 * PAD, h + 2 * PAD, dpr)       # színes háttér előtt látszik, mennyire átlátszó
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    back = QLinearGradient(0, 0, w + 2 * PAD, h + 2 * PAD)
    for at, color in ((0, "#e8503a"), (0.45, "#8a3f96"), (1, "#2a5fc0")):
        back.setColorAt(at, QColor(color))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(back)
    p.drawRoundedRect(QRectF(0, 0, w + 2 * PAD, h + 2 * PAD), 10, 10)
    p.drawPixmap(0, 0, pane)
    p.end()
    return out


def glass_swatch(name, w, h) -> QPixmap:
    """Kis üres üveglap a színválasztó lenyílójába; mindig tömör, hogy a színe látszódjon."""
    saved, saved_clear = dict(_TINT), _CLEAR["value"]
    _TINT.update(_valid_tint(name, STRENGTH_DEFAULT))
    _CLEAR["value"] = 0
    try:
        pix = blank(w, h, 1.0)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_glass(p, w, h, 5)
        p.end()
        return pix
    finally:
        _TINT.update(saved)
        _CLEAR["value"] = saved_clear


class Csuszka(QWidget):
    """Vékony folyamatjelző fénylő ponttal. Csak mutat, kattintani nem lehet rá."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(18)
        self.value = 0.0
        self.setAccessibleName("Folyamat")
        ink_bus().changed.connect(self.update)

    def set_percent(self, value):
        value = max(0.0, min(100.0, float(value)))
        if value != self.value:
            self.value = value
            self.setAccessibleDescription(f"{int(value)}%")
            self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        y, left, right = self.height() / 2, 12, self.width() - 12
        x = left + (right - left) * self.value / 100
        p.setBrush(QColor(255, 255, 255, 90))
        p.drawRoundedRect(QRectF(left, y - 1.5, right - left, 3), 1.5, 1.5)
        p.setBrush(QColor(icon_ink()))
        p.drawRoundedRect(QRectF(left, y - 1.5, x - left, 3), 1.5, 1.5)
        glow = QRadialGradient(QPointF(x, y), 11)
        glow.setColorAt(0.4, QColor(255, 255, 255, 170))
        glow.setColorAt(1, QColor(255, 255, 255, 0))
        p.setBrush(glow)
        p.drawEllipse(QPointF(x, y), 11, 11)
        p.setBrush(QColor(icon_ink()))
        p.drawEllipse(QPointF(x, y), 6, 6)
        p.end()
