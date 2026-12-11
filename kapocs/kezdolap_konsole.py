"""Kezdőlapi gyorsindító a KDE Konsole terminálhoz."""
from html import escape
import os
from pathlib import Path
import shutil
import socket

from PyQt6.QtCore import QProcess, QStandardPaths, Qt
from PyQt6.QtGui import QFontDatabase
from PyQt6.QtWidgets import (QFileDialog, QInputDialog, QLabel, QPushButton, QSizePolicy, QToolButton,
                             QVBoxLayout, QWidget)

from .elemek import mac_tile_icon
from .kezdolap_elemek import HCard
from .kezdolap_gyors import FavoriteActions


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

        self.preview = QPushButton()
        self.preview.setObjectName("konsolePreview")
        self.preview.setMinimumHeight(86)
        self.preview.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preview.setAccessibleName("Konsole megnyitása a saját mappában")
        self.preview.setToolTip("Konsole megnyitása a saját mappában")
        self.preview.setStyleSheet(
            "QPushButton#konsolePreview { background: qlineargradient(x1:0, y1:0, x2:1, y2:1,"
            "stop:0 #351329, stop:1 #612940); border: 1px solid #783951; border-radius: 12px; }"
            "QPushButton#konsolePreview:hover, QPushButton#konsolePreview:focus { border-color: #F7AD91; }")
        prompt = QLabel(self.preview)
        prompt.setTextFormat(Qt.TextFormat.RichText)
        prompt.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        prompt.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        prompt.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        user = escape(os.environ.get("USER") or os.path.basename(os.path.expanduser("~")))
        host = escape(socket.gethostname().split(".")[0])
        prompt.setText(f'<b style="color:#B4ED70">{user}</b><b style="color:#62E5ED">@{host}</b>'
                       '<span style="color:#FFF3F4">:~$ ▉</span>')
        preview_layout = QVBoxLayout(self.preview)
        preview_layout.setContentsMargins(11, 8, 11, 8)
        preview_layout.addWidget(prompt, 0, Qt.AlignmentFlag.AlignTop)
        preview_layout.addStretch(1)
        self.preview.clicked.connect(lambda: self._launch(os.path.expanduser("~")))
        self.lay.addWidget(self.preview)

        options = QWidget()
        options_layout = QVBoxLayout(options)
        options_layout.setContentsMargins(0, 0, 0, 0)
        folder = QPushButton("Megnyitás másik mappában…")
        folder.clicked.connect(self._choose_folder)
        options_layout.addWidget(folder)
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
        if not shutil.which("konsole"):
            self.side.setText("Konsole nem található")
            self.preview.setEnabled(False)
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
