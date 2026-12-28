"""Kezdőlapi üvegkártyák bemutatása a tényleges asztali elrendezéssel."""

from pathlib import Path

from PyQt6.QtCore import QPoint, QPointF, QProcess, QRectF, Qt
from PyQt6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPixmap,
    QRadialGradient,
    QRegion,
)
from PyQt6.QtWidgets import QWidget

from .intro import player


def smooth(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def layers(p, parts, w, h, t):
    """Másodpercben megadott idő. A fejléc és a sáv után a sorok lépnek be."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    mask = QPainterPath()
    mask.setFillRule(Qt.FillRule.WindingFill)
    for i, (rect, image) in enumerate(parts):
        if i == 0:
            start, dx, dy, duration = 0.82, 0, -rect.height() - 12, 1.15
        elif i == 1:
            start, dx, dy, duration = 1.78, -rect.width() - 10, 0, 1.15
        else:
            start = 2.4 + (i - 2) * 2.65 / max(1, len(parts) - 3)
            dx, dy, duration = 0, min(h * 0.38, rect.height() * 1.25), 1.16
        a = smooth((t - start) / duration)
        if not a:
            continue
        dest = rect.translated(dx * (1 - a), dy * (1 - a))
        if i >= 2:
            k = 0.10 * (1 - a)
            dest.adjust(rect.width() * k, rect.height() * k, -rect.width() * k, -rect.height() * k)
        p.setOpacity(smooth(a * 1.6))
        p.drawPixmap(dest, image, QRectF(image.rect()))
        mask.addRoundedRect(dest, 14, 14)
        if a < 1:
            glow = QRadialGradient(QPointF(dest.left() + a * dest.width(), dest.top() + 4), 38)
            glow.setColorAt(0, QColor(255, 255, 255, 245))
            glow.setColorAt(0.16, QColor(185, 224, 255, 120))
            glow.setColorAt(1, QColor(160, 220, 255, 0))
            p.fillRect(dest, glow)
    p.setOpacity(1)
    if 6.8 < t < 9.18:
        p.setClipPath(mask, Qt.ClipOperation.IntersectClip)
        x = (w + h * 0.6 + w * 0.4) * (t - 6.8) / 2.38 - w * 0.2
        g = QLinearGradient(x - w * 0.17, 0, x + w * 0.17, w * 0.204)
        for pos, c in (
            (0, "#00ffffff"),
            (0.31, "#17c8f5ff"),
            (0.44, "#55efffff"),
            (0.49, "#aaffffff"),
            (0.52, "#74ccfaff"),
            (0.55, "#43e4b7ff"),
            (0.58, "#36ffcc8f"),
            (0.68, "#18ffffff"),
            (1, "#00ffffff"),
        ):
            g.setColorAt(pos, QColor(c))
        p.fillRect(QRectF(0, 0, w, h), g)
    p.restore()


def snapshot(widget, flags=QWidget.RenderFlag.DrawChildren):
    dpr = widget.devicePixelRatioF()
    pix = QPixmap(widget.size() * dpr)
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.GlobalColor.transparent)
    widget.render(pix, QPoint(), QRegion(), flags)
    return pix


def card_layout(win):
    """Induláskor a meghajtók és a többi kártya helye még változhat."""
    home = win.home_page
    viewport = home.home_scroll.viewport()
    return (viewport.mapTo(win.central, QPoint()), viewport.size(),
            home.dash.mapTo(win.central, QPoint()),
            tuple((cid, home.dash.cards[cid][0].geometry()) for cid in home.dash.visible_ids()
                  if home.dash.cards[cid][0].isVisible()))


def capture(win):
    home = win.home_page
    target = win.central

    def box(widget):
        return QRectF(QPointF(widget.mapTo(target, QPoint())), widget.size().toSizeF())

    viewport = box(home.home_scroll.viewport())
    parts = []
    header = getattr(home, "header_glass", None)
    if header is not None:
        parts.append((box(header), snapshot(header)))
    else:
        area = home.header_layout.geometry()
        area.moveTopLeft(home.home_scroll.widget().mapTo(target, area.topLeft()))
        parts.append((QRectF(area), target.grab(area)))
    parts.append((box(win.side), snapshot(win.side)))
    cards = []
    for cid in home.dash.visible_ids():
        card = home.dash.cards[cid][0]
        if not card.isVisible():
            continue
        original = box(card)
        visible = original.intersected(viewport)
        if visible.isEmpty():
            continue
        pic = snapshot(card)
        if visible != original:
            offset = visible.translated(-original.topLeft())
            pic = pic.copy(
                QRectF(
                    offset.topLeft() * pic.devicePixelRatio(), offset.size() * pic.devicePixelRatio()
                ).toRect()
            )
        cards.append((visible, pic))
    parts.extend(sorted(cards, key=lambda pair: (pair[0].top(), pair[0].left())))
    return parts


def start_audio(parent):
    cmd = player()
    path = Path(__file__).with_name("prizma.wav")
    if cmd and path.is_file():
        proc = QProcess(parent)
        proc.start(cmd[0], cmd[1:] + [str(path)])
        return proc
