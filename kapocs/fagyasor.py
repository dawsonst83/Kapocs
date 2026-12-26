"""Fagyásőr: ha a felület sokáig nem válaszol, a hibanaplóba kerül, hol akadt el. A program közben fut tovább.

A főszál időzítője rendszeresen jelentkezik. Ha a jelzés elmarad, egy figyelőszál leírja, melyik szál hol tart. Ha a
figyelőszál sem jut szóhoz (a főszál a Python közös zárját, a GIL-t fogva akadt el), a faulthandler írja ki ugyanezt a
saját, Pythontól független szálából.

A faulthandler csak tartalék: ha közben más szálak dolgoznak, a kiírása összeomlaszthatja a Pythont (3.12-vel és
3.14-gyel is kipróbálva). A GIL-t fogó fagyásnál minden más szál áll, ott biztonságos. Ezért kap a figyelőszál bőven
időt, hogy megelőzze, és ezért kell altatás előtt kitolni a határidőt: ébredéskor minden szál egyszerre indul el."""
from collections import deque, namedtuple
from datetime import datetime
import faulthandler
from itertools import islice
import os
import re
import sys
import threading
import time
import traceback

from PyQt6.QtCore import QObject, QTimer, pyqtSlot
try:
    from PyQt6.QtDBus import QDBusConnection
except ImportError:
    QDBusConnection = None

from .common import APP_VERSION
from .lathatosag import on_screen

LIMIT = 8                       # mp: ennyi válasz nélküli idő már fagyás
BEAT, QUIET_BEAT = 2, 10        # mp: ilyen sűrűn jelentkezik a felület; ha nem látszik az ablak, ritkábban
EXTRA = 4                       # mp: ennyivel később lép közbe a faulthandler, ha a figyelőszál nem jut szóhoz
START, SLEEP = 30, 120          # mp: türelem induláskor, illetve amíg a gép elalszik és felébred
GRACE = 1                       # mp: ha a figyelő ennél többet késik, nem a felület, hanem az egész program állt
MAX_LOG, KEEP_LOG = 512 * 1024, 256 * 1024

RAW = re.compile(rb"^Timeout \([\d:.]+\)!\n", re.M)          # a faulthandler ezzel kezdi; a kész bejegyzésben már nincs
STATES = {"R": "dolgozik", "S": "vár", "D": "a lemezre vagy a hálózatra vár"}

Sign = namedtuple("Sign", "last due slept")                  # az utolsó jelzés, a következő határideje, az alvásóra
Raw = namedtuple("Raw", "data start stop written")           # a faulthandler még cím nélküli bejegyzése a naplóban


def sleep_clock() -> float:
    """Ennyit aludt a gép a bekapcsolása óta: csak altatáskor változik."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()


def trim(path: str):
    """A túl nagy naplónak csak a vége marad meg. Helyben, mert a faulthandler nyitva tartja a fájlt."""
    try:
        with open(path, "r+b") as f:
            if f.seek(0, os.SEEK_END) <= MAX_LOG:
                return
            f.seek(-KEEP_LOG, os.SEEK_END)
            tail = f.read()
            f.seek(0)
            f.truncate()
            f.write(tail[max(0, tail.find(b"\n=== ")):])      # egész bejegyzéssel kezdődjön
    except OSError:
        pass


def main_state() -> str:
    """Mit csinál a főszál a rendszer szerint: így a Qt-ban elakadt programról is látszik, vár-e vagy dolgozik."""
    folder = f"/proc/self/task/{os.getpid()}/"
    try:
        with open(folder + "stat", encoding="utf-8", errors="replace") as f:
            state = f.read().rsplit(")", 1)[1].split()[0]
        with open(folder + "wchan", encoding="utf-8", errors="replace") as f:
            return f"{STATES.get(state, state)}, {f.read() or '-'}"
    except (OSError, IndexError):
        return "ismeretlen"


def stacks() -> str:
    """Hol tartanak a szálak, elöl a felületé. A figyelőszál saját magát kihagyja."""
    main, names = threading.main_thread().ident, {t.ident: t.name for t in threading.enumerate()}
    frames, out = sys._current_frames(), []
    frames.pop(threading.get_ident(), None)
    for ident in sorted(frames, key=lambda i: i != main):
        out.append(f"A felület szála ({main_state()}):\n" if ident == main else f"\nSzál: {names.get(ident, '?')}\n")
        for frame, line in islice(traceback.walk_stack(frames[ident]), 100):
            code = frame.f_code
            out.append(f'  File "{code.co_filename}", line {line}, in {getattr(code, "co_qualname", code.co_name)}\n')
    return "".join(out)


def title(when: float, version: str, text: str) -> str:
    return f"\n=== {datetime.fromtimestamp(when):%Y-%m-%d %H:%M:%S} – Kapocs {version} – FAGYÁS: {text}\n"


class Fagyasor(QObject):
    """A főszálon kell létrehozni; a window beállítása után rejtett ablaknál ritkábban jelentkezik."""

    def __init__(self, path: str, last_version: str = ""):
        super().__init__()
        self.path, self.window, self.asleep = path, None, False
        self.file = open(path, "a+b", buffering=0)
        self.back = deque()                                   # (elmaradt jelzés, mikor tért magához) a figyelőszálnak
        self.ended = threading.Event()
        raw = self._raw()
        if raw:                                               # a legutóbbi futás fagyás közben ért véget
            self._name(raw, title(os.fstat(self.file.fileno()).st_mtime, last_version or APP_VERSION,
                                  "a felület nem válaszolt, és a program nem tért magához (a legalsó szál a felületé)"))
        trim(path)
        self.timer = QTimer(self, interval=int(BEAT * 1000))
        self.timer.timeout.connect(self.beat)
        self.timer.start()
        self._arm(START)
        if QDBusConnection is not None:
            QDBusConnection.systemBus().connect("org.freedesktop.login1", "/org/freedesktop/login1",
                                                "org.freedesktop.login1.Manager", "PrepareForSleep", self.sleeping)
        self.thread = threading.Thread(target=self._watch, name="kapocs-fagyasor", daemon=True)
        self.thread.start()

    # ---- a főszálon
    def beat(self):
        now = time.monotonic()
        if now >= self.sign.due:
            self.back.append((self.sign, now))
        beat = BEAT if self.window is None or on_screen(self.window) else QUIET_BEAT
        if self.timer.interval() != int(beat * 1000):
            self.timer.setInterval(int(beat * 1000))
        self._arm(SLEEP if self.asleep else LIMIT - BEAT + beat)

    @pyqtSlot(bool)
    def sleeping(self, asleep: bool):
        """A rendszer szól altatás előtt és felébredés után."""
        self.asleep = asleep
        self.beat()

    def stop(self):
        self.timer.stop()
        self.ended.set()
        self.thread.join(2)
        faulthandler.cancel_dump_traceback_later()

    # ---- bármelyik szálon
    def _arm(self, limit: float):
        now = time.monotonic()
        self.sign = Sign(now, now + limit, sleep_clock())
        faulthandler.dump_traceback_later(limit + EXTRA, file=self.file)

    # ---- a figyelőszálon
    def _watch(self):
        # Legfeljebb LIMIT-nyit alszik: a türelmi idő közben rövidülhet (indulás, felébredés, előkerülő ablak).
        while not self.ended.wait(min(LIMIT, max(.05, self.sign.due - time.monotonic()))):
            sign, end = self.back.popleft() if self.back else (self.sign, None)
            if end is None and time.monotonic() < sign.due:
                continue
            try:
                self._freeze(sign, end)
            except OSError:                                   # pl. betelt a lemez
                pass

    def _freeze(self, sign: Sign, end):
        """Elmaradt a jelzés. end: a felület mikor tért magához (None: még mindig nem válaszol)."""
        if end is None:
            faulthandler.cancel_dump_traceback_later()        # ez a szál szóhoz jutott, a tartalék nem kell
        now, raw = time.monotonic(), self._raw()
        late = (raw.written - EXTRA if raw else now) - sign.due
        if ((late > GRACE or sleep_clock() - sign.slept > .5)              # az egész program állt vagy a gép aludt
                and (raw is None or (end or now) - raw.written < LIMIT)):  # és azóta nem telt el újabb fagyásnyi idő
            if raw:
                os.ftruncate(self.file.fileno(), raw.start)
            if end is None:
                self._arm(LIMIT)                              # ha tényleg elakadt, innen számolva derül ki
            return
        when = time.time() - (now - sign.last)
        if raw:
            self._name(raw, title(when, APP_VERSION,
                                  "a felület ettől kezdve nem válaszolt (a legalsó szál a felületé)"))
        elif end is None:
            self._write(title(when, APP_VERSION, "a felület ettől kezdve nem válaszolt") + stacks())
        else:
            return
        while end is None:
            if self.ended.wait(.5):
                return
            if self.back:
                end = self.back.popleft()[1]
        self._write(f"--- {datetime.now():%Y-%m-%d %H:%M:%S} – a fenti fagyásnak vége, kb. {end - sign.last:.0f} "
                    "másodpercig tartott, a Kapocs fut tovább\n")
        trim(self.path)

    def _raw(self):
        now, clock, info = time.monotonic(), time.time(), os.fstat(self.file.fileno())
        self.file.seek(0)
        data, found = self.file.read(), None
        for found in RAW.finditer(data):
            pass
        return found and Raw(data, found.start(), found.end(), now - max(0, clock - info.st_mtime))

    def _name(self, raw: Raw, heading: str):
        """A faulthandler első sora helyére a rendes cím kerül."""
        os.ftruncate(self.file.fileno(), raw.start)
        self._write(heading, raw.data[raw.stop:])

    def _write(self, text: str, rest: bytes = b""):
        self.file.write(text.encode("utf-8", "replace") + rest)


def start(path: str, last_version: str = ""):
    """None, ha a napló nem írható: a program enélkül is induljon el."""
    try:
        return Fagyasor(path, last_version)
    except OSError:
        return None
