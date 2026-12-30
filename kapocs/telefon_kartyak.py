"""A Kezdőlap kártyái a telefon böngészőjében: minden kártya egyszerű, szöveges adattá alakítva.
A fő szálon fut, mert a Kezdőlap már kiszámolt értékeit olvassa – így ugyanaz látszik, mint a gépen."""
import json
import time
from urllib.parse import urlsplit

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QTextDocumentFragment

from .common import human_size
from .idojaras import fmt_temp
from .nyelv import tr

CARDS_KEY = "tailscale/cards"                        # JSON-lista; ha nincs, az alapértelmezett kártyák
DEFAULT_CARDS = {"weather", "calendar", "cpu", "mem", "net"}
NOTES = {"messages": "csak az olvasatlanok száma", "konsole": "csak a kedvencek listája",
         "openrgb": "csak az állapota"}
REFRESH_S = 2                                        # ennél sűrűbben nem frissíti a rejtett Kezdőlapot
_last_tick = {"at": 0.0}


def _plain(text) -> str:
    text = tr(str(text or ""))
    if Qt.mightBeRichText(text):
        text = QTextDocumentFragment.fromHtml(text).toPlainText()
    return " ".join(text.split())


def _of(label) -> str:
    return _plain(label.text())


def chosen_cards(settings):
    """A Tailscale-en engedélyezett kártyák azonosítói; None: még nem választott (alapértelmezés)."""
    raw = settings.value(CARDS_KEY, None)
    if raw is None:
        return None
    try:
        data = json.loads(str(raw))
    except ValueError:
        return set()                                 # sérült beállítás: inkább semmi
    return {str(c) for c in data} if isinstance(data, list) else set()


def card_chosen(cid: str, chosen) -> bool:
    return cid in chosen if chosen is not None else cid in DEFAULT_CARDS or cid.startswith("disk:")


def _home(ctrl):
    return getattr(getattr(ctrl, "window", None), "home_page", None)


def _ordered(home) -> list:
    order = [c for c in home.dash.layout_data["order"] if c in home.dash.cards]
    return order + [c for c in home.dash.cards if c not in order]


def card_choices(ctrl) -> list:
    """Minden kártya a Telefon oldal Tailscale részéhez: (azonosító, felirat) – a gépen rejtettek is."""
    home = _home(ctrl)
    if home is None:
        return []
    hidden = set(home.dash.layout_data["hidden"])
    out = []
    for cid in _ordered(home):
        notes = []
        if cid in home.web_cards:
            notes.append("weblap, csak link")
        elif cid in NOTES:
            notes.append(NOTES[cid])
        if cid in home.dash.extra_hidden:
            notes.append("most nem elérhető")
        elif cid in hidden:
            notes.append("a gépen rejtett")
        name = _plain(home.dash.cards[cid][1])
        out.append((cid, name + (f" ({', '.join(tr(n) for n in notes)})" if notes else "")))
    return out


# ---------------------------------------------------------------- az egyes kártyák
# rows: [felirat, érték, százalék vagy None]
def _weather(h, _c):
    values = [_of(w) for _label, w in h.weather_values.values()]
    rows = [[d.d["name"], " / ".join(x for x in (fmt_temp(d.d.get("hi")), fmt_temp(d.d.get("lo"))) if x)
             + (tr(f" · {d.d['rain']}% eső") if d.d.get("rain") is not None else ""), None] for d in h.days if d.d]
    return dict(side=_of(h.w_place), big=_of(h.w_temp), lines=[_of(h.w_desc), " · ".join(values)], rows=rows)


def _calendar(h, _c):
    from datetime import date, datetime, timedelta
    from .kezdolap_naptar import day_label
    from .naptar import ev_date
    soon = datetime.now() - timedelta(hours=1)
    rows = []
    for e in h.all_events():
        day = ev_date(e)
        if day < date.today() or (day == date.today() and not e.get("allday")
                                  and isinstance(e["start"], datetime) and e["start"] < soon):
            continue
        when = "" if e.get("allday") else f" {e['start']:%H:%M}"
        rows.append([tr(day_label(day)) + when, str(e.get("title") or ""), None])
        if len(rows) == 8:
            break
    return dict(rows=rows, lines=[] if rows else ["Nincs közelgő esemény."])


def _cpu(h, _c):
    big = _of(h.cpu_big)
    rows = [[tr("Hőmérséklet"), _of(h.cpu_details.metrics["temp"]), None],
            [tr("Üzemidő"), _of(h.cpu_details.metrics["uptime"]), None]]
    return dict(big=big, pct=_percent(big), lines=[_of(h.cpu_name)], rows=rows)


def _gpu(h, card):
    big = _of(h.gpu_big)
    names = {"clock": "Órajel", "power": "Fogyasztás", "memory": "Videómemória", "temp": "Hőmérséklet"}
    rows = [[tr(name), _of(h.gpu_details.metrics[key]), None] for key, name in names.items()]
    return dict(side=_of(card.side), big=big, pct=_percent(big), lines=[_of(h.gpu_name)],
                rows=[r for r in rows if r[1] not in ("", "–")])


def _mem(h, card):
    side = _of(card.side)
    return dict(side=side, big=_of(h.mem_big), pct=_percent(side), lines=[_of(h.mem_total)])


def _net(_h, card):
    rows = [[tr("↓ Letöltés"), _of(card.down), None], [tr("↑ Feltöltés"), _of(card.up), None]]
    return dict(lines=[_plain(card.toolTip())], rows=rows)


def _cooling(_h, card):
    control = next((c for c in card.children() if hasattr(c, "_fan_rows")), card)
    fans = getattr(control, "_fan_rows", [])
    rows = [[_of(r.name_lbl), _of(r.val_lbl), r.bar.value()] for r in fans]
    return dict(side=_of(card.side), rows=rows, lines=[] if rows else [_of(control.empty_lbl)])


def _openrgb(_h, card):
    return dict(side=_of(card.side), lines=["A világítást a gépen lehet állítani."])


def _konsole(_h, card):
    labels = [str(e.get("label") or "") for e in card.favorites.entries if isinstance(e, dict)]
    return dict(lines=labels or ["Nincs mentett kedvenc."])


def _backup(_h, card):
    return dict(side=card.provider.currentText(), lines=[_of(card.location), _of(card.result)])


def _programs(h, card):
    rows = [[str(a["name"]), f"{a['cpu']:.0f}% · {human_size(a['mem'])}", None] for a in h.proc_feed.apps[:8]]
    return dict(side=_of(card.side), rows=rows)


def _history(h, _c):
    from .kezdolap import TransferHistoryDelegate
    rows = []
    for i in range(h.hist_list.count()):
        parts = h.hist_list.item(i).data(TransferHistoryDelegate.PartsRole) or ("", "")
        rows.append([str(parts[0]), str(parts[1]), None])
    return dict(rows=rows, lines=[] if rows else [_of(h.hist_empty)])


def _phone(h, card):
    s = h.phone_status
    has = not s.bar.isHidden()
    return dict(title=_of(card.title), side=_of(s.charging), big=_of(s.big), pct=s.bar.value() if has else None,
                lines=[_of(s.net), _of(s.notes_head)])


def _devices(h, _c):
    core = getattr(h.ctrl, "ls_core", None)
    names = sorted((str(d.alias) for d in core.devices.values()), key=str.lower) if core else []
    return dict(lines=names or ["Most nincs látható eszköz." if core else "A Fájlküldés wifin ki van kapcsolva."])


def _updates(h, card):
    items = [" ".join(h.upd_list.item(i).text().split()) for i in range(min(10, h.upd_list.count()))]
    more = h.upd_list.count() - len(items)
    return dict(side=_of(card.side), lines=[_of(h.upd_status)] + items + ([f"… és még {more}"] if more > 0 else []))


def _clean(h, _c):
    return dict(big=_of(h.clean_big), lines=["felszabadítható", _of(h.clean_info)])


def _messages(h, _c):
    rows = [[str(s.name), tr(f"{s.count} olvasatlan" if s.count else "nincs új"), None]
            for s in getattr(h.ctrl, "services", [])]
    chat = getattr(getattr(h.ctrl.window, "remote_page", None), "chat", None)
    unread = chat.unread_count() if chat is not None else 0
    if unread:
        rows.append([tr("Élő beszélgetés"), tr(f"{unread} olvasatlan"), None])
    return dict(rows=rows, lines=[] if rows else ["Nincs bekapcsolt üzenetküldő."])


def _disk(_h, card):
    usable = card.drive.usable
    health = "" if card.health.isHidden() else _of(card.health)
    free, _sep, total = _of(card.free).partition(" / ")
    return dict(pct=round(getattr(card, "pct", 0)) if usable else None, big=free, side=total,
                lines=[_of(card.model), " · ".join(x for x in (_of(card.temp) if usable else "", health) if x)])


def _web(_h, card):
    url = str(card.data.get("url") or "")
    ok = urlsplit(url).scheme in ("http", "https")
    return dict(link=url if ok else "", lines=[] if ok else ["Ez a weblap nem nyitható meg."])


READERS = {"weather": _weather, "calendar": _calendar, "cpu": _cpu, "gpu": _gpu, "mem": _mem, "net": _net,
           "cooling": _cooling, "openrgb": _openrgb, "konsole": _konsole, "backup": _backup,
           "programs": _programs, "history": _history, "phone": _phone, "devices": _devices,
           "updates": _updates, "clean": _clean, "messages": _messages}


def _percent(text):
    """A szövegben lévő első százalék egész számként, vagy None."""
    head, sign, _rest = str(text).partition("%")
    digits = head.strip().split(" ")[-1] if sign else ""
    return max(0, min(100, int(digits))) if digits.isdigit() else None


def phone_cards(ctrl, away: bool) -> dict:
    """A telefonos Kezdőlap adatai. Tailscale-en (away) csak a Telefon oldalon kipipált kártyák, a házi
    hálózaton ugyanazok, amelyek a gép Kezdőlapján is látszanak."""
    home = _home(ctrl)
    if home is None:
        return dict(hello="", date="", cards=[])
    if not home.timer.isActive() and time.monotonic() - _last_tick["at"] >= REFRESH_S:
        _last_tick["at"] = time.monotonic()          # a gépen más oldal van elöl: a kártyák állnának
        home.tick()
    if away:
        chosen = chosen_cards(ctrl.settings)
        ids = [c for c in _ordered(home) if card_chosen(c, chosen) and c not in home.dash.extra_hidden]
    else:
        ids = home.dash.visible_ids()
    cards = []
    for cid in ids:
        card, name = home.dash.cards[cid]
        reader = (_disk if cid.startswith("disk:") else _web if cid in home.web_cards else READERS.get(cid))
        if reader is None:
            continue
        data = dict(id=cid, title=_plain(name), side="", big="", pct=None, lines=[], rows=[], link="")
        try:
            data.update(reader(home, card))
        except Exception:                            # noqa: BLE001 – egy hibás kártya ne vigye el a többit
            data["lines"] = ["Most nem olvasható."]
        data["lines"] = [tr(line) for line in data["lines"] if line and line != "–"]
        cards.append(data)
    return dict(hello=_of(home.hello), date=_of(home.date), cards=cards)
