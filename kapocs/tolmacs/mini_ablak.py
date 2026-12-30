"""A mini vezérlő: amíg a tolmács figyel, mindig látszik, hogy a hangot feldolgozza, és egy kattintással leállítható."""
import json

from PyQt6.QtCore import QPoint, QRectF, Qt
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen

from ..common import lucide_pixmap
from ..nyelv import tr
from .felirat import Movable
from .vezerlo import LOADING, PAUSED, RUNNING

HEIGHT, BUTTON = 40, 30


class Mini(Movable):
    BUTTONS = (("szunet", "Szünet"), ("allj", "Leállítás"), ("ablak", "Beállítások"), ("elrejt", "Elrejtés"))

    def __init__(self, owner, screen, floater):
        super().__init__(screen, 262, HEIGHT, floater)
        self.owner = owner
        self.setWindowTitle("Kapocs – Élő tolmács")
        self.setAccessibleName(tr("Élő tolmács"))
        self.setMouseTracking(True)
        self.over = ""

    def _rects(self) -> dict:
        left = self.width() - 8 - BUTTON * len(self.BUTTONS)
        return {key: QRectF(left + n * BUTTON, (HEIGHT - BUTTON) / 2, BUTTON, BUTTON) for n, (key, _) in enumerate(self.BUTTONS)}

    def _at(self, point) -> str:
        return next((key for key, rect in self._rects().items() if rect.contains(point)), "")

    def status(self) -> str:
        engine = self.owner.engine
        if engine.state == LOADING:
            return tr("betöltés…")
        if engine.state == PAUSED:
            return tr("szünet")
        return f"{engine.delay:.1f} {tr('mp')}".replace(".", ",") if engine.delay is not None else tr("figyel")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and (key := self._at(event.position())):
            self.owner.mini_action(key)
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        over = self._at(event.position()) if self.press is None else ""
        if over != self.over:
            self.over = over
            titles = dict(self.BUTTONS)
            self.setToolTip("Folytatás" if over == "szunet" and self.owner.engine.state == PAUSED else titles.get(over, ""))
            self.setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.OpenHandCursor)
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, _event):
        self.over = ""
        self.update()

    def dropped(self, spot):
        self.owner.options["mini_hely"] = json.dumps([self.screen().name(), spot.x(), spot.y()])

    @staticmethod
    def default_spot(screen, width):
        """Jobbra fent."""
        area, usable = screen.geometry(), screen.availableGeometry()
        return QPoint(area.width() - width - 24, usable.top() - area.top() + 24)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        shape = QPainterPath()
        shape.addRoundedRect(box, HEIGHT / 2 - 1, HEIGHT / 2 - 1)
        fill = QLinearGradient(box.topLeft(), box.bottomRight())
        fill.setColorAt(0, QColor(28, 84, 108, 238))
        fill.setColorAt(1, QColor(12, 44, 62, 238))
        p.fillPath(shape, fill)
        p.setPen(QPen(QColor(200, 240, 255, 120), 1.2))
        p.drawPath(shape)
        state = self.owner.engine.state
        self._icon(p, "headphones", QRectF(14, 11, 18, 18))
        p.setPen(Qt.PenStyle.NoPen)
        # piros pont: épp hallgat; sárga: áll vagy tölt
        p.setBrush(QColor("#FF4D4D" if state == RUNNING else "#FFC24B"))
        p.drawEllipse(QRectF(42, 15, 10, 10))
        font = self.font()
        font.setPixelSize(13)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor("#FFFFFF"))
        room = QRectF(60, 0, min(r.left() for r in self._rects().values()) - 62, HEIGHT)
        p.drawText(room, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   p.fontMetrics().elidedText(self.status(), Qt.TextElideMode.ElideRight, int(room.width())))
        for key, rect in self._rects().items():
            if key == self.over:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, 46))
                p.drawEllipse(rect.adjusted(2, 2, -2, -2))
            inner = rect.adjusted(8, 8, -8, -8)
            if key == "allj":
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#FFFFFF"))
                p.drawRoundedRect(inner.adjusted(1, 1, -1, -1), 2, 2)
                continue
            self._icon(p, {"szunet": "play" if state == PAUSED else "pause", "ablak": "settings", "elrejt": "x"}[key], inner.adjusted(-1, -1, 1, 1))
        p.end()

    @staticmethod
    def _icon(p, name, rect):
        mark = lucide_pixmap(name, round(rect.width() * 2), "#FFFFFF", 2.2, raw=True)
        if mark is not None:
            p.drawPixmap(rect, mark, QRectF(mark.rect()))
