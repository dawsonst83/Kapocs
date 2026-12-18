"""Keresés név szerint az almappákban, a fájlkezelő keresőmezőjéhez. Külön szálon jár be mindent, így nem akad meg
az ablak; új betűnél vagy mappaváltáskor az előző keresés leáll."""
import fnmatch
import os
import threading
import time
import unicodedata

from PyQt6.QtCore import QFileInfo, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QFileIconProvider, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

LIMIT = 500                                  # ennyi találat után megáll
SKIP = {"/proc", "/sys", "/dev", "/run"}     # nem valódi fájlok
SHORTEST = 2                                 # ennyi betűtől keres


def _plain(text) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def matcher(text):
    """A névre illő szabály: kis- és nagybetű mindegy; * és ? helyettesítő karakter is lehet benne."""
    want = _plain(text.strip())
    if "*" in want or "?" in want:
        return lambda name: fnmatch.fnmatchcase(_plain(name), want)
    return lambda name: want in _plain(name)


def walk(root, text, hidden=False, stop=lambda: False):
    """Az almappákban lévő találatok útvonalai, a közeliekkel kezdve. A root saját elemeit a nézet mutatja."""
    fits, level = matcher(text), [root]
    while level:
        deeper = []
        for folder in level:
            if stop():
                return
            try:
                with os.scandir(folder) as entries:
                    found = sorted(entries, key=lambda e: _plain(e.name))
            except OSError:                              # nincs jog hozzá, vagy közben eltűnt
                continue
            for entry in found:
                if stop():
                    return
                if entry.name.startswith(".") and not hidden:
                    continue
                if folder != root and fits(entry.name):
                    yield entry.path
                try:
                    if entry.is_dir(follow_symlinks=False) and entry.path not in SKIP:
                        deeper.append(entry.path)
                except OSError:
                    pass
        level = deeper


class SubfolderResults(QWidget):
    """A találatok listája a mappa nézete alatt; kattintásra a fájl mappája nyílik meg, a fájl kijelölve."""
    chosen = pyqtSignal(str)
    _found = pyqtSignal(int, list, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.run, self.root, self.count = 0, "", 0
        self.provider = QFileIconProvider()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.title = QLabel()
        self.list = QListWidget()
        self.list.setAccessibleName("Találatok az almappákban")
        self.list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.list.itemActivated.connect(self._choose)
        self.list.itemClicked.connect(self._choose)
        lay.addWidget(self.title)
        lay.addWidget(self.list, 1)
        self.wait = QTimer(self, singleShot=True, interval=350)      # gépelés közben ne induljon minden betűnél
        self.wait.timeout.connect(self._start)
        self._found.connect(self._add)
        self.hide()

    def search(self, root, text, hidden=False):
        self.run += 1                                                # az előző keresés ettől leáll
        self.wait.stop()
        self.list.clear()
        self.count = 0
        if len(text.strip()) < SHORTEST:
            self.hide()
            return
        self.root, self.text, self.hidden = root, text, hidden
        self.title.setText("Keresés az almappákban…")
        self.show()
        self.wait.start()

    def _start(self):
        mine, root, text, hidden = self.run, self.root, self.text, self.hidden

        def work():
            batch, total, last = [], 0, time.monotonic()
            try:
                for path in walk(root, text, hidden, lambda: self.run != mine):
                    batch.append(path)
                    total += 1
                    if total >= LIMIT:
                        break
                    if time.monotonic() - last > 0.2:
                        self._found.emit(mine, batch, False)
                        batch, last = [], time.monotonic()
                self._found.emit(mine, batch, True)
            except RuntimeError:                                     # közben bezárták az ablakot
                pass
        threading.Thread(target=work, name="kapocs-kereses", daemon=True).start()

    def _add(self, run, paths, done):
        if run != self.run:
            return
        for path in paths:
            item = QListWidgetItem(self.provider.icon(QFileInfo(path)), os.path.relpath(path, self.root))
            item.setData(Qt.ItemDataRole.UserRole, path)
            item.setToolTip(path)
            self.list.addItem(item)
        self.count += len(paths)
        if not done:
            self.title.setText(f"Keresés az almappákban… eddig {self.count} találat")
        elif not self.count:
            self.title.setText("Nincs találat az almappákban.")
        else:
            more = f" (az első {LIMIT}; írj be többet a névből)" if self.count >= LIMIT else ""
            self.title.setText(f"{self.count} találat az almappákban{more}. Kattints rá, és megnyílik a mappája.")

    def _choose(self, item):
        self.chosen.emit(item.data(Qt.ItemDataRole.UserRole))
