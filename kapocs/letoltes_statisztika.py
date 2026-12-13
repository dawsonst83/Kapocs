"""A Letöltések sebességdiagramja és a szűrhető összesítés."""
from collections import deque
from datetime import datetime
import math
import time

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QConicalGradient, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QToolTip, QVBoxLayout, QWidget

from .common import human_size
from .elemek import card_frame


STATUSES = ("Folyamatban", "Hátravan", "Kész")
COLORS = (("#5145ed", "#00a8ea"), ("#ff502e", "#ffba08"), ("#00a98f", "#74cb36"))


def download_status(item):
    if item.state in ("done", "seeding"):
        return 2
    if item.state == "running":
        return 0
    return 1


class DownloadSpeedChart(QWidget):
    PERIOD = 120

    def __init__(self):
        super().__init__()
        self.samples = deque(maxlen=self.PERIOD + 1)
        self.setMinimumSize(220, 118)
        self.setMouseTracking(True)

    def add_sample(self, speed):
        now = time.time()
        self.samples.append((now, max(0, speed)))
        while self.samples and self.samples[0][0] < now - self.PERIOD:
            self.samples.popleft()
        self.update()

    def _plot(self):
        return QRectF(76, 8, max(1, self.width() - 88), max(1, self.height() - 32))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self._plot()
        fg = self.palette().text().color()
        grid = QColor(fg)
        grid.setAlpha(38)
        latest = self.samples[-1][0] if self.samples else time.time()
        peak = max((speed for _, speed in self.samples), default=0)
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
                       human_size(i * step) + "/s")
        for i in range(5):
            x = r.left() + r.width() * i / 4
            p.setPen(grid)
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            p.setPen(fg)
            label = "Most" if i == 4 else f"−{(4-i)*30} mp"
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
            shade.setColorAt(0, QColor(55, 119, 239, 96))
            shade.setColorAt(1, QColor(55, 119, 239, 12))
            p.fillPath(area, shade)
        p.setPen(QPen(QColor("#3375f0"), 2.4))
        p.drawPath(path)
        p.setBrush(QColor("#3375f0"))
        p.drawEllipse(points[-1], 2.4, 2.4)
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
    def __init__(self):
        super().__init__()
        self.counts = (0, 0, 0)
        self.setFixedSize(126, 126)
        self.setAccessibleName("Letöltések megoszlása")

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = QPointF(63, 63)
        total = sum(self.counts)
        for i, count in enumerate(self.counts):
            radius = 54 - i * 10
            circle = QRectF(center.x()-radius, center.y()-radius, radius*2, radius*2)
            p.setPen(QPen(QColor("#dce4ef"), 6))
            p.drawEllipse(circle)
            if count and total:
                fill = QConicalGradient(center, 90)
                fill.setColorAt(0, QColor(COLORS[i][0]))
                fill.setColorAt(0.001, QColor(COLORS[i][1]))
                fill.setColorAt(1, QColor(COLORS[i][0]))
                p.setPen(QPen(QBrush(fill), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawArc(circle, 90 * 16, -round(360 * 16 * count / total))
        p.setPen(self.palette().text().color())
        font = p.font()
        font.setBold(True)
        font.setPointSize(16)
        p.setFont(font)
        p.drawText(QRectF(24, 44, 78, 38), Qt.AlignmentFlag.AlignCenter, str(total))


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
        box.addWidget(title)
        row = QHBoxLayout()
        self.rings = DownloadRings()
        row.addWidget(self.rings)
        table = QGridLayout()
        table.setHorizontalSpacing(8)
        row.addLayout(table, 1)
        box.addLayout(row)
        for col, word in enumerate(("Darab", "Letöltve", "Hátralévő", "Összesen"), 1):
            table.addWidget(QLabel(word), 0, col, Qt.AlignmentFlag.AlignRight)
        self.buttons = []
        self.values = []
        for i, label in enumerate((*STATUSES, "Összesen")):
            button = QPushButton(label)
            if i < len(COLORS):
                button.setStyleSheet(f"QPushButton {{ border-left: 4px solid {COLORS[i][0]}; }}")
            button.setCheckable(True)
            button.clicked.connect(lambda _, index=i: set_filter(None if index == 3 else index))
            self.buttons.append(button)
            table.addWidget(button, i+1, 0)
            fields = [QLabel() for _ in range(4)]
            for col, field in enumerate(fields, 1):
                field.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                table.addWidget(field, i+1, col)
            self.values.append(fields)

    def refresh(self, items, selected):
        groups = [[], [], []]
        for item in items:
            if item.state != "cancelled":
                groups[download_status(item)].append(item)
        counts = tuple(map(len, groups))
        if counts != self.rings.counts:
            self.rings.counts = counts
            self.rings.update()
        for i, group in enumerate([*groups, sum(groups, [])]):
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
            self.buttons[i].setChecked(selected == (None if i == 3 else i))
            suffix = " + ?" if unknown else ""
            for field, value in zip(self.values[i], (f"{count} db", gb(done), gb(remaining)+suffix, gb(total)+suffix)):
                if field.text() != value:
                    field.setText(value)
                field.setToolTip("A pontos méret egyes letöltéseknél még ismeretlen." if unknown else "")
