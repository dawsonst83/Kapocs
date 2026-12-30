"""A Letöltések sebességdiagramja és a szűrhető összesítés."""
from collections import deque
from datetime import datetime
import math
import time

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QToolTip, QVBoxLayout, QWidget

from .nyelv import tr
from .common import human_size
from .elemek import card_frame
from .kezdolap_elemek import Donut
from .atvitel_stilus import ink, themed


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

    def busy(self) -> bool:
        """Van-e még forgalom a grafikon két percében."""
        return any(speed for _, speed in self.samples) or any(self.uploads)

    def _plot(self):
        return QRectF(90, 8, max(1, self.width() - 117), max(1, self.height() - 32))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self._plot()
        fg = QColor(ink("#2b3a4e"))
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


# A gyűrű négy része: (kulcs, felirat, szín, az oldalfal sötétebb színe)
SHARES = (("http_running", "HTTP folyamatban", "#4f8fe8", "#2f5d9e"),
          ("http_done", "HTTP kész", "#3fb56b", "#257243"),
          ("torrent_running", "Torrent folyamatban", "#f7a52b", "#b87312"),
          ("torrent_seed", "Torrent seed", "#a774e6", "#6c44a3"))


def share_kind(item):
    """Melyik részbe tartozik a letöltés; None: sorban áll, szünetel, hibás vagy már nem seedelő torrent."""
    torrent = getattr(item, "kind", "") == "torrent"
    if item.state == "running":
        return "torrent_running" if torrent else "http_running"
    if torrent:
        return "torrent_seed" if item.state in ("seeding", "seed_wait") else None
    return "http_done" if item.state == "done" else None


class DownloadShareRing(QWidget):
    """A letöltések darabszáma négy részre bontva egy térbeli gyűrűn (egy torrent egynek számít)."""

    def __init__(self):
        super().__init__()
        self.counts = (0,) * len(SHARES)         # darabszámok a SHARES sorrendjében
        self.setFixedSize(150, 112)
        self.setAccessibleName("HTTP- és torrentletöltések darabszáma állapot szerint")

    def set_counts(self, counts):
        counts = tuple(counts)
        if counts != self.counts:
            self.counts = counts
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        depth = 11
        outer = QRectF(4, 3, self.width() - 8, self.height() - depth - 6)
        hole = 0.6
        inner = QRectF(0, 0, outer.width() * hole, outer.height() * hole)
        inner.moveCenter(outer.center())
        total = sum(self.counts)
        parts = [] if total else [(90, -360, "#d3dce6", "#a9b7c6")]
        start = 90.0                             # fentről, az óramutató járásával
        for count, (_key, _name, top, side) in zip(self.counts, SHARES):
            if count:
                sweep = 360 * count / total
                parts.append((start, -sweep, top, side))
                start -= sweep
        for shift in range(depth, -1, -1):       # lefelé eltolt, sötétebb rétegek: ettől térbeli
            for begin, size, top, side in parts:
                path = Donut._segment(outer.translated(0, shift), inner.translated(0, shift), begin, size)
                p.fillPath(path, QColor(side if shift else top))
        p.setPen(QPen(QColor(255, 255, 255, 120), 1.2))
        p.drawArc(outer.adjusted(1, 1, -1, -1), 20 * 16, 140 * 16)
        font = p.font()
        font.setBold(True)
        font.setPixelSize(18)
        p.setFont(font)
        p.setPen(QColor(ink("#4a5a6e")))
        p.drawText(outer, Qt.AlignmentFlag.AlignCenter, tr(f"{total} db") if total else "—")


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
        row.setSpacing(10)
        self.ring = DownloadShareRing()
        row.addWidget(self.ring)
        self.legend = QLabel()
        self.legend.setTextFormat(Qt.TextFormat.RichText)
        row.addWidget(self.legend)
        table = QGridLayout()
        table.setHorizontalSpacing(8)
        row.addLayout(table, 1)
        box.addLayout(row)
        for col, word in enumerate(("Darab", "Feltöltve", "Letöltve", "Hátralévő"), 1):
            table.addWidget(QLabel(word), 0, col, Qt.AlignmentFlag.AlignRight)
        self.buttons = []
        self.values = []
        for i, (label, status) in enumerate(ROWS):
            button = QPushButton(label)
            themed(button, "QPushButton {text-align:left;background:transparent;border:none;padding:3px;}"
                           "QPushButton:checked {background:#cfe0f3;font-weight:600;}"
                           "QPushButton:hover {background:#e1ebf6;}")
            button.setCheckable(True)
            button.clicked.connect(lambda _, value=status: set_filter(value))
            self.buttons.append(button)
            table.addWidget(button, i+1, 0)
            fields = [QLabel() for _ in range(4)]
            for col, field in enumerate(fields, 1):
                field.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                table.addWidget(field, i+1, col)
            self.values.append(fields)

    def fit(self, width):
        """Ha a színmagyarázattal nem férne el ennyi helyen, az elbújik (a gyűrű súgójában ott van): így a két felső
        kártya mindig egyforma széles."""
        need = self.layout().minimumSize().width()
        if self.legend.isHidden():
            need += self.legend.sizeHint().width() + 10
        self.legend.setVisible(need <= width)

    def minimumSizeHint(self):
        """Mindig a színmagyarázat nélküli méret: az magától elbújik, ne attól függjön, hogy most épp látszik-e."""
        size = super().minimumSizeHint()
        if not self.legend.isHidden():
            size.setWidth(size.width() - self.legend.minimumSizeHint().width() - 10)
        return size

    def _refresh_shares(self, items):
        kinds = [share_kind(item) for item in items]
        counts = [kinds.count(key) for key, *_ in SHARES]
        self.ring.set_counts(counts)
        running = sum(item.state == "running" for item in items)
        self.heading.setText(f"Letöltési statisztika   ·   {running} fut éppen")
        text = "<br>".join(f"<span style='color:{color}'>■</span> {name} <b>{count} db</b>"
                           for count, (_key, name, color, _side) in zip(counts, SHARES))
        if self.legend.text() != text:
            self.legend.setText(text)
            tip = ("A letöltések darabszáma; egy torrent egynek számít, akárhány fájl van benne.\n"
                   "A sorban álló, szünetelő, hibás és már nem seedelő elemek nincsenek benne.")
            self.ring.setToolTip("\n".join(f"{name}: {count} db" for count, (_k, name, _c, _s) in zip(counts, SHARES))
                                 + "\n\n" + tip)
            self.legend.setToolTip(tip)

    def refresh(self, items, selected):
        groups = [[], [], []]
        live = [d for d in items if d.state != "cancelled"]
        self._refresh_shares(live)
        for item in items:
            if item.state != "cancelled":
                groups[download_status(item)].append(item)
        for i, (_label, status) in enumerate(ROWS):
            group = sum(groups, []) if status is None else groups[status]
            count, uploaded, done, remaining, unknown = len(group), 0, 0, 0, 0
            for item in group:
                uploaded += max(0, getattr(item, "uploaded", 0))      # csak a torrent tölt fel
                downloaded = max(0, item.done)
                done += downloaded
                if item.total > 0 or download_status(item) == 2:
                    remaining += max(0, item.total - downloaded)
                else:
                    unknown += 1
            self.buttons[i].setChecked(selected == status)
            suffix = " + ?" if unknown else ""
            texts = (f"{count} db", gb(uploaded), gb(done), gb(remaining)+suffix)
            for field, value in zip(self.values[i], texts):
                if field.text() != value:
                    field.setText(value)
                field.setToolTip("A pontos méret egyes letöltéseknél még ismeretlen." if unknown else "")
