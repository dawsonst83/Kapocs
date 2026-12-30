"""Mentett kezdőlapi gyorsműveletek."""
import os
import shutil

from PyQt6.QtCore import QProcess, Qt
from PyQt6.QtWidgets import QComboBox, QFileDialog, QHBoxLayout, QInputDialog, QMenu, QPushButton

from PyQt6.QtGui import QIcon

from . import webikonok
from .common import open_file_checked, liquid_icon, icon_style
from .elemek import mac_tile_icon
from .kezdolap_elemek import HCard
from .meghajtok import set_places
from .nyelv import tr
from .tulajdonsagok import _desktop_dirs, _read_desktop


QUICK_ACTIONS_KEY = "home/quick_actions"


class FavoriteActions:
    def __init__(self, card, settings, key, launch, *, layout=None, on_changed=None):
        self.settings, self.key = settings, key
        self.on_changed = on_changed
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
        self._save()

    def _save(self):
        self.settings.setValue(self.key, self.entries)
        self._refresh()
        if self.on_changed is not None:
            self.on_changed()

    def add(self, item):
        for index, saved in enumerate(self.entries):
            if saved == item:
                self.items.setCurrentIndex(index)
                return
        self.entries.append(item)
        self._save()


class QuickActionsCard(HCard):
    def __init__(self, settings, rgb, parent=None, *, on_changed=None, window=None, on_split=None):
        super().__init__("Gyorsműveletek", "zap", parent)
        self.rgb = rgb
        self.on_split = on_split                  # a Beállítások másik választója is kövesse
        self.owner = window                       # a főablak: a program a jobb oldali helyére kerül
        self.favorites = FavoriteActions(self, settings, QUICK_ACTIONS_KEY, self._launch, on_changed=on_changed)
        add = QPushButton("Hozzáadás…")
        menu = QMenu(add)
        menu.addAction("Mappa…", self._add_folder)
        menu.addAction("Alkalmazás…", self._add_application)
        menu.addAction("OpenRGB-profil…", self._add_rgb)
        if window is not None:
            web_menu = menu.addMenu("Webkártya")
            web_menu.aboutToShow.connect(lambda: self._fill_web(web_menu))
        add.setMenu(menu)
        self.favorites.buttons.insertWidget(0, add)
        if window is not None and hasattr(window, "desktop_content_row"):
            self.split = QPushButton()
            self.split.setToolTip("Ekkora részt kap a képernyő jobb oldalán a megnyitott program")
            split_menu = QMenu(self.split)
            split_menu.aboutToShow.connect(lambda: self._fill_split(split_menu))
            split_menu.triggered.connect(lambda _a: self._sync_split(True))
            self.split.setMenu(split_menu)
            self.lay.addWidget(self.split)
            self._sync_split()

    def _fill_split(self, menu):
        from .desktop.programablak import fill_width_menu
        fill_width_menu(menu, self.owner)

    def _sync_split(self, changed=False):
        from .desktop.programablak import quick_width, split_label
        pct = quick_width(self.owner)
        if changed and self.on_split is not None:
            self.on_split(pct)
        self.split.setText(f"Képernyő leosztása: {split_label(pct)}" if pct
                           else "Képernyő leosztása: automatikus")

    def _fill_web(self, menu):
        menu.clear()
        for cid, card in self.owner.home_page.web_cards.items():
            title = card.data["title"]
            menu.addAction(title.replace("&", "&&"),
                           lambda c=cid, t=title: self.favorites.add(web_action(c, t)))
        if menu.isEmpty():
            menu.addAction("Nincs webkártya").setEnabled(False)

    def _add_folder(self):
        path = QFileDialog.getExistingDirectory(self, tr("Mappa hozzáadása"), os.path.expanduser("~"))
        if path:
            self.favorites.add(dict(kind="folder", label=os.path.basename(path) or path, target=path))

    def _add_application(self):
        directories = _desktop_dirs()
        dialog = QFileDialog(self, tr("Alkalmazás hozzáadása"),
                             directories[0] if directories else os.path.expanduser("~"),
                             tr("Linux alkalmazásindítók (*.desktop)"))
        dialog.setFileMode(QFileDialog.FileMode.ExistingFile)
        dialog.setOptions(QFileDialog.Option.DontUseNativeDialog)
        set_places(dialog, directories)
        if dialog.exec():
            path = dialog.selectedFiles()[0]
            if path.endswith(".desktop"):
                name, _icon = _read_desktop(os.path.basename(path), [os.path.dirname(path)])
                self.favorites.add(dict(kind="app", label=name, target=path))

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
        self.side.clear()
        if item["kind"] == "web" and self.owner is not None:
            if not self.owner.open_webcard(item["target"]):
                self.side.setText("A mentett cél nem található.")
            return
        place = self.owner is not None and hasattr(self.owner, "desktop_content_row")
        launch_quick_action(item, self.rgb, self.owner if place else self, self.side.setText, place_window=place)


def web_action(cid, title):
    """Egy webkártya a bal sávban: a kártya azonosítójára mutat, így a címe és a neve később is módosítható."""
    return dict(kind="web", label=title, target=cid)


def quick_action_icon(item, url=""):
    if item["kind"] == "web":
        return liquid_icon(webikonok.icon_for(url, item["label"]))
    if item["kind"] == "app":
        target = item["target"]
        _, icon_name = _read_desktop(os.path.basename(target), [os.path.dirname(target)])
        icon = QIcon(icon_name) if os.path.isabs(icon_name) else QIcon.fromTheme(icon_name)
        if not icon.isNull():
            return liquid_icon(icon)
        return mac_tile_icon("layout-grid", "#3B82F6")
    if item["kind"] == "updates":
        return mac_tile_icon("download", "#C0571F")
    if item["kind"] == "folder":
        if icon_style() == "liquid":
            return mac_tile_icon("folder")
        return QIcon.fromTheme("folder", mac_tile_icon("folder", "#DB9C36"))
    return mac_tile_icon("zap", "#C4523B", letter="ϟ")


def launch_quick_action(item, rgb, parent, report, *, place_window=False):
    kind, target = item["kind"], item["target"]
    if kind == "folder" and os.path.isdir(target):
        open_file_checked(target, parent, lambda _: report("A mappa megnyitása sikertelen."))
    elif kind == "app" and os.path.isfile(target):
        gio = shutil.which("gio")
        if gio and place_window:
            from .desktop.programablak import arm_quick_launch

            if arm_quick_launch(parent, item):
                return
        if not gio or not QProcess.startDetached(gio, ["launch", target])[0]:
            report("Az alkalmazás indítása sikertelen.")
    elif kind == "rgb":
        report(rgb.activate_profile(target) or "Állapot az OpenRGB-kártyán.")
    else:
        report("A mentett cél nem található.")
