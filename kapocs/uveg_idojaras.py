"""A kezdőlap natív üveg időjáráskártyája."""
import math
import time
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from PyQt6.QtCore import Qt, QTimer, QPointF, QRectF
from PyQt6.QtGui import (QColor, QCursor, QPainter,
                         QPainterPath, QPen, QRadialGradient)
from PyQt6.QtWidgets import QLabel
from .kezdolap_elemek import HCard
from .common import on_dark
from .egbolt_ikon import weather_icon


def daylight(data, now=None):
    """Nappali fény erőssége és az aranyóra súlya a város helyi ideje szerint."""
    fallback = (0. if data.get("night") else 1., 0.)
    if not data.get("sun"):
        return fallback
    try:
        try:
            tz = ZoneInfo(data["timezone"])
        except (KeyError, ValueError, TypeError):
            tz = timezone(timedelta(seconds=data.get("offset", 0)))
        local = datetime.fromtimestamp(time.time() if now is None else now, tz).replace(tzinfo=None)
        rise, setting = data["sun"][local.date().isoformat()]
        delta = min((local - datetime.fromisoformat(rise)).total_seconds(),
                    (datetime.fromisoformat(setting) - local).total_seconds())
        return max(0., min(1., .5 + delta / 3600)), max(0., 1 - abs(delta) / 3000)
    except (ValueError, KeyError, TypeError, OverflowError):
        return fallback


class SkyIcon(QLabel):
    kind = "cloudy"
    night = False
    phase = 0.

    def paintEvent(self, event):
        p = QPainter(self)
        weather_icon(p, 1, 3 + 2.5 * math.sin(self.phase * 1.8),
                     self.width() - 6, self.kind, self.night)
        p.end()


class WeatherGlass(HCard):
    def __init__(self):
        super().__init__()
        self.data = {}
        self.icon = SkyIcon(self)
        self.refresh_colors()
        self.start_frames()

    def refresh_colors(self):
        self.dark = on_dark()
        self.setStyleSheet("""
            QLabel { color: #f7fbff; background: transparent; border: none; }
            QLabel[detail="true"] { background: rgba(235,248,255,23);
                border: 1px solid rgba(255,255,255,42); border-radius: 9px;
                padding: 3px 9px; font-size: 12px; }
        """.replace("#f7fbff", "#f7fbff" if self.dark else "#102239"))

    def start_frames(self):
        self.frames = QTimer(self, interval=40)
        self.frames.timeout.connect(self.animate)
        self.last_check = -100.
        self.set_forecast({})

    def set_forecast(self, data):
        self.data = data
        self.icon.kind = data.get("kind", "cloudy")
        self.last_check = -100.
        self.animate()

    def showEvent(self, event):
        super().showEvent(event)
        self.animate()
        self.frames.start()

    def hideEvent(self, event):
        self.frames.stop()
        super().hideEvent(event)

    def animate(self):
        if self.dark != on_dark():
            self.refresh_colors()
        t = time.monotonic()
        if t - self.last_check >= 15:
            self.last_check = t
            self.light, self.gold = daylight(self.data)
            self.icon.night = self.light < .5
        self.icon.phase = t
        self.icon.update()
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        t = self.icon.phase
        w, h = self.width(), self.height()
        kind = self.icon.kind
        if kind == "drizzle":
            kind = "rain"
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(.75, .75, w-1.5, h-1.5), 14, 14)
        p.setClipPath(path)
        def orb(x, y, radius, color, alpha):
            c = QColor(color)
            g = QRadialGradient(x, y, radius)
            c.setAlpha(alpha)
            g.setColorAt(0, c)
            c.setAlpha(0)
            g.setColorAt(1, c)
            p.fillRect(QRectF(x-radius, y-radius, 2*radius, 2*radius), g)

        if kind in ("clear", "partly") and self.light > 0:
            orb(w*.16, h*.14, 100, "#ffcb69", int((20 + 26*self.gold)*self.light))
        if kind == "storm":
            orb(w*.6, 0, w*.7, "#e5dcff", int(110 * max(0., 1-(t % 9)/.48)))
        if kind == "fog":
            for j in range(4):
                orb(w*(.5+.45*math.sin(t*.18+j)), h*j/4, w*.35, "#eafaff", 46)
        if self.underMouse():
            pos = self.mapFromGlobal(QCursor.pos())
            orb(pos.x(), pos.y(), 145, "#ffffff", 52)
        rain = kind in ("rain", "storm")
        snow = kind == "snow"
        if rain or snow or self.light < .5 or kind == "clear":
            p.setPen(QPen(QColor(220, 245, 255, 74) if self.dark else QColor(40, 100, 150, 88), 1.1))
            for i in range(46):
                speed = (185 if rain else 23 if snow else 2) * (1+i%5*.18)
                y = (i*97 + t*speed) % (h+25) - 15
                x = (w*((i*.618034)%1) + (math.sin(t+i)*11 if snow else 0)) % w
                if rain:
                    p.drawLine(QPointF(x, y), QPointF(x-3, y+10+i%6))
                else:
                    size = 1.6 if snow else .65
                    p.drawEllipse(QPointF(x, y), size, size)

        p.end()
