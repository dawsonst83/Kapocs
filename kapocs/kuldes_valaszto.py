"""A fájlküldés választóablaka: bal oldalt a saját mappa, a meghajtók, a pendrive-ok és a csatlakoztatott NAS / FTP
szerverek; alul gombbal csatolható, ami még nincs csatolva.

A rendszer saját ablaka nem ismeri a Kapocsban felvett szervereket, ezért ez a Qt-é."""
import os

from PyQt6.QtWidgets import (QFileDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QPushButton, QTreeView,
                             QWidget)

from .nyelv import tr

# a meghajtok, az ftp és az ftp_oldal csak a függvényekben töltődik be: közvetve ezek is erre a modulra épülnek


class SendDialog(QFileDialog):
    def __init__(self, ctrl, parent, title, mode="file"):
        """mode: "file" (egy fájl), "files" (több fájl) vagy "folder" (egy mappa)."""
        super().__init__(parent, tr(title), os.path.expanduser("~"))
        self.window_ = getattr(ctrl, "window", None)
        self.page = getattr(self.window_, "ftp_page", None)
        self.volumes = getattr(self.window_, "external_volumes", None)
        self.waiting = ""                                    # amire a felhasználó épp vár: ha kész, megnyílik
        kinds = QFileDialog.FileMode
        self.setFileMode({"file": kinds.ExistingFile, "files": kinds.ExistingFiles, "folder": kinds.Directory}[mode])
        self.setOption(QFileDialog.Option.DontUseNativeDialog)
        self.setOption(QFileDialog.Option.ShowDirsOnly, mode == "folder")
        label = QFileDialog.DialogLabel
        for which, text in ((label.Accept, "Kiválasztás"), (label.Reject, "Mégse"), (label.LookIn, "Hely:"),
                            (label.FileName, "Mappa:" if mode == "folder" else "Fájl:"), (label.FileType, "Típus:")):
            self.setLabelText(which, tr(text))
        if mode != "folder":
            self.setNameFilter(tr("Minden fájl") + " (*)")
        for tree in self.findChildren(QTreeView, "treeView"):        # a hosszú fájlnevek is kiférjenek
            tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.row = QWidget()
        self.buttons = QHBoxLayout(self.row)
        self.buttons.setContentsMargins(0, 4, 0, 0)
        self.note = QLabel()
        self.note.setWordWrap(True)
        grid = self.layout()
        grid.addWidget(self.row, grid.rowCount(), 0, 1, -1)
        grid.addWidget(self.note, grid.rowCount(), 0, 1, -1)
        self.note.hide()
        if self.volumes is not None:
            self.volumes.changed.connect(self.refresh)
            self.volumes.completed.connect(self._mounted)
        self.refresh()

    def places(self):
        """(a megnyitható mappák, [(felirat, művelet)] a még nem csatoltakhoz)"""
        from .ftp import is_mounted, mount_point
        from .meghajtok import usable_drives
        drives = self.window_.drive_list(everything=True) if hasattr(self.window_, "drive_list") else usable_drives()
        paths = [d.path for d in drives if d.usable]
        missing = [(d.label, lambda d=d: self.mount(d)) for d in drives if d.external and not d.mounted]
        for server in getattr(self.page, "servers", ()):
            if is_mounted(server, root=self.page.mount_root):
                paths.append(mount_point(server, self.page.mount_root))
            else:
                missing.append((server["name"], lambda s=server: self.connect_server(s)))
        return paths, missing

    def refresh(self):
        from .meghajtok import set_places
        paths, missing = self.places()
        set_places(self, paths)
        while self.buttons.count():
            widget = self.buttons.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        if missing:
            self.buttons.addWidget(QLabel(tr("Még nincs csatolva:")))
        for name, action in missing:
            button = QPushButton(name)
            button.setToolTip(tr("Kattintás: csatolás és megnyitás"))
            button.setAutoDefault(False)
            button.setEnabled(not self.waiting)
            button.clicked.connect(lambda _on=False, action=action: action())
            self.buttons.addWidget(button)
        self.buttons.addStretch(1)
        self.row.setVisible(bool(missing))

    def say(self, text):
        self.note.setText(text)
        self.note.setVisible(bool(text))

    def _wait(self, key, name):
        self.waiting = key
        self.say(f"{tr('Csatolás…')} {name}")
        self.refresh()

    def _open(self, path):
        self.waiting = ""
        self.say("")
        self.refresh()
        if path:
            self.setDirectory(path)

    # --- pendrive
    def mount(self, drive):
        self.window_.picker_mounts.add(drive.device)         # a főablak közben ne lapozzon a meghajtóra
        self._wait(drive.device, drive.label)
        self.volumes.operate(drive)

    def _mounted(self, device, action, error):
        from .meghajtok import usable_drives
        if device == self.waiting and action == "mount":     # a hibáról a főablak szól
            self._open("" if error else next((d.path for d in usable_drives() if d.device == device), ""))

    # --- NAS / FTP
    def connect_server(self, server):
        from .ftp import mount, mount_point
        from .ftp_oldal import _MountJob
        password = None
        if server.get("user") and not server.get("secret"):
            password, ok = QInputDialog.getText(self, server["name"], f"{server['user']}@{server['host']} jelszava:",
                                                QLineEdit.EchoMode.Password)
            if not ok:
                return
        self._wait(server["id"], server["name"])
        page, root = self.page, self.page.mount_root
        job = _MountJob(page)                                # az ablak bezárása után is befejeződik

        def done(error):
            job.deleteLater()
            page._server_changed()
            page.changed.emit()
        job.done.connect(done)
        job.done.connect(self._connected)
        self.target = server["name"], mount_point(server, root)
        job.start(lambda: mount(server, password, root))

    def _connected(self, error):
        name, path = self.target
        self._open("" if error else path)
        if error:
            self.say(f"{name}: {error}")


def pick(ctrl, parent, title, mode="file") -> list:
    """A küldendő fájl(ok) vagy mappa útja; üres lista, ha a felhasználó meggondolta magát."""
    dialog = SendDialog(ctrl, parent, title, mode)
    picked = dialog.selectedFiles() if dialog.exec() else []
    dialog.deleteLater()
    return picked
