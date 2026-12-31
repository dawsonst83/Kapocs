"""A mérések helyi, billentyűzet és egér nélkül is olvasható kijelzője."""
from PyQt6.QtCore import Qt, QRectF, QPointF, QTimer, pyqtSlot
from PyQt6.QtGui import QColor, QPainter, QPen, QLinearGradient
from PyQt6.QtWidgets import QWidget
from .nyelv import tr


class Meter(QWidget):
    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.setFixedHeight({"system": 164, "network": 200, "translation": 162}[kind])
        self.setMinimumWidth(310)
        self.timer = QTimer(self, interval=24)
        self.timer.timeout.connect(self.animate)
        self.clear()

    def clear(self):
        self.timer.stop()
        self.data = {}
        self.history = {"down": [], "up": []}
        self.display = {}
        self.hide()

    @pyqtSlot(dict)
    def feed(self, values):
        self.data.update(values)
        for key in self.history:
            if key in values and values[key] is not None:
                self.history[key].append(values[key])
        self.show()
        self.timer.start()
        self.update()

    def animate(self):
        moving = False
        for key, value in self.data.items():
            if not isinstance(value, (float, int)):
                continue
            current = self.display.get(key, 0)
            if abs(current - value) < .005:
                self.display[key] = value
            else:
                self.display[key] = current + .28 * (value - current)
                moving = True
        if not moving:
            self.timer.stop()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = self.width()
        ink = self.palette().windowText().color()
        dark = ink.lightness() > 135
        track = QColor(ink)
        track.setAlpha(36)
        blue, teal = ("#63baff", "#39dec0") if dark else ("#226ad0", "#008372")
        glass = QLinearGradient(0, 0, width, self.height())
        glass.setColorAt(0, QColor(117, 180, 236, 40))
        glass.setColorAt(1, QColor(74, 194, 179, 18))
        p.setPen(QPen(track, 1))
        p.setBrush(glass)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 14, 14)
        p.setBrush(Qt.BrushStyle.NoBrush)

        def label(x, y, w, text, size=13, bold=False, align=Qt.AlignmentFlag.AlignHCenter):
            font = self.font()
            font.setBold(bold)
            font.setPixelSize(size)
            p.setFont(font)
            p.setPen(ink)
            p.drawText(QRectF(x, y, w, 24), align | Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, max(1, int(w))))

        def arc(center, key, title, maximum, color, unit):
            box = QRectF(center - 42, 17, 84, 84)
            v = self.data.get(key)
            portion = min(1, self.display.get(key, 0) / maximum) if v is not None else 0
            for fraction, shade in ((1, track), (portion, QColor(color))):
                p.setPen(QPen(shade, 8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawArc(box, 220*16, -round(260*16*fraction))
            text = "—" if v is None else (f"{v:.0f}%" if unit == "%" else f"{v:.1f}")
            label(center-40, 43, 80, text, 17 if len(text) < 7 else 13, True)
            if unit != "%":
                label(center-38, 63, 76, unit, 11)
            label(center-70, 97, 140, title, 13, True)

        if self.kind == "system":
            for i, key in enumerate(("cpu", "ram", "gpu")):
                value = self.data.get(key) or 0
                color = "#da4852" if value >= 85 else "#dc9217" if value >= 65 else teal
                arc(width*(i+.5)/3, key, key.upper(), 100, color, "%")
            disk = self.data.get("disk")
            label(8, 129, width-16, tr("Próbaírás") + (" · —" if disk is None else f" · {disk:.1f} MiB/s"), 14, True)
        elif self.kind == "network":
            maximum = max([10] + self.history["down"] + self.history["up"])
            for i, (key, title, color) in enumerate((("down", "Letöltés", blue), ("up", "Feltöltés", teal))):
                center = width*(i+.5)/2
                arc(center, key, tr(title), maximum, color, "Mbit/s")
                points = self.history[key]
                left, span = i*width/2+20, width/2-40
                p.setPen(QPen(track, 1))
                p.drawLine(QPointF(left, 159), QPointF(left+span, 159))
                p.setPen(QPen(QColor(color), 2.5))
                last = None
                for j, rate in enumerate(points):
                    point = QPointF(left+span*j/max(1, len(points)-1), 158-32*rate/maximum)
                    if last is not None:
                        p.drawLine(last, point)
                    last = point
                if last is not None:
                    p.drawEllipse(last, 2, 2)
            if "latency" in self.data:
                label(6, 168, width-12, f"HTTPS · {self.data['latency']:.1f} ms     Jitter · {self.data['jitter']:.1f} ms", 13, True)
        else:
            keys = ("masodperc", "forditas", "hangido")
            maximum = max(.001, sum(self.data.get(k, 0) for k in keys))
            for i, (key, title, color) in enumerate(zip(keys, ("Felismerés", "Fordítás", "Magyar hang"), (blue, teal, "#9964d4"))):
                y = 12 + 34*i
                label(14, y, 108, tr(title), 13, True, Qt.AlignmentFlag.AlignLeft)
                value = self.data.get(key)
                for shade, part in ((track, 1), (QColor(color), self.display.get(key, 0)/maximum)):
                    p.setPen(QPen(shade, 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    if part:
                        p.drawLine(QPointF(125, y+12), QPointF(125+(width-222)*part, y+12))
                label(width-88, y, 74, "—" if value is None else f"{value:.2f} s", 13, True, Qt.AlignmentFlag.AlignRight)
            label(8, 121, width-16, self.data.get("profile", ""), 15, True)
        p.end()
