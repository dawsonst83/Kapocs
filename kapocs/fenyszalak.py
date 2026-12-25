"""Fényszálak + Aurora: középről fényszálak futnak a kártyákhoz (a prizma.py nyolcadik effektje).

Amelyikhez a fény odaér, az felvillan, és halványan megjelenik. Ezután sarki fény úszik át balról jobbra a képen, és
maga mögött hagyja a kész kártyákat. Minden az eltelt időből (0..1) számolódik, ezért bármelyik pillanata külön is
kirajzolható. A sarki fény elmosott, ezért kicsiben készül, és felnagyítva kerül a képre."""
import math
from functools import lru_cache

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF, QRadialGradient

LENGTH = 5000                                  # ms
RUN = (.04, .38)                               # ekkor futnak a szálak; a leghosszabb a végére ér oda
DARK = (.46, .64)                              # ekkor alszanak ki
AURORA = (.34, .97)                            # ekkor úszik át a sarki fény
FAINT = .4                                     # ennyire látszik a kártya, amíg a sarki fény oda nem ér
FIBERS = ("#6eebff", "#cd8cff", "#6eebff", "#7dffd4")
# szín, eltolás és szélesség a kép magasságához mérve, erősség
RIBBONS = (("#3cc8dc", -.12, 1.30, .34), ("#46f0c8", .02, .46, .58), ("#5a96ff", -.22, .52, .52),
           ("#be5aff", -.47, .46, .52), ("#ff6ebe", .22, .32, .40))
BEHIND, AHEAD = .95, .70                       # a sarki fény ennyivel lóg a közepe mögé és elé (a magassághoz mérve)
RADIUS = 14


def ease(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def _color(color, alpha):
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


def wire(rect, w, h):
    """A kép közepéből a kártya felénk eső széléig vezető, derékszögben törő szál pontjai."""
    cx, cy = w / 2, h / 2
    x, y = rect.center().x(), rect.center().y()
    bend = .35 + .3 * ((rect.x() * 7 + rect.y() * 13) % 97) / 97          # ne ugyanott törjön mindegyik
    if rect.left() <= cx <= rect.right():
        if rect.top() <= cy <= rect.bottom():
            return [QPointF(cx, cy)]
        end = rect.top() if y > cy else rect.bottom()
        middle = cy + (end - cy) * bend
        return [QPointF(cx, cy), QPointF(cx, middle), QPointF(x, middle), QPointF(x, end)]
    end = rect.left() if x > cx else rect.right()
    middle = cx + (end - cx) * bend
    return [QPointF(cx, cy), QPointF(middle, cy), QPointF(middle, y), QPointF(end, y)]


def _length(points):
    return sum(abs(b.x() - a.x()) + abs(b.y() - a.y()) for a, b in zip(points, points[1:]))


def _until(points, distance):
    """A szál eleje, ennyi képpont hosszan."""
    out = [points[0]]
    for a, b in zip(points, points[1:]):
        piece = abs(b.x() - a.x()) + abs(b.y() - a.y())
        if distance < piece:
            out.append(a + (b - a) * (distance / piece))
            break
        out.append(b)
        distance -= piece
    return out


def _glow(p, at, radius, color, alpha):
    if alpha <= 0 or radius <= 0:
        return
    g = QRadialGradient(at, radius)
    g.setColorAt(0, _color("#ffffff", alpha))
    g.setColorAt(.18, _color(color, alpha * .6))
    g.setColorAt(.5, _color(color, alpha * .16))
    g.setColorAt(1, _color(color, 0))
    p.fillRect(QRectF(at.x() - radius, at.y() - radius, 2 * radius, 2 * radius), g)


@lru_cache(maxsize=None)
def _profile(color):
    """Egy szalag keresztmetszete: középen fényes, a széle felé elfogy."""
    image = QImage(64, 1, QImage.Format.Format_ARGB32_Premultiplied)
    for x in range(64):
        c = _color(color, math.exp(-((x - 31.5) / 14) ** 2) - math.exp(-(31.5 / 14) ** 2))
        image.setPixelColor(x, 0, c)
    return image


def center(t, w, h):
    """A sarki fény közepének helye: a képen kívül indul, és kívül ér célba."""
    k = max(0.0, min(1.0, (t - AURORA[0]) / (AURORA[1] - AURORA[0])))
    return -AHEAD * h + (w + (AHEAD + BEHIND) * h) * k


def aurora(p, w, h, t):
    if not AURORA[0] < t < AURORA[1]:
        return
    scale = max(3.0, h / 90)
    middle = center(t, w, h)
    left, right = max(0.0, middle - BEHIND * h), min(float(w), middle + AHEAD * h)
    if right - left < 1:
        return
    rows = math.ceil(h / scale)
    image = QImage(math.ceil((right - left) / scale) + 1, rows, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    q = QPainter(image)
    q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    source = QRectF(0, 0, 64, 1)
    for i, (color, shift, wide, power) in enumerate(RIBBONS):
        picture, wide = _profile(color), wide * h / scale
        for y in range(rows):
            v = y / rows
            x = middle + h * (shift + .11 * math.sin(4.8 * v + 8 * t + 1.4 * i) + .05 * math.sin(9.3 * v - 6 * t + i))
            q.setOpacity(power * (.72 + .28 * math.sin(7 * v + 11 * t + 2.1 * i)))
            q.drawImage(QRectF((x - left) / scale - wide / 2, y, wide, 1), picture, source)
    q.end()
    p.save()
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.drawImage(QRectF(left, 0, image.width() * scale, rows * scale), image)
    p.restore()


def _card(p, rect, pic, on, edge, zone):
    """A kártya képe: az edge előtti része kész, a zone széles sávban halványul át, a többi on erősségű."""
    dpr = pic.devicePixelRatio()
    wide, high = pic.width(), pic.height()

    def piece(a, b, alpha):
        if b > a and alpha > 0:
            p.setOpacity(alpha)
            p.drawPixmap(QRectF(rect.x() + a / dpr, rect.y(), (b - a) / dpr, high / dpr), pic, QRectF(a, 0, b - a, high))
    first = max(0, min(wide, round((edge - zone - rect.x()) * dpr)))
    last = max(0, min(wide, round((edge - rect.x()) * dpr)))
    piece(0, first, 1.0)
    step = max(2, round(zone * dpr / 32))
    for a in range(first, last, step):
        b = min(last, a + step)
        k = (edge - rect.x() - (a + b) / 2 / dpr) / zone
        piece(a, b, on + (1 - on) * ease(k))
    piece(last, wide, on)
    p.setOpacity(1)


def paint(p, parts, w, h, t):
    """parts: [(hely, kép)], t: hol tart az effekt (0..1)."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    thin = max(.6, h / 900)
    wires = [wire(rect, w, h) for rect, _pic in parts]
    lengths = [_length(points) for points in wires]
    longest = max(lengths, default=0) or 1
    run = max(0.0, min(1.0, (t - RUN[0]) / (RUN[1] - RUN[0])))
    lit = 1 - ease((t - DARK[0]) / (DARK[1] - DARK[0]))
    source = ease(t / .05) * lit
    heads = []
    if lit > 0 and run > 0:
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i, (points, length) in enumerate(zip(wires, lengths)):
            if not length:
                continue
            color = FIBERS[i % len(FIBERS)]
            path = _until(points, run * longest)
            line = QPolygonF(path)
            for width, alpha in ((9, .13), (4, .34), (1.5, .95)):
                p.setPen(QPen(_color(color, alpha * lit), width * thin, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap,
                              Qt.PenJoinStyle.RoundJoin))
                p.drawPolyline(line)
            if run * longest < length:
                heads.append((path[-1], color))
    _glow(p, QPointF(w / 2, h / 2), h * (.15 + .015 * math.sin(60 * t)), FIBERS[0], .85 * source)
    zone = .5 * h
    edge = center(t, w, h) + zone / 2 if t > AURORA[0] else -zone
    for i, ((rect, pic), length) in enumerate(zip(parts, lengths)):
        since = t - RUN[0] - (RUN[1] - RUN[0]) * length / longest          # a fény ennyi ideje ért oda
        if since <= 0:
            continue
        _card(p, rect, pic, 1.0 if t >= 1 else FAINT * ease(since / .05), edge, zone)
        flash = ease(since / .02) * (1 - ease((since - .02) / .13))
        if flash > 0:
            color = FIBERS[i % len(FIBERS)]
            frame = rect.adjusted(1, 1, -1, -1)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_color(color, .34 * flash))
            p.drawRoundedRect(frame, RADIUS, RADIUS)
            p.setBrush(Qt.BrushStyle.NoBrush)
            for width, alpha in ((7, .3), (2, 1)):
                p.setPen(QPen(_color(color, alpha * flash), width * thin))
                p.drawRoundedRect(frame, RADIUS, RADIUS)
    for at, color in heads:
        _glow(p, at, h * .035, color, .95)
    aurora(p, w, h, t)
    p.restore()
