"""„Mi foglalja a helyet?” – mappánkénti helyfoglalás egy meghajtón vagy mappában.

Egy háttérszálas bejárás (os.scandir, linkek követése nélkül) összegzi minden mappa teljes méretét
(a lefoglalt blokkok szerint, ahogy a du is), és gyűjti a legnagyobb fájlokat. Más eszközről csatolt
lemezekre (külső meghajtó, mentés) nem lép át – a btrfs-alkötetekre igen. Az ablakban mappáról
mappára lehet lefelé haladni (sávos arányjelzővel), bármelyik elem egy kattintással megnyílik a
Kapocs fájlkezelőjében.
"""
import heapq
import os
import threading

from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from PyQt6.QtWidgets import QTreeWidget, QTreeWidgetItem, QHeaderView  # noqa: E402

TOP_FILES = 15
SHOW_CHILDREN = 60


def _usage(st) -> int:
    """Lefoglalt hely (a ritka fájlok és a tömörítés miatt a látszólagos mérettől eltérhet)."""
    return getattr(st, "st_blocks", 0) * 512 or st.st_size


def scan(root: str, stop=None, progress=None, skip=None):
    """(mappaméretek {út: bájt}, legnagyobb fájlok [(bájt, út)], összesen).
    stop(): igaz, ha abba kell hagyni; progress(mappák száma, eddigi bájt) időnként."""
    root = os.path.normpath(root)
    if skip is None:
        try:
            from .duplikatum import foreign_mounts
            skip = foreign_mounts(root)
        except Exception:                                   # noqa: BLE001
            skip = set()
    skip = set(skip) | {"/proc", "/sys", "/dev", "/run"}
    sizes, files, seen = {}, [], set()
    count, total = 0, 0
    # bejárás mélységi sorrendben, a mappák méretét utólag (alulról felfelé) összegezve
    order, stack = [], [root]
    own = {}
    while stack:
        if stop is not None and stop():
            return {}, [], 0
        d = stack.pop()
        order.append(d)
        here = 0
        try:
            with os.scandir(d) as it:
                for e in sorted(it, key=lambda e: e.name, reverse=True):
                    try:
                        if e.is_dir(follow_symlinks=False):
                            p = e.path
                            if p not in skip:
                                stack.append(p)
                            continue
                        st = e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    key = (st.st_dev, st.st_ino)
                    if st.st_nlink > 1:                     # hard link: egyszer számít
                        if key in seen:
                            continue
                        seen.add(key)
                    u = _usage(st)
                    here += u
                    if len(files) < TOP_FILES:
                        heapq.heappush(files, (u, e.path))
                    elif u > files[0][0]:
                        heapq.heapreplace(files, (u, e.path))
        except OSError:
            pass
        own[d] = here
        total += here
        count += 1
        if progress is not None and count % 500 == 0:
            progress(count, total)
    for d in reversed(order):                                # a gyerekek előbb készülnek el
        sizes[d] = sizes.get(d, 0) + own.get(d, 0)
        parent = os.path.dirname(d)
        if d != root and parent:
            sizes[parent] = sizes.get(parent, 0) + sizes[d]
    return sizes, sorted(files, reverse=True), sizes.get(root, 0)


def children(folder: str, sizes: dict) -> list:
    """A mappa közvetlen elemei méret szerint csökkenő sorrendben: [(bájt, út, mappa-e)]."""
    out = []
    try:
        with os.scandir(folder) as it:
            for e in it:
                try:
                    if e.is_dir(follow_symlinks=False):
                        out.append((sizes.get(e.path, 0), e.path, True))
                    else:
                        out.append((_usage(e.stat(follow_symlinks=False)), e.path, False))
                except OSError:
                    continue
    except OSError:
        pass
    return sorted(out, reverse=True)


class _Bridge(QObject):
    progress = pyqtSignal(int, object)
    done = pyqtSignal(object, object, object)


class UsageDialog(QDialog):
    """A helyfoglalás ablaka: mappáról mappára lefelé, és a legnagyobb fájlok."""

    def __init__(self, root: str, ctrl=None, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.ctrl, self.root = ctrl, os.path.normpath(root)
        self.sizes, self.cur, self._stop = {}, self.root, False
        self.setWindowTitle(f"Mi foglalja a helyet? – {self.root}")
        self.resize(900, 640)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.back_btn = QPushButton("⬆ Feljebb")
        self.back_btn.clicked.connect(self.go_up)
        top.addWidget(self.back_btn)
        self.where = QLabel()
        self.where.setTextFormat(Qt.TextFormat.PlainText)
        top.addWidget(self.where, 1)
        self.open_btn = QPushButton("Megnyitás a fájlkezelőben")
        self.open_btn.clicked.connect(lambda: self._open(self._selected() or self.cur))
        top.addWidget(self.open_btn)
        lay.addLayout(top)
        self.status = QLabel("Számolás…")
        self.status.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(self.status)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Név", "Méret", "Arány"])
        self.tree.setRootIsDecorated(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.itemActivated.connect(self._activated)
        lay.addWidget(self.tree, 3)
        lay.addWidget(QLabel("<b>A legnagyobb fájlok</b>"))
        self.files = QTreeWidget()
        self.files.setHeaderLabels(["Fájl", "Méret"])
        self.files.setRootIsDecorated(False)
        self.files.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.files.itemActivated.connect(lambda it, _c: self._open(it.data(0, Qt.ItemDataRole.UserRole)))
        lay.addWidget(self.files, 2)
        self.bridge = _Bridge(self)
        self.bridge.progress.connect(lambda n, b: self.status.setText(
            f"Számolás… {n} mappa, eddig {human_size(b)}"))
        self.bridge.done.connect(self._done)
        self._show_dir()
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        res = scan(self.root, stop=lambda: self._stop,
                   progress=lambda n, b: self._emit(self.bridge.progress, n, b))
        self._emit(self.bridge.done, *res)

    @staticmethod
    def _emit(sig, *a):
        try:
            sig.emit(*a)
        except RuntimeError:                               # az ablakot közben bezárták
            pass

    def done(self, r):
        self._stop = True
        super().done(r)

    def _done(self, sizes, files, total):
        self.sizes = sizes or {}
        try:
            st = os.statvfs(self.root)
            free = f" · szabad: {human_size(st.f_bavail * st.f_frsize)}"
        except OSError:
            free = ""
        self.status.setText(f"Összesen {human_size(total)} ebben: {self.root}{free}. "
                            "Dupla kattintás egy mappán: befelé.")
        self.files.clear()
        for size, path in files or []:
            it = QTreeWidgetItem([path, human_size(size)])
            it.setData(0, Qt.ItemDataRole.UserRole, path)
            it.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.files.addTopLevelItem(it)
        self._show_dir()

    def _show_dir(self):
        self.where.setText(self.cur)
        self.back_btn.setEnabled(self.cur != self.root)
        self.tree.clear()
        if not self.sizes:
            return
        items = children(self.cur, self.sizes)[:SHOW_CHILDREN]
        whole = max(1, self.sizes.get(self.cur, 0))
        for size, path, is_dir in items:
            name = os.path.basename(path) + ("/" if is_dir else "")
            it = QTreeWidgetItem([name, human_size(size), ""])
            it.setData(0, Qt.ItemDataRole.UserRole, path)
            it.setData(1, Qt.ItemDataRole.UserRole, is_dir)
            it.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.tree.addTopLevelItem(it)
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setValue(int(1000 * size / whole))
            bar.setFormat(f"{100 * size / whole:.0f}%")
            bar.setMaximumHeight(16)
            self.tree.setItemWidget(it, 2, bar)

    def _selected(self):
        it = self.tree.currentItem()
        return it.data(0, Qt.ItemDataRole.UserRole) if it is not None else None

    def _activated(self, it, _col=0):
        path = it.data(0, Qt.ItemDataRole.UserRole)
        if it.data(1, Qt.ItemDataRole.UserRole):
            self.cur = path
            self._show_dir()
        else:
            self._open(path)

    def go_up(self):
        if self.cur != self.root:
            self.cur = os.path.dirname(self.cur)
            self._show_dir()

    def _open(self, path):
        if not path:
            return
        win = getattr(self.ctrl, "window", None) if self.ctrl is not None else None
        if win is None or not hasattr(win, "show_in_files") or not win.show_in_files(path):
            open_file(path if os.path.isdir(path) else os.path.dirname(path))


__all__ = ["UsageDialog", "scan", "children"]
