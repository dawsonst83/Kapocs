"""A Névjegyből indítható diagnosztikai ablak."""
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PyQt6.QtCore import QProcess, QProcessEnvironment, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (QDialog, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QProgressBar,
                             QTreeWidget, QTreeWidgetItem, QFileDialog, QMessageBox, QHeaderView)

MODES = {"quick": "Gyors ellenőrzés", "full": "Teljes ellenőrzés", "perf": "Teljesítmény · 60 mp"}


class CheckDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Kapocs – Diagnosztika")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(780, 620)
        self.setObjectName("kapocsDiagnostics")
        self.setStyleSheet("""
            QDialog#kapocsDiagnostics QPushButton {padding: 7px 12px;}
            QDialog#kapocsDiagnostics QPushButton:checked {background: #11766f; color: white; border-radius: 6px;}
            QDialog#kapocsDiagnostics QProgressBar {border: none; background: rgba(130,145,150,45); border-radius: 4px;}
            QDialog#kapocsDiagnostics QProgressBar::chunk {background: #14968a; border-radius: 4px;}
            QDialog#kapocsDiagnostics QTreeWidget {border: 1px solid rgba(130,145,150,85); border-radius: 6px;}
            QDialog#kapocsDiagnostics QTreeWidget::item {padding: 4px 8px;}
            QDialog#kapocsDiagnostics QHeaderView::section {padding: 6px;}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        self.status = QLabel()
        self.status.setStyleSheet("font-size: 17px; font-weight: bold;")
        layout.addWidget(self.status)
        modes = QHBoxLayout()
        layout.addLayout(modes)
        self.modes = {}
        for key, title in MODES.items():
            b = QPushButton(title)
            b.setCheckable(True)
            b.clicked.connect(lambda _, k=key: self.start(k))
            modes.addWidget(b)
            self.modes[key] = b
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        layout.addWidget(self.progress)
        self.table = QTreeWidget()
        self.table.setHeaderLabels(["Vizsgálat", "Eredmény", "Idő"])
        self.table.setRootIsDecorated(False)
        self.table.setAlternatingRowColors(True)
        self.table.header().setStretchLastSection(False)
        self.table.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(1, 135)
        self.table.setColumnWidth(2, 110)
        self.table.currentItemChanged.connect(self.details)
        layout.addWidget(self.table, 1)
        self.detail = QLabel()
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        self.detail.setWordWrap(True)
        self.detail.setMinimumHeight(52)
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.detail)
        bottom = QHBoxLayout()
        layout.addLayout(bottom)
        self.repair = QPushButton("Összetevők javítása…")
        self.repair.clicked.connect(self.fix)
        self.repair.setToolTip("A teljes ellenőrzésben talált hiányzó csomagok pótlása, külön jóváhagyással.")
        self.save = QPushButton("Jelentés mentése…")
        self.save.clicked.connect(self.export)
        self.button = QPushButton()
        self.button.clicked.connect(self.reject)
        bottom.addWidget(self.repair)
        bottom.addWidget(self.save)
        bottom.addStretch()
        bottom.addWidget(self.button)
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        self.timer = QTimer(self, singleShot=True, interval=60000)
        self.timer.timeout.connect(lambda: self.stop("Időtúllépés"))
        self.process = None
        self.measurement = None
        central = getattr(getattr(getattr(parent, "ctrl", None), "window", None), "central", None)
        self.backdrop = None
        if getattr(central, "enabled", False):
            self.backdrop = central.background()
            from .common import is_dark, glass_css
            self.dark = is_dark()
            ink = "#f4f8ff" if self.dark else "#132a42"
            pane = glass_css(21, 31, 49, 175, True) if self.dark else glass_css(255, 255, 255, 166, False)
            header = "rgba(12,21,39,120)" if self.dark else "rgba(255,255,255,145)"
            self.setStyleSheet(self.styleSheet() + f"""
                QDialog#kapocsDiagnostics QLabel {{color:{ink}; background: transparent;}}
                QDialog#kapocsDiagnostics QTreeWidget {{background:{pane}; color:{ink};
                    alternate-background-color:{header}; border:1px solid rgba(255,255,255,140);
                    selection-background-color:#106f71; selection-color:white; border-radius:10px;}}
                QDialog#kapocsDiagnostics QHeaderView {{background:transparent;}}
                QDialog#kapocsDiagnostics QHeaderView::section {{background:{header}; color:{ink}; border:none; font-weight:bold;}}
                QDialog#kapocsDiagnostics QPushButton:!checked {{background:{pane}; color:{ink};
                    border:1px solid rgba(255,255,255,160); border-radius:8px;}}
                QDialog#kapocsDiagnostics QPushButton:disabled:!checked {{color:rgba(125,133,145,185);}}
                QDialog#kapocsDiagnostics QPushButton:enabled:hover {{background:#106f71; color:white;}}
            """)
        self.start("quick")

    def paintEvent(self, event):
        if self.backdrop is None:
            super().paintEvent(event)
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(self.rect(), self.backdrop)
        painter.fillRect(self.rect(), QColor(9, 17, 33, 99) if self.dark else QColor(248, 252, 255, 95))
        painter.end()

    def start(self, mode):
        self.mode = mode
        self.running = True
        self.rows = []
        self.table.clear()
        self.status.setText(MODES[mode] + " folyamatban…")
        self.detail.setText("Az eredmények részleteiért kattints egy sorra.")
        self.repair.setEnabled(False)
        self.save.setEnabled(False)
        self.button.setText("Leállítás")
        for key, b in self.modes.items():
            b.setEnabled(False)
            b.setChecked(key == mode)
        self.progress.setRange(0, 60 if mode == "perf" else 0)
        self.progress.setValue(0)
        if mode == "perf":
            from .teljesitmeny_proba import Measurement
            self.detail.setText("A főfolyamat mérése közben a 20–40. másodpercben egy próbagombot is kirajzolunk.")
            self.measurement = Measurement(self)
            return
        from .common import DATA_DIR
        folder = Path(DATA_DIR)
        self.access = os.access(folder if folder.exists() else folder.parent, os.R_OK | os.W_OK | os.X_OK)
        self.temp = TemporaryDirectory(prefix="kapocs-proba-")
        self.process = QProcess(self)
        self.process.setWorkingDirectory(str(Path(__file__).resolve().parents[1]))
        env = QProcessEnvironment.systemEnvironment()
        for key in ("HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "TMPDIR"):
            env.insert(key, self.temp.name)
        for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "PYTEST_CURRENT_TEST"):
            env.remove(key)
        env.insert("QT_QPA_PLATFORM", "offscreen")
        env.insert("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
        env.insert("KAPOCS_NO_FIREFOX_HOST", "1")
        env.insert("KAPOCS_NO_INTRO", "1")
        self.process.setProcessEnvironment(env)
        self.process.readyReadStandardOutput.connect(self.read_log)
        self.process.finished.connect(self.finished_check)
        self.process.errorOccurred.connect(self.error)
        self.timer.start()
        self.process.start(sys.executable, ["-B", "-u", "-m", "kapocs.diagnosztika", mode])

    def read_log(self):
        while self.process.canReadLine():
            line = bytes(self.process.readLine())
            if not line.startswith(b"KAPOCS "):
                continue
            data = json.loads(line[7:])
            if data[0] == "start":
                self.progress.setRange(0, data[1] + int(self.mode == "full"))
                self.status.setText(MODES[self.mode] + " · " + data[2])
                if self.mode == "full":
                    self.row("Adatmappa jogosultságai", "Rendben" if self.access else "Figyelem",
                             "Olvasható és írható." if self.access else "A folyamat nem kapott teljes hozzáférést. A mappa jogosultságait és a futtatási környezet korlátozásait is ellenőrizd.")
            elif data[0] == "row":
                self.row(*data[1:])

    def row(self, title, state, detail, duration=None):
        timing = "" if duration is None else f"{duration*1000:.0f} ms"
        if duration and duration > 2 and state == "Rendben":
            state = "Figyelem"
            detail += " A próba két másodpercnél tovább tartott. Ismételd meg nyugalomban."
        self.rows.append((title, state, detail, timing))
        item = QTreeWidgetItem(self.table, [title, state, timing])
        item.setData(0, Qt.ItemDataRole.UserRole, detail)
        dark = self.dark if self.backdrop is not None else self.table.palette().base().color().lightness() < 128
        colors = {"Rendben": ("#08775d", "#68e5bb"), "Hiba": ("#b92332", "#ff8e97"),
                  "Figyelem": ("#925000", "#ffbf62"), "Mérés": ("#175eab", "#88bfff")}
        item.setForeground(1, QColor(colors[state][dark]))
        if self.mode != "perf":
            self.progress.setValue(len(self.rows))
            self.status.setText(f"{MODES[self.mode]}   ·   {len(self.rows)} / {self.progress.maximum()}")

    def details(self, item):
        if item:
            self.detail.setText(item.data(0, Qt.ItemDataRole.UserRole))

    def error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.complete("Nem indult el a tesztfolyamat")

    def finished_check(self, code, status):
        self.read_log()
        ok = (code == 0 and status == QProcess.ExitStatus.NormalExit
              and len(self.rows) == self.progress.maximum() and self.rows)
        self.complete("" if ok else "Hiányos vizsgálat")

    def stop(self, reason):
        if self.process:
            self.process.finished.disconnect(self.finished_check)
            self.process.kill()
            self.process.waitForFinished(1000)
        self.complete(reason)

    def complete(self, reason=""):
        self.running = False
        self.timer.stop()
        if self.process:
            self.process.deleteLater()
            self.process = None
            self.temp.cleanup()
        if self.measurement:
            self.measurement.stop()
            self.measurement = None
        if not self.progress.maximum():
            self.progress.setRange(0, 1)
        states = [r[1] for r in self.rows]
        self.status.setText(reason or f"{len(states)} vizsgálat   ·   {states.count('Figyelem')} figyelmeztetés   ·   {states.count('Hiba')} hiba")
        if states:
            index = next((states.index(s) for s in ("Hiba", "Figyelem") if s in states), 0)
            self.table.setCurrentItem(self.table.topLevelItem(index))
        self.repair.setEnabled(any(r[0] == "Telepített csomagok" and r[2].startswith("Hiányzó") for r in self.rows))
        self.save.setEnabled(bool(states))
        self.button.setText("Bezárás")
        for b in self.modes.values():
            b.setEnabled(True)

    def fix(self):
        from .fuggosegek import offer
        offer(self)

    def report(self):
        from .common import APP_VERSION
        lines = [f"Kapocs {APP_VERSION} · {MODES[self.mode]}", self.status.text(), ""]
        for title, state, detail, timing in self.rows:
            lines.append(f"{state} · {title}  {timing}\n{detail}\n")
        return "\n".join(lines)

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Jelentés mentése", "Kapocs-diagnosztika.txt", "Szöveg (*.txt)")
        if path:
            try:
                Path(path).write_text(self.report(), encoding="utf-8")
            except OSError:
                QMessageBox.warning(self, "Kapocs", "Nem sikerült menteni. Válassz másik mappát.")

    def reject(self):
        if self.running:
            self.stop("Leállítva")
        else:
            super().reject()


def check_logo(parent, icon):
    logo = QPushButton(parent)
    logo.setObjectName("kapocsSelfTest")
    logo.setIcon(icon)
    logo.setIconSize(QSize(72, 72))
    logo.setFixedSize(72, 72)
    logo.setAutoDefault(False)
    logo.setStyleSheet("QPushButton#kapocsSelfTest {background: transparent; border: 0; padding: 0;}")
    logo.setCursor(Qt.CursorShape.PointingHandCursor)
    logo.setToolTip("Kapocs diagnosztika indítása")
    logo.setAccessibleName(logo.toolTip())
    logo.clicked.connect(lambda: CheckDialog(parent).open())
    return logo
