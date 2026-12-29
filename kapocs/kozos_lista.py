"""Közös bevásárlólista a Wi-Fi-n összekapcsolt gépek között.

A Fájlküldés wifin oldalon mindkét gépen be kell pipálni a másikat. A kérés csak a kipipált ujjlenyomatú géphez jut el
(localsend._PinnedHTTPS), és a fogadó ugyanígy visszakérdez: tényleg tőle jött-e. Más gép ezért nem olvashatja és nem írhatja.

Az egyforma tétel egyszer szerepel, a különbözők mindkét gépről megmaradnak. Pipálásnál és törlésnél a későbbi számít; ha nem
tudni, melyik volt később (az első összekapcsoláskor), a tétel megmarad, és pipa nélkül, nehogy kimaradjon a vásárlásból."""
import json
import re
import secrets
import threading
import time

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from .localsend import LS_PORT, LSDevice, ls_http_json
from .nyelv import tr

PATH, ASK = "/api/kapocs/lista", "/api/kapocs/lista/tole"
KEY, OPT = "ls/list_peers", "shared_list"
MOST_ROWS, MOST_TEXT, MOST_BYTES = 2000, 300, 1024 * 1024
SOON_MS, AGAIN_MS, MOST_MS = 2000, 30_000, 600_000       # gépelés után ennyivel; ha a másik gép nem elérhető, egyre ritkábban
NAME, HINT = "Bevásárlólista", "Húzz ide fájlt a küldéshez"


# ---------------------------------------------------------------- összeolvasztás (felület nélkül)
def key_of(text) -> str:
    return " ".join(text.split()).casefold()


def read(rows) -> dict:
    """[[szöveg, rajta van, kipipálva, idő], …] → {kulcs: tétel}. ValueError, ha nem ilyen."""
    if not isinstance(rows, list) or len(rows) > MOST_ROWS:
        raise ValueError("hibás lista")
    state = {}
    for row in rows:
        if not isinstance(row, list) or len(row) != 4 or not isinstance(row[0], str) or type(row[1]) is not bool \
                or type(row[2]) is not bool or type(row[3]) is not int or not 0 <= row[3] < 1 << 53:
            raise ValueError("hibás tétel")
        text = " ".join(row[0].split())
        if text and len(text) <= MOST_TEXT:
            state[key_of(text)] = (text, row[1], row[1] and row[2], row[3])
    return state


def packed(state) -> list:
    return [list(item) for item in state.values()]


def noticed(lines, done, known, now) -> dict:
    """A jegyzet mostani sorai a legutóbb ismert állapothoz mérve. Ami változott, új időt kap: a mostanit, de mindig későbbit
    az ismertnél, így a két gép eltérő órája sem fordítja meg a sorrendet."""
    state, seen = dict(known), {}
    for n, line in enumerate(lines):
        text = " ".join(line.split())
        if text and len(text) <= MOST_TEXT:
            seen.setdefault(key_of(text), (text, set()))[1].add(n in done)
    for key, (text, ticks) in seen.items():
        was = known.get(key)
        if was is None or not was[1]:
            state[key] = (text, True, ticks == {True}, max(now, was[3] + 1) if was else now if known else 0)
        elif (not was[2]) in ticks:
            state[key] = (was[0], True, not was[2], max(now, was[3] + 1))
    for key, was in known.items():
        if was[1] and key not in seen:
            state[key] = (was[0], False, False, max(now, was[3] + 1))
    return state


def _pick(one, two):
    for x, y in ((one, two), (two, one)):
        if x[1] and not x[3] and not y[1]:               # nem tudni, mikor írták fel: egy régi törlés miatt ne vesszen el
            return x[0], True, x[2], y[3] + 1
    if one[3] != two[3]:
        return max(one, two, key=lambda item: item[3])
    return min(one[0], two[0]), one[1] or two[1], one[2] and two[2], one[3]


def merged(ours, theirs) -> dict:
    """A két gép állapota együtt; mindegy, melyiken számoljuk ki, ugyanaz jön ki."""
    state = dict(ours)
    for key, item in theirs.items():
        state[key] = _pick(state[key], item) if key in state else item
    state = {key: (*item[:3], max(1, item[3])) for key, item in state.items()}      # innentől ismert tételek
    extra = len(state) - MOST_ROWS
    if extra > 0:                                        # a legrégebben töröltekre már nem kell emlékezni
        for key in sorted((k for k, v in state.items() if not v[1]), key=lambda k: (state[k][3], k))[:extra]:
            del state[key]
    return state


def changes(lines, done, state) -> tuple:
    """Mit kell a jegyzetben átírni: ({sor: pipa}, [törlendő sorok], [(új tétel, pipa)])."""
    ticks, drop, have = {}, [], set()
    for n, line in enumerate(lines):
        key = key_of(line)
        item = state.get(key) if key else None
        if item is None:
            continue
        have.add(key)
        if not item[1]:
            drop.append(n)
        elif item[2] != (n in done):
            ticks[n] = item[2]
    return ticks, drop, [(item[0], item[2]) for key, item in state.items() if item[1] and key not in have]


# ---------------------------------------------------------------- a gépek
class KozosLista(QObject):
    changed = pyqtSignal()                               # a pipa vagy a mellette lévő felirat változott
    _back = pyqtSignal(str, object, object, object)      # ujjlenyomat, állapotkód, válasz, a cím, ahol elérte

    def __init__(self, ctrl):
        super().__init__(ctrl.window)
        from .web import WebBridge
        self.ctrl, self.notes, self.settings = ctrl, ctrl.notes, ctrl.settings
        self.peers, self.said, self.agreed = self._load(), {}, {}
        self.busy, self.asking, self.fails, self.over = set(), {}, 0, False
        self.on = ctrl.opt(OPT, True)                    # Beállítások → Általános; másik szál is olvassa
        self.bridge = WebBridge(ctrl)                    # a kérések másik szálon jönnek
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.sync)
        self._back.connect(self._answered)

    def _load(self) -> dict:
        try:
            rows = json.loads(str(self.settings.value(KEY, "{}") or "{}"))
            return {fp: {"name": str(p.get("name", ""))[:80], "ip": str(p.get("ip", "")), "port": int(p.get("port", LS_PORT))}
                    for fp, p in rows.items() if re.fullmatch(r"[0-9A-F]{64}", fp)}
        except (ValueError, TypeError, AttributeError):
            return {}

    def _save(self):
        self.settings.setValue(KEY, json.dumps(self.peers, ensure_ascii=False))

    def switch(self, on):
        """Beállítások → Általános. Kikapcsolva a lista itt megmarad, csak nem egyeztet; a kipipált gépeket megjegyzi."""
        self.settings.setValue("opt/" + OPT, on)
        if on != self.on:
            self.on = on
            self.agreed.clear()
            self.changed.emit()
            self.later(0)

    # --- a pipa a gép kártyáján
    @staticmethod
    def possible(dev) -> bool:
        """Csak számítógépnél, és ha a titkosított kapcsolat azonosítani is tudja."""
        return dev.type == "desktop" and dev.protocol == "https" and bool(re.fullmatch(r"[0-9A-Fa-f]{64}", str(dev.fingerprint)))

    def ticked(self, dev) -> bool:
        return str(dev.fingerprint).upper() in self.peers

    def words(self, dev) -> tuple:
        """(a pipa előtti felirat, a pipa súgója)."""
        fp = str(dev.fingerprint).upper()
        if fp not in self.peers:
            return tr(HINT), tr("Egy közös bevásárlólista a két gépen. A másik gépen is be kell pipálni.")
        return (tr({"tick": "A másik gépen is pipáld be", "old": "A másik gépen 3.4.21 kell",
                    "away": "Nem elérhető, később egyeztet"}.get(self.said.get(fp), HINT)),
                tr("Közös lista: ami az egyik gépen változik, a másikon is megjelenik."))

    def tick(self, dev, on):
        fp = str(dev.fingerprint).upper()
        if on and self.possible(dev):
            self.peers[fp] = {"name": dev.alias, "ip": dev.ip, "port": dev.port}
            self._choose()
        else:
            self.peers.pop(fp, None)
        self.said.pop(fp, None)
        self.agreed.pop(fp, None)
        self._save()
        self.changed.emit()
        self.later(0)

    # --- melyik jegyzet a közös
    def note(self):
        return next((n for n in self.notes.alive() if n["shared"] and n["list"]), None)

    def _choose(self):
        if self.note() is not None:
            return
        names = {NAME.casefold(), tr(NAME).casefold()}
        note = next((n for n in self.notes.alive() if n["list"] and n["title"].strip().casefold() in names), None)
        if note is None:
            from .jegyzetek import fresh
            note = fresh("shop", top=True)               # még nincs: a felső sávban, csukva jelenik meg
            self.notes.notes[note["id"]] = note
        self.share(note["id"])

    def share(self, nid):
        """Ez legyen a közös; az eddigi megmarad rendes listának."""
        for note in self.notes.notes.values():
            if note["shared"] != (note["id"] == nid):
                note.update(shared=note["id"] == nid, items=[])
        self.agreed.clear()
        self.notes.apply()
        self.notes.later()

    def _state(self, note) -> dict:
        try:
            known = read(note["items"])
        except ValueError:
            known = {}
        return noticed(note["text"].split("\n"), set(note["done"]), known, int(time.time() * 1000))

    def _write(self, note, state):
        self.notes.arrange(note["id"], *changes(note["text"].split("\n"), set(note["done"]), state))
        note["items"] = packed(state)
        self.notes.later()

    # --- küldés: a főszálon készül, másik szálon megy
    def later(self, ms=SOON_MS):
        if self.on and self.peers and not self.over:
            self.timer.start(ms)

    def seen(self, dev):
        """Megjelent a hálózaton: ha van mit egyeztetni, ne várjon a következő próbálkozásig."""
        fp = str(dev.fingerprint).upper()
        if fp in self.peers and (fp not in self.agreed or self.said.get(fp) != "ok"):
            self.fails = 0
            self.later(500)

    def sync(self):
        core = self.ctrl.ls_core
        if self.over or not self.on or core is None or not self.peers or not self.notes.enabled():
            return
        note = self.note()
        if note is None:                                 # a közös jegyzetet itt törölték: a másik gépen megmarad
            self.peers, self.said, self.agreed = {}, {}, {}
            self._save()
            self.changed.emit()
            return
        state = self._state(note)
        for fp, peer in self.peers.items():
            if fp in self.busy or self.agreed.get(fp) == state:
                continue
            self.busy.add(fp)
            met = next((d for d in list(core.devices.values()) if str(d.fingerprint).upper() == fp), None)
            places = list(dict.fromkeys(([(met.ip, met.port)] if met else []) + [(peer["ip"], peer["port"])]))
            threading.Thread(target=self._talk, args=(core, fp, places, packed(state)), daemon=True).start()

    def _talk(self, core, fp, places, rows):
        code = answer = place = None
        for place in places:
            nonce = secrets.token_hex(16)
            self.asking[nonce] = fp
            dev = LSDevice({"fingerprint": fp, "port": place[1], "protocol": "https"}, place[0])
            code, answer = ls_http_json(dev, "POST", PATH, {"info": core.info(), "nonce": nonce, "items": rows}, timeout=8)
            self.asking.pop(nonce, None)
            if code is not None:
                break
        try:
            self._back.emit(fp, code, answer, place)
        except RuntimeError:                             # közben kilépett
            pass

    def _answered(self, fp, code, answer, place):
        self.busy.discard(fp)
        note = self.note()
        if self.over or not self.on or fp not in self.peers or note is None:
            return
        try:
            theirs = read(answer["items"]) if code == 200 else None
        except (ValueError, KeyError, TypeError):
            theirs = None
        if theirs is None:
            self._say(fp, {403: "tick", 404: "old"}.get(code, "away"))
            self.fails += 1
            self.later(min(MOST_MS, AGAIN_MS * 2 ** min(self.fails - 1, 5)))
            return
        self.fails = 0
        self._met(fp, *place)
        self.agreed[fp] = theirs
        state = merged(self._state(note), theirs)
        self._write(note, state)
        self._say(fp, "ok")                              # ha közben itt is változott, a _write már időzítette a következőt

    def _met(self, fp, ip, port):
        if (self.peers[fp]["ip"], self.peers[fp]["port"]) != (ip, port):
            self.peers[fp].update(ip=ip, port=port)
            self._save()

    def _say(self, fp, what):
        if self.said.get(fp) != what:
            self.said[fp] = what
            self.changed.emit()

    # --- fogadás: a localsend.py kiszolgálójának szálain
    def answer(self, core, body, ip) -> tuple:
        dev = LSDevice(body["info"], ip)
        fp, theirs = str(dev.fingerprint).upper(), read(body["items"])
        if not self.on or fp not in self.peers or dev.protocol != "https" or core.policy.get(fp) == "deny":
            return 403, None
        code, said = ls_http_json(dev, "POST", ASK, {"nonce": str(body["nonce"]), "from": core.fingerprint}, timeout=4)
        if code != 200 or not isinstance(said, dict) or said.get("mine") is not True:
            return 403, None
        rows = self.bridge.call(lambda: self._take(fp, dev, theirs))
        return (503, None) if rows is None else (200, {"items": rows})

    def mine(self, body) -> tuple:
        """A másik gép visszakérdez: tényleg innen, neki ment-e a kérés?"""
        return 200, {"mine": self.asking.get(str(body["nonce"])) == str(body["from"]).upper()}

    def _take(self, fp, dev, theirs):
        note = self.note()
        if self.over or fp not in self.peers or note is None or not self.notes.enabled():
            return None
        state = merged(self._state(note), theirs)
        self._write(note, state)
        self.agreed[fp] = state
        self._met(fp, dev.ip, dev.port)
        self._say(fp, "ok")
        return packed(state)

    def shutdown(self):
        self.over = True
        self.bridge.suspended = True
        self.timer.stop()
