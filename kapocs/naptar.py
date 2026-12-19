"""Naptár a Kezdőlaphoz: a Google Naptár (vagy bármely naptár) titkos iCal-címének olvasása,
saját emlékeztetők, és értesítés az események előtt. Írni a naptar_iras.py szkriptjén át tud."""
from .idojaras import *  # noqa: F401,F403
from .naptar_iras import linked, load_link, list_events, same_event, event_end, CalendarWriter  # noqa: F401

import urllib.request as _ureq
from datetime import date as _date, timedelta as _td

try:
    from zoneinfo import ZoneInfo as _ZoneInfo
except ImportError:                       # nagyon régi Python
    _ZoneInfo = None

WINDOW_BACK, WINDOW_FWD = 40, 120
# a Google nyilvános magyar ünnepnap-naptára
HU_HOLIDAYS = ("https://calendar.google.com/calendar/ical/"
               "hu.hungarian%23holiday%40group.v.calendar.google.com/public/basic.ics")         # ennyi napot bont ki az ismétlődő eseményekből


# ---------------------------------------------------------------- iCal (ICS) feldolgozás
def _unfold(text: str):
    lines = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw.startswith((" ", "\t")) and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def _unescape(v: str) -> str:
    return (v.replace("\\n", "\n").replace("\\N", "\n").replace("\\,", ",")
            .replace("\\;", ";").replace("\\\\", "\\")).strip()


def _parse_dt(value: str, params: dict):
    """(datetime helyi időben vagy date, egész napos?)"""
    value = value.strip()
    if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", value):
        return _date(int(value[:4]), int(value[4:6]), int(value[6:8])), True
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})(Z?)", value)
    if not m:
        raise ValueError(value)
    y, mo, d, h, mi, s, z = m.groups()
    dt = datetime(int(y), int(mo), int(d), int(h), int(mi), int(s))
    if z:
        dt = dt.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
    elif params.get("TZID") and _ZoneInfo is not None:
        try:
            dt = dt.replace(tzinfo=_ZoneInfo(params["TZID"])).astimezone().replace(tzinfo=None)
        except Exception:                                   # ismeretlen időzóna: helyi időnek veszi
            pass
    return dt, False


def _prop(line: str):
    """„NÉV;PARAM=X:érték” → (NÉV, {PARAM: X}, érték)"""
    head, _, value = line.partition(":")
    parts = head.split(";")
    params = {}
    for p in parts[1:]:
        k, _, v = p.partition("=")
        params[k.upper()] = v.strip('"')
    return parts[0].upper(), params, value


_WD = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


def _expand(start, rrule: str, exdates: set, lo: _date, hi: _date):
    """Egyszerű RRULE-kibontás (DAILY/WEEKLY/MONTHLY/YEARLY, INTERVAL, COUNT, UNTIL, BYDAY)."""
    r = dict(p.split("=", 1) for p in rrule.split(";") if "=" in p)
    freq = r.get("FREQ", "")
    interval = max(1, int(r.get("INTERVAL", "1") or 1))
    count = int(r["COUNT"]) if r.get("COUNT", "").isdigit() else None
    until = None
    if r.get("UNTIL"):
        try:
            u, _ = _parse_dt(r["UNTIL"], {})
            until = u if isinstance(u, _date) and not isinstance(u, datetime) else u.date()
        except ValueError:
            pass
    byday = [_WD[d[-2:]] for d in r.get("BYDAY", "").split(",") if d[-2:] in _WD]
    sd = start if not isinstance(start, datetime) else start.date()
    out, n, i = [], 0, 0
    while i < 5000:
        if freq == "DAILY":
            cands = [sd + _td(days=i * interval)]
        elif freq == "WEEKLY":
            week0 = sd - _td(days=sd.weekday()) + _td(weeks=i * interval)
            cands = [week0 + _td(days=w) for w in (sorted(byday) or [sd.weekday()])]
        elif freq == "MONTHLY":
            mo = sd.month - 1 + i * interval
            y, mo = sd.year + mo // 12, mo % 12 + 1
            try:
                cands = [_date(y, mo, sd.day)]
            except ValueError:
                cands = []                                   # pl. február 30. nincs
        elif freq == "YEARLY":
            try:
                cands = [_date(sd.year + i * interval, sd.month, sd.day)]
            except ValueError:
                cands = []                                   # február 29. nem szökőévben
        else:
            return [start]
        i += 1
        for c in cands:
            if c < sd:
                continue
            if until and c > until or c > hi:
                return out
            n += 1
            if count and n > count:
                return out
            if c >= lo and c not in exdates:
                out.append(datetime.combine(c, start.time()) if isinstance(start, datetime) else c)
    return out


def parse_ics(text: str, today: _date = None, source: str = "google") -> list:
    """Az iCal-szöveg eseményei a mai nap körüli ablakban: [{start, allday, title, where, src}]."""
    today = today or _date.today()
    lo, hi = today - _td(days=WINDOW_BACK), today + _td(days=WINDOW_FWD)
    events, cur, overrides = [], None, set()
    for line in _unfold(text):
        if line == "BEGIN:VEVENT":
            cur = {"exdates": set()}
            continue
        if line == "END:VEVENT":
            if cur and "start" in cur and cur.get("status") != "CANCELLED":
                if cur.get("recurrence_id"):
                    overrides.add((cur.get("uid"), cur["recurrence_id"]))
                try:
                    starts = (_expand(cur["start"], cur["rrule"], cur["exdates"], lo, hi)
                              if cur.get("rrule") else [cur["start"]])
                except (ValueError, OverflowError):     # egyetlen hibás meghívó ne állítsa le az egész naptárt
                    starts = [cur["start"]]
                for s in starts:
                    d = s.date() if isinstance(s, datetime) else s
                    if lo <= d <= hi:
                        events.append(dict(start=s, allday=cur["allday"], title=cur.get("title", "(nincs cím)"),
                                           where=cur.get("where", ""), src=source, uid=cur.get("uid", ""),
                                           rec=bool(cur.get("rrule"))))
            cur = None
            continue
        if cur is None or ":" not in line:
            continue
        name, params, value = _prop(line)
        try:
            if name == "DTSTART":
                cur["start"], cur["allday"] = _parse_dt(value, params)
            elif name == "SUMMARY":
                cur["title"] = _unescape(value)
            elif name == "LOCATION":
                cur["where"] = _unescape(value)
            elif name == "RRULE":
                cur["rrule"] = value
            elif name == "UID":
                cur["uid"] = value
            elif name == "STATUS":
                cur["status"] = value.upper()
            elif name == "RECURRENCE-ID":
                cur["recurrence_id"] = _parse_dt(value, params)[0]
            elif name == "EXDATE":
                for v in value.split(","):
                    dt, _ = _parse_dt(v, params)
                    cur["exdates"].add(dt.date() if isinstance(dt, datetime) else dt)
        except (ValueError, OverflowError):
            continue
    # ismétlődő esemény áthelyezett alkalma: az eredeti időpont kimarad
    if overrides:
        events = [e for e in events if not (e["rec"] and (e["uid"], e["start"]) in overrides)]
    return events


# ---------------------------------------------------------------- tárolás, lekérés
def event_to_json(e):
    return dict(e, start=e["start"].isoformat())


def event_from_json(d):
    s = d.get("start", "")
    if not isinstance(s, str):
        return None
    try:
        start = datetime.fromisoformat(s) if "T" in s else _date.fromisoformat(s)
    except ValueError:
        return None
    return dict(d, start=start)


def local_reminders(settings) -> list:
    try:
        raw = json.loads(str(settings.value("cal/local", "[]") or "[]"))
    except ValueError:
        raw = []
    out = []
    for d in raw if isinstance(raw, list) else []:
        if not isinstance(d, dict):
            continue
        e = event_from_json(dict(d, src="local"))
        if e:
            out.append(e)
    return out


def save_local_reminders(settings, events):
    settings.setValue("cal/local", json.dumps(
        [event_to_json({k: v for k, v in e.items() if k in ("start", "allday", "title", "id")}) for e in events],
        ensure_ascii=False))


def ev_date(e):
    return e["start"].date() if isinstance(e["start"], datetime) else e["start"]


def ev_sort_key(e):
    s = e["start"]
    return (ev_date(e), 0 if e.get("allday") else 1, s.time() if isinstance(s, datetime) else datetime.min.time())


class CalendarFetcher(QObject):
    """A beállított iCal-címek letöltése a háttérben (egy cím soronként)."""
    done = pyqtSignal(object, str)            # (események vagy None, hibaüzenet)

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings, self.busy = settings, False
        self.again = False                    # letöltés közben változott valami: utána újra kell kérni
        self.script_err = ""                  # a Google-szkript hibája (az iCal-címektől külön)

    def urls(self):
        text = str(self.settings.value("cal/ics", "") or "")
        return [u.strip() for u in text.splitlines() if u.strip().startswith(("http://", "https://", "webcal://"))]

    def fetch(self):
        urls, link = self.urls(), load_link()
        if not (link.get("url") and link.get("key")):
            link = {}
        if self.busy:
            self.again = True
            return
        if not urls and not link:
            return
        self.busy = True
        threading.Thread(target=self._work, args=(urls, link), daemon=True).start()

    def store(self, events):
        self.settings.setValue("cal/cache", json.dumps([event_to_json(e) for e in events], ensure_ascii=False))

    def _from_script(self, link):
        """A szkripten át olvasott naptár; hibánál a legutóbb látott események maradnak."""
        today = _date.today()
        try:
            events = list_events(link, today - _td(days=WINDOW_BACK), today + _td(days=WINDOW_FWD))[1]
            self.script_err = ""
        except ValueError as e:
            events = [x for x in self.cached() if x.get("script")]
            self.script_err = str(e)
        return events

    def _work(self, urls, link=None):
        events, errors = [], []
        self.script_err = ""
        if link:
            events = self._from_script(link)
            if self.script_err:
                errors.append(self.script_err)
            # ugyanaz a naptár iCal-címen is be lehet állítva: az órákat késhet, és mindent megdupláz
            own = str(link.get("calendar") or "").lower()
            if own:
                urls = [u for u in urls if own not in _ureq.unquote(u).lower()]
        for u in urls:
            try:
                u = "https://" + u[len("webcal://"):] if u.startswith("webcal://") else u
                req = _ureq.Request(u, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
                with _ureq.urlopen(req, timeout=20) as r:
                    data = r.read(20 * 1024 * 1024).decode("utf-8", "replace")
                if "BEGIN:VCALENDAR" not in data:
                    raise ValueError("a cím nem naptárfájlt ad vissza (jó a titkos iCal-cím?)")
                events += parse_ics(data)
            except (OSError, ValueError) as e:
                errors.append(str(e) if isinstance(e, ValueError) else "nem érhető el (nincs internet?)")
        try:
            if not errors or events:
                self.store(events)
            self.busy = False
            self.done.emit(events if (events or not errors) else None, "; ".join(errors))
        except RuntimeError:
            pass
        finally:
            self.busy = False

    def cached(self):
        try:
            raw = json.loads(str(self.settings.value("cal/cache", "[]") or "[]"))
        except ValueError:
            return []
        return [e for e in (event_from_json(d) for d in raw) if e]


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
