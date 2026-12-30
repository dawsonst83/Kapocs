"""Közös könyvjelzők. A régi URL → cím táblázat mellett tároljuk a mappákat."""
import sqlite3

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (QApplication, QFileDialog, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                             QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QToolButton,
                             QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from .nyelv import tr

BOOKMARKS_KEY = "home/web_bookmarks"
FOLDERS = "home/web_bookmark_folders"
ROLE = Qt.ItemDataRole.UserRole


def folder_name(text):
    return "/".join(part.strip() for part in text.split("/") if part.strip())


class Bookmarks:
    def __init__(self, card, row):
        self.card = card
        self.settings = card.settings
        self.star = QToolButton()
        self.star.setAutoRaise(True)
        self.star.clicked.connect(self.edit_current)
        self.star.setFixedSize(28, 28)                   # mint a címsor többi gombja
        row.addWidget(self.star)
        for key, action in (("Ctrl+D", self.edit_current), ("Ctrl+Shift+O", self.manage)):
            shortcut = QShortcut(QKeySequence(key), card)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(action)

    def folders(self):
        return self.settings.value(FOLDERS, {}, type=dict)

    def current(self):
        view = self.card.view
        return view.url().toString() if view else ""

    def update(self):
        from .kezdolap_web import normalize_url
        url = self.current()
        saved = url in self.card._bookmarks()
        self.star.setEnabled(bool(normalize_url(url)))
        self.star.setText("★" if saved else "☆")
        self.star.setStyleSheet("font-size: 19px;" + ("color: #2183df;" if saved else ""))
        self.star.setToolTip(("Könyvjelző szerkesztése" if saved else "Oldal mentése") + " (Ctrl+D)")
        self.star.setAccessibleName(self.star.toolTip())

    def save(self, old, url, title, folder):
        self.settings.sync()
        data, folders = self.card._bookmarks(), self.folders()
        if old:
            data.pop(old, None)
            folders.pop(old, None)
        if url:
            data[url] = title or url
            if folder:
                folders[url] = folder
            else:
                folders.pop(url, None)
        self.store(data, folders)

    def store(self, data, folders):
        self.settings.setValue(BOOKMARKS_KEY, data)
        self.settings.setValue(FOLDERS, folders)
        self.settings.sync()
        for other in self.card.window().findChildren(type(self.card)):
            other.bookmarks.update()
        self.update()

    def import_firefox(self):
        from .firefox_import import read_html
        path, _ = QFileDialog.getOpenFileName(self.card, tr("Firefox-könyvjelzők importálása"),
                                              "", "Firefox HTML (*.html *.htm *.HTML)")
        if not path:
            return
        self.settings.sync()
        try:
            result = read_html(path, self.card._bookmarks())
        except (OSError, ValueError, AssertionError):
            QMessageBox.warning(self.card, "Importálás", "Nem olvasható a fájl. Válassz legfeljebb 32 MB-os Firefox HTML-exportot.")
            return
        self._merge_import(result)

    def import_firefox_profile(self):
        """A gépen lévő Firefox könyvjelzői. A Firefox adatait csak olvassa, egy ideiglenes másolatból."""
        from .firefox_import import newest_profile, read_profile
        path = newest_profile()
        if not path:
            QMessageBox.information(self.card, "Firefox", "Nem találtam Firefox-profilt ezen a gépen.")
            return
        self.settings.sync()
        try:
            result = read_profile(path, self.card._bookmarks())
        except (OSError, ValueError, sqlite3.Error):
            QMessageBox.warning(self.card, "Firefox", "Nem sikerült beolvasni a Firefox könyvjelzőit.")
            return
        self._merge_import(result)

    def _merge_import(self, result):
        from .firefox_import import identity
        summary = (f"Új könyvjelzők száma: {len(result.items)}\n"
                   f"Már szerepel: {result.duplicates}\nNem támogatott: {result.skipped}")
        if not result.items:
            QMessageBox.information(self.card, "Nincs új könyvjelző", summary)
            return
        if QMessageBox.question(self.card, "Importálás Firefoxból",
                                summary + "\n\nHozzáadod az új címeket a mappáikkal együtt?") != QMessageBox.StandardButton.Yes:
            return
        self.settings.sync()
        data, folders = self.card._bookmarks(), self.folders()
        seen = {identity(url) for url in data}
        added = 0
        for url, (title, folder) in result.items.items():
            if url not in seen:
                data[url] = title
                if folder:
                    folders[url] = folder
                added += 1
        self.store(data, folders)
        if self.settings.status() != self.settings.Status.NoError:
            QMessageBox.warning(self.card, "Importálás", "A könyvjelzők mentése nem sikerült.")
            return
        QMessageBox.information(self.card, "Importálás kész", f"{added} új könyvjelzőt mentettem.")

    def edit_current(self):
        url = self.current()
        if self.star.isEnabled():
            self.edit(url, self.card.view.title(), self.card)

    def edit(self, url, default, parent):
        from .kezdolap_web import normalize_url, title_from_url
        data, folders = self.card._bookmarks(), self.folders()
        dialog = QDialog(parent)
        dialog.setWindowTitle("Könyvjelző szerkesztése" if url in data else "Könyvjelző hozzáadása")
        dialog.setMinimumWidth(420)
        form = QFormLayout(dialog)
        title = QLineEdit(data.get(url) or default or title_from_url(url))
        address = QLineEdit(url)
        folder = QComboBox()
        folder.setEditable(True)
        folder.addItems([""] + sorted(set(folders.values())))
        folder.setCurrentText(folders.get(url, ""))
        folder.lineEdit().setPlaceholderText("Főmappa vagy új mappa, pl. Munka/Hírek")
        form.addRow("Név", title)
        form.addRow("Cím", address)
        form.addRow("Mappa", folder)
        buttons = QDialogButtonBox()
        if url in data:
            remove = buttons.addButton("Eltávolítás", QDialogButtonBox.ButtonRole.DestructiveRole)
            remove.clicked.connect(lambda: (self.save(url, "", "", ""), dialog.accept()))
        buttons.addButton("Mégse", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.addButton("Mentés", QDialogButtonBox.ButtonRole.AcceptRole).setDefault(True)
        buttons.rejected.connect(dialog.reject)

        def commit():
            target = normalize_url(address.text())
            if not target or QUrl(target).userInfo():
                QMessageBox.warning(dialog, "Könyvjelző", "Adj meg érvényes HTTP vagy HTTPS webcímet.")
                return
            if target != url and target in self.card._bookmarks():
                QMessageBox.warning(dialog, "Könyvjelző", "Ez a cím már szerepel a könyvjelzők között.")
                return
            path = folder_name(folder.currentText())
            if path.count("/") > 12:
                QMessageBox.warning(dialog, "Könyvjelző", "Túl sok egymásba ágyazott mappa.")
                return
            self.save(url, target, title.text().strip() or title_from_url(target), path)
            dialog.accept()

        buttons.accepted.connect(commit)
        form.addRow(buttons)
        title.selectAll()
        dialog.exec()
        dialog.deleteLater()

    def open(self, url, new=False):
        if getattr(self.card, "firefox_mode", False):
            return self.card.open_url(url)
        if new or QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier:
            view = self.card._new_tab()
        else:
            view = self.card.view
        view.setUrl(QUrl(url))

    def menu(self, menu):
        self.settings.sync()
        self.update()
        data, folders = self.card._bookmarks(), self.folders()
        label = "Könyvjelző szerkesztése…" if self.current() in data else "Aktuális oldal mentése…"
        menu.addAction(label + "\tCtrl+D", self.edit_current).setEnabled(self.star.isEnabled())
        menu.addAction("Könyvjelzők kezelése…\tCtrl+Shift+O", self.manage)
        menu.addAction("Importálás Firefoxból…", self.import_firefox)
        if data:
            menu.addSeparator()
        menus = {"": menu}
        for url, title in data.items():
            path = ""
            for part in filter(None, folders.get(url, "").split("/")):
                key = path + "/" + part
                if key not in menus:
                    menus[key] = menus[path].addMenu(part.replace("&", "&&"))
                path = key
            action = menus[path].addAction(title.replace("&", "&&"), lambda _=False, u=url: self.open(u))
            action.setToolTip(url + "\nCtrl+kattintás az új laphoz")

    def manage(self):
        dialog = QDialog(self.card)
        dialog.setWindowTitle("Könyvjelzők kezelése")
        dialog.resize(780, 470)
        layout = QVBoxLayout(dialog)
        search = QLineEdit()
        search.setPlaceholderText("Keresés név, cím vagy mappa alapján")
        search.setClearButtonEnabled(True)
        layout.addWidget(search)
        tree = QTreeWidget()
        tree.setHeaderLabels(["Név", "Mappa", "Webcím"])
        tree.setRootIsDecorated(False)
        tree.setColumnWidth(0, 250)
        tree.setColumnWidth(1, 150)
        tree.setSortingEnabled(True)
        tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        layout.addWidget(tree)
        count = QLabel()
        layout.addWidget(count)
        row = QHBoxLayout()
        layout.addLayout(row)

        def fill():
            tree.clear()
            needle = search.text().casefold()
            folders = self.folders()
            for url, title in self.card._bookmarks().items():
                cols = [title, folders.get(url, ""), url]
                if needle in " ".join(cols).casefold():
                    item = QTreeWidgetItem(tree, cols)
                    item.setData(0, ROLE, url)
            count.setText(f"{tree.topLevelItemCount()} könyvjelző")
            if tree.topLevelItemCount():
                tree.setCurrentItem(tree.topLevelItem(0))

        def choose(action):
            item = tree.currentItem()
            if not item:
                return
            url = item.data(0, ROLE)
            if action == "edit":
                self.edit(url, item.text(0), dialog)
                fill()
            elif action == "delete":
                if QMessageBox.question(dialog, "Könyvjelző", "Eltávolítod a kijelölt könyvjelzőt?") == QMessageBox.StandardButton.Yes:
                    self.save(url, "", "", "")
                    fill()
            else:
                self.open(url, action == "new")
                dialog.accept()

        for label, action in (("Megnyitás", "open"), ("Új lapon", "new"), ("Szerkesztés…", "edit"), ("Törlés", "delete")):
            button = QPushButton(label)
            button.clicked.connect(lambda _, a=action: choose(a))
            row.addWidget(button)
        row.addStretch()
        close = QPushButton("Bezárás")
        close.clicked.connect(dialog.reject)
        row.addWidget(close)
        tree.itemActivated.connect(lambda *_: choose("open"))
        search.textChanged.connect(fill)
        self.settings.sync()
        fill()
        dialog.exec()
        dialog.deleteLater()
