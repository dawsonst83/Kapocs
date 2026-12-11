"""Mentett kezdőlapi gyorsműveletek."""
import os
import shutil

from PyQt6.QtCore import QProcess, Qt, QUrl
from PyQt6.QtWidgets import QComboBox, QFileDialog, QHBoxLayout, QInputDialog, QMenu, QPushButton, QToolButton, QWidgetAction

from .common import QSize, open_file_checked
from .elemek import SideButton, mac_tile_icon
from .kezdolap_elemek import HCard
from .tulajdonsagok import _desktop_dirs


class FavoriteActions:
    def __init__(self, card, settings, key, launch, *, layout=None):
        self.settings, self.key = settings, key
        if layout is None:
            layout = card.lay
        self.entries = settings.value(key, [], type=list)
        self.items = QComboBox(card)
        self.items.setAccessibleName("Mentett műveletek")
        self.items.setPlaceholderText("Nincs mentett művelet")
        layout.addWidget(self.items)
        self.buttons = QHBoxLayout()
        layout.addLayout(self.buttons)
        self.open = QPushButton("Indítás")
        self.remove = QPushButton("Eltávolítás")
        self.open.clicked.connect(lambda: launch(self.entries[self.items.currentIndex()]))
        self.remove.clicked.connect(self._remove)
        self.buttons.addWidget(self.open)
        self.buttons.addWidget(self.remove)
        self.items.currentIndexChanged.connect(self._sync)
        self._refresh()

    def _sync(self):
        selected = self.items.currentIndex() >= 0
        self.open.setEnabled(selected)
        self.remove.setEnabled(selected)

    def _refresh(self):
        self.items.clear()
        for item in self.entries:
            self.items.addItem(item["label"])
            self.items.setItemData(self.items.count() - 1, item["target"], role=Qt.ItemDataRole.ToolTipRole)
        if self.entries:
            self.items.setCurrentIndex(len(self.entries) - 1)
        self._sync()

    def _remove(self):
        self.entries.pop(self.items.currentIndex())
        self.settings.setValue(self.key, self.entries)
        self._refresh()

    def add(self, item):
        for index, saved in enumerate(self.entries):
            if saved == item:
                self.items.setCurrentIndex(index)
                return
        self.entries.append(item)
        self.settings.setValue(self.key, self.entries)
        self._refresh()


class QuickActionsCard(HCard):
    def __init__(self, settings, rgb, parent=None):
        super().__init__("Gyorsműveletek", "zap", parent)
        self.rgb = rgb
        self.favorites = FavoriteActions(self, settings, "home/quick_actions", self._launch)
        add = QPushButton("Hozzáadás…")
        menu = QMenu(add)
        menu.addAction("Mappa…", self._add_folder)
        menu.addAction("Alkalmazás…", self._add_application)
        menu.addAction("OpenRGB-profil…", self._add_rgb)
        add.setMenu(menu)
        self.favorites.buttons.insertWidget(0, add)

    def _add_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Mappa hozzáadása", os.path.expanduser("~"))
        if path:
            self.favorites.add(dict(kind="folder", label=os.path.basename(path) or path, target=path))

    def _add_application(self):
        directories = _desktop_dirs()
        dialog = QFileDialog(self, "Alkalmazás hozzáadása",
                             directories[0] if directories else os.path.expanduser("~"),
                             "Linux alkalmazásindítók (*.desktop)")
        dialog.setFileMode(QFileDialog.FileMode.ExistingFile)
        dialog.setOptions(QFileDialog.Option.DontUseNativeDialog)
        dialog.setSidebarUrls(dialog.sidebarUrls() + [QUrl.fromLocalFile(d) for d in directories])
        if dialog.exec():
            path = dialog.selectedFiles()[0]
            if path.endswith(".desktop"):
                self.favorites.add(dict(kind="app", label=os.path.basename(path).removesuffix(".desktop"),
                                        target=path))

    def _add_rgb(self):
        profiles = self.rgb.profile_choices()
        if not profiles:
            self.side.setText("Keresd meg a profilokat az OpenRGB-kártyán.")
            return
        label, ok = QInputDialog.getItem(self, "OpenRGB-profil hozzáadása", "Profil:",
                                         list(profiles), 0, False)
        if ok:
            self.favorites.add(dict(kind="rgb", label=label, target=profiles[label]))

    def _launch(self, item):
        kind, target = item["kind"], item["target"]
        self.side.clear()
        if kind == "folder" and os.path.isdir(target):
            open_file_checked(target, self, lambda _: self.side.setText("A mappa megnyitása sikertelen."))
        elif kind == "app" and os.path.isfile(target):
            gio = shutil.which("gio")
            if not gio or not QProcess.startDetached(gio, ["launch", target])[0]:
                self.side.setText("Az alkalmazás indítása sikertelen.")
        elif kind == "rgb":
            self.side.setText(self.rgb.activate_profile(target) or "Állapot az OpenRGB-kártyán.")
        else:
            self.side.setText("A mentett cél nem található.")


class QuickActionsButton(SideButton):
    def __init__(self, settings, rgb, parent=None):
        super().__init__(mac_tile_icon("zap", "#C4523B", letter="ϟ"), "Gyorsműveletek", parent=parent)
        self.setAccessibleName("Gyorsműveletek")
        self.setCheckable(False)
        self.setIconSize(QSize(26, 26))
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self)
        action = QWidgetAction(menu)
        action.setDefaultWidget(QuickActionsCard(settings, rgb))
        menu.addAction(action)
        self.setMenu(menu)
