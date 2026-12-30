"""A Kuka üvegablaka: mi van benne, honnan való, mekkora, keresés, visszaállítás és végleges törlés."""
import os
import threading
import time
import unicodedata

from PyQt6.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (QAbstractItemView, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                             QPushButton, QVBoxLayout)

from . import kuka
from .common import human_size
from .elemek import confirm
from .fajlikonok import document_icon, folder_icon
from .nyelv import tr
from .tulajdonsagok import tree_size
from .uvegkerdes import MARGINS, GlassDialog

SORT_KEY = "files/bin_sort"
SORTS = {"date": "Legutóbb törölt elöl", "size": "Legnagyobb elöl", "name": "Név szerint"}


def plain(text) -> str:
    """Kereséshez: kis- és nagybetű, ékezet nem számít."""
    return "".join(ch for ch in unicodedata.normalize("NFD", str(text).casefold()) if not unicodedata.combining(ch))


class Row:
    """A kuka egy eleme. size: bájt, vagy None, amíg a háttérszál meg nem mérte."""

    def __init__(self, path, drive):
        self.path = path
        self.source, self.when = kuka.origin(path)
        self.name = os.path.basename(self.source or path)    # a kukában a név egy számmal bővülhet
        self.drive, self.size, self.icon = drive, None, None
        self.key = plain(f"{self.name} {os.path.dirname(self.source)} {drive}")

    def text(self) -> str:
        details = [human_size(self.size) if self.size is not None else "…", self.drive, os.path.dirname(self.source),
                   self.when[:16].replace("-", ".").replace("T", ". ")]
        return self.name + "\n" + "  ·  ".join(part for part in details if part)


class BinDialog(GlassDialog):
    """tools: a fájlkezelő eszközei (fajleszkozok.FileTools), ő tartja számon a meghajtók kukáit."""
    worked = pyqtSignal(str, list, list)                     # (művelet, sikeres elemek, hibák) a háttérszálból
    sized = pyqtSignal(int, dict, bool)                      # (hányadik mérés, út → bájt, kész-e) a háttérszálból

    def __init__(self, tools, files):
        super().__init__(tools.page, bare=True)
        self.tools, self.busy, self.empty = tools, False, []
        self.rows, self.items, self.sizes, self.round = [], {}, {}, 0
        self.note = ""                                       # az utolsó művelet eredménye, a következő kijelölésig
        order = str(tools.page.ctrl.settings.value(SORT_KEY, "date") or "date")
        self.order = order if order in SORTS else "date"
        self.setWindowTitle("Kuka • Előnézet")
        self.resize(800 if files else 560, 580 if files else 460)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(*MARGINS)
        self.lay.setSpacing(12)
        title = QLabel("Kuka")
        title.setObjectName("glassTitle")
        head = QHBoxLayout()
        head.addWidget(title, 1)
        self.total = QLabel()                                # hány elem, összesen mekkora
        head.addWidget(self.total)
        self.lay.addLayout(head)
        find = QHBoxLayout()
        find.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Keresés a Kukában…")
        self.search.setAccessibleName("Keresés a Kukában…")
        self.search.setClearButtonEnabled(True)
        self.search.setProperty("keepColor", True)           # az ablak sötét üvegéhez illő mező
        self.typing = QTimer(self, singleShot=True, interval=120)
        self.typing.timeout.connect(self.show_rows)
        self.search.textChanged.connect(lambda _text: self.typing.start())
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self.search.setFocus)
        find.addWidget(self.search, 1)
        self.sorter = QPushButton()
        self.sorter.setAutoDefault(False)
        self.sorter.setToolTip("Rendezés")
        self.sorter.clicked.connect(self.sort_menu)
        find.addWidget(self.sorter)
        self.lay.addLayout(find)
        self.listing = QListWidget()
        self.listing.setMouseTracking(True)
        self.listing.setIconSize(QSize(44, 44))
        self.listing.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.listing.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.listing.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.listing.itemSelectionChanged.connect(self.sync)
        self.listing.itemDoubleClicked.connect(lambda _item: self.look())
        QShortcut(QKeySequence("Space"), self.listing, activated=self.look, context=Qt.ShortcutContext.WidgetShortcut)
        self.lay.addWidget(self.listing, 1)
        self.state = QLabel()
        self.state.setTextFormat(Qt.TextFormat.PlainText)
        self.state.setWordWrap(True)
        self.lay.addWidget(self.state)
        row = QHBoxLayout()
        row.setSpacing(8)

        def button(text, fn):
            b = QPushButton(text)
            b.setAutoDefault(False)                          # az Enter ne indítson törlést
            b.clicked.connect(fn)
            row.addWidget(b)
            return b
        self.eye = button("Megnézés", self.look)
        self.back = button("Visszaállítás", self.restore)
        self.gone = button("Végleges törlés", self.erase)
        self.clear = button("Kuka ürítése", self.erase_all)
        row.addStretch(1)
        self.every = button("Összes kijelölése", self.select_every)
        self.shut = button("Bezárás", self.reject)
        self.shut.setDefault(True)
        self.lay.addLayout(row)
        self.own_look(self.sorter, self.eye, self.back, self.gone, self.clear, self.every, self.shut)
        self.shade(title, self.total, self.state)
        self.worked.connect(self.finished_work)
        self.sized.connect(self._sized)
        self.finished.connect(self._stop_sizing)
        self.fill(files)

    # --- lista
    def fill(self, files):
        self.rows = [Row(path, tr(self.tools.drive_of(path))) for path in files]
        for row in self.rows:
            row.size = self.sizes.get(row.path)
        self.show_rows()
        self._measure()

    def show_rows(self):
        """A keresésnek megfelelő elemek a választott sorrendben. A lista csak a látható elemeket tartalmazza, így
        a kijelölés és a törlés sosem érinthet olyat, amit a keresés elrejtett."""
        self.typing.stop()
        words = plain(self.search.text()).split()
        rows = [row for row in self.rows if all(word in row.key for word in words)]
        rows.sort(key=lambda row: (plain(row.name), row.path))
        if self.order == "date":
            rows.sort(key=lambda row: row.when, reverse=True)
        elif self.order == "size":
            rows.sort(key=lambda row: -1 if row.size is None else row.size, reverse=True)
        kept, at = set(self.files(True)), self.listing.verticalScrollBar().value()
        self.listing.blockSignals(True)
        self.listing.clear()
        self.items = {}
        high = max(56, 2 * self.listing.fontMetrics().height() + 18)
        for row in rows:
            if row.icon is None:
                row.icon = folder_icon() if os.path.isdir(row.path) else document_icon(row.path.rpartition(".")[2])
            item = self.items[row.path] = QListWidgetItem(row.icon, row.text(), self.listing)
            item.setSizeHint(QSize(0, high))                 # a hosszú út rövidül, nem lóg ki
            item.setToolTip(row.source or row.path)
            item.setData(Qt.ItemDataRole.UserRole, row.path)
            item.setSelected(row.path in kept)
        self.listing.verticalScrollBar().setValue(at)
        self.listing.blockSignals(False)
        self._show_empty(not self.rows)
        self.search.setVisible(bool(self.rows))
        self.sorter.setVisible(bool(self.rows))
        self.sorter.setText(SORTS[self.order])
        self._show_total()
        self.sync()

    def _show_total(self):
        known = [row.size for row in self.rows if row.size is not None]
        more = "…" if len(known) < len(self.rows) else ""
        self.total.setText(f"{len(self.rows)} elem  ·  {human_size(sum(known))}{more}" if self.rows else "")

    def sort_menu(self):
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.fill_sorts(menu)
        menu.popup(self.sorter.mapToGlobal(self.sorter.rect().bottomLeft()))

    def fill_sorts(self, menu):
        for key, label in SORTS.items():
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(key == self.order)
            action.triggered.connect(lambda _=False, key=key: self.set_order(key))

    def set_order(self, key):
        self.order = key
        self.tools.page.ctrl.settings.setValue(SORT_KEY, key)
        self.show_rows()
        self.listing.scrollToTop()

    # --- méretek: egy nagy mappa bejárása sokáig tarthat, ezért háttérszálban
    def _measure(self):
        self.round += 1
        mine, todo = self.round, [row.path for row in self.rows if row.size is None]
        if not todo:
            return

        def stop():
            return self.round != mine

        def run():
            found, last = {}, time.monotonic()
            try:
                for path in todo:
                    size = tree_size([path], stop)[0]
                    if stop():
                        return                               # a félbehagyott mérés nem a valódi méret
                    found[path] = size
                    if time.monotonic() - last > 0.3:
                        self.sized.emit(mine, found, False)
                        found, last = {}, time.monotonic()
                self.sized.emit(mine, found, True)
            except RuntimeError:                             # közben bezárták az ablakot
                pass
        threading.Thread(target=run, daemon=True).start()

    def _sized(self, number, found, ready):
        if number != self.round:
            return
        self.sizes.update(found)
        for row in self.rows:
            if row.path in found:
                row.size = found[row.path]
                if row.path in self.items:
                    self.items[row.path].setText(row.text())
        if ready and self.order == "size":
            self.show_rows()
        else:
            self._show_total()
            self.sync()

    def _stop_sizing(self, *_):
        self.round += 1

    def _show_empty(self, on):
        """Üres lista helyett nagy üvegkuka középen."""
        self.listing.setVisible(not on)
        if on and not self.empty:
            from .fajleszkozok import bin_icon
            picture, text = QLabel(), QLabel("Nincs megjeleníthető elem.")
            picture.setPixmap(bin_icon([]).pixmap(QSize(128, 128)))
            at = self.lay.indexOf(self.listing)
            for n, label in enumerate((picture, text), at + 1):
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self.lay.insertWidget(n, label, 1)
            picture.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
            text.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            self.shade(text)
            self.empty = [picture, text]
        for label in self.empty:
            label.setVisible(on)

    def files(self, chosen=False) -> list:
        """chosen: a kijelöltek; különben a kuka minden eleme, a keresés által elrejtettek is."""
        if not chosen:
            return [row.path for row in self.rows]
        return [item.data(Qt.ItemDataRole.UserRole) for item in self.listing.selectedItems()]

    def sync(self):
        """A gombok és az állapotsor a kijelöléshez igazodnak."""
        count, picked = len(self.rows), self.files(True)
        shown, chosen = self.listing.count(), len(picked)
        self.eye.setEnabled(chosen == 1 and not self.busy)
        self.eye.setVisible(bool(count))
        for b in (self.back, self.gone):
            b.setEnabled(bool(chosen) and not self.busy)
            b.setVisible(bool(count))
        self.every.setText("Kijelölés megszüntetése" if shown and chosen == shown else "Összes kijelölése")
        self.every.setEnabled(bool(shown) and not self.busy)
        self.every.setVisible(bool(count))
        self.clear.setEnabled(bool(count) and not self.busy)
        self.clear.setVisible(bool(count))
        if not self.busy:
            sizes = [self.sizes.get(path) for path in picked]
            if chosen:
                self.note = ""
                text = (tr(f"{shown} elem, kijelölve: {chosen}  ·  {human_size(sum(size or 0 for size in sizes))}")
                        + ("…" if None in sizes else ""))
            elif self.note:
                text = self.note
            elif count and not shown:
                text = "Nincs találat."
            elif shown < count:
                text = f"{shown} találat"
            else:
                text = ("Dupla kattintás vagy szóköz: megnézés, lejátszás. Több elem a Ctrl billentyűvel jelölhető ki."
                        if count else "")
            self.state.setText(text)
        self.state.setVisible(bool(self.state.text()))

    def select_every(self):
        if len(self.listing.selectedItems()) == self.listing.count():
            self.listing.clearSelection()
        else:
            self.listing.selectAll()
        self.listing.setFocus()

    def keyPressEvent(self, event):
        key, typing = event.key(), self.search.hasFocus()
        if typing and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):      # ne a Bezárás gombot nyomja meg
            self.show_rows()
            self.listing.setFocus()
        elif typing and key == Qt.Key.Key_Escape and self.search.text():
            self.search.clear()
        elif key == Qt.Key.Key_Delete and not typing and self.gone.isEnabled() and self.gone.isVisible():
            self.erase()
        else:
            super().keyPressEvent(event)

    # --- műveletek
    def look(self):
        """Kép, film, zene, PDF, szöveg vagy mappa megnézése; a fájl közben a kukában marad."""
        items = self.listing.selectedItems()
        if len(items) != 1 or self.busy:
            return
        from .fajleszkozok import quicklook
        path = items[0].data(Qt.ItemDataRole.UserRole)
        # a szülő az oldal: ennek az ablaknak a stíluslapja átszínezné a gyorsnézetet
        quicklook(self.tools.page, path, items[0].text().split("\n")[0])
        self.activateWindow()
        self.listing.setFocus()

    def restore(self):
        self.work("restore", self.files(True))

    def erase(self):
        files = self.files(True)
        what = os.path.basename(files[0]) if len(files) == 1 else f"{len(files)} elem"
        if files and confirm(self, f"Véglegesen törlöd: {what}?\n\nEz NEM vonható vissza.", center=self.tools.page):
            self.work("erase", files)

    def erase_all(self):
        files, places = self.files(), {}
        for path in files:
            drive = tr(self.tools.drive_of(path)) or "?"
            places[drive] = places.get(drive, 0) + 1
        lines = "\n".join(f"• {drive}: {count} elem" for drive, count in places.items())
        hidden = len(files) - self.listing.count()
        if hidden:                                           # a szűrt lista mellett félreérthető lenne
            lines += tr(f"\n\nA keresés miatt most nem látszó {hidden} elem is törlődik.")
        if files and confirm(self, f"Kiüríted a Kukát? Mind a(z) {len(files)} elem véglegesen törlődik:\n{lines}"
                                   "\n\nEz NEM vonható vissza.", center=self.tools.page):
            self.work("erase", files)

    def work(self, kind, files):
        if self.busy or not files:
            return
        self.busy = True
        self.state.setText("Visszaállítás folyamatban…" if kind == "restore" else "Törlés folyamatban…")
        self.sync()
        act = kuka.restore if kind == "restore" else kuka.erase

        def run():
            done, errors = [], []
            for path in files:
                try:
                    done.append(act(path) or path)
                except Exception as e:                       # noqa: BLE001 – a többi elemmel folytatja
                    errors.append(f"{os.path.basename(path)}: {getattr(e, 'strerror', None) or e}")
            try:
                self.worked.emit(kind, done, errors)
            except RuntimeError:                             # közben bezárták az ablakot
                pass
        threading.Thread(target=run, daemon=True).start()

    def finished_work(self, kind, done, errors):
        self.busy = False
        text = f"{'Visszaállítva' if kind == 'restore' else 'Véglegesen törölve'}: {len(done)} elem"
        if kind == "restore" and len(done) == 1:
            text = f"Visszaállítva ide: {done[0]}"
        if errors:
            text = (text + ". " if done else "") + tr(f"⚠ Nem sikerült: {len(errors)} elem – ") + "; ".join(errors[:3])
        self.note = text
        self.tools.bin_changed()
        self.fill(self.tools.contents())
        self.tools.page._set_status(text)
