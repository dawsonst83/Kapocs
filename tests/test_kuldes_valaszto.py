"""A fájlküldés választója: meghajtók, pendrive és NAS / FTP a bal oldalon, a nem csatoltak gombbal."""
import os
import time
from types import SimpleNamespace

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QPushButton


class _Volumes(QObject):
    changed = pyqtSignal()
    completed = pyqtSignal(str, str, str)

    def __init__(self):
        super().__init__()
        self.asked = []

    def operate(self, drive):
        self.asked.append(drive.device)


class _Page(QObject):
    changed = pyqtSignal()

    def _server_changed(self):
        pass


def _names(dialog):
    return [b.text() for b in dialog.row.findChildren(QPushButton) if not b.isHidden()]


def _button(dialog, name):
    return next(b for b in dialog.row.findChildren(QPushButton) if b.text() == name and not b.isHidden())


def test_nas_es_pendrive_a_kuldes_valasztojaban(app, tmp, monkeypatch):
    from kapocs import ftp, kuldes_valaszto as kv
    from kapocs.meghajtok import Drive
    disk, stick, root = (os.path.join(tmp, n) for n in ("Samsung", "PENDRIVE", "ftp"))
    for folder in (disk, stick, root):
        os.makedirs(folder)
    nas = ftp.clean_server(dict(name="NAS", proto="smb", host="192.168.1.2"))
    router = ftp.clean_server(dict(name="Router USB", proto="smb", host="192.168.1.1"))
    online = {"NAS"}
    os.makedirs(ftp.mount_point(nas, root))
    monkeypatch.setattr(ftp, "is_mounted", lambda s, text=None, root=None: s["name"] in online)
    usb = Drive("usb:/dev/sdz1", "/dev/sdz1", "PENDRIVE", mounted=False)
    usb.device, usb.external = "/dev/sdz1", True
    drives = [Drive(disk, disk, "Samsung"), usb]
    monkeypatch.setattr("kapocs.meghajtok.usable_drives", lambda: [d for d in drives if d.usable])
    page = _Page()
    page.servers, page.mount_root = [nas, router], root
    window = SimpleNamespace(ftp_page=page, external_volumes=_Volumes(), picker_mounts=set(),
                             drive_list=lambda everything=False: list(drives))
    dialog = kv.SendDialog(SimpleNamespace(window=window), None, "Melyik fájlt küldöd?")

    def places():
        return [u.toLocalFile() for u in dialog.sidebarUrls()]
    assert disk in places() and ftp.mount_point(nas, root) in places()
    assert _names(dialog) == ["PENDRIVE", "Router USB"]

    # pendrive: csatolás után a tartalma nyílik meg, a főablak nem lapoz el
    _button(dialog, "PENDRIVE").click()
    assert window.external_volumes.asked == ["/dev/sdz1"] and window.picker_mounts == {"/dev/sdz1"}
    assert not _button(dialog, "Router USB").isEnabled()                  # egyszerre egyet csatol
    mounted = Drive(stick, stick, "PENDRIVE")
    mounted.device = "/dev/sdz1"
    drives[1] = mounted
    window.external_volumes.completed.emit("/dev/sdz1", "mount", "")
    assert dialog.directory().absolutePath() == stick and stick in places() and _names(dialog) == ["Router USB"]

    # NAS / router: háttérben csatlakozik; hibánál a választó marad, és kiírja az okot
    results = ["A szerver nem válaszol", ""]

    def mount(server, password=None, root=None):
        error = results.pop(0)
        if not error:
            os.makedirs(ftp.mount_point(server, root))
            online.add(server["name"])
        return error
    monkeypatch.setattr(ftp, "mount", mount)

    def wait():
        end = time.monotonic() + 10
        while dialog.waiting and time.monotonic() < end:
            app.processEvents()
            time.sleep(.01)
    _button(dialog, "Router USB").click()
    wait()
    assert "nem válaszol" in dialog.note.text() and dialog.directory().absolutePath() == stick
    _button(dialog, "Router USB").click()
    wait()
    assert dialog.directory().absolutePath() == ftp.mount_point(router, root)
    assert _names(dialog) == [] and dialog.row.isHidden() and dialog.note.isHidden()
    dialog.deleteLater()
    app.processEvents()


def test_valaszto_modjai_fajl_es_mappa(app, tmp):
    from PyQt6.QtWidgets import QFileDialog
    from kapocs.kuldes_valaszto import SendDialog
    for mode, kind in (("file", "ExistingFile"), ("files", "ExistingFiles"), ("folder", "Directory")):
        dialog = SendDialog(None, None, "Próba", mode)              # főablak nélkül is működik
        assert dialog.fileMode() == QFileDialog.FileMode[kind]
        dialog.deleteLater()
    app.processEvents()
