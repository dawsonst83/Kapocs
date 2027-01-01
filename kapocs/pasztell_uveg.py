"""Pasztell üvegikonok. A rajz mérete 100 × 100 egység."""
from functools import lru_cache

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

from .folyekony_uveg import _gradient

COLORS = {
    "house": "#79a9d8", "settings": "#8796a7", "trash-2": "#63636c",
    "mail": "#e37d93", "globe": "#55accf", "calendar": "#e89263",
    "calendar-days": "#e89263", "search": "#44b3a5", "folder-plus": "#dca25d",
    "layout-grid": "#78a5dc", "eye": "#52bbb3", "image": "#cf77ab",
    "download": "#a080cf", "music": "#73abdf", "zip": "#75c69f",
    "pdf": "#e8756c", "file-text": "#d9a362", "lock": "#76a6cc",
    "code": "#3eaea5", "film": "#9384cb",
}


def _shadow(p, path, color):
    p.save()
    outside = QPainterPath()
    outside.addRect(QRectF(0, 0, 100, 100))
    p.setClipPath(outside.subtracted(path))
    p.setPen(Qt.PenStyle.NoPen)
    for x in range(-2, 5, 2):
        for y in range(-1, 6):
            p.fillPath(path.translated(1.7+x*1.35, 2.2+y*1.4), color)
    p.restore()


def _plate(p, rect, tint, radius):
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    a, b = rect.topLeft(), rect.bottomRight()
    hue, sat, light, _ = QColor(tint).getHsl()
    def shade(l, alpha):
        return QColor.fromHsl(hue, min(160, sat) * 2 // 5, l, alpha)
    _shadow(p, path, QColor(30, 42, 55, 2))
    p.fillPath(path, shade(108 + light//2, 72))
    p.fillPath(path, _gradient(a, b, [(0, '#9cffffff'), (.309, '#4affffff'),
                                      (.316, '#00ffffff'), (.73, '#07ffffff'), (1, '#8affffff')]))
    p.setBrush(Qt.BrushStyle.NoBrush)
    for inset, width, stops in (
        (0, .86, [(0, '#eaffffff'), (.22, shade(64, 199)), (.49, '#caffffff'), (.82, shade(70, 192)), (1, 'white')]),
        (1.35, 1.1, [(0, 'white'), (.43, '#30ffffff'), (.76, '#55ffffff'), (1, 'white')]),
        (2.6, 1.6, [(0, '#2257667a'), (.58, '#02ffffff'), (1, '#98ffffff')]),
        (4.4, 2.2, [(0, '#08ffffff'), (.4, '#10526174'), (1, '#22ffffff')]),
    ):
        p.setPen(QPen(_gradient(a, b, stops), width))
        p.drawRoundedRect(rect.adjusted(inset, inset, -inset, -inset), radius-inset, radius-inset)


def _folder(p, tint, name, mark):
    from PyQt6.QtCore import QPointF
    from PyQt6.QtGui import QRadialGradient

    p.scale(.5, .5)
    rear = QPainterPath()
    rear.addRoundedRect(QRectF(11, 22, 172, 148), 13, 13)
    front = QPainterPath(QPointF(12, 51))
    front.lineTo(182, 51)
    front.quadTo(195, 51, 193, 64)
    front.lineTo(185, 157)
    front.quadTo(184, 171, 171, 171)
    front.lineTo(23, 171)
    front.quadTo(10, 171, 9, 157)
    front.lineTo(1, 64)
    front.quadTo(0, 51, 12, 51)
    front.closeSubpath()
    hue, sat, light, _ = QColor(tint).getHsl()
    def shade(l, alpha):
        return QColor.fromHsl(hue, min(118, sat), l, alpha)

    def gradient(x, y, u, v, stops):
        return _gradient(QPointF(x, y), QPointF(u, v), stops)

    def stroke(path, width, brush):
        p.setPen(QPen(brush, width))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)

    p.save()
    p.scale(2, 2)
    from PyQt6.QtGui import QTransform
    _shadow(p, QTransform.fromScale(.5, .5).map(front.united(rear)), QColor(30, 42, 55, 2))
    p.restore()
    p.fillPath(rear, gradient(0, 22, 0, 170, [(0, shade(205, 85)), (.25, shade(163, 72)), (1, shade(151, 44))]))
    stroke(rear, 1.15, gradient(10, 22, 182, 62, [(0, shade(47, 202)), (.32, shade(92, 123)),
                                                (.76, shade(78, 187)), (1, shade(73, 100))]))
    inner = QPainterPath()
    inner.addRoundedRect(QRectF(13, 24, 168, 144), 11, 11)
    stroke(inner, 1.6, QColor(255, 255, 255, 151))
    p.fillPath(rear, gradient(0, 22, 0, 51, [(0, '#9affffff'), (.31, '#4affffff'),
                                             (.61, '#00586579'), (1, '#08465678')]))
    p.fillPath(front, gradient(12, 54, 152, 165, [(0, shade(224, 65)), (.65, shade(165, 42)), (1, shade(192, 34))]))
    p.save()
    p.setClipPath(front)
    # A fényvisszaverődés a hátlap szélétől indul.
    shine = QPainterPath(QPointF(11, 51))
    shine.lineTo(89, 51)
    shine.lineTo(12, 165)
    shine.closeSubpath()
    p.fillPath(shine, gradient(38, 51, 53, 134, [(0, '#86ffffff'), (1, '#00ffffff')]))
    p.fillPath(front, gradient(0, 51, 0, 171, [(0, '#83ffffff'), (.039, '#19ffffff'), (.32, '#00ffffff'),
                                             (.87, '#00ffffff'), (.95, '#30ffffff'), (.985, '#3c243747'), (1, '#d8ffffff')]))
    for x, direction in ((11, 1), (183, -1)):
        p.fillPath(front, gradient(x, 0, x+direction*14, 0, [(0, '#03ffffff'), (.08, '#aeffffff'),
                                                       (.24, '#4dffffff'), (1, '#00ffffff')]))
    p.restore()
    stroke(front, 1.12, gradient(1, 60, 193, 69, [(0, shade(40, 211)), (.22, shade(77, 104)),
                                                (.65, shade(55, 110)), (.92, shade(68, 153)), (1, shade(38, 210))]))
    stroke(front.translated(0, 1.4), .8, QColor(255, 255, 255, 170))
    for x, y in ((18, 163), (175, 164)):
        spot = QRadialGradient(QPointF(x, y), 14)
        for t, c in ((0, '#faffffff'), (.28, '#aaffffff'), (.7, '#17ffffff'), (1, '#00ffffff')):
            spot.setColorAt(t, QColor(c))
        p.fillPath(front, spot)
    if not name:
        return
    symbol = QPainterPath()
    if name == "music":
        for x, y in ((74, 134), (112, 125)):
            symbol.addEllipse(QRectF(x-10, y-9, 21, 17))
            symbol.addRect(QRectF(x+7, y-44, 4, 44))
        symbol.setFillRule(Qt.FillRule.WindingFill)
        symbol.moveTo(81, 87)
        symbol.lineTo(123, 76)
        symbol.lineTo(123, 91)
        symbol.lineTo(81, 102)
        symbol.closeSubpath()
    elif name == "lock":
        symbol.addRoundedRect(QRectF(69, 103, 56, 41), 6, 6)
        symbol.addEllipse(QRectF(91, 113, 12, 12))
        symbol.addRect(QRectF(94, 125, 6, 9))
        arch = QPainterPath(QPointF(81, 103))
        arch.lineTo(81, 95)
        arch.cubicTo(81, 74, 113, 74, 113, 95)
        arch.lineTo(113, 103)
    elif name == "code":
        for x, dx in ((55, 18), (139, -18)):
            symbol.moveTo(x+dx, 91)
            symbol.lineTo(x, 110)
            symbol.lineTo(x+dx, 129)
        symbol.moveTo(106, 81)
        symbol.lineTo(88, 139)
    elif name == "download":
        symbol.moveTo(97, 81)
        symbol.lineTo(97, 126)
        symbol.moveTo(78, 109)
        symbol.lineTo(97, 128)
        symbol.lineTo(116, 109)
        symbol.moveTo(70, 144)
        symbol.lineTo(124, 144)
    else:
        p.scale(2, 2)
        p.translate(0, 7)
        _symbol(p, mark, "", name, "folder")
        return
    for dy, ink in ((6, '#10433235'), (4, '#15413235'), (2, '#18413235'), (0, '#cfffffff')):
        p.save()
        p.translate(dy*.65, dy)
        if name in ("code", "download", "lock"):
            p.setPen(QPen(QColor(ink), 6.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(arch if name == "lock" else symbol)
        if name in ("music", "lock"):
            p.fillPath(symbol, QColor(ink))
        p.restore()


def _porcelain_folder(p, tint):
    rear, front = QPainterPath(), QPainterPath()
    rear.addRoundedRect(QRectF(21, 9, 82, 73), 6, 6)
    front.addRoundedRect(QRectF(20, 26, 85, 60), 5, 5)
    p.setPen(Qt.PenStyle.NoPen)
    for x in range(-4, 5):
        for y in range(-4, 5):
            if x*x + y*y <= 16:
                p.fillPath(front.translated(1+x*1.6, 5+y*1.6), QColor(31, 50, 69, 2))
    for path, start, end, colors in (
        (rear, 9, 29, ("#f2f8fc", "#dce9f2", "#c9dbe8")),
        (front, 26, 86, ("#f3f9fc", "#e4eff6", "#cee1ef")),
    ):
        fill = QLinearGradient(0, start, 0, end)
        for t, value in zip((0, .56, 1), colors):
            color = QColor(value)
            if tint != "#acbac9":
                color.setHsl(QColor(tint).hslHue(), 92, color.lightness())
            fill.setColorAt(t, color)
        p.fillPath(path, fill)
        p.save()
        p.setClipPath(path)
        shine = QLinearGradient(0, start, 0, start+5)
        shine.setColorAt(0, QColor("#aeffffff"))
        shine.setColorAt(1, QColor("#00ffffff"))
        p.fillPath(path, shine)
        p.restore()


def _finish(p, rect, radius, tint, clear):
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    a, b = rect.topLeft(), rect.bottomRight()
    hue = QColor(tint).hslHue()
    _shadow(p, path, QColor(22, 32, 45, 2))
    if clear:
        p.fillPath(path, _gradient(a, b, [(0, "#82ffffff"), (.32, "#38ffffff"),
                                            (.33, "#050e2233"), (.78, "#12384755"), (1, "#50ffffff")]))
        edge = QColor.fromHsl(hue, 66, 104, 189)
        for inset, width, stops in (
                (0, 1.1, [(0, "white"), (.27, edge), (.47, "#c8ffffff"), (.74, edge), (1, "white")]),
                (1.7, 1.6, [(0, "white"), (.4, "#448597a4"), (.76, "#52ffffff"), (1, "white")]),
                (3.4, .9, [(0, "#aaffffff"), (.5, "#10273943"), (1, "#ddffffff")])):
            p.setPen(QPen(_gradient(a, b, stops), width))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect.adjusted(inset, inset, -inset, -inset), radius-inset, radius-inset)
    else:
        pale = QColor.fromHsl(hue, 48, 232, 241)
        p.fillPath(path, _gradient(a, rect.bottomLeft(), [(0, "#faffffff"), (.85, pale),
                                                           (1, pale.lighter(104))]))
        p.setPen(QPen(QColor("#eaffffff"), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)


def _midnight(p, kind, color):
    from PyQt6.QtCore import QPointF
    from PyQt6.QtGui import QRadialGradient
    doc = kind == "document"
    hue = QColor(color).hslHue() if doc else 198
    def tint(light, alpha=255):
        return QColor.fromHsl(hue, 132 if doc else 83, light, alpha)

    p.save()
    p.translate(49, 90)
    p.scale(1, .24)
    halo = QRadialGradient(QPointF(0, 0), 45)
    halo.setColorAt(0, tint(180, 95))
    halo.setColorAt(1, tint(120, 0))
    p.fillRect(QRectF(-46, -46, 92, 92), halo)
    p.restore()
    path = QPainterPath()
    if doc:
        path.moveTo(24, 4)
        path.lineTo(63, 4)
        path.lineTo(83, 24)
        path.lineTo(83, 76)
        path.quadTo(83, 85, 74, 85)
        path.lineTo(24, 85)
        path.quadTo(15, 85, 15, 76)
        path.lineTo(15, 13)
        path.quadTo(15, 4, 24, 4)
    else:
        path.addRoundedRect(QRectF(8, 3, 82, 82), 17, 17)
    path.closeSubpath()
    r = path.boundingRect()
    a, b = r.topLeft(), r.bottomRight()
    p.fillPath(path, _gradient(a, b, [(0, tint(209, 195)), (.25, tint(113, 174)),
                                        (.64, tint(65, 194)), (1, tint(178, 210))]))
    p.fillPath(path, _gradient(a, r.bottomLeft(), [(0, "#45ffffff"), (.17, "#0bffffff"),
                                                     (.83, "#00ffffff"), (1, tint(190, 88))]))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(_gradient(a, b, [(0, "#eeffffff"), (.5, tint(188, 165)), (1, tint(223))]), 1.25))
    p.drawPath(path)
    if doc:
        flap = QPainterPath(QPointF(63, 4))
        flap.lineTo(63, 17)
        flap.quadTo(63, 24, 70, 24)
        flap.lineTo(83, 24)
        flap.closeSubpath()
        p.fillPath(flap, _gradient(QPointF(64, 24), QPointF(74, 14), [(0, tint(176)), (1, tint(69))]))
        p.setPen(QPen(tint(212), .85))
        p.drawPath(flap)
    p.translate(0, -4 if not doc else 1)
    return tint(204 if doc else 222)


def tile(mark, tint, px, letter=None, *, logo=False, name="", kind="tile", style="pastel"):
    side = max(160, px)
    pm = QPixmap(side, side)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    p.scale(side / 100, side / 100)
    try:
        color = tint if kind == "folder" else COLORS.get(name, tint)
        if kind == "folder" and style == "porcelain":
            p.save()
            p.translate(-13, 1)
            _porcelain_folder(p, color)
            p.restore()
            p.translate(0, 9)
            _symbol(p, mark, letter, name, kind, QColor.fromHsl(QColor(color).hslHue(), 34, 128), outline=True)
        elif kind == "folder":
            _folder(p, color, name, mark)
        elif style == "midnight":
            ink = _midnight(p, kind, color)
            if logo:
                p.drawPixmap(17, 16, 63, 63, mark)
            else:
                _symbol(p, mark, letter, name, kind, ink, glow=True)
        elif style in ("porcelain", "porcelain_glass", "crystal"):
            clear = style == "crystal"
            if kind == "document":
                _finish(p, QRectF(15, 4, 67, 87), 8, color, clear)
            else:
                _finish(p, QRectF(5, 4, 87, 87), 16, color, clear)
            if logo:
                p.drawPixmap(17, 16, 63, 63, mark)
            else:
                ink = None if clear else QColor.fromHsl(QColor(color).hslHue(), 34, 128)
                _symbol(p, mark, letter, name, kind, ink, outline=True)
        else:
            if kind == "document":
                _plate(p, QRectF(14, 5, 69, 86), color, 8)
            else:
                _plate(p, QRectF(5, 4, 87, 87), color, 13)
            if logo:
                p.drawPixmap(17, 16, 63, 63, mark)
            else:
                _symbol(p, mark, letter, name, kind)
    finally:
        p.end()
    return pm if side == px else pm.scaledToWidth(px, Qt.TransformationMode.SmoothTransformation)


def _symbol(p, mark, letter, name, kind, tone=None, outline=False, glow=False):
    layers = ((0, tone),) if tone is not None else ((4, '#1140334a'), (2.6, '#20516076'), (1.3, '#28516076'), (0, '#dbfaffff'))
    if glow:
        layers = ((2, "#88304754"), (-.7, "#ccffffff"), (0, tone))
    for offset, ink in layers:
        p.save()
        p.translate(offset*.55, offset)
        pen = QPen(QColor(ink), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        if name == "globe":
            p.drawEllipse(QRectF(23, 22, 51, 51))
            p.drawEllipse(QRectF(36, 22, 25, 51))
            p.drawLine(23, 48, 74, 48)
            p.drawLine(49, 23, 49, 72)
            for y, bend in ((34, 6), (62, -6)):
                arc = QPainterPath()
                arc.moveTo(28, y)
                arc.quadTo(49, y+bend, 69, y)
                p.drawPath(arc)
        elif name == "layout-grid" and not outline:
            for x in (25, 52):
                for y in (24, 51):
                    square = QPainterPath()
                    square.addRoundedRect(QRectF(x, y, 21, 21), 3, 3)
                    p.fillPath(square, QColor(ink))
        elif name == "house" and not outline:
            house = QPainterPath()
            house.moveTo(20, 46)
            for x, y in ((48, 20), (76, 46), (69, 46), (69, 73), (54, 73), (54, 54),
                         (42, 54), (42, 73), (27, 73), (27, 46)):
                house.lineTo(x, y)
            house.closeSubpath()
            p.fillPath(house, QColor(ink))
        elif name == "code":
            for x, direction in ((31, 1), (67, -1)):
                for y in (40, 56):
                    p.drawLine(x, 48, x+8*direction, y)
            p.drawLine(45, 61, 53, 35)
        elif name == "zip":
            for j in range(15):
                x = 44 if j % 2 else 48
                p.drawLine(x, 8+j*3, x+5, 8+j*3)
            p.drawRoundedRect(QRectF(42, 51, 13, 20), 5, 5)
            p.drawLine(48, 64, 49, 64)
        elif name == "pdf" or name == "file-text":
            for i, length in enumerate([41, 41, 27] if name == "pdf" else [41, 41, 32, 41, 24]):
                p.drawLine(28, 31+i*8, 28+length, 31+i*8)
            if name == "pdf":
                font = QFont()
                font.setBold(True)
                badge = QPainterPath()
                badge.addRoundedRect(QRectF(30, 58, 37, 17), 3, 3)
                p.fillPath(badge, QColor(ink))
                if offset == 0:
                    font.setPixelSize(12)
                    p.setFont(font)
                    p.setPen(QColor("#512f34" if glow else "white" if tone is not None else "#87919c" if outline else "#ae8989"))
                    p.drawText(QRectF(30, 58, 37, 17), Qt.AlignmentFlag.AlignCenter, "PDF")
        elif mark is not None:
            layer = QPixmap(mark)
            q = QPainter(layer)
            q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            q.fillRect(layer.rect(), QColor(ink))
            q.end()
            size = 39 if kind == "folder" else 48 if kind == "document" else 57
            p.drawPixmap(49-size//2, 48-size//2, size, size, layer)
        elif letter:
            font = QFont()
            font.setBold(True)
            font.setPixelSize(min(38, 74 // len(letter)))
            p.setFont(font)
            p.drawText(QRectF(5, 4, 87, 87), Qt.AlignmentFlag.AlignCenter, letter)
        p.restore()


@lru_cache(maxsize=64)
def file_icon(kind, name, tint, label="", *, style="pastel"):
    from .common import lucide_pixmap
    mark = lucide_pixmap(name, 180, "white", 1.75, raw=True) if name else None
    if name == "music":
        label = "♫"
    return QIcon(tile(mark, tint, 384, label, name=name, kind=kind, style=style))
