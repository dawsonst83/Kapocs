"""A tálcaikon és az oldalsáv gombjának jelzése, amíg a tolmács figyel. Külön fájl, hogy a tolmács többi része ne töltődjön be hozzá."""
from PyQt6.QtCore import QPointF, QRectF
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen


def dot(p, area):
    """Piros pont az ikon helyének bal alsó sarkába; a jobb felső az olvasatlanok számáé."""
    side = area.width()
    r = side * 0.17
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("white"), max(1.0, side * 0.05)))
    p.setBrush(QColor("#E5262B"))
    p.drawEllipse(QPointF(area.left() + r + side * 0.04, area.top() + side - r - side * 0.04), r, r)
    p.restore()


def listening_icon(icon) -> QIcon:
    """A tálcaikon a piros ponttal."""
    out = QIcon()
    for size in (22, 32, 48, 64, 128):
        picture = icon.pixmap(size, size)
        side = min(picture.width(), picture.height()) / picture.devicePixelRatio()
        p = QPainter(picture)
        dot(p, QRectF(0, 0, side, side))
        p.end()
        out.addPixmap(picture)
    return out
