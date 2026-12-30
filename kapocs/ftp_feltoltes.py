"""A szerverre (NAS, router) feltöltés valódi állása.

A csatolt szerverre írt fájl előbb a gépen lévő átmeneti tárba kerül, és az rclone pár másodperccel később, a
háttérben tölti fel. A másolás ezért már kész, amikor a feltöltés még tart. Hogy mennyi ért fel belőle, azt magától
az rclone-tól kérdezzük meg (ftp.pending_uploads); a hálózatot ez nem terheli."""
import os
import threading
import time
from collections import deque

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from .common import human_size, human_time
from .ftp import load_servers, mount_point, pending_uploads, upload_socket
from .nyelv import tr

POLL = 1000                                    # ennyi ezredmásodpercenként kérdezi
WINDOW = 10                                    # a sebesség az utolsó ennyi másodperc átlaga


class Allas:
    """Egy szerver feltöltése az első várakozó fájltól addig, amíg minden fel nem ért."""

    def __init__(self, server):
        self.server, self.name = server, server["name"]
        self.sizes, self.samples = {}, deque()
        self.left = self.done = self.total = self.speed = 0
        self.eta, self.running, self.stuck, self.error = -1, False, False, ""

    @property
    def count(self):
        """Eddig ennyi fájl tartozott ehhez a feltöltéshez."""
        return len(self.sizes)

    @property
    def percent(self):
        """100 csak akkor lehet, ha tényleg minden fent van; addig legfeljebb 99."""
        return min(99, int(self.done * 100 / self.total)) if self.total else 0

    def update(self, files, error="", now=None):
        """files: az rclone sora (ftp.pending_uploads)."""
        now = time.monotonic() if now is None else now
        for one in files:
            self.sizes[one["id"]] = max(one["size"], one["done"])
        self.left = len(files)
        self.total = sum(self.sizes.values())
        done = self.total - sum(self.sizes[one["id"]] - one["done"] for one in files)
        self.running = any(one["uploading"] for one in files)
        self.stuck = bool(files) and not self.running and any(one["tries"] for one in files)
        self.error = error if self.stuck else ""
        if done < self.done or not self.running:             # újrakezdte, vagy épp vár: a régi sebesség nem érvényes
            self.samples.clear()
        self.done = done
        self.samples.append((now, done))
        while len(self.samples) > 2 and now - self.samples[1][0] >= WINDOW:
            self.samples.popleft()
        spent = now - self.samples[0][0]
        self.speed = (done - self.samples[0][1]) / spent if spent >= 1 else 0
        self.eta = (self.total - done) / self.speed if self.speed > 0 else -1

    def text(self, wide=True) -> str:
        """(63% – 12 MB/s – hátralévő idő: 4 perc)"""
        if self.stuck:
            return tr("a szerver nem fogadta, újrapróbálom") + (f" – {self.error}" if self.error else "")
        if not self.running and not self.done:
            return f"mindjárt indul, {human_size(self.total)}"
        if self.done >= self.total:                          # minden bájt elment, de a szerver még nem igazolta vissza
            return f"{self.percent}% – a szerver még menti"
        parts = [f"{self.percent}%"]
        if self.speed > 0:
            parts.append(human_size(self.speed) + "/s")
            parts.append(("hátralévő idő: " if wide else "még ") + human_time(self.eta))
        if self.left > 1:
            parts.append(f"még {self.left} fájl")
        return " – ".join(parts)


class Feltoltesek(QObject):
    """Figyeli az összes csatolt szervert. changed: változott az állás; finished(név, darab, bájt): minden felért."""
    changed = pyqtSignal()
    finished = pyqtSignal(str, int, object)
    _answer = pyqtSignal(object)

    def __init__(self, parent, servers_file=None, mount_root=None):
        super().__init__(parent)
        self.servers_file, self.mount_root = servers_file, mount_root
        self.active = {}                                     # {szerver azonosítója: Allas}
        self._asking = False
        self._answer.connect(self._received)
        self.timer = QTimer(self, interval=POLL)
        self.timer.timeout.connect(self.poll)

    def watch(self, on):
        """Amíg az oldal látszik, figyel; ha elrejtik, a már futó feltöltést még végigkíséri."""
        if on:
            self.timer.start()
            self.poll()
        elif not self.active:
            self.timer.stop()

    def poll(self):
        if self._asking:                                     # az előző kérdésre még nem jött válasz
            return
        self._asking = True
        threading.Thread(target=self._ask, daemon=True).start()

    def _ask(self):
        out = []
        try:
            for server in load_servers(self.servers_file):
                mp = mount_point(server, self.mount_root)
                if os.path.exists(upload_socket(mp)):
                    out.append((server, pending_uploads(mp)))
        except Exception:                                    # noqa: BLE001 – a figyelés hibája a másolást ne zavarja
            out = []
        try:
            self._answer.emit(out)
        except RuntimeError:                                 # közben bezárták a programot
            pass

    def _received(self, answers):
        self._asking = False
        had = bool(self.active)
        known = set()
        for server, answer in answers:
            sid = server["id"]
            known.add(sid)
            if answer is None:                               # most nem felelt: marad az előző állás
                continue
            files, error = answer
            if files:
                self.active.setdefault(sid, Allas(server)).update(files, error)
            elif sid in self.active:
                state = self.active.pop(sid)
                self.finished.emit(state.name, state.count, state.total)
        for sid in [one for one in self.active if one not in known]:             # bontották a kapcsolatot
            del self.active[sid]
        if had or self.active:
            self.changed.emit()
        if not self.active and not self.parent().isVisible():
            self.timer.stop()

    def server_at(self, path):
        """Az a szerver, amelyikre ez a mappa mutat, ha a feltöltése követhető; különben None."""
        path = os.path.normpath(path or "/")
        for server in load_servers(self.servers_file):
            mp = os.path.normpath(mount_point(server, self.mount_root))
            if (path == mp or path.startswith(mp + os.sep)) and os.path.exists(upload_socket(mp)):
                return server
        return None
