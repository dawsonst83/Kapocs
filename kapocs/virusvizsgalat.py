"""Kézi ClamAV-vizsgálat fájlokra, mappákra és csatolt meghajtókra."""
import os
import re
import shutil
import time

from PyQt6 import sip
from PyQt6.QtCore import QProcess, QProcessEnvironment, QTimer, Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit,
                             QProgressBar, QPushButton, QVBoxLayout)
from . import biztonsag as security
from .uvegkerdes import MARGINS, GlassDialog, GlassQuestion


def add_action(menu, ctrl, paths, title="Víruskeresés"):
    targets = list(paths)
    action = menu.addAction(QIcon.fromTheme("security-high"), title)
    action.triggered.connect(lambda: start(ctrl, targets))
    exe = shutil.which("clamui")
    if exe and targets and all(os.path.isabs(path) for path in targets):
        external = menu.addAction(QIcon.fromTheme("io.github.linx_systems.ClamUI", action.icon()),
                                  "Ellenőrzés ClamUI-val")
        external.triggered.connect(lambda: open_clamui(ctrl, exe, targets))
    return action


def open_clamui(ctrl, exe, targets):
    if getattr(ctrl, "locked", False):
        return
    ok, _ = QProcess.startDetached(exe, ["--open", *map(os.fspath, targets)])
    if not ok:
        QMessageBox.warning(ctrl.window, "ClamUI", "A ClamUI nem indítható el.")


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


def _on_drive(path, root):
    return path == root or path.startswith(root.rstrip("/") + "/")


def ask_start(ctrl, path):
    """Most bedugott és csatolt meghajtó: Igen / Nem kérdés. Zárolt Kapocsnál a feloldás után kérdez."""
    if not ctrl.settings.value("security/scan_usb", True, type=bool) or not security.scanner():
        return
    if getattr(ctrl, "locked", False):
        waiting = ctrl.__dict__.setdefault("scan_asks", [])
        if path not in waiting:
            waiting.append(path)
        return
    box = GlassQuestion(ctrl.window, "Víruskeresés • Kapocs", os.path.basename(path.rstrip("/")) or path,
                        "Meghajtó csatlakoztatva. Elindítod a víruskeresést?")
    box.accepted.connect(lambda: auto_start(ctrl, path))

    def watch():
        if getattr(ctrl, "locked", False):                       # zárolás alatt ne látsszon; utána újra kérdez
            box.close()
            ask_start(ctrl, path)
        elif not os.path.ismount(path):                          # közben kihúzták
            box.close()
    timer = QTimer(box, interval=1000)
    timer.timeout.connect(watch)
    timer.start()
    box.show()
    return box


def ask_waiting(ctrl):
    """Feloldás után: a zárolás alatt bedugott meghajtók kérdései."""
    waiting, ctrl.scan_asks = getattr(ctrl, "scan_asks", []), []
    for path in waiting:
        if os.path.ismount(path):
            ask_start(ctrl, path)


def auto_start(ctrl, path):
    """Meghajtó vizsgálata ablak nélkül: a Kezdőlap fejlécében látszik, a találat ablakban is megjelenik.
    Ha épp megy egy vizsgálat, utána következik."""
    if not security.scanner():
        return
    queue = ctrl.__dict__.setdefault("scan_queue", [])
    if path not in queue:
        queue.append(path)
    _next(ctrl)


def _next(ctrl):
    queue = getattr(ctrl, "scan_queue", None)
    live = getattr(ctrl, "manual_scan", None)
    if live is not None and sip.isdeleted(live):
        live = None
    if not queue or (live is not None and live.running):
        return
    path = queue.pop(0)
    if not os.path.ismount(path):                    # közben kihúzták
        _next(ctrl)
        return
    if live is not None:
        if live.found or live.isVisible():           # a találatokat és a nyitva hagyott eredményt nem dobja el
            live.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        else:
            live.deleteLater()
    ctrl.manual_scan = ScanDialog(ctrl, [path])
    ctrl.manual_scan.begin()


def stop_on(ctrl, path):
    """Leválasztás előtt: az ezen a meghajtón futó vagy sorban álló vizsgálat leáll, különben foglalt maradna."""
    if not path:
        return
    queue = getattr(ctrl, "scan_queue", None)
    if queue:
        queue[:] = [p for p in queue if not _on_drive(p, path)]
    live = getattr(ctrl, "manual_scan", None)
    if live is not None and not sip.isdeleted(live) and live.running and any(_on_drive(p, path) for p in live.paths):
        live.stop()
        live.proc.waitForFinished(3000)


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


class ScanDialog(GlassDialog):
    def __init__(self, ctrl, paths):
        super().__init__(ctrl.window)
        self.ctrl, self.paths = ctrl, paths
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setWindowTitle("Víruskeresés • Kapocs")
        self.resize(640, 410)
        self.running = self.stopped = False
        self.buffer = b""
        self.count = self.errors = self.limits = self.found = 0
        self.limit_errors = 0
        self.limit_error_line = None
        self.hits = set()
        self.t0 = time.monotonic()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*MARGINS)
        self.head = QLabel("<h2>Víruskeresés</h2>")
        layout.addWidget(self.head)
        self.scope = QLabel()
        self.scope.setTextFormat(Qt.TextFormat.PlainText)
        self.scope.setWordWrap(True)
        self.scope.setText(paths[0] if len(paths) == 1 else f"{len(paths)} kijelölt elem")
        layout.addWidget(self.scope)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setTextVisible(False)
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
        self.own_look(self.isolate, self.stop_btn, self.dismiss)
        self.shade(self.head, self.scope, self.stats)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.consume)
        self.proc.finished.connect(self.finish)
        self.proc.errorOccurred.connect(self.error)
        self.timer = QTimer(self, interval=500)
        self.timer.timeout.connect(self.refresh)

    def publish(self):
        """A vizsgálat állása a Kezdőlap fejlécében."""
        home = getattr(self.ctrl.window, "home_page", None)
        if home is not None:
            home.show_scan(self)

    def place(self):
        """Rövid név a fejlécbe: a meghajtó vagy a mappa neve."""
        if len(self.paths) != 1:
            return f"{len(self.paths)} elem"
        name = os.path.basename(self.paths[0].rstrip("/")) or self.paths[0]
        return name if len(name) <= 24 else name[:23] + "…"

    def begin(self):
        self.running = True
        self.t0 = time.monotonic()
        self.timer.start()
        exe = security.scanner()
        env = QProcessEnvironment.systemEnvironment()
        env.insert("LC_ALL", "C")
        if len(self.paths) == 1 and security.oversized(self.paths[0]):
            self.limits = 1
            self.details.appendPlainText(security.SCAN_TEXT["limit"])
            self.finish(0)
            return
        args = ["--stdout", *security.SCAN_LIMITS, "--recursive", "--follow-dir-symlinks=0", "--follow-file-symlinks=0",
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
        if line == self.limit_error_line:
            self.limit_errors += 1
            self.limit_error_line = None
            return
        self.limit_error_line = None
        if line.endswith(": OK"):
            self.count += 1
        elif line.endswith(" FOUND"):
            self.count += 1
            if line.rsplit(": ", 1)[-1].startswith("Heuristics.Limits.Exceeded"):
                self.limits += 1
                self.limit_error_line = line.rsplit(": ", 1)[0] + ": Virus(es) detected ERROR"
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
                self.errors = max(self.errors, int(value) - self.limit_errors)
        elif "ERROR" in line or "WARNING" in line or "Access denied" in line:
            self.errors += 1
            self.details.appendPlainText(line)

    def refresh(self):
        sec = int(time.monotonic() - self.t0)
        summary = (f"Vizsgált fájlok: {self.count}   •   Találat: {self.found}   •   Hibák: {self.errors}"
                   f"   •   Korlát miatt hiányos: {self.limits}   •   Idő: {sec // 60}:{sec % 60:02}")
        self.stats.setText(summary)
        self.publish()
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
            if (code not in (0, 1) and not (code == 2 and self.limit_errors)) or status != QProcess.ExitStatus.NormalExit or (code == 1 and not (self.found or self.limits)):
                self.errors = max(self.errors, 1)
            if self.found:
                title = "Fenyegetést talált a ClamAV"
                if self.errors or self.limits:
                    title += " – a vizsgálat hiányos"
            elif self.limits:
                title = "A vizsgálat hiányos – elértük a vizsgálati korlátot"
            elif self.errors or not self.count:
                title = "A vizsgálat hiányos" if self.count else "Nincs ellenőrzött fájl"
            else:
                title = "Nem találtam fenyegetést"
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
        QTimer.singleShot(0, lambda ctrl=self.ctrl: _next(ctrl))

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
