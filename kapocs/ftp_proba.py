"""A csatolt mappa vizsgálata kizárólag munkaszálon."""
import os
import stat
import threading
import time

from .common import DATA_DIR, APP_VERSION
from .fagyasor import trim

SLOW = 3.0
LOG = os.path.join(DATA_DIR, "hibanaplo.txt")
_lock = threading.Lock()


def record(action, number, started, result):
    with _lock:
        try:
            trim(LOG)
            with open(LOG, "a", encoding="utf-8") as out:
                out.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} – Kapocs {APP_VERSION} – "
                          f"HÁLÓZAT #{number} – {action} – {time.monotonic()-started:.2f} s – {result}\n")
        except OSError:
            pass


def probe(path, action, browse):
    started = time.monotonic()
    number = time.monotonic_ns()
    phase = "mappa adatainak lekérése"

    def slow():
        record(action, number, started, "várakozás: " + phase)

    timer = threading.Timer(SLOW, slow)
    timer.start()
    try:
        directory = stat.S_ISDIR(os.stat(path).st_mode)
        if directory and browse:
            # A Qt a gyökér beállításakor maga is kér adatokat. Előbb az
            # rclone töltse fel a könyvtár gyorsítótárát a munkaszálon.
            phase = "könyvtárlista"
            with os.scandir(path) as entries:
                next(entries, None)
        result = "mappa" if directory else "fájl"
    except OSError as exc:
        result = f"{phase}: {type(exc).__name__}, errno={exc.errno}"
        directory = None
    finally:
        timer.cancel()
        timer.join()
    if directory is None or time.monotonic() - started >= SLOW:
        record(action, number, started, result)
    return directory


class TransferWatch:
    """A másolás előrehaladását figyeli, nem módosítja a műveletet."""
    def __init__(self, action, delay=8):
        self.action = action
        self.delay = delay
        self.started = self.last = time.monotonic()
        self.number = time.monotonic_ns()
        self.done = 0
        self.end = None
        self.changed = threading.Condition()
        threading.Thread(target=self._watch, daemon=True).start()

    def progress(self, done):
        with self.changed:
            if done != self.done:
                self.done, self.last = done, time.monotonic()
                self.changed.notify()

    def finish(self, success):
        with self.changed:
            self.end = "befejezve" if success else "megszakítva vagy hibás"
            self.changed.notify()

    def _watch(self):
        stalled = False
        while True:
            with self.changed:
                remaining = self.delay - (time.monotonic() - self.last)
                if self.end:
                    message = self.end if stalled or self.end != "befejezve" else None
                elif remaining <= 0 and not stalled:
                    stalled = True
                    message = "nem érkezett új előrehaladási adat"
                elif remaining > 0 and stalled:
                    stalled = False
                    message = "újra halad"
                else:
                    self.changed.wait(None if stalled else remaining)
                    continue
                done, end = self.done, self.end
            if message:
                record(self.action, self.number, self.started, f"{message}, {done} bájt")
            if end:
                return
