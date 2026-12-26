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


def _no_scan(win, monkeypatch):
    """A gép valódi meghajtóinak háttérben futó felderítése ne írja felül a próba meghajtóit."""
    ext = win.external_volumes
    monkeypatch.setattr(ext, "refresh", lambda: None)
    ext.scan.waitForFinished(5000)


def test_usb_sidebar_menu(shared_ctrl, monkeypatch):
    from kapocs import ablak
    win = shared_ctrl.window
    dev = "/dev/sdz1"
    path = "/run/media/test/USB"
    disk = Drive(path, path, "USB")
    disk.device = dev
    actions = []
    _no_scan(win, monkeypatch)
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


def test_megnyitott_mappa_mellett_pendrive(shared_ctrl, app, monkeypatch, tmp_path):
    """A gyorsműveletből vagy a telefonról megnyitott mappa nem meghajtó: más pendrive ki- és bedugásától nem ugrik
    vissza a Kezdőlapra, csak ha épp az a meghajtó tűnik el, amelyiken a mappa van."""
    from kapocs import ablak
    win, here = shared_ctrl.window, tmp_path / "itthon"
    stick, twin = str(tmp_path / "USB"), tmp_path / "USB 2" / "munka"
    for folder in (here, twin, tmp_path / "USB" / "filmek"):
        folder.mkdir(parents=True)
    plugged = []

    def drives():
        out = [Drive("~", "/home/test", "Saját mappa")]
        for path in plugged:
            disk = Drive(path, path, "USB")
            disk.device = "/dev/sdz1"
            out.append(disk)
        return out

    def plug(on):
        plugged[:] = [stick] if on else []
        win.external_volumes.volumes = {"/dev/sdz1": ("USB", (stick,), "id")} if on else {}
        win.rebuild_drives()
        app.processEvents()
        return win.stack.currentIndex() == win.files_index
    _no_scan(win, monkeypatch)
    # az időzítő lekérdezése se írja felül a kitalált meghajtókat a gépbe épp bedugott pendrive-val
    monkeypatch.setattr(win.external_volumes, "_update", lambda *_a: None)
    monkeypatch.setattr(ablak, "mounted_drives", drives)
    monkeypatch.setattr(ablak, "drive_device", lambda p: "/dev/sdz1" if p == stick else "")
    monkeypatch.setattr(shared_ctrl, "selected_drive_keys", lambda: [])
    monkeypatch.setattr(win.external_volumes, "volumes", {})
    try:
        win.show()
        plug(False)
        for path, key in ((here, ""), (here, "kdc:telefon"), (twin, "")):                # a hasonló nevű mappa sem az
            win.open_folder(str(path), key=key)
            assert plug(True) and plug(False)
            assert win.files_page.current() == str(path)
        plug(True)
        win.open_folder(f"{stick}/filmek")
        assert not plug(False) and win.stack.currentIndex() == win.home_index             # ezt tényleg kihúzták
        plug(True)
        win.open_any_drive(next(d for d in win.drive_ids.values() if d.path == stick))
        assert win.stack.currentIndex() == win.files_index and not plug(False)            # a meghajtónál marad a régi
    finally:
        monkeypatch.undo()
        win.select(win.home_index)
        win.rebuild_drives(force=True)


def _lsblk(tran="usb", roots=(["/run/media/x/Adat"], ["/run/media/x/EFI"])):
    import json
    return json.dumps({"blockdevices": [
        {"path": "/dev/nvme0n1", "type": "disk", "tran": "nvme", "children": [
            {"path": "/dev/nvme0n1p1", "type": "part", "mountpoints": ["/"]}]},
        {"path": "/dev/sdz", "type": "disk", "tran": tran, "rm": False, "mountpoints": [None], "children": [
            {"path": "/dev/sdz1", "type": "part", "mountpoints": roots[1]},
            {"path": "/dev/sdz2", "type": "part", "mountpoints": [None], "children": [
                {"path": "/dev/mapper/titok", "type": "crypt", "mountpoints": roots[0]}]}]}]})


def test_lemez_leallitasa(monkeypatch):
    from kapocs import kulso_meghajtok as km
    ran, bad, present = [], set(), [True]
    data = [_lsblk()]

    def run(*cmd):
        if cmd[0] == "lsblk":
            return True, data[0]
        ran.append((cmd[1], cmd[3]))
        if cmd[1] in bad:
            return False, "target is busy"
        if cmd[1] == "power-off":
            present[0] = False
        return True, ""
    monkeypatch.setattr(km, "_run", run)
    monkeypatch.setattr(km.shutil, "which", lambda n: "/usr/bin/" + n)
    monkeypatch.setattr(km.os.path, "exists", lambda p: present[0])
    monkeypatch.setattr(km, "GONE_S", 0)
    assert km.stop_disk("/dev/sdz1") == ("off", "")               # minden partíció, a titkosított is
    assert ran == [("unmount", "/dev/sdz1"), ("unmount", "/dev/mapper/titok"), ("lock", "/dev/sdz2"),
                   ("power-off", "/dev/sdz")]
    ran.clear()
    bad.add("unmount")
    state, reason = km.stop_disk("/dev/sdz1")                     # használatban: nem áll le
    assert state == "failed" and "busy" in reason and ran == [("unmount", "/dev/sdz1")]
    bad.clear()
    bad.add("power-off")
    assert km.stop_disk("/dev/sdz1")[0] == "unmounted"
    bad.clear()
    monkeypatch.setattr(km.os.path, "exists", lambda p: True)     # a parancs sikerült, de a lemez ott maradt
    assert km.stop_disk("/dev/sdz1")[0] == "unmounted"
    ran.clear()
    data[0] = _lsblk(tran="sata")                                 # belső lemezt nem állít le
    assert km.stop_disk("/dev/sdz1")[0] == "unmounted" and "power-off" not in [a for a, _ in ran]
    ran.clear()
    data[0] = _lsblk(roots=(["/"], ["/run/media/x/EFI"]))         # a futó rendszer lemezéhez nem nyúl
    assert km.stop_disk("/dev/sdz1")[0] == "failed" and not ran
    assert km.stop_disk("/dev/nincs")[0] == "failed" and not ran


def test_leallitas_menubol_es_ertesites(shared_ctrl, app, monkeypatch):
    import time
    from kapocs import ablak, kulso_meghajtok as km
    win, dev, path = shared_ctrl.window, "/dev/sdz1", "/run/media/test/USB"
    disk = Drive(path, path, "One Touch")
    disk.device = dev
    told, results = [], [("off", ""), ("unmounted", "nem megy"), ("failed", "busy")]
    warned = []
    _no_scan(win, monkeypatch)
    try:
        monkeypatch.setattr(ablak, "mounted_drives", lambda: [disk] if disk.mounted else [])
        monkeypatch.setattr(shared_ctrl, "selected_drive_keys", lambda: [])
        monkeypatch.setattr(shared_ctrl, "notify", lambda title, body: told.append((title, body)))
        monkeypatch.setattr(win.external_volumes, "volumes", {dev: ("One Touch", (path,), "id")})
        monkeypatch.setattr(ablak, "drive_device", lambda p: dev)
        monkeypatch.setattr(ablak.QMessageBox, "warning", lambda *a: warned.append(a[-1]))
        monkeypatch.setattr(km, "stop_disk", lambda d: results.pop(0))
        labels = []

        def choose(menu, pos):
            labels.append([a.text() for a in menu.actions()])
            return menu.actions()[1]
        monkeypatch.setattr(ablak.QMenu, "exec", choose)
        for n in range(1, 4):
            if n == 2:                                            # leválasztva, de még áram alatt: onnan is leállítható
                disk.mounted = False
                win.external_volumes.volumes = {dev: ("One Touch", (), "id")}
            win.rebuild_drives(force=True)
            index = next(i for i, d in win.drive_ids.items() if d.device == dev)
            btn = win.group.button(index)
            btn.customContextMenuRequested.emit(btn.rect().center())
            end = time.monotonic() + 5
            while len(told) < n and time.monotonic() < end:
                app.processEvents()
        assert [t for t, _ in told] == ["Kihúzható", "Leválasztva, de nem állt le", "Ne húzd ki"]
        assert all("One Touch" in b for _, b in told) and len(warned) == 1 and not win.external_volumes.jobs
        assert labels[0] == ["Leválasztás", "Leválasztás és leállítás", "Utolsó mappa megnyitása", "Meghajtó vírusvizsgálata"]
        assert labels[1][1].startswith("Leállítás") and len(labels[1]) == 2
    finally:
        monkeypatch.undo()
        win.rebuild_drives(force=True)


def test_csatlakozasrol_is_szol(app):
    from PyQt6.QtCore import QObject
    from kapocs.kulso_meghajtok import ExternalVolumes
    parent = QObject()
    ext, seen = ExternalVolumes(parent), []
    ext.appeared.connect(seen.append)
    stick, disk = ("Pendrive", (), "a"), ("One Touch", (), "b")
    ext._update({"/dev/sdy1": stick})                             # induláskor már bent volt
    assert not seen
    ext._update({"/dev/sdy1": stick, "/dev/sdz1": disk})
    ext._update({"/dev/sdy1": stick, "/dev/sdz1": ("One Touch", ("/run/media/x/One Touch",), "b")})   # csak csatolás
    assert seen == [["One Touch"]]
    ext._update({"/dev/sdy1": stick})
    ext._update({"/dev/sdy1": stick, "/dev/sdz1": disk})          # kihúzták, majd visszadugták
    assert len(seen) == 2


def test_uj_meghajto_a_nas_oldalon(shared_ctrl, app, monkeypatch, tmp_path):
    from kapocs import ablak, ftp_oldal
    win, dev, folder = shared_ctrl.window, "/dev/sdz2", tmp_path / "One Touch"
    page, ext = win.ftp_page, win.external_volumes
    mounted, asked = [], []
    disk = Drive(str(folder), str(folder), "One Touch")
    disk.device = dev
    _no_scan(win, monkeypatch)
    before = dict(ext.volumes), ext.known
    try:
        for mod in (ablak, ftp_oldal):
            if hasattr(mod, "mounted_drives"):
                monkeypatch.setattr(mod, "mounted_drives", lambda: list(mounted))
        monkeypatch.setattr(ftp_oldal, "usable_drives", lambda: list(mounted))
        monkeypatch.setattr(shared_ctrl, "notify", lambda *a: None)
        monkeypatch.setattr(ext, "operate", lambda d: asked.append((d.device, d.mounted)))
        win.select(win.ftp_index)
        app.processEvents()

        def names():
            return [page.remote.places.itemText(i) for i in range(page.remote.places.count())]
        assert not any("One Touch" in n for n in names())
        ext._update({dev: ("One Touch", (), "id")})               # bedugták, miközben az oldal nyitva van
        assert "🖴 One Touch – csatolás…" in names()
        page.remote._place_chosen(names().index("🖴 One Touch – csatolás…"))
        assert asked == [(dev, False)]
        folder.mkdir()
        mounted.append(disk)
        ext.completed.emit(dev, "mount", "")
        assert page.remote.current() == str(folder)                # ott nyílt meg, ahol kérték
        assert win.stack.currentWidget() is page
        ext._update({dev: ("One Touch", (str(folder),), "id")})
        assert "🖴 One Touch" in names() and not any("csatolás" in n and "One" in n for n in names())
        mounted.clear()
        folder.rmdir()
        ext._update({})                                            # kihúzták
        assert not any("One Touch" in n for n in names()) and page.remote.current() != str(folder)
    finally:
        monkeypatch.undo()
        ext.volumes, ext.known = before
        win.rebuild_drives(force=True)
        win.select(win.home_index)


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
