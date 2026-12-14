from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QMessageBox

from kapocs.fajlkezelo import FilesPage
from kapocs.kulso_meghajtok import external_volumes, sidebar_drives
from kapocs.meghajtok import Drive


def test_delete_focus(app, monkeypatch):
    for permanent, key, expected in [(True, Qt.Key.Key_Return, True),
                                     (True, Qt.Key.Key_Escape, False),
                                     (False, Qt.Key.Key_Return, False)]:
        box = QMessageBox()
        state = []

        def check():
            box.show()
            state.append(box.defaultButton().text())
            state.append(box.focusWidget() is box.defaultButton())
            QTest.keyClick(box, key)

        monkeypatch.setattr(box, "exec", check)
        assert FilesPage._confirm_delete(box, permanent) == expected
        assert state == ["Végleges törlés" if permanent else "Mégse", True]


def test_konsole_folder(monkeypatch, tmp_path):
    from kapocs import fajlkezelo as files
    folder = str(tmp_path / "Képek és videók")
    calls = []
    monkeypatch.setattr(files.shutil, "which", lambda x: "/usr/bin/konsole")
    monkeypatch.setattr(files.QProcess, "startDetached", lambda *args: (calls.append(args) or True, 123))
    FilesPage._open_konsole(None, folder)
    assert calls == [("/usr/bin/konsole", ["--workdir", folder], folder)]


def test_usb_sidebar():
    data = {"blockdevices": [
        {"tran": "usb", "rm": False, "children": [
            {"type": "part", "fstype": "ntfs", "path": "/dev/sdb1", "mountpoints": ["/mnt/USB HDD"]}]},
        {"type": "disk", "path": "/dev/sdc", "rm": True, "fstype": "vfat", "mountpoints": [None]},
        {"type": "disk", "path": "/dev/sda", "tran": "sata", "fstype": "ext4"},
        {"type": "part", "path": "/dev/sdd1", "tran": "usb", "fstype": "ext4", "mountpoints": ["/"]}]}
    volumes = external_volumes(data)
    assert set(volumes) == {"/dev/sdb1", "/dev/sdc"}
    disk = Drive("/mnt/USB HDD", "/mnt/USB HDD", "USB HDD")
    disk.device = "/dev/sdb1"
    home = Drive("~", "/home/test", "Home")
    shown = sidebar_drives([disk, home], [], volumes)
    assert shown[0] is disk and disk.external
    assert len(shown) == 2 and not shown[1].usable and shown[1].device == "/dev/sdc"
    assert sidebar_drives([home], ["~"], {}) == [home]


def test_usb_sidebar_menu(shared_ctrl, monkeypatch):
    from kapocs import ablak
    win = shared_ctrl.window
    dev = "/dev/sdz1"
    path = "/run/media/test/USB"
    disk = Drive(path, path, "USB")
    disk.device = dev
    actions = []
    try:
        monkeypatch.setattr(ablak, "mounted_drives", lambda: [disk] if disk.mounted else [])
        monkeypatch.setattr(shared_ctrl, "selected_drive_keys", lambda: [])
        monkeypatch.setattr(win.external_volumes, "volumes", {dev: ("USB", (path,), "id")})
        monkeypatch.setattr(win.external_volumes, "operate", lambda d: actions.append((d.device, d.mounted)))
        monkeypatch.setattr(ablak, "drive_device", lambda p: dev)
        monkeypatch.setattr(ablak.QMenu, "exec", lambda menu, pos: menu.actions()[0])
        win.rebuild_drives(force=True)
        index = next(i for i, d in win.drive_ids.items() if d.device == dev)
        btn = win.group.button(index)
        assert btn.contextMenuPolicy() == Qt.ContextMenuPolicy.CustomContextMenu
        btn.customContextMenuRequested.emit(btn.rect().center())
        assert actions == [(dev, True)]
        disk.mounted = False
        win.external_volumes.volumes = {dev: ("USB", (), "id")}
        win.rebuild_drives()
        index = next(i for i, d in win.drive_ids.items() if d.device == dev)
        assert not win.group.button(index).acceptDrops()
        win.select(index)
        assert actions[-1] == (dev, False)
        win.external_volumes.volumes = {}
        win.rebuild_drives()
        assert all(d.device != dev for d in win.drive_ids.values())
    finally:
        monkeypatch.undo()
        win.rebuild_drives(force=True)


def test_konsole_in_context_menu(shared_ctrl, monkeypatch, tmp_path):
    from PyQt6.QtCore import QPoint
    from PyQt6.QtWidgets import QMenu
    page = shared_ctrl.window.files_page
    opened = []
    monkeypatch.setattr(page, "current", lambda: str(tmp_path))
    monkeypatch.setattr(page, "_open_konsole", opened.append)

    def choose(menu, pos):
        next(a for a in menu.actions() if "Konsole" in a.text()).trigger()

    monkeypatch.setattr(QMenu, "exec", choose)
    page._menu(QPoint(-1, -1))
    assert opened == [str(tmp_path)]
