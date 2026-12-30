"""Restic- és Borg-mentések állapota a helyi tárolóból."""
from datetime import datetime
import json
import os
import re
import shlex
import shutil

from PyQt6.QtCore import QProcess, QProcessEnvironment, QTimer, Qt
from PyQt6.QtWidgets import QComboBox, QFileDialog, QHBoxLayout, QLabel, QMenu, QPushButton

from .kezdolap_elemek import HCard
from .nyelv import tr


def latest_backup(provider, raw):
    data = json.loads(raw)
    entries = data if provider == "restic" else data.get("archives")
    if not isinstance(entries, list):
        raise ValueError("A mentési lista hiányzik.")
    if not entries:
        return None
    stamps = []
    for item in entries:
        value = item.get("time") or item.get("start") or item.get("timestamp")
        if isinstance(value, str):
            stamps.append(datetime.fromisoformat(value).astimezone())
    if not stamps:
        raise ValueError("A mentések időpontja hiányzik.")
    return max(stamps)


class BackupStatusCard(HCard):
    def __init__(self, settings, parent=None):
        super().__init__("Mentések", "archive", parent)
        self.settings = settings
        self.process = QProcess(self)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._process_error)
        self.deadline = QTimer(self, singleShot=True, interval=20000)
        self.deadline.timeout.connect(self._timeout)
        self.periodic = QTimer(self, interval=15 * 60 * 1000)
        self.periodic.timeout.connect(self.refresh)
        self.timed_out = False
        self.checking_version = False

        self.provider = QComboBox()
        self.provider.addItem("Restic", "restic")
        self.provider.addItem("Borg", "borg")
        self.provider.setCurrentIndex(max(0, self.provider.findData(settings.value("home/backup/provider"))))
        self.provider.currentIndexChanged.connect(self._changed)
        self.lay.addWidget(self.provider)

        self.location = QLabel()
        self.location.setTextFormat(Qt.TextFormat.PlainText)
        self.location.setWordWrap(True)
        self.lay.addWidget(self.location)
        self.result = QLabel()
        self.result.setTextFormat(Qt.TextFormat.PlainText)
        self.result.setWordWrap(True)
        self.lay.addWidget(self.result)

        buttons = QHBoxLayout()
        self.setup = QPushButton("Beállítás…")
        menu = QMenu(self.setup)
        menu.addAction("Tárolómappa kiválasztása…", self._choose_repo)
        menu.addAction("Jelszófájl kiválasztása…", self._choose_password_file)
        menu.addAction("Jelszófájl leválasztása", self._clear_password_file)
        self.setup.setMenu(menu)
        self.check = QPushButton("Frissítés")
        self.check.clicked.connect(self.refresh)
        buttons.addWidget(self.setup)
        buttons.addWidget(self.check)
        self.lay.addLayout(buttons)
        self._show_repo()

    def _key(self, suffix):
        return f"home/backup/{self.provider.currentData()}/{suffix}"

    def _repo(self):
        return self.settings.value(self._key("repo"), "", type=str)

    def _show_repo(self):
        repo = self._repo()
        self.location.setText(repo or "Válassz helyi Restic- vagy Borg-tárolót.")
        has_password_file = bool(self.settings.value(self._key("password_file"), "", type=str))
        self.location.setToolTip("Jelszófájl beállítva." if has_password_file else "")
        self.check.setEnabled(bool(repo))
        self.result.clear()

    def _changed(self):
        self.settings.setValue("home/backup/provider", self.provider.currentData())
        self._show_repo()
        if self.isVisible():
            self.refresh()

    def _choose_repo(self):
        path = QFileDialog.getExistingDirectory(self, tr("Mentési tároló"), self._repo() or os.path.expanduser("~"))
        if path:
            if path != self._repo():
                self.settings.remove(self._key("password_file"))
            self.settings.setValue(self._key("repo"), path)
            self._show_repo()
            self.refresh()

    def _choose_password_file(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("A tároló jelszófájlja"), os.path.expanduser("~"))
        if path:
            self.settings.setValue(self._key("password_file"), path)
            self._show_repo()
            self.refresh()

    def _clear_password_file(self):
        self.settings.remove(self._key("password_file"))
        self._show_repo()
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.periodic.start()
        self.refresh()

    def hideEvent(self, event):
        self.periodic.stop()
        super().hideEvent(event)

    def _set_busy(self, busy):
        self.provider.setEnabled(not busy)
        self.setup.setEnabled(not busy)
        self.check.setEnabled(not busy and bool(self._repo()))

    def refresh(self):
        repo = self._repo()
        if not repo or self.process.state() != QProcess.ProcessState.NotRunning:
            return
        if not os.path.isdir(repo):
            self.result.setText("A tárolómappa nem érhető el.")
            return
        provider = self.provider.currentData()
        executable = shutil.which(provider) or (shutil.which("borg2") if provider == "borg" else None)
        if not executable:
            self.result.setText(f"A(z) {self.provider.currentText()} nincs telepítve.")
            return
        env = QProcessEnvironment.systemEnvironment()
        password_file = self.settings.value(self._key("password_file"), "", type=str)
        if password_file and not os.path.isfile(password_file):
            self.result.setText("A beállított jelszófájl nem érhető el.")
            return
        if provider == "borg":
            env.insert("BORG_REPO", repo)
            if password_file:
                env.remove("BORG_PASSPHRASE")
                env.remove("BORG_PASSPHRASE_FD")
                env.insert("BORG_PASSCOMMAND", shlex.join(["cat", "--", password_file]))
            args = ["--version"]
        else:
            args = ["--repo", repo, "--json"]
            if password_file:
                env.remove("RESTIC_PASSWORD")
                env.remove("RESTIC_PASSWORD_COMMAND")
                args += ["--password-file", password_file]
            args += ["snapshots", "--latest", "1"]
        self.process.setProcessEnvironment(env)
        self.checking_version = provider == "borg"
        self.timed_out = False
        self.result.setText("Ellenőrzés folyamatban…")
        self.result.setToolTip("")
        self._set_busy(True)
        self._run(executable, args)

    def _run(self, executable, args):
        self.deadline.start()
        self.process.start(executable, args)
        self.process.closeWriteChannel()

    def _timeout(self):
        self.timed_out = True
        self.process.kill()

    def _process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.deadline.stop()
            self._set_busy(False)
            self.result.setText("A mentőprogram nem indult el.")
            self.result.setToolTip(self.process.errorString())

    def _finished(self, code, status):
        self.deadline.stop()
        output = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        details = bytes(self.process.readAllStandardError()).decode("utf-8", errors="replace").strip()
        if self.timed_out:
            self.result.setText("A tároló ellenőrzése túllépte az időkorlátot.")
        elif code or status != QProcess.ExitStatus.NormalExit:
            self.result.setText(f"A tároló lekérdezése sikertelen ({code}).")
            self.result.setToolTip(details[-1500:])
        elif self.checking_version:
            version = re.search(r"\bborg\s+(\d+)\.", output, re.IGNORECASE)
            if version:
                self.checking_version = False
                command = "repo-list" if int(version[1]) >= 2 else "list"
                self._run(self.process.program(), [command, "--json"])
                return
            self.result.setText("A Borg verziója nem azonosítható.")
        else:
            try:
                latest = latest_backup(self.provider.currentData(), output)
            except (ValueError, TypeError, AttributeError):
                self.result.setText("A mentőprogram válasza nem olvasható.")
            else:
                self.result.setText(latest.strftime(tr("Legutóbbi mentés: %Y.%m.%d. %H:%M"))
                                    if latest else "A tárolóban még nincs mentés.")
        self._set_busy(False)
