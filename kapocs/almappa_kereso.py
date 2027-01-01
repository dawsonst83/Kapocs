"""Keresés név szerint az almappákban, a fájlkezelő keresőmezőjéhez. Külön szálon jár be mindent, így nem akad meg
az ablak; új betűnél vagy mappaváltáskor az előző keresés leáll."""
import fnmatch
import os
import stat
import threading
import time
import unicodedata
from datetime import datetime

from PyQt6.QtCore import QAbstractTableModel, QFileInfo, QModelIndex, QSortFilterProxyModel, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QAbstractItemView, QFileIconProvider, QHeaderView, QLabel, QListView, QStackedWidget,
                             QTreeView, QVBoxLayout, QWidget)

from . import rejtett
from .common import human_size, uses_glass_tiles
from .fajlikonok import folder_icon, document_icon
from .elokep import kind_of

LIMIT = 500                                  # ennyi találat után megáll
SKIP = {"/proc", "/sys", "/dev", "/run"}     # nem valódi fájlok
SHORTEST = 2                                 # ennyi betűtől keres
SORT_ROLE = Qt.ItemDataRole.UserRole + 1


def _plain(text) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def matcher(text):
    """A névre illő szabály: kis- és nagybetű mindegy; * és ? helyettesítő karakter is lehet benne."""
    want = _plain(text.strip())
    if "*" in want or "?" in want:
        return lambda name: fnmatch.fnmatchcase(_plain(name), want)
    return lambda name: want in _plain(name)


def walk(root, text, hidden=False, stop=lambda: False, excluded=()):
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
            listed = frozenset() if hidden else rejtett.names(folder)
            for entry in found:
                if stop():
                    return
                if (entry.name.startswith(".") or entry.name in listed) and not hidden:
                    continue
                if not hidden and os.path.splitext(entry.name)[1].casefold() in excluded:
                    try:
                        if not entry.is_dir():
                            continue
                    except OSError:
                        continue
                if folder != root and fits(entry.name):
                    yield entry.path
                try:
                    if entry.is_dir(follow_symlinks=False) and entry.path not in SKIP:
                        deeper.append(entry.path)
                except OSError:
                    pass
        level = deeper


def details(path) -> tuple:
    """(útvonal, mappa-e, méret, módosítás ideje) – a keresőszálon készül, hogy a lista ne akadozzon."""
    try:
        st = os.stat(path)
    except OSError:
        return path, False, 0, 0.0
    folder = stat.S_ISDIR(st.st_mode)
    return path, folder, 0 if folder else st.st_size, st.st_mtime


class ResultModel(QAbstractTableModel):
    HEADERS = ("Név", "Hely", "Méret", "Módosítva")

    def __init__(self, parent=None, thumbs=lambda: None):
        """thumbs: visszaadja a fájlkezelő előképgyárát, vagy None-t, ha az előképek ki vannak kapcsolva."""
        super().__init__(parent)
        self.thumbs, self.root, self.rows, self.at = thumbs, "", [], {}
        self.provider = QFileIconProvider()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.HEADERS)

    def reset(self, root=""):
        self.beginResetModel()
        self.root, self.rows, self.at = root, [], {}
        self.endResetModel()

    def add(self, rows):
        if not rows:
            return
        self.beginInsertRows(QModelIndex(), len(self.rows), len(self.rows) + len(rows) - 1)
        for row in rows:
            self.at[row[0]] = len(self.rows)
            self.rows.append(row)
        self.endInsertRows()

    def thumb_ready(self, path):
        if path in self.at:
            index = self.index(self.at[path], 0)
            self.dataChanged.emit(index, index, [Qt.ItemDataRole.DecorationRole])

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.HEADERS[section]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        (path, folder, size, changed), column = self.rows[index.row()], index.column()
        place = os.path.relpath(os.path.dirname(path), self.root)
        if role == Qt.ItemDataRole.DisplayRole:
            if column == 0:
                return os.path.basename(path)
            if column == 1:
                return place
            if column == 2:
                return "" if folder else human_size(size)
            return datetime.fromtimestamp(changed).strftime("%Y.%m.%d. %H:%M") if changed else ""
        if role == SORT_ROLE:                            # a mappák elöl, mint a rendes nézetben
            return (not folder, (_plain(os.path.basename(path)), _plain(place), size, changed)[column])
        if role == Qt.ItemDataRole.UserRole or role == Qt.ItemDataRole.ToolTipRole:
            return path
        if role == Qt.ItemDataRole.DecorationRole and column == 0:
            loader = self.thumbs()
            if loader is not None and not folder and kind_of(path):
                picture = loader.get(path)
                if picture is not None:
                    return picture
            info = QFileInfo(path)
            if uses_glass_tiles() and not info.isSymLink():
                if folder and hasattr(self, "folder_tools"):
                    return self.folder_tools.icon(path)
                return folder_icon(name=info.fileName()) if folder else document_icon(info.suffix())
            return self.provider.icon(info)
        if role == Qt.ItemDataRole.TextAlignmentRole and column == 2:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        return None


class _Sorted(QSortFilterProxyModel):
    def lessThan(self, left, right):
        a, b = left.data(SORT_ROLE), right.data(SORT_ROLE)
        if a[0] != b[0]:                                 # csökkenő sorrendben is a mappák maradnak elöl
            return (a[0] < b[0]) == (self.sortOrder() == Qt.SortOrder.AscendingOrder)
        return a[1] < b[1]


class SubfolderResults(QWidget):
    """A találatok a mappa nézete alatt, ugyanúgy ikonokkal vagy részletekkel; kattintásra a fájl mappája nyílik
    meg, a fájl kijelölve."""
    chosen = pyqtSignal(str)
    _found = pyqtSignal(int, list, bool)

    def __init__(self, parent=None, thumbs=lambda: None):
        super().__init__(parent)
        self.run, self.root = 0, ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.title = QLabel()
        self.model = ResultModel(self, thumbs)
        self.sorted = _Sorted(self)
        self.sorted.setSourceModel(self.model)
        self.sorted.setDynamicSortFilter(True)

        self.tree = QTreeView()
        self.tree.setModel(self.sorted)
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(True)
        self.tree.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        header = self.tree.header()
        header.setStretchLastSection(False)
        for column in (0, 1):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
        for column, width in ((2, 100), (3, 150)):
            header.resizeSection(column, width)

        self.icons = QListView()
        self.icons.setModel(self.sorted)
        self.icons.setViewMode(QListView.ViewMode.IconMode)
        self.icons.setResizeMode(QListView.ResizeMode.Adjust)
        self.icons.setMovement(QListView.Movement.Static)
        self.icons.setWordWrap(True)
        self.icons.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.icons.setUniformItemSizes(True)
        self.icons.setSpacing(6)

        self.views = QStackedWidget()
        for view in (self.tree, self.icons):
            view.setAccessibleName("Találatok az almappákban")
            view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            view.clicked.connect(self._choose)
            view.activated.connect(self._choose)
            self.views.addWidget(view)
        lay.addWidget(self.title)
        lay.addWidget(self.views, 1)
        self.wait = QTimer(self, singleShot=True, interval=350)      # gépelés közben ne induljon minden betűnél
        self.wait.timeout.connect(self._start)
        self._found.connect(self._add)
        self.hide()

    # --- nézet: a fájlkezelő gombjai és ikonmérete szerint
    def set_mode(self, mode):
        self.views.setCurrentWidget(self.icons if mode == "icons" else self.tree)

    def set_icon_size(self, icon, grid):
        self.icons.setIconSize(icon)
        self.icons.setGridSize(grid)

    # --- keresés
    def search(self, root, text, hidden=False, excluded=()):
        self.excluded = excluded
        self.run += 1                                                # az előző keresés ettől leáll
        self.wait.stop()
        self.model.reset(root)
        if len(text.strip()) < SHORTEST:
            self.hide()
            return
        self.root, self.text, self.hidden = root, text, hidden
        self.title.setText("Keresés az almappákban…")
        self.show()
        self.wait.start()

    def _start(self):
        mine, root, text, hidden = self.run, self.root, self.text, self.hidden
        excluded = self.excluded

        def work():
            batch, total, last = [], 0, time.monotonic()
            try:
                for path in walk(root, text, hidden, lambda: self.run != mine, excluded):
                    batch.append(details(path))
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

    def _add(self, run, rows, done):
        if run != self.run:
            return
        self.model.add(rows)
        count = self.model.rowCount()
        if not done:
            self.title.setText(f"Keresés az almappákban… eddig {count} találat")
        elif not count:
            self.title.setText("Nincs találat az almappákban.")
        else:
            more = f" (az első {LIMIT}; írj be többet a névből)" if count >= LIMIT else ""
            self.title.setText(f"{count} találat az almappákban{more}. Kattints rá, és megnyílik a mappája.")

    def _choose(self, index):
        path = index.data(Qt.ItemDataRole.UserRole)
        if path and not self.isHidden():                             # kattintás és Enter együtt se nyissa kétszer
            self.chosen.emit(path)
