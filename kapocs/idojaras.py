"""Időjárás a Kezdőlaphoz: Open-Meteo (ingyenes, regisztráció nélkül) és saját rajzolású,
színes, Mac-stílusú időjárás-ikonok."""
from .rendszer import *  # noqa: F401,F403
from .nyelv import day_short

import math as _math
import urllib.parse as _uparse
import urllib.request as _ureq

from PyQt6.QtCore import QPointF, QRectF
from PyQt6.QtGui import QPainterPath, QLinearGradient, QRadialGradient, QPolygonF, QGuiApplication

# WMO időjárás-kód → (fajta, magyar leírás)
WMO = {
    0: ("clear", "Derült"), 1: ("partly", "Többnyire derült"), 2: ("partly", "Részben felhős"),
    3: ("cloudy", "Borult"), 45: ("fog", "Köd"), 48: ("fog", "Zúzmarás köd"),
    51: ("drizzle", "Gyenge szitálás"), 53: ("drizzle", "Szitálás"), 55: ("drizzle", "Erős szitálás"),
    56: ("drizzle", "Ónos szitálás"), 57: ("drizzle", "Erős ónos szitálás"),
    61: ("rain", "Gyenge eső"), 63: ("rain", "Eső"), 65: ("rain", "Erős eső"),
    66: ("rain", "Ónos eső"), 67: ("rain", "Erős ónos eső"),
    71: ("snow", "Gyenge havazás"), 73: ("snow", "Havazás"), 75: ("snow", "Erős havazás"),
    77: ("snow", "Hószemcse"), 80: ("rain", "Zápor"), 81: ("rain", "Erős zápor"),
    82: ("rain", "Felhőszakadás"), 85: ("snow", "Hózápor"), 86: ("snow", "Erős hózápor"),
    95: ("storm", "Zivatar"), 96: ("storm", "Zivatar jégesővel"), 99: ("storm", "Erős zivatar jégesővel"),
}
DAY_NAMES = ("H", "K", "Sze", "Cs", "P", "Szo", "V")


def wmo(code):
    return WMO.get(int(code or 0), ("cloudy", "Felhős"))


def _get_json(url, timeout=10):
    req = _ureq.Request(url, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
    with _ureq.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(2 * 1024 * 1024).decode("utf-8"))


def geocode(city: str):
    """(szélesség, hosszúság, megjelenő név) vagy None."""
    # „Sopron, HU” / „Bécs, Ausztria”: a kereső a vesszős formát nem bontja – másodjára a vessző előtti név
    for query in dict.fromkeys((city, city.split(",", 1)[0].strip())):
        if not query:
            continue
        q = _uparse.urlencode({"name": query, "count": 1, "language": "hu", "format": "json"})
        data = _get_json("https://geocoding-api.open-meteo.com/v1/search?" + q)
        res = (data or {}).get("results") or []
        if res:
            r = res[0]
            return float(r["latitude"]), float(r["longitude"]), r.get("name") or query
    return None


def forecast(lat, lon) -> dict:
    q = _uparse.urlencode({
        "latitude": f"{lat:.4f}", "longitude": f"{lon:.4f}", "timezone": "auto",
        "wind_speed_unit": "ms", "forecast_days": 7,
        "current": ("temperature_2m,weather_code,wind_speed_10m,is_day,apparent_temperature,"
                    "wind_direction_10m,relative_humidity_2m,pressure_msl"),
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset",
    })
    return _get_json("https://api.open-meteo.com/v1/forecast?" + q)


def _at(seq, i, default=None):
    """seq[i], ha van ilyen elem (egy hiányos / üres napi lista ne dobjon IndexError-t)."""
    return seq[i] if isinstance(seq, list) and 0 <= i < len(seq) else default


def parse_forecast(data: dict, place: str) -> dict:
    """Az Open-Meteo válaszából a Kezdőlap adatai."""
    cur = data.get("current") or {}
    daily = data.get("daily") or {}
    kind, desc = wmo(cur.get("weather_code"))
    out = dict(place=place, temp=cur.get("temperature_2m"), feels=cur.get("apparent_temperature"),
               wind=cur.get("wind_speed_10m"), wind_direction=cur.get("wind_direction_10m"),
               humidity=cur.get("relative_humidity_2m"), pressure=cur.get("pressure_msl"),
               kind=kind, desc=desc,
               night=not cur.get("is_day", 1), days=[], fetched=time.time())
    times = daily.get("time") or []
    out.update(timezone=data.get("timezone"), offset=data.get("utc_offset_seconds", 0), sun={})
    for i, day in enumerate(times):
        rise, setting = _at(daily.get("sunrise"), i), _at(daily.get("sunset"), i)
        if rise and setting:
            out["sun"][day] = (rise, setting)
        try:
            wd = datetime.strptime(day, "%Y-%m-%d").weekday()
        except ValueError:
            continue
        k, d = wmo(_at(daily.get("weather_code"), i, 0))
        out["days"].append(dict(
            name="Ma" if i == 0 else day_short(wd, DAY_NAMES[wd]), kind=k, desc=d,
            hi=_at(daily.get("temperature_2m_max"), i),
            lo=_at(daily.get("temperature_2m_min"), i),
            rain=_at(daily.get("precipitation_probability_max"), i)))
    return out


class WeatherFetcher(QObject):
    """Háttérszálon kéri le az időjárást; a felület a `done` jelzést kapja."""
    done = pyqtSignal(object, str)          # (adatok vagy None, hibaüzenet)
    _save = pyqtSignal(str, str, object)    # háttérszálból: (kulcs, koordináta-JSON, adatok) – a fő szálon ment

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.busy = False
        self._save.connect(self._persist)

    def _persist(self, key, geo_json, data):
        """A QSettings nem szálbiztos: csak a fő szálon írjuk."""
        if key and geo_json:
            self.settings.setValue(key, geo_json)
        self.settings.setValue("weather/last", json.dumps(data))

    def fetch(self, city: str):
        city = city.strip()
        if self.busy or not city:
            return
        self.busy = True
        key = f"weather/geo/{city.lower()}"
        cached = self.settings.value(key)            # a fő szálon olvassuk
        threading.Thread(target=self._work, args=(city, key, cached), daemon=True).start()

    def _work(self, city, key, cached):
        try:
            geo_json = ""
            if cached:
                lat, lon, name = json.loads(cached)
            else:
                g = geocode(city)
                if not g:
                    raise ValueError(f"Nem találom ezt a várost: {city}")
                lat, lon, name = g
                geo_json = json.dumps([lat, lon, name])
            data = parse_forecast(forecast(lat, lon), name)
            try:
                self._save.emit(key, geo_json, data)
            except RuntimeError:
                pass
            self._emit(data, "")
        except (OSError, ValueError, KeyError, TypeError) as e:
            self._emit(None, str(e) if isinstance(e, ValueError) else "Nincs internetkapcsolat.")
        finally:
            self.busy = False

    def _emit(self, data, err):
        try:
            self.done.emit(data, err)
        except RuntimeError:
            pass

    def cached(self):
        try:
            return json.loads(self.settings.value("weather/last") or "null")
        except ValueError:
            return None


# ---------------------------------------------------------------- rajzolt időjárás-ikonok
def _cloud_path(x, y, w):
    h = w * 0.62
    path = QPainterPath()
    path.addEllipse(QRectF(x + w * 0.05, y + h * 0.38, w * 0.42, h * 0.58))
    path.addEllipse(QRectF(x + w * 0.22, y + h * 0.05, w * 0.50, h * 0.75))
    path.addEllipse(QRectF(x + w * 0.52, y + h * 0.30, w * 0.43, h * 0.66))
    path.addRoundedRect(QRectF(x + w * 0.18, y + h * 0.55, w * 0.66, h * 0.41), h * 0.2, h * 0.2)
    path.setFillRule(Qt.FillRule.WindingFill)
    return path.simplified()


def _sun(p, cx, cy, r):
    g = QRadialGradient(QPointF(cx - r * 0.3, cy - r * 0.3), r * 1.3)
    g.setColorAt(0, QColor("#FFE26A"))
    g.setColorAt(1, QColor("#FFB300"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawEllipse(QPointF(cx, cy), r, r)


def _moon(p, cx, cy, r):
    path = QPainterPath()
    path.addEllipse(QPointF(cx, cy), r, r)
    cut = QPainterPath()
    cut.addEllipse(QPointF(cx + r * 0.55, cy - r * 0.35), r * 0.9, r * 0.9)
    g = QLinearGradient(QPointF(cx - r, cy - r), QPointF(cx + r, cy + r))
    g.setColorAt(0, QColor("#FFF3B0"))
    g.setColorAt(1, QColor("#F2C94C"))
    p.fillPath(path.subtracted(cut), g)


def _cloud(p, x, y, w, dark=False):
    path = _cloud_path(x, y, w)
    p.fillPath(path.translated(0, max(1.0, w / 30)), QColor(0, 0, 0, 25))
    g = QLinearGradient(QPointF(0, y), QPointF(0, y + w * 0.62))
    g.setColorAt(0, QColor("#8A94A3" if dark else "#FFFFFF"))
    g.setColorAt(1, QColor("#5E6774" if dark else "#DCE3EC"))
    p.fillPath(path, g)


def _drops(p, x, y, w, kind):
    for i in range(3):
        cx = x + w * (0.3 + 0.2 * i)
        cy = y + (i % 2) * w * 0.08
        if kind == "snow":
            p.setBrush(QColor("#FFFFFF"))
            p.setPen(QPen(QColor("#9DB7D5"), max(1.0, w / 80)))
            p.drawEllipse(QPointF(cx, cy + w * 0.04), w * 0.04, w * 0.04)
        else:
            pen = QPen(QColor("#3D8BFD"), w * (0.025 if kind == "drizzle" else 0.035))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            ln = w * (0.06 if kind == "drizzle" else 0.1)
            p.drawLine(QPointF(cx + ln * 0.25, cy), QPointF(cx - ln * 0.25, cy + ln))


def draw_weather(p: QPainter, x: float, y: float, s: float, kind: str, night: bool = False):
    """Időjárás-ikon az (x, y) bal felső sarkú, s méretű négyzetbe."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if kind == "clear":
        (_moon if night else _sun)(p, x + s * 0.5, y + s * 0.5, s * 0.3)
    elif kind == "partly":
        (_moon if night else _sun)(p, x + s * 0.38, y + s * 0.36, s * 0.22)
        _cloud(p, x + s * 0.24, y + s * 0.34, s * 0.7)
    elif kind == "cloudy":
        _cloud(p, x + s * 0.08, y + s * 0.18, s * 0.6, dark=True)
        _cloud(p, x + s * 0.2, y + s * 0.32, s * 0.72)
    elif kind == "fog":
        _cloud(p, x + s * 0.14, y + s * 0.14, s * 0.72)
        pen = QPen(QColor("#AAB4C0"), s * 0.05)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        for i, (a, b) in enumerate(((0.18, 0.78), (0.3, 0.86))):
            yy = y + s * (0.72 + 0.12 * i)
            p.drawLine(QPointF(x + s * a, yy), QPointF(x + s * b, yy))
    elif kind in ("rain", "drizzle", "snow"):
        _cloud(p, x + s * 0.1, y + s * 0.1, s * 0.8, dark=kind != "snow")
        _drops(p, x + s * 0.1, y + s * 0.66, s * 0.8, kind)
    elif kind == "storm":
        _cloud(p, x + s * 0.1, y + s * 0.06, s * 0.8, dark=True)
        pts = [(0.52, 0.5), (0.42, 0.7), (0.52, 0.7), (0.46, 0.92), (0.66, 0.62), (0.55, 0.62), (0.61, 0.5)]
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#FFC93C"))
        p.drawPolygon(QPolygonF([QPointF(x + s * a, y + s * b) for a, b in pts]))   # élsimítva
    p.restore()


def weather_pixmap(kind: str, night: bool, px: int, dpr: float = None) -> QPixmap:
    """Éles ikon nagyított kijelzőn is (125–150%): a képernyő pixelarányával rajzol."""
    if dpr is None:
        scr = QGuiApplication.primaryScreen() if QGuiApplication.instance() else None
        dpr = scr.devicePixelRatio() if scr is not None else 1.0
    pm = QPixmap(max(1, round(px * dpr)), max(1, round(px * dpr)))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    draw_weather(p, 0, 0, px, kind, night)
    p.end()
    return pm


def fmt_temp(v) -> str:
    if v is None:
        return "–"
    n = int(round(v))
    return ("−" if n < 0 else "") + f"{abs(n)} °C"


def fmt_wind(v) -> str:
    return "–" if v is None else f"{v:.1f}".replace(".", ",") + " m/s"


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
