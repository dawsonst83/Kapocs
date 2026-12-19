"""Kézi ClamAV-vizsgálat fájlokra, mappákra és csatolt meghajtókra."""
import os
import re
import time

from PyQt6 import sip
from PyQt6.QtCore import QProcess, QProcessEnvironment, QTimer, Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit,
                             QProgressBar, QPushButton, QVBoxLayout)
from . import biztonsag as security


def add_action(menu, ctrl, paths, title="Víruskeresés"):
    targets = list(paths)
    action = menu.addAction(QIcon.fromTheme("security-high"), title)
    action.triggered.connect(lambda: start(ctrl, targets))
    return action


def start(ctrl, paths):
    if getattr(ctrl, "locked", False):
        return
    live = getattr(ctrl, "manual_scan", None)
    if live is not None and not sip.isdeleted(live) and live.running:
        live.showNormal()
        live.raise_()
        live.activateWindow()
        return
    if not security.scanner():
        QMessageBox.warning(ctrl.window, "Víruskeresés", "A ClamAV nem érhető el.")
        return
    targets = list(dict.fromkeys(os.path.abspath(p) for p in paths if p))
    if not targets:
        return
    if live is not None and not sip.isdeleted(live):
        live.deleteLater()
    dlg = ScanDialog(ctrl, targets)
    ctrl.manual_scan = dlg
    dlg.show()
    dlg.begin()
    return dlg


def show_last(ctrl, parent):
    report = getattr(ctrl, "manual_scan", None)
    if report is None or sip.isdeleted(report):
        QMessageBox.information(parent, "Víruskeresés", "Nincs aktív vizsgálat. A korábbi összegzések a naplóban láthatók.")
        return
    if report.running:
        QMessageBox.information(parent, "Víruskeresés folyamatban", report.stats.text())
        return
    QMessageBox.information(parent, "Utolsó vizsgálat", report.stats.text())
    report.showNormal()
    report.raise_()
    report.activateWindow()


class ScanDialog(QDialog):
    def __init__(self, ctrl, paths):
        super().__init__(ctrl.window)
        self.ctrl, self.paths = ctrl, paths
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setWindowTitle("Víruskeresés • Kapocs")
        self.resize(640, 410)
        self.running = self.stopped = False
        self.buffer = b""
        self.count = self.errors = self.limits = self.found = 0
        self.hits = set()
        self.t0 = time.monotonic()
        layout = QVBoxLayout(self)
        self.head = QLabel("<h2>Víruskeresés</h2>")
        layout.addWidget(self.head)
        self.scope = QLabel()
        self.scope.setTextFormat(Qt.TextFormat.PlainText)
        self.scope.setWordWrap(True)
        self.scope.setText(paths[0] if len(paths) == 1 else f"{len(paths)} kijelölt elem")
        layout.addWidget(self.scope)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        layout.addWidget(self.bar)
        self.stats = QLabel("A ClamAV betölti a vírusadatbázist…")
        self.stats.setWordWrap(True)
        layout.addWidget(self.stats)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setMaximumBlockCount(1000)
        self.details.setPlaceholderText("Itt jelennek meg a találatok és a hibák. A vizsgálat nem töröl fájlokat.")
        layout.addWidget(self.details)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.isolate = QPushButton("Találatok karanténba helyezése…")
        self.isolate.hide()
        self.isolate.clicked.connect(self.quarantine)
        row.addWidget(self.isolate)
        row.addStretch()
        self.stop_btn = QPushButton("Leállítás")
        self.stop_btn.clicked.connect(self.stop)
        row.addWidget(self.stop_btn)
        self.dismiss = QPushButton("Háttérben")
        self.dismiss.clicked.connect(self.reject)
        row.addWidget(self.dismiss)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.consume)
        self.proc.finished.connect(self.finish)
        self.proc.errorOccurred.connect(self.error)
        self.timer = QTimer(self, interval=500)
        self.timer.timeout.connect(self.refresh)

    def begin(self):
        self.running = True
        self.t0 = time.monotonic()
        self.timer.start()
        exe = security.scanner()
        env = QProcessEnvironment.systemEnvironment()
        env.insert("LC_ALL", "C")
        args = ["--stdout", "--recursive", "--follow-dir-symlinks=0", "--follow-file-symlinks=0",
                "--cross-fs=no", "--alert-exceeds-max=yes", "--exclude-dir=^/(proc|sys|dev)(/|$)",
                "--exclude-dir=^" + re.escape(str(security.QUARANTINE)) + "(/|$)"]
        if exe == str(security.ENGINE / "bin/clamscan"):
            env.insert("LD_LIBRARY_PATH", str(security.ENGINE / "lib"))
            env.insert("CVD_CERTS_DIR", str(security.ENGINE / "certs"))
            args.append("--database=" + str(security.ENGINE / "db"))
        self.proc.setProcessEnvironment(env)
        if not exe:
            self.finish(2)
            return
        self.proc.start(exe, args + self.paths)

    def consume(self):
        self.buffer += bytes(self.proc.readAllStandardOutput())
        lines = self.buffer.split(b"\n")
        self.buffer = lines.pop()
        for raw in lines:
            self.parse(raw.decode("utf-8", "replace").rstrip("\r"))

    def parse(self, line):
        if line.endswith(": OK"):
            self.count += 1
        elif line.endswith(" FOUND"):
            self.count += 1
            if "Heuristics.Limits.Exceeded" in line:
                self.limits += 1
                self.details.appendPlainText("Vizsgálati korlát: " + line.rsplit(": ", 1)[0])
                return
            self.found += 1
            self.details.appendPlainText(line)
            name = line.rsplit(": ", 1)[0]
            if os.path.isabs(name) and not os.path.islink(name) and os.path.isfile(name):
                real = os.path.realpath(name)
                if any(real == root or real.startswith(root.rstrip("/") + "/") for root in self.paths):
                    self.hits.add(real)
        elif line.startswith("Scanned files:"):
            value = line.partition(":")[2].strip()
            if value.isdigit():
                self.count = int(value)
        elif line.startswith("Total errors:"):
            value = line.partition(":")[2].strip()
            if value.isdigit():
                self.errors = max(self.errors, int(value))
        elif "ERROR" in line or "WARNING" in line or "Access denied" in line:
            self.errors += 1
            self.details.appendPlainText(line)

    def refresh(self):
        sec = int(time.monotonic() - self.t0)
        summary = (f"Vizsgált fájlok: {self.count}   •   Találat: {self.found}   •   Hibák: {self.errors}"
                   f"   •   Korlát miatt hiányos: {self.limits}   •   Idő: {sec // 60}:{sec % 60:02}")
        self.stats.setText(summary)
        return summary

    def stop(self):
        self.stopped = True
        self.stop_btn.setEnabled(False)
        self.proc.kill()

    def error(self, code):
        if code == QProcess.ProcessError.FailedToStart:
            self.details.appendPlainText(self.proc.errorString())
            self.finish(2)

    def finish(self, code, status=QProcess.ExitStatus.NormalExit):
        if not self.running:
            return
        self.consume()
        if self.buffer:
            self.parse(self.buffer.decode("utf-8", "replace"))
        self.running = False
        self.timer.stop()
        if self.stopped:
            title = "A víruskeresés megszakadt"
        else:
            if code not in (0, 1) or status != QProcess.ExitStatus.NormalExit or (code == 1 and not (self.found or self.limits)):
                self.errors = max(self.errors, 1)
            if self.errors or self.limits or not self.count:
                title = "A vizsgálat hiányos" if self.count else "Nincs ellenőrzött fájl"
            else:
                title = "Fenyegetést talált a ClamAV" if self.found else "Nem találtam fenyegetést"
        self.head.setText("<h2>" + title + "</h2>")
        self.bar.hide()
        self.stop_btn.hide()
        self.dismiss.setText("Bezárás")
        self.isolate.setVisible(bool(self.hits))
        if self.details.document().isEmpty():
            self.details.hide()
            self.layout().activate()
            self.resize(self.width(), self.minimumSizeHint().height())
        summary = self.refresh()
        security.event(title + " – " + summary)
        self.ctrl._notify(title, summary, self.ctrl.app_icon, 9000)
        if self.found and not getattr(self.ctrl, "locked", False):
            self.showNormal()

    def quarantine(self):
        if QMessageBox.question(self, "Karantén", f"Újraellenőrizzem a kijelölt helyeken talált "
                                f"{len(self.hits)} fájlt, és helyezzem át a továbbra is fertőzötteket?") != QMessageBox.StandardButton.Yes:
            return
        self.isolate.setEnabled(False)
        for path in self.hits:
            if os.path.realpath(path) == path and os.path.isfile(path):
                self.ctrl.scanner.submit(path, force_isolation=True)

    def reject(self):
        if self.running:
            self.hide()
        else:
            super().reject()

    def closeEvent(self, e):
        if self.running:
            e.ignore()
            self.hide()
        else:
            super().closeEvent(e)
