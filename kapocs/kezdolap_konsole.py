"""Kezdőlapi gyorsindító a KDE Konsole terminálhoz."""
import os
from pathlib import Path
import shutil

from PyQt6.QtCore import QProcess, QStandardPaths, Qt
from PyQt6.QtWidgets import (QFileDialog, QInputDialog, QLabel, QPushButton, QToolButton,
                             QVBoxLayout, QWidget)

from .elemek import mac_tile_icon
from .kezdolap_elemek import HCard
from .kezdolap_gyors import FavoriteActions
from .nyelv import tr


class KonsoleCard(HCard):
    def __init__(self, settings, parent=None):
        super().__init__("Konsole", parent=parent)
        self.lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.lay.setSpacing(10)
        head = self.lay.itemAt(0).layout()
        icon = QLabel()
        icon.setPixmap(mac_tile_icon("terminal", "#7F263C", letter="›_").pixmap(32, 32))
        head.insertWidget(0, icon)
        arrow = QToolButton()
        arrow.setAutoRaise(True)
        arrow.setArrowType(Qt.ArrowType.RightArrow)
        arrow.setCheckable(True)
        arrow.setAccessibleName("Konsole beállításai és kedvencei")
        arrow.setToolTip("Mappaválasztás és kedvencek")
        head.addWidget(arrow)

        self.terminal = None
        self.open_shell = QPushButton("›_  Terminál indítása")
        self.open_shell.setObjectName("konsolePreview")
        self.open_shell.setMinimumHeight(76)
        self.open_shell.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_shell.setToolTip("Interaktív terminál a Kezdőlapon")
        self.open_shell.setStyleSheet(
            "QPushButton#konsolePreview { background: qlineargradient(x1:0, y1:0, x2:1, y2:1,"
            "stop:0 #351329, stop:1 #612940); border: 1px solid #783951; border-radius: 12px;"
            "color: #FFF3F4; text-align: left; padding-left: 12px; font-family: monospace; }"
            "QPushButton#konsolePreview:hover, QPushButton#konsolePreview:focus { border-color: #F7AD91; }")
        self.open_shell.clicked.connect(lambda: self._start_embedded(os.path.expanduser("~")))
        self.lay.addWidget(self.open_shell)
        self.stop_shell = QToolButton()
        self.stop_shell.setText("■")
        self.stop_shell.setAccessibleName("Terminál bezárása")
        self.stop_shell.setToolTip("Terminál bezárása")
        self.stop_shell.clicked.connect(lambda: self.terminal.stop_session())
        self.stop_shell.hide()
        head.insertWidget(head.count() - 1, self.stop_shell)

        options = QWidget()
        options_layout = QVBoxLayout(options)
        options_layout.setContentsMargins(0, 0, 0, 0)
        folder = QPushButton("Terminál másik mappában…")
        external = QPushButton("Külön Konsole-ablak")
        external.clicked.connect(lambda: self._launch(os.path.expanduser("~")))
        external.setEnabled(bool(shutil.which("konsole")))
        folder.clicked.connect(self._choose_folder)
        options_layout.addWidget(folder)
        options_layout.addWidget(external)
        self.favorites = FavoriteActions(options, settings, "home/konsole_favorites", self._launch_favorite,
                                         layout=options_layout)
        add = QPushButton("Kedvenc hozzáadása…")
        add.clicked.connect(self._add_favorite)
        self.favorites.buttons.insertWidget(0, add)
        self.lay.addWidget(options)
        options.hide()
        arrow.toggled.connect(options.setVisible)
        arrow.toggled.connect(lambda opened: arrow.setArrowType(
            Qt.ArrowType.DownArrow if opened else Qt.ArrowType.RightArrow))
    def _start_embedded(self, path):
        if not os.path.isdir(path):
            self.side.setText("A mentett mappa nem található")
            return
        if self.terminal is None:
            from .terminal_view import EmbeddedTerminal

            self.terminal = EmbeddedTerminal(self)
            self.lay.insertWidget(1, self.terminal, 1)
            self.terminal.status_changed.connect(self.side.setText)
            self.terminal.activity_changed.connect(self._terminal_active)
        self.terminal.show()
        self.terminal.start_session(path)

    def _terminal_active(self, active):
        self.open_shell.setVisible(not active)
        self.stop_shell.setVisible(active)
        if not active:
            self.open_shell.setText("›_  Új terminál indítása")

    def _choose_folder(self):
        path = QFileDialog.getExistingDirectory(self, tr("A terminál munkamappája"), os.path.expanduser("~"))
        if path:
            if self.terminal is not None and self.terminal.bridge.running:
                self._launch(path)
            else:
                self._start_embedded(path)

    def _add_favorite(self):
        path = QFileDialog.getExistingDirectory(self, tr("A kedvenc munkamappája"), os.path.expanduser("~"))
        if not path:
            return
        locations = QStandardPaths.standardLocations(QStandardPaths.StandardLocation.GenericDataLocation)
        profiles = sorted({entry.stem for directory in locations
                           for entry in (Path(directory) / "konsole").glob("*.profile")})
        default = tr("Alapértelmezett Konsole-profil")
        profile, ok = QInputDialog.getItem(self, "Konsole-kedvenc", "Profil:", [default, *profiles], 0, False)
        if ok:
            label = os.path.basename(path) or path
            self.favorites.add(dict(label=f"{label} · {profile}", target=path,
                                    profile="" if profile == default else profile + ".profile"))

    def _launch_favorite(self, item):
        if item["profile"] or (self.terminal is not None and self.terminal.bridge.running):
            self._launch(item["target"], item["profile"])
        else:
            self._start_embedded(item["target"])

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
