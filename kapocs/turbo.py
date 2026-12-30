"""Túrbó gomb: játékra hangolt processzorütemező (sched-ext), amely a nagy magokat részesíti előnyben.

Az scxctl parancson át az scx_loader szolgáltatást vezérli, ugyanazt, amit az SCX Manager is.
Az scx_bpfland a „-m performance” kapcsolót közvetlenül kapja: az újabb scx_loader Gaming profilja
már minden magot használ („-m all”), ezért a profil neve önmagában nem elég.
Kikapcsoláskor visszaáll, ami előtte futott; ha semmi, akkor a kernel saját ütemezője.
"""
import json
import re
import shlex
import shutil

from PyQt6 import sip
from PyQt6.QtCore import QProcess, QProcessEnvironment, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QActionGroup
from PyQt6.QtWidgets import QMenu, QMessageBox, QToolButton

from .common import APP_NAME, HEADER_BUTTON, HEADER_ICON, header_icon
from .nyelv import tr

PREVIOUS_KEY = "turbo/previous"
CHOICE_KEY = "turbo/scheduler"
COMMAND = "scxctl"
INSTALL = "sudo pacman -S scx-scheds scx-tools"
CHOICES = {"bpfland": ("scx_bpfland – nagy magok előnyben", ["--args=-m,performance"]),
           "lavd": ("scx_lavd – teljesítmény mód", ["--args=--performance"])}


def parse_status(text) -> dict:
    """Az „scxctl get” válasza: {sched, mode, args}; üres sched: nem fut külön ütemező; None: nem érthető."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", text or "").strip()
    if "no scx scheduler running" in text:
        return dict(sched="", mode="", args=[])
    match = re.search(r"running (.+?) (?:in (\w+) mode|with arguments \"(.*)\"|with its own defaults)", text)
    if not match:
        return None
    sched = re.findall(r"\w+", match.group(1))[-1].lower().removeprefix("scx_")
    try:
        args = shlex.split(match.group(3) or "")
    except ValueError:
        args = []
    return dict(sched=sched, mode=(match.group(2) or "").lower(), args=args)


def is_turbo(status) -> bool:
    if not status or status["sched"] not in CHOICES:
        return False
    if status["args"]:
        return "performance" in status["args"] or "--performance" in status["args"]
    return status["mode"] in (("gaming", "lowlatency") if status["sched"] == "lavd" else ("lowlatency",))


def restore_command(status) -> list:
    """Az elmentett állapot visszaállítása."""
    if not status or not status.get("sched") or is_turbo(status):
        return ["stop"]
    command = ["switch", "--sched", status["sched"]]
    if status.get("args"):
        return command + ["--args=" + ",".join(status["args"])]
    return command + ["--mode", status.get("mode") or "auto"]


class TurboButton(QToolButton):
    """A gomb mindig a valóban futó ütemezőt mutatja, kattintás után csak a sikeres váltás látszik."""
    status_changed = pyqtSignal()

    def __init__(self, settings, color, command=None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.command = command or COMMAND
        self.color = color
        self.proc = None
        self.status = None
        self.setCheckable(True)
        self.setIconSize(QSize(HEADER_ICON, HEADER_ICON))
        self.setFixedSize(HEADER_BUTTON, HEADER_BUTTON)
        self.setAccessibleName("Túrbó")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("QToolButton { border: 0; border-radius: 8px; background: transparent; }"
                           "QToolButton:hover, QToolButton:checked { background: qlineargradient("
                           "x1:0, y1:0, x2:1, y2:1, stop:0 #FFD166, stop:1 #F0722B); }")
        self.clicked.connect(self._clicked)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda pos: self.menu_for_choice().exec(self.mapToGlobal(pos)))
        self.timer = QTimer(self, interval=30000)
        self.timer.timeout.connect(self.refresh)
        self._show()

    @property
    def choice(self):
        value = str(self.settings.value(CHOICE_KEY, "bpfland") or "bpfland")
        return value if value in CHOICES else "bpfland"

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self.timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()

    def set_color(self, color):
        self.color = color
        self._show()

    def _show(self):
        on = is_turbo(self.status)
        self.setChecked(on)
        self.setIcon(header_icon("zap", "#3A1B00" if on else self.color, 40))
        running = f"scx_{self.status['sched']}" if self.status and self.status["sched"] else "a kernel saját ütemezője"
        self.setToolTip(("Túrbó bekapcsolva. Kattintásra visszaáll az előző ütemező." if on else
                         "Túrbó: a játékok szálai a nagy magokra kerülnek. A váltás jelszót kérhet.")
                        + tr(f"\nMost fut: {running}\nJobb gomb: ütemező választása"))

    def menu_for_choice(self):
        menu = QMenu(self)
        menu.aboutToHide.connect(menu.deleteLater)
        group = QActionGroup(menu)
        for key, (label, _args) in CHOICES.items():
            action = QAction(label, menu)
            action.setCheckable(True)
            action.setChecked(key == self.choice)
            action.triggered.connect(lambda _=False, k=key: self._choose(k))
            group.addAction(action)
            menu.addAction(action)
        return menu

    def _choose(self, key):
        changed = key != self.choice
        self.settings.setValue(CHOICE_KEY, key)
        if changed and is_turbo(self.status):            # bekapcsolt túrbónál azonnal vált
            self._switch(["switch", "--sched", key, *CHOICES[key][1]])

    def _run(self, args, finished):
        if self.proc is not None:
            return False
        exe = shutil.which(self.command)
        if not exe:
            return False
        proc = self.proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("NO_COLOR", "1")
        proc.setProcessEnvironment(env)

        def done(code, _status):
            if sip.isdeleted(proc) or sip.isdeleted(self) or self.proc is not proc:
                return
            self.proc = None
            out = bytes(proc.readAllStandardOutput()).decode("utf-8", "replace").strip()
            err = bytes(proc.readAllStandardError()).decode("utf-8", "replace").strip()
            proc.deleteLater()
            finished(code, out, err)

        def failed(error):
            if error == QProcess.ProcessError.FailedToStart:
                done(1, None)
        proc.finished.connect(done)
        proc.errorOccurred.connect(failed)
        proc.start(exe, args)
        return True

    def refresh(self):
        def got(code, out, _err):
            if code == 0:
                self.status = parse_status(out)
            self._show()
            self.status_changed.emit()
        self._run(["get"], got)

    def _clicked(self):
        self._show()                                  # a gomb csak a tényleges váltás után vált
        if not shutil.which(self.command):
            QMessageBox.information(self.window(), APP_NAME,
                                    "A túrbóhoz az scx ütemezők és az scxctl szükséges. Terminálban:\n\n" + INSTALL)
            return

        def got(code, out, err):
            status = parse_status(out) if code == 0 else None
            if status is None:
                self._failed(err or out)
                return
            self.status = status
            if is_turbo(status):
                try:
                    previous = json.loads(str(self.settings.value(PREVIOUS_KEY, "") or "{}"))
                except ValueError:
                    previous = {}
                self._switch(restore_command(previous))
            else:
                self.settings.setValue(PREVIOUS_KEY, json.dumps(status))
                key = self.choice
                self._switch(["switch" if status["sched"] else "start", "--sched", key, *CHOICES[key][1]])
        self._run(["get"], got)

    def _switch(self, args):
        def finished(code, out, err):
            if code:
                self._failed(err or out)
            QTimer.singleShot(400, self.refresh)       # a valóban futó ütemezőt mutassa
        self._run(args, finished)

    def _failed(self, text):
        self._show()
        text = re.sub(r"\x1b\[[0-9;]*m", "", text or "").strip()
        QMessageBox.warning(self.window(), APP_NAME,
                            "Nem sikerült ütemezőt váltani. Ellenőrizd, hogy a kernel támogatja-e a sched-ext "
                            f"keretrendszert, és fut-e az scx_loader szolgáltatás.\n\n{text[-300:]}")
