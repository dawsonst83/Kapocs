"""Kezdőlapi vezérlők az OpenRGB parancssori felületéhez."""
import os
from pathlib import Path
import re
import shutil

from PyQt6.QtCore import QProcess, QTimer, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QFormLayout, QHBoxLayout,
                             QInputDialog, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QVBoxLayout, QWidget)

from .kezdolap_elemek import HCard
from .nyelv import tr


def parse_devices(output):
    devices = {}
    for line in output.splitlines():
        device = re.fullmatch(r"(\d+):\s+(.+)", line)
        if device:
            number = int(device[1])
            modes = []
            devices[number] = (device[2].strip(), modes)
        elif devices and line.strip().startswith("Modes:"):
            for token in re.finditer(r"\[(?:'[^']*'|\"[^\"]*\"|[^\]]+)\]|'[^']*'|\"[^\"]*\"|\S+",
                                     line.split(":", 1)[1]):
                value = token[0]
                active = value.startswith("[") and value.endswith("]")
                mode = (value[1:-1] if active else value).strip("'\"")
                modes.append((mode, active))
    return devices


class OpenRGBCard(HCard):
    min_card_width = 215

    def __init__(self, parent=None):
        super().__init__("OpenRGB", "lightbulb", parent)
        self.devices = {}
        self.options = ""
        self.color = None
        self.pending = None
        self.timed_out = False
        self.process = QProcess(self)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._process_error)
        self.timeout = QTimer(self, singleShot=True, interval=20000)
        self.timeout.timeout.connect(self._kill)

        self.controls = QScrollArea(self)
        self.controls.setWidgetResizable(True)
        self.controls.setFrameShape(QScrollArea.Shape.NoFrame)
        self.controls.setStyleSheet("QScrollArea { background: transparent; }")
        self.controls.setMinimumHeight(66)
        controls = QWidget()
        controls_layout = QVBoxLayout(controls)
        controls_layout.setContentsMargins(0, 0, 2, 0)
        controls_layout.setSpacing(4)
        self.controls.setWidget(controls)
        self.controls.viewport().setAutoFillBackground(False)
        controls.setAutoFillBackground(False)
        self.lay.addWidget(self.controls)

        self.refresh = QPushButton("Eszközök keresése")
        self.refresh.clicked.connect(self._refresh)
        controls_layout.addWidget(self.refresh)

        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.device = QComboBox()
        self.device.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.device.setMinimumContentsLength(8)
        self.device.currentIndexChanged.connect(self._select_device)
        self.mode = QComboBox()
        self.mode.currentIndexChanged.connect(self._sync_controls)
        self.pick_color = QPushButton("Szín kiválasztása…")
        self.pick_color.clicked.connect(self._pick_color)
        self.set_brightness = QCheckBox("Módosítás")
        self.set_brightness.toggled.connect(self._sync_controls)
        self.brightness = QSpinBox()
        self.brightness.setRange(0, 100)
        self.brightness.setValue(100)
        self.brightness.setSuffix(" %")
        brightness_row = QHBoxLayout()
        brightness_row.addWidget(self.set_brightness)
        brightness_row.addWidget(self.brightness)
        form.addRow("Eszköz", self.device)
        form.addRow("Mód", self.mode)
        form.addRow("Szín", self.pick_color)
        form.addRow("Fényerő", brightness_row)
        controls_layout.addLayout(form)

        self.apply = QPushButton("Alkalmaz")
        self.apply.clicked.connect(self._apply)
        controls_layout.addWidget(self.apply)

        self.profiles = QComboBox()
        self.profiles.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.profiles.setMinimumContentsLength(8)
        self.profiles.setAccessibleName("OpenRGB-profil")
        self.profiles.currentIndexChanged.connect(self._sync_controls)
        controls_layout.addWidget(self.profiles)
        profile_row = QHBoxLayout()
        self.load_profile = QPushButton("Profil betöltése")
        self.load_profile.clicked.connect(self._load_profile)
        self.save_profile = QPushButton("Profil mentése")
        self.save_profile.setToolTip("Alkalmazza a kártyán megadott beállításokat, majd új OpenRGB-profilt ment.")
        self.save_profile.clicked.connect(self._save_profile)
        profile_row.addWidget(self.load_profile)
        profile_row.addWidget(self.save_profile)
        controls_layout.addLayout(profile_row)
        self.effects_button = QPushButton("OpenRGB megnyitása – effektek")
        self.effects_button.setToolTip("A Rain és más szoftveres effektek az OpenRGB Effects Pluginban érhetők el.")
        self.effects_button.clicked.connect(self._open_effects)
        controls_layout.addWidget(self.effects_button)

        self.side.setMinimumWidth(55)
        self.side.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.side.setTextFormat(Qt.TextFormat.PlainText)
        self.side.setText("Keresésre vár" if shutil.which("openrgb") else "OpenRGB nem található")
        self._sync_controls()

    def _sync_controls(self):
        busy = self.pending is not None
        device = self.device.currentData() in self.devices
        self.refresh.setEnabled(not busy)
        self.effects_button.setEnabled(not busy and bool(shutil.which("openrgb")))
        self.device.setEnabled(not busy and bool(self.devices))
        self.mode.setEnabled(not busy and device and self.mode.count() > 0)
        self.pick_color.setEnabled(not busy and device)
        self.set_brightness.setEnabled(not busy and device and "--brightness" in self.options)
        self.brightness.setEnabled(self.set_brightness.isEnabled() and self.set_brightness.isChecked())
        self.apply.setEnabled(not busy and device and bool(
            self.mode.currentData() or self.color or self.brightness.isEnabled()))
        self.profiles.setEnabled(not busy and self.profiles.count() > 0)
        self.load_profile.setEnabled(not busy and self.profiles.currentIndex() >= 0)
        self.save_profile.setEnabled(not busy and device and "--save-profile" in self.options)

    def _status(self, message, details=""):
        self.side.setText(message)
        self.side.setToolTip(details)

    def _run(self, args, callback):
        if self.pending is not None:
            return
        binary = shutil.which("openrgb")
        if not binary:
            self._status("OpenRGB nem található")
            return
        self.pending = callback
        self.timed_out = False
        self._status("Folyamatban…")
        self._sync_controls()
        self.timeout.start()
        self.process.start(binary, args)

    def _kill(self):
        self.timed_out = True
        self.process.kill()

    def _process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.timeout.stop()
            self.pending = None
            self._status("Indítási hiba", self.process.errorString())
            self._sync_controls()

    def _finished(self, code, exit_status):
        self.timeout.stop()
        output = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        errors = bytes(self.process.readAllStandardError()).decode("utf-8", errors="replace")
        callback, self.pending = self.pending, None
        self._sync_controls()
        if self.timed_out:
            self._status("Időtúllépés")
        elif (code or exit_status != QProcess.ExitStatus.NormalExit
              or re.search(r"^\s*Error:|Profile (?:failed to load|saving failed)",
                           output + "\n" + errors, re.IGNORECASE | re.MULTILINE)):
            self._status("OpenRGB-hiba", (errors + "\n" + output).strip()[-2000:])
        elif callback is not None:
            callback(output)

    def _open_effects(self):
        binary = shutil.which("openrgb")
        if not binary:
            self._status("OpenRGB nem található")
            return
        started, _ = QProcess.startDetached(binary, ["--gui"])
        if not started:
            self._status("Az OpenRGB nem indult el")

    def _refresh(self):
        self._run(["--help"], self._read_options)

    def _read_options(self, output):
        self.options = output
        self._run(["--list-detailed" if "--list-detailed" in output else "--list-devices"],
                  self._read_devices)

    def _read_devices(self, output):
        self.devices = parse_devices(output)
        self.device.clear()
        for number, (name, _) in self.devices.items():
            self.device.addItem(f"{number}: {name}", number)
        self._select_device()
        self._refresh_profiles()

    def _select_device(self):
        _, modes = self.devices.get(self.device.currentData(), ("", []))
        self.mode.clear()
        for name, active in modes:
            self.mode.addItem(name, name)
            if active:
                self.mode.setCurrentIndex(self.mode.count() - 1)
        self.color = None
        self.pick_color.setText("Szín kiválasztása…")
        self.set_brightness.setChecked(False)
        self._sync_controls()

    def _pick_color(self):
        color = QColorDialog.getColor(self.color or QColor("#ffffff"), self, tr("RGB-szín"))
        if color.isValid():
            self.color = color
            self.pick_color.setText(color.name().upper())
            self._sync_controls()

    def _lighting_args(self):
        args = ["--device", str(self.device.currentData())]
        if self.mode.currentData():
            args += ["--mode", self.mode.currentData()]
        if self.color:
            args += ["--color", self.color.name()[1:]]
        if self.brightness.isEnabled():
            args += ["--brightness", str(self.brightness.value())]
        return args

    def _apply(self):
        self._run(self._lighting_args(), lambda _: self._status("Alkalmazva"))

    def _refresh_profiles(self, saved=""):
        if "--list-profiles" in self.options:
            self._run(["--list-profiles"], lambda output: self._read_profiles(output, saved))
        else:
            profiles = [(p.stem, str(p)) for p in sorted(self._legacy_folder().glob("*.orp"))]
            self._fill_profiles(profiles, saved)

    def _read_profiles(self, output, saved):
        names = re.findall(r"^\s*\*?\s*\d+:\s*(\S[^\r\n]*)", output, re.MULTILINE)
        self._fill_profiles([(name.strip(), name.strip()) for name in names], saved)

    def _fill_profiles(self, profiles, saved):
        selected = self.profiles.currentData()
        self.profiles.clear()
        self.profiles.setPlaceholderText("Nincs OpenRGB-profil")
        for label, argument in profiles:
            self.profiles.addItem(label, argument)
        index = self.profiles.findData(saved or selected)
        if index < 0 and self.profiles.count():
            index = 0
        self.profiles.setCurrentIndex(index)
        if saved:
            self._status("Profil elmentve" if self.profiles.findData(saved) >= 0 else "A mentett profil nem található")
        else:
            self._status(f"{len(self.devices)} eszköz" if self.devices else "Nincs érzékelt eszköz")
        self._sync_controls()

    @staticmethod
    def _legacy_folder():
        return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "OpenRGB"

    def profile_choices(self):
        return {self.profiles.itemText(i): self.profiles.itemData(i) for i in range(self.profiles.count())}

    def activate_profile(self, profile):
        if self.pending is not None:
            return "Az OpenRGB már dolgozik."
        if not shutil.which("openrgb"):
            return "OpenRGB nem található."
        self._run(["--profile", profile], lambda _: self._status("Profil betöltve"))
        return ""

    def _load_profile(self):
        profile = self.profiles.currentData()
        if profile:
            self.activate_profile(profile)

    def _save_profile(self):
        name, ok = QInputDialog.getText(self, "OpenRGB-profil mentése", "Új profil neve:")
        if not ok:
            return
        name = name.strip()
        if (not name or len(name) > 80 or name.startswith((".", "-"))
                or re.search(r"[/\\\x00-\x1f]", name)):
            self._status("Érvénytelen profilnév")
            return
        argument = name if "--list-profiles" in self.options else str(self._legacy_folder() / f"{name}.orp")
        if self.profiles.findText(name, Qt.MatchFlag.MatchFixedString) >= 0:
            self._status("Már van ilyen profil")
            return
        args = self._lighting_args() + ["--save-profile", argument]
        self._run(args, lambda _: self._refresh_profiles(argument))
