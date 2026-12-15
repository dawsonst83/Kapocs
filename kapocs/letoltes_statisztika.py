"""A Letöltések sebességdiagramja és a szűrhető összesítés."""
from collections import deque
from datetime import datetime
import math
import time

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QToolTip, QVBoxLayout, QWidget

from .common import human_size
from .elemek import card_frame


# A sorban álló és szüneteltetett elemek csak az Összesen sorban szerepelnek.
ROWS = (("Folyamatban", 0), ("Kész", 2), ("Összesen", None))


def download_status(item):
    if item.state in ("done", "seeding", "seed_wait"):
        return 2
    if item.state == "running":
        return 0
    return 1


class DownloadSpeedChart(QWidget):
    PERIOD = 120

    def __init__(self):
        super().__init__()
        self.samples = deque(maxlen=self.PERIOD + 1)
        self.uploads = deque(maxlen=self.PERIOD + 1)
        self.setMinimumSize(220, 106)
        self.setMouseTracking(True)

    def add_sample(self, speed, upload=0):
        now = time.time()
        self.samples.append((now, max(0, speed)))
        self.uploads.append(max(0, upload))
        while self.samples and self.samples[0][0] < now - self.PERIOD:
            self.samples.popleft()
            self.uploads.popleft()
        self.update()

    def _plot(self):
        return QRectF(90, 8, max(1, self.width() - 117), max(1, self.height() - 32))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self._plot()
        fg = QColor("#42343e")
        grid = QColor(fg)
        grid.setAlpha(38)
        latest = self.samples[-1][0] if self.samples else time.time()
        peak = max((speed for _, speed in self.samples), default=0)
        peak = max(peak, max(self.uploads, default=0))
        step = 1024
        if peak > 4096:
            scale = 10 ** math.floor(math.log10(peak / 4))
            step = math.ceil(peak / (4 * scale)) * scale
        for i in range(5):
            y = r.bottom() - r.height() * i / 4
            p.setPen(grid)
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(fg)
            p.drawText(QRectF(0, y - 9, r.left() - 7, 18),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       f"{i * step * 8 / 1e6:.2f} Mbps" if i else "0 bps")
        for i in range(5):
            x = r.left() + r.width() * i / 4
            p.setPen(grid)
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            p.setPen(fg)
            label = datetime.fromtimestamp(latest - (4-i)*30).strftime("%H:%M")
            p.drawText(QRectF(x - 34, r.bottom() + 4, 68, 18), Qt.AlignmentFlag.AlignCenter, label)
        points = [QPointF(r.right() - (latest - stamp) * r.width() / self.PERIOD,
                          r.bottom() - speed * r.height() / (4 * step))
                  for stamp, speed in self.samples]
        if not points:
            return
        p.save()
        p.setClipRect(r.adjusted(0, -2, 2, 2))
        path = QPainterPath(points[0])
        for point in points[1:]:
            path.lineTo(point)
        if len(points) > 1:
            area = QPainterPath(path)
            area.lineTo(points[-1].x(), r.bottom())
            area.lineTo(points[0].x(), r.bottom())
            area.closeSubpath()
            shade = QLinearGradient(r.topLeft(), r.bottomLeft())
            shade.setColorAt(0, QColor(213, 87, 67, 96))
            shade.setColorAt(1, QColor(213, 87, 67, 12))
            p.fillPath(area, shade)
        p.setPen(QPen(QColor("#d15f50"), 2.4))
        p.drawPath(path)
        p.setBrush(QColor("#d15f50"))
        p.drawEllipse(points[-1], 2.4, 2.4)
        upload_line = QPainterPath()
        for i, (point, rate) in enumerate(zip(points, self.uploads)):
            pos = QPointF(point.x(), r.bottom() - rate * r.height() / (4 * step))
            if i:
                upload_line.lineTo(pos)
            else:
                upload_line.moveTo(pos)
        p.setPen(QPen(QColor("#138fa0"), 2))
        p.drawPath(upload_line)
        p.restore()

    def mouseMoveEvent(self, event):
        r = self._plot()
        if not self.samples or not r.contains(event.position()):
            QToolTip.hideText()
            return
        stamp = self.samples[-1][0] - (r.right() - event.position().x()) * self.PERIOD / r.width()
        if stamp < self.samples[0][0] - 1:
            QToolTip.hideText()
            return
        when, speed = min(self.samples, key=lambda sample: abs(sample[0] - stamp))
        QToolTip.showText(event.globalPosition().toPoint(),
                          f"{datetime.fromtimestamp(when):%H:%M:%S} · {human_size(speed)}/s", self)


class DownloadRings(QWidget):
    def __init__(self, name, fill, side):
        super().__init__()
        self.name, self.fill, self.side = name, fill, side
        self.count = 0
        self.fraction = None
        self.setFixedSize(110, 112)
        self.setAccessibleName(f"{name}-letöltések készültsége")

    def update_items(self, items):
        done = sum(max(0, d.done) for d in items)
        total = sum(max(d.done, d.total) for d in items)
        unknown = any(d.total <= 0 and download_status(d) != 2 for d in items)
        fraction = done / total if total and not unknown else None
        self.setToolTip(f"{self.name}: {len(items)} db · {gb(done)} / {gb(total)}"
                        + (" + ismeretlen méret" if unknown else ""))
        if (len(items), fraction) != (self.count, self.fraction):
            self.count, self.fraction = len(items), fraction
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        ring = QRectF(13, 12, 84, 62)
        for offset, base, fill in ((6, "#c8b9b9", self.side), (0, "#e4d7da", self.fill)):
            p.setPen(QPen(QColor(base), 17))
            p.drawEllipse(ring.translated(0, offset))
            if self.fraction:
                p.setPen(QPen(QColor(fill), 17))
                p.drawArc(ring.translated(0, offset), 1440, -round(5760*self.fraction))
        p.setPen(QColor("#383045"))
        font = p.font()
        font.setBold(True)
        font.setPixelSize(17)
        p.setFont(font)
        p.drawText(QRectF(0, 12, 110, 62), Qt.AlignmentFlag.AlignCenter, "—" if self.fraction is None else f"{self.fraction:.0%}")
        font.setPixelSize(12)
        p.setFont(font)
        p.drawText(QRectF(0, 94, 110, 18), Qt.AlignmentFlag.AlignCenter, f"{self.name} · {self.count} db")


def gb(value):
    return f"{value / 1024**3:.2f}".replace(".", ",") + " GB"


class DownloadStatistics(QFrame):
    def __init__(self, set_filter):
        super().__init__()
        card_frame(self)
        box = QVBoxLayout(self)
        title = QLabel("Letöltési statisztika")
        font = title.font()
        font.setBold(True)
        title.setFont(font)
        self.heading = title
        box.addWidget(title)
        row = QHBoxLayout()
        self.https_ring = DownloadRings("HTTPS", "#4f8fe8", "#345f9c")
        self.torrent_ring = DownloadRings("Torrent", "#f7ad34", "#c48d40")
        row.addWidget(self.https_ring)
        row.addWidget(self.torrent_ring)
        table = QGridLayout()
        table.setHorizontalSpacing(8)
        row.addLayout(table, 1)
        box.addLayout(row)
        for col, word in enumerate(("Darab", "Letöltve", "Hátralévő", "Összesen"), 1):
            table.addWidget(QLabel(word), 0, col, Qt.AlignmentFlag.AlignRight)
        self.buttons = []
        self.values = []
        for i, (label, status) in enumerate(ROWS):
            button = QPushButton(label)
            button.setStyleSheet("QPushButton {text-align:left;background:transparent;border:none;padding:3px;}"
                                 "QPushButton:checked {background:#ecd6de;font-weight:600;}"
                                 "QPushButton:hover {background:#dfdef6;}")
            button.setCheckable(True)
            button.clicked.connect(lambda _, value=status: set_filter(value))
            self.buttons.append(button)
            table.addWidget(button, i+1, 0)
            fields = [QLabel() for _ in range(4)]
            for col, field in enumerate(fields, 1):
                field.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                table.addWidget(field, i+1, col)
            self.values.append(fields)

    def refresh(self, items, selected):
        groups = [[], [], []]
        live = [d for d in items if d.state != "cancelled"]
        self.torrent_ring.update_items([d for d in live if getattr(d, "kind", "") == "torrent"])
        self.https_ring.update_items([d for d in live if getattr(d, "kind", "") != "torrent"])
        for item in items:
            if item.state != "cancelled":
                groups[download_status(item)].append(item)
        for i, (_label, status) in enumerate(ROWS):
            group = sum(groups, []) if status is None else groups[status]
            count, done, remaining, total, unknown = len(group), 0, 0, 0, 0
            for item in group:
                downloaded = max(0, item.done)
                size = max(downloaded, item.total)
                done += downloaded
                if item.total > 0 or download_status(item) == 2:
                    total += size
                    remaining += size - downloaded
                else:
                    unknown += 1
            if status is None:
                self.heading.setText("Letöltési statisztika   ·   " + gb(total) + (" + ?" if unknown else " összesen"))
            self.buttons[i].setChecked(selected == status)
            suffix = " + ?" if unknown else ""
            for field, value in zip(self.values[i], (f"{count} db", gb(done), gb(remaining)+suffix, gb(total)+suffix)):
                if field.text() != value:
                    field.setText(value)
                field.setToolTip("A pontos méret egyes letöltéseknél még ismeretlen." if unknown else "")
