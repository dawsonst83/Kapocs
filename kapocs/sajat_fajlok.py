"""Háttérszál saját nyitott fájlokkal, hogy egy megakadt hálózati mappa ne állíthassa meg az egész programot.

A szálak közös táblában tartják a nyitott fájlokat, és minden elindított segédprogram (lsblk, notify-send…) megörökli
ezt a táblát. Induláskor lezárja a megörökölt fájlokat, és ha az egyik egy nem válaszoló routeren vagy NAS-on van, a
lezárás a szerverre vár – vele együtt pedig a segédprogramot indító főszál is, tehát az egész ablak. Aki hálózati
fájlt is olvashat egy háttérszálon, az előbb hívja meg a separate_files() függvényt."""
import os
import queue
import threading

KEEP = ("anon_inode:[eventfd]", "/dev/")       # ezen ébreszti a szál a főszálat, illetve ide ír hibaüzenetet
LOG = "/hibanaplo.txt"                         # összeomláskor a faulthandler bármelyik szálból ide ír


def separate_files() -> bool:
    """A mostani háttérszál innentől saját táblába nyitja a fájljait. False: ezen a rendszeren nem megy (Python 3.12-től)."""
    if threading.current_thread() is threading.main_thread():
        return False
    try:
        os.unshare(os.CLONE_FILES)
        numbers = [int(name) for name in os.listdir("/proc/thread-self/fd")]
    except (AttributeError, OSError):
        return False
    for number in numbers:                     # a többi szál fájljainak másolatai: itt nyitva maradva feleslegesen
        try:                                   # foglalnák őket (pl. egy csővezeték vége sosem záródna le)
            target = os.readlink(f"/proc/thread-self/fd/{number}")
            if number > 2 and not target.startswith(KEEP) and not target.endswith(LOG):
                os.close(number)
        except OSError:
            pass
    return True


class Feed:
    """Egy fájl darabjai külön olvasószálból, ha a hívó szál nem választhatja le a fájljait (a hálózati kapcsolatát
    más szál is lezárhatja). with Feed(megnyitó, darabméret) as f: f.read(megszakítva) -> bytes, a végén üres."""

    def __init__(self, opener, chunk: int):
        self.opener, self.chunk = opener, chunk
        self.parts = queue.Queue(maxsize=2)
        self.closed = threading.Event()

    def __enter__(self):
        threading.Thread(target=self._run, name="kapocs-olvaso", daemon=True).start()
        return self

    def __exit__(self, *_error):
        self.closed.set()

    def _put(self, part):
        while not self.closed.is_set():
            try:
                return self.parts.put(part, timeout=.2)
            except queue.Full:
                pass

    def _run(self):
        separate_files()
        try:
            with self.opener() as file:
                while not self.closed.is_set():
                    part = file.read(self.chunk)
                    self._put(part)
                    if not part:
                        break
        except Exception as error:             # noqa: BLE001 – az olvasó szálban kapja meg a hívó
            self._put(error)

    def read(self, cancelled=lambda: False) -> bytes:
        while not cancelled():
            try:
                part = self.parts.get(timeout=.2)
            except queue.Empty:
                continue
            if isinstance(part, Exception):
                raise part
            return part
        return b""
