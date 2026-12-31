"""A kezdőlapi hálózati sebesség és a mért adatok grafikonja."""
from collections import deque
from datetime import datetime
import math
import re
import shutil
import time

from PyQt6.QtCore import QPointF, QProcess, QRectF, QTimer, Qt
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QBoxLayout, QComboBox, QFormLayout, QStyledItemDelegate, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .common import lucide_pixmap
from .kezdolap_elemek import FANCY_CHARTS, HCard, Sparkline
from .rendszer import human_rate, iface_ipv4, iface_label, is_wifi_iface


DOWNLOAD = "#F0643D"
UPLOAD = "#1DAEAF"
PERIODS = (2, 10, 30)


def parse_wifi_link(output):
    signal = re.search(r"^\s*signal:\s*(-?\d+(?:\.\d+)?)\s*dBm", output, re.MULTILINE)
    frequency = re.search(r"^\s*freq:\s*(\d+)\b", output, re.MULTILINE)
    return float(signal[1]) if signal else None, int(frequency[1]) if frequency else None


def parse_wifi_ssid(output):
    ssid = re.search(r"^[ 	]*SSID:[ 	]*(.*)$", output, re.MULTILINE)
    return ssid[1].strip() if ssid else ""


class NetworkChart(Sparkline):
    def __init__(self):
        super().__init__(DOWNLOAD, fmt=human_rate, color2=UPLOAD)
        self.seconds = 120
        self.values = deque(maxlen=960)
        self.values2 = deque(maxlen=960)
        self.times = deque(maxlen=960)

    def apply_style(self):
        self.setFixedHeight(146 if FANCY_CHARTS[0] else 122)
        self.update()

    def push(self, down, up=None):
        self.times.append(time.monotonic())
        super().push(down, 0 if up is None else up)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        end = time.monotonic()
        start = end - self.seconds
        visible = [(t, a, b) for t, a, b in zip(self.times, self.values, self.values2) if t >= start]
        peak = max((max(a, b) for _, a, b in visible), default=0.0)
        raw_bits = max(1000, peak * 8 / 4)
        scale = 10 ** math.floor(math.log10(raw_bits))
        step = next(n * scale / 8 for n in (1, 2, 5, 10) if n * scale >= raw_bits)
        top = p.fontMetrics().height() / 2 + 1
        left = p.fontMetrics().horizontalAdvance(human_rate(4 * step)) + 8
        right = self.width() - 3
        bottom = self.height() - p.fontMetrics().height() - 4
        if right <= left:
            p.end()
            return
        text = self.palette().text().color()
        grid = QColor(text)
        grid.setAlpha(36)
        for i in range(5):
            y = bottom - (bottom - top) * i / 4
            p.setPen(grid)
            p.drawLine(QPointF(left, y), QPointF(right, y))
            p.setPen(text)
            p.drawText(QRectF(0, y - top, left - 5, 2 * top),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, human_rate(i * step))
        count = 4 if right - left >= 280 else 2
        for i in range(count + 1):
            fraction = i / count
            x = left + (right - left) * fraction
            p.setPen(grid)
            p.drawLine(QPointF(x, top), QPointF(x, bottom))
            label = datetime.fromtimestamp(time.time() - self.seconds * (1 - fraction)).strftime("%H:%M")
            label_width = p.fontMetrics().horizontalAdvance(label)
            p.setPen(text)
            p.drawText(QPointF(min(self.width() - label_width, x - label_width / 2),
                               self.height() - 3), label)

        p.setClipRect(QRectF(left, top, right - left, bottom - top + 1))
        for index, color in ((1, DOWNLOAD), (2, UPLOAD)):
            points = [QPointF(left + (row[0] - start) / self.seconds * (right - left),
                              bottom - row[index] / (4 * step) * (bottom - top))
                      for row in visible]
            first = 0
            for i in range(1, len(points) + 1):
                if i == len(points) or visible[i][0] - visible[i - 1][0] > 8:
                    self._draw_series(p, points[first:i], color, top, bottom)
                    first = i
        p.end()

    @staticmethod
    def _draw_series(p, points, color, top, bottom):
        pen = QPen(QColor(color), 1.8)
        if len(points) == 1:
            p.setPen(pen)
            p.drawEllipse(points[0], 2, 2)
            return
        line = QPainterPath(points[0])
        for point in points[1:]:
            line.lineTo(point)
        area = QPainterPath(line)
        area.lineTo(points[-1].x(), bottom)
        area.lineTo(points[0].x(), bottom)
        area.closeSubpath()
        gradient = QLinearGradient(0, top, 0, bottom)
        tint = QColor(color)
        tint.setAlpha(148 if FANCY_CHARTS[0] else 85)
        gradient.setColorAt(0, tint)
        tint.setAlpha(18)
        gradient.setColorAt(1, tint)
        p.fillPath(area, gradient)
        p.setPen(pen)
        p.drawPath(line)


class NetworkCard(HCard):
    has_chart = has_mini = True

    def __init__(self, settings):
        super().__init__("Hálózat", "wifi")
        self.settings = settings
        self.chart = NetworkChart()
        period = self.period = QComboBox()
        # Az azonosító elsőbbséget ad a közös üvegmező színátmenetével szemben.
        period.setObjectName("networkPeriod")
        period.setStyleSheet("QComboBox#networkPeriod { background: transparent; }")
        # A lista külön felugró ablakban van, annak is kell alfa-csatorna.
        view = period.view()
        view.setItemDelegate(QStyledItemDelegate(view))
        popup = view.window()
        popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        popup.setObjectName("networkPeriodPopup")
        popup.setStyleSheet("#networkPeriodPopup { background: transparent; border: none; }")
        view.setObjectName("networkPeriodList")
        view.setStyleSheet("""
            #networkPeriodList { background: transparent; border: none;
                selection-background-color: rgba(0, 157, 189, 90); }
            #networkPeriodList::item { background: transparent; padding: 5px 7px; }
            #networkPeriodList::item:selected { background: rgba(0, 157, 189, 90); }
        """)
        view.viewport().setAutoFillBackground(False)
        period.setAccessibleName("Hálózati grafikon időtartama")
        for minutes in PERIODS:
            period.addItem(f"Utolsó {minutes} perc", minutes)
        period.setCurrentIndex(max(0, period.findData(settings.value("home/network_minutes", 2, type=int))))
        self._set_period(period.currentData())
        period.currentIndexChanged.connect(lambda: self._set_period(period.currentData()))
        self.lay.itemAt(0).layout().addWidget(period)
        self.wifi_details = QWidget()
        wifi_layout = QFormLayout(self.wifi_details)
        wifi_layout.setContentsMargins(0, 0, 0, 0)
        wifi_layout.setHorizontalSpacing(12)
        wifi_layout.setVerticalSpacing(1)
        self.wifi_ssid = QLabel("–")
        self.wifi_ssid.setTextFormat(Qt.TextFormat.PlainText)
        self.wifi_signal = QLabel("–")
        self.wifi_frequency = QLabel("–")
        wifi_layout.addRow("SSID", self.wifi_ssid)
        wifi_layout.addRow("Jel erőssége", self.wifi_signal)
        wifi_layout.addRow("Frekvencia", self.wifi_frequency)
        self.lay.addWidget(self.wifi_details, 0, Qt.AlignmentFlag.AlignHCenter)
        self.wifi_details.hide()
        self.wifi_expanded = False
        self.iface = None
        self._wifi_poll_at = 0.0
        self._wifi_request_iface = None
        self._wifi_process = QProcess(self)
        self._wifi_process.finished.connect(self._wifi_result)
        self._wifi_process.errorOccurred.connect(self._wifi_error)
        self._wifi_timeout = QTimer(self, singleShot=True, interval=2000)
        self._wifi_timeout.timeout.connect(self._wifi_process.kill)
        self.content = QHBoxLayout()
        self.content.setSpacing(12)
        self.content.addWidget(self.chart, 1)
        self.rates = QVBoxLayout()
        self.rates.setSpacing(10)
        self.down = self._rate("↓ Letöltés", DOWNLOAD)
        self.up = self._rate("↑ Feltöltés", UPLOAD)
        self.content.addLayout(self.rates)
        self.lay.addLayout(self.content)

    def _set_period(self, minutes):
        self.chart.seconds = 60 * minutes
        self.chart.update()
        if self.settings.value("home/network_minutes", 2, type=int) != minutes:
            self.settings.setValue("home/network_minutes", minutes)

    def show_chart(self, on):
        """Grafikon nélkül az időtartam-választónak sincs szerepe."""
        self.chart.setVisible(on)
        self.period.setVisible(on)
        self.content.setStretchFactor(self.chart, 1 if on else 0)
        self.lay.setStretchFactor(self.content, 0 if on else 1)          # a sebességek a többi sor alatt maradnak
        self.lay.setAlignment(self.content, Qt.AlignmentFlag(0) if on else Qt.AlignmentFlag.AlignTop)

    def _rate(self, title, color):
        column = QVBoxLayout()
        column.setSpacing(1)
        caption = QLabel(title)
        caption.setStyleSheet(f"color: {color}; font-weight: 600;")
        column.addWidget(caption)
        value = QLabel("–")
        value.setStyleSheet("font-weight: 700; font-size: 15px;")
        column.addWidget(value)
        self.rates.addLayout(column)
        return value

    def resizeEvent(self, event):
        super().resizeEvent(event)
        wide = self.width() >= 500
        self.content.setDirection(QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom)
        self.rates.setDirection(QBoxLayout.Direction.TopToBottom if wide else QBoxLayout.Direction.LeftToRight)

    def set_wifi_expanded(self, expanded):
        self.wifi_expanded = expanded
        self._update_wifi_panel()

    def _update_wifi_panel(self):
        show = self.wifi_expanded and is_wifi_iface(self.iface)
        self.wifi_details.setVisible(show)
        if not show or self._wifi_process.state() != QProcess.ProcessState.NotRunning:
            return
        now = time.monotonic()
        if now < self._wifi_poll_at:
            return
        self._wifi_poll_at = now + 10
        program = shutil.which("iw")
        if program:
            self._wifi_request_iface = self.iface
            self._wifi_timeout.start()
            self._wifi_process.start(program, ["dev", self.iface, "link"])

    def _wifi_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._wifi_timeout.stop()
            self._show_wifi_link(None, None)

    def _wifi_result(self, code, status):
        self._wifi_timeout.stop()
        output = bytes(self._wifi_process.readAllStandardOutput()).decode("utf-8", errors="replace")
        if self._wifi_request_iface != self.iface:
            self._update_wifi_panel()
            return
        if code == 0 and status == QProcess.ExitStatus.NormalExit:
            self._show_wifi_link(*parse_wifi_link(output), ssid=parse_wifi_ssid(output))
        else:
            self._show_wifi_link(None, None)

    def _show_wifi_link(self, signal, frequency, ssid=""):
        self.wifi_ssid.setText(ssid or "–")
        signal_text = f"{signal:.0f} dBm" if signal is not None else ""
        icon = lucide_pixmap("wifi", 14, self.palette().windowText().color().name()) if signal_text else None
        if icon is not None:
            self.wifi_signal.setPixmap(icon)
        else:
            self.wifi_signal.setText(signal_text or "–")
        self.wifi_signal.setToolTip(signal_text)
        self.wifi_signal.setAccessibleName(signal_text)
        self.wifi_frequency.setText(f"{frequency / 1000:.2f} GHz".replace(".", ",") if frequency else "–")

    def set_sample(self, iface, rates):
        if iface != self.iface:
            self.iface = iface
            self._wifi_poll_at = 0.0
            self._show_wifi_link(None, None)
        self._update_wifi_panel()
        interface = iface_label(iface) if iface else "Nincs hálózati kapcsolat"
        address = iface_ipv4(iface) if iface else None
        self.setToolTip(f"{interface} · {address}" if address else interface)
        if rates is None:
            self.down.setText("–")
            self.up.setText("–")
            return
        down, up = rates
        self.chart.push(down, up)
        self.down.setText(human_rate(down))
        self.up.setText(human_rate(up))
