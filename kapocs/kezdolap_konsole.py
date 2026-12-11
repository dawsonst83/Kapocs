"""Kezdőlapi gyorsindító a KDE Konsole terminálhoz."""
import os
from pathlib import Path
import shutil

from PyQt6.QtCore import QProcess, QStandardPaths
from PyQt6.QtWidgets import QFileDialog, QInputDialog, QPushButton

from .kezdolap_elemek import HCard
from .kezdolap_gyors import FavoriteActions


class KonsoleCard(HCard):
    def __init__(self, settings, parent=None):
        super().__init__("Konsole", "terminal", parent)
        home = QPushButton("Terminál a saját mappában")
        home.clicked.connect(lambda: self._launch(os.path.expanduser("~")))
        folder = QPushButton("Megnyitás másik mappában…")
        folder.clicked.connect(self._choose_folder)
        for button in (home, folder):
            self.lay.addWidget(button)
        self.favorites = FavoriteActions(self, settings, "home/konsole_favorites", self._launch_favorite)
        add = QPushButton("Kedvenc hozzáadása…")
        add.clicked.connect(self._add_favorite)
        self.favorites.buttons.insertWidget(0, add)
        if not shutil.which("konsole"):
            self.side.setText("Konsole nem található")
            home.setEnabled(False)
            folder.setEnabled(False)

    def _choose_folder(self):
        path = QFileDialog.getExistingDirectory(self, "A terminál munkamappája", os.path.expanduser("~"))
        if path:
            self._launch(path)

    def _add_favorite(self):
        path = QFileDialog.getExistingDirectory(self, "A kedvenc munkamappája", os.path.expanduser("~"))
        if not path:
            return
        locations = QStandardPaths.standardLocations(QStandardPaths.StandardLocation.GenericDataLocation)
        profiles = sorted({entry.stem for directory in locations
                           for entry in (Path(directory) / "konsole").glob("*.profile")})
        default = "Alapértelmezett Konsole-profil"
        profile, ok = QInputDialog.getItem(self, "Konsole-kedvenc", "Profil:", [default, *profiles], 0, False)
        if ok:
            label = os.path.basename(path) or path
            self.favorites.add(dict(label=f"{label} · {profile}", target=path,
                                    profile="" if profile == default else profile + ".profile"))

    def _launch_favorite(self, item):
        self._launch(item["target"], item["profile"])

    def _launch(self, path, profile=""):
        program = shutil.which("konsole")
        if not program:
            self.side.setText("Konsole nem található")
            return
        if not os.path.isdir(path):
            self.side.setText("A mentett mappa nem található")
            return
        args = ["--workdir", path]
        if profile:
            args += ["--profile", profile]
        started, _ = QProcess.startDetached(program, args)
        self.side.setText("" if started else "Indítási hiba")
