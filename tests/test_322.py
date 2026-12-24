"""A 3.2.2 újdonságai: az FTP / NAS oldal új felülete, előnézet, és a telefonos fotók mentése."""
import os
import struct
import time
from datetime import datetime

import pytest


def _wait(app, cond, secs=10):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def _file(path, data=b"x", when=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    if when:
        os.utime(path, (when.timestamp(),) * 2)
    return path


def _jpeg_exif(order="<"):
    e = order

    def entry(tag, kind, count, value):
        return struct.pack(e + "HHI", tag, kind, count) + value
    def num(v): return struct.pack(e + "I", v)
    stamp = b"2026:11:15 14:22:00\0"
    gps_at = 8 + 2 + 2 * 12 + 4
    data_at = gps_at + 2 + 4 * 12 + 4
    body = struct.pack(e + "H", 2) + entry(0x0132, 2, len(stamp), num(data_at + 48)) + entry(0x8825, 4, 1, num(gps_at)) + num(0)
    gps = (struct.pack(e + "H", 4) + entry(1, 2, 2, b"S\0\0\0") + entry(2, 5, 3, num(data_at))
           + entry(3, 2, 2, b"E\0\0\0") + entry(4, 5, 3, num(data_at + 24)) + num(0))
    rat = b"".join(struct.pack(e + "II", a, 1) for a in (48, 30, 0, 20, 15, 0))
    tiff = (b"II*\0" if e == "<" else b"MM\0*") + num(8) + body + gps + rat + stamp
    seg = b"Exif\0\0" + tiff
    return b"\xff\xd8\xff\xe1" + struct.pack(">H", len(seg) + 2) + seg + b"\xff\xda"


@pytest.mark.parametrize("order", ["<", ">"])
def test_exif_ido_es_hely(order):
    from kapocs.ftp_fotok import parse_exif, gps_text, gps_url
    data = _jpeg_exif(order)
    info = parse_exif(data)
    assert info["taken"] == datetime(2026, 11, 15, 14, 22)
    assert info["gps"] == (-48.5, 20.25)
    assert gps_text(info["gps"]) == "48,5000° D, 20,2500° K" and "mlat=-48.5" in gps_url(info["gps"])
    assert parse_exif(b"nem jpeg") == {}


def test_hibas_exif_nem_okoz_hibat(tmp):
    from kapocs.ftp_fotok import exif_info
    data = _jpeg_exif()
    for n in range(0, len(data), 3):                       # csonka fájlok
        exif_info(_file(os.path.join(tmp, "x.jpg"), data[:n]))
    assert exif_info(os.path.join(tmp, "nincs.jpg")) == {}


def test_fotok_terve_es_masolasa(app, tmp):
    from kapocs.fajlkezelo import FileOps
    from kapocs.ftp_fotok import photo_roots, plan_backup, scan_photos
    phone, dest = os.path.join(tmp, "telefon"), os.path.join(tmp, "nas", "Pixel")
    nov, dec = datetime(2026, 11, 15, 12), datetime(2026, 12, 2, 12)
    _file(f"{phone}/DCIM/Camera/a.jpg", b"aaa", nov)
    _file(f"{phone}/DCIM/Camera/b.mp4", b"bbbb", dec)
    _file(f"{phone}/DCIM/Masik/a.jpg", b"AAAAA", nov)        # azonos név, más kép
    _file(f"{phone}/DCIM/.thumbnails/t.jpg", b"t", nov)
    _file(f"{phone}/DCIM/Camera/.trashed-1-x.jpg", b"t", nov)
    _file(f"{phone}/DCIM/Camera/jegyzet.txt", b"t", nov)
    roots = photo_roots([phone])
    assert roots == [f"{phone}/DCIM"]
    photos = scan_photos(roots)
    jobs, size, have = plan_backup(photos, dest)
    assert len(jobs) == 3 and size == 12 and have == 0
    ops, done = FileOps(), []
    ops.sig_done.connect(done.append)
    ops.copy_pairs(jobs, dest)
    assert _wait(app, lambda: done) and done[0].startswith("✅")
    assert sorted(os.listdir(f"{dest}/2026-11")) == ["a (1).jpg", "a.jpg"] and os.listdir(f"{dest}/2026-12") == ["b.mp4"]
    assert os.path.exists(f"{phone}/DCIM/Camera/a.jpg")        # a telefonon minden megmarad
    assert plan_backup(scan_photos(roots), dest) == ([], 0, 3)   # másodszorra nincs új
    with open(f"{dest}/2026-11/a.jpg", "wb") as f:              # félbemaradt / sérült mentés: újra másolja, felülírás nélkül
        f.write(b"a")
    again = plan_backup(scan_photos(roots), dest)[0]
    assert [os.path.basename(p) for p, _d in again] == ["a.jpg"]


def test_olvashatatlan_telefonnal_nem_keszul_terv(tmp):
    from kapocs.ftp_fotok import scan_photos
    with pytest.raises(OSError):
        scan_photos([os.path.join(tmp, "megszakadt")])


def test_utvonal_kereses_es_cim():
    from kapocs.ftp_fotok import server_url
    from kapocs.ftp_nezet import crumb_nodes, wildcard
    from kapocs.ftp import clean_server
    from kapocs.ftp_oldal import place_text
    assert crumb_nodes("/m/NAS/a/b", "/m/NAS", "NAS") == [("NAS", "/m/NAS"), ("a", "/m/NAS/a"), ("b", "/m/NAS/a/b")]
    assert crumb_nodes("/home/p/Képek", home="/home/p") == [("Saját gép", "/home/p"), ("Képek", "/home/p/Képek")]
    assert crumb_nodes("/home/pezo2", home="/home/p")[0] == ("Rendszer", "/")
    assert wildcard(" a[1]* ") == ["*a[[]1[]][*]*"] and wildcard("  ") == []
    assert place_text("🗄 NAS (SMB)") == "NAS" and place_text("🖴 Rendszer (/)") == "Rendszer (/)"
    s = clean_server(dict(name="NAS", proto="smb", host="192.168.1.10", user="pezo", secret="titok", path="/kozos"))
    assert server_url(s, "Nyári képek/á#1.jpg") == "smb://192.168.1.10/kozos/Ny%C3%A1ri%20k%C3%A9pek/%C3%A1%231.jpg"


@pytest.fixture
def page(app, tmp, monkeypatch):
    from kapocs import ftp_oldal
    from kapocs.ftp import save_servers
    s = dict(id="nas1", name="NAS", proto="sftp", host="192.168.1.10")
    sf = os.path.join(tmp, "s.json")
    save_servers([s], sf)
    p = ftp_oldal.FtpPage(None, servers_file=sf, mount_root=os.path.join(tmp, "m"))
    p.settings.remove("ftp")
    p.resize(1350, 760)
    p.show()
    app.processEvents()
    yield p
    p.settings.remove("ftp")
    p.close()
    p.deleteLater()
    app.processEvents()


def _pick(panel, *names):
    from PyQt6.QtCore import QItemSelectionModel as S
    sel = panel.tree.selectionModel()
    sel.clear()
    for n in names:
        sel.select(panel.model.index(os.path.join(panel.current(), n)), S.SelectionFlag.Select | S.SelectionFlag.Rows)


def test_nezetek_kereses_osszesites_elonezet(app, tmp, page):
    folder = os.path.join(tmp, "kepek")
    _file(f"{folder}/egy.jpg", _jpeg_exif())
    _file(f"{folder}/ketto.txt", b"12345")
    os.makedirs(f"{folder}/Mappa")
    page.local.open_place(folder)
    page.set_active(page.local)
    assert _wait(app, lambda: "Összesen: 3 elem" in page.totals.text())
    _pick(page.local, "egy.jpg")
    assert _wait(app, lambda: "2026.11.15. 14:22" in page.preview.rows["Dátum"][1].text())
    assert "openstreetmap" in page.preview.rows["Helyszín"][1].text()
    for mode in ("grid", "details", "rows"):                   # a kijelölés minden nézetben megmarad
        page.local.set_view(mode)
        assert page.local.selected() == [f"{folder}/egy.jpg"] and page.local.showing()
    _pick(page.local, "egy.jpg", "ketto.txt")
    assert _wait(app, lambda: "Kijelölve: 2 elem" in page.totals.text() and page.preview.path == "")
    page.local.search.setText("KETT")
    root = page.local.model.index(folder)
    assert _wait(app, lambda: page.local.model.rowCount(root) == 1)
    page.local.go(f"{folder}/Mappa")                            # másik mappában a szűrés megszűnik
    assert page.local.search.text() == "" and page.local.selected() == []
    page.local.up()
    assert _wait(app, lambda: page.local.model.rowCount(page.local.model.index(folder)) == 3)


@pytest.mark.parametrize("how", ["eger", "kijelolve"])
def test_kereses_az_eger_alatti_mappat_is_elrejti(app, tmp, page, how):
    """A Qt magától ott hagyta volna azt a mappát, amelyiken az egér áll, vagy amelyik ki van jelölve."""
    from PyQt6.QtCore import QEvent, QPointF
    from PyQt6.QtGui import QHoverEvent
    from PyQt6.QtWidgets import QApplication
    model, tree = page.local.model, page.local.tree
    folder = os.path.join(tmp, "m")
    for name in ("egy.jpg", "ketto.txt"):
        _file(f"{folder}/{name}")
    os.makedirs(f"{folder}/Mappa")
    page.local.open_place(folder)

    def names():
        root = model.index(folder)
        return sorted(model.index(i, 0, root).data() for i in range(model.rowCount(root)))
    assert _wait(app, lambda: len(names()) == 3 and tree.visualRect(model.index(f"{folder}/Mappa")).height() > 0)
    if how == "eger":
        at = QPointF(tree.visualRect(model.index(f"{folder}/Mappa")).center())
        QApplication.sendEvent(tree.viewport(), QHoverEvent(QEvent.Type.HoverMove, at, at, at))
    else:
        tree.setCurrentIndex(model.index(f"{folder}/Mappa"))
        assert page.local.selected() == [f"{folder}/Mappa"]
    page.local.search.setText("KETT")
    _wait(app, lambda: False, 0.4)
    assert _wait(app, lambda: names() == ["ketto.txt"], 4), names()
    assert page.local.selected() == []


def test_kereses_kozben_valtozo_mappa(app, tmp, page):
    """Frissen keletkezett fájl után sem marad kint a nem illő mappa."""
    model = page.local.model
    for n in range(12):
        folder = os.path.join(tmp, f"v{n}")
        for name in ("egy.jpg", "ketto.txt"):
            _file(f"{folder}/{name}")
        os.makedirs(f"{folder}/Mappa")
        page.local.search.clear()
        page.local.open_place(folder)

        def names():
            root = model.index(folder)
            return sorted(model.index(i, 0, root).data() for i in range(model.rowCount(root)))
        assert _wait(app, lambda: len(names()) == 3)
        _file(f"{folder}/uj.bin")
        _wait(app, lambda: False, 0.005 * n)
        page.local.search.setText("KETT")
        assert _wait(app, lambda: names() == ["ketto.txt"], 4), (n, names())
        page.local.search.clear()                        # a szűrés megszűnésével minden visszajön
        assert _wait(app, lambda: len(names()) == 4, 4), (n, names())


def test_egyszeru_nezet_es_keskeny_ablak(app, page):
    page.set_dual(False)
    assert page.local.isHidden() and page.active is page.remote and not page.fkeys["F5"].isEnabled()
    page.open_quick("home")                                      # abban az egy panelben nyílik meg
    assert page.remote.current() == os.path.expanduser("~")
    page.set_dual(True)
    assert not page.local.isHidden() and page.fkeys["F5"].isEnabled()
    page.resize(700, 600)
    app.processEvents()
    assert page.quick.isHidden() and page.preview.isHidden() and page.minimumSizeHint().width() <= 620
    page.resize(1350, 760)
    app.processEvents()
    assert page.quick.isVisible() and page.preview.isVisible()


def test_gyors_eleres_elrejtheto(app, page):
    assert page.quick.isVisible() and page.quick_btn.isChecked()
    page.quick_btn.click()
    app.processEvents()
    assert page.quick.isHidden() and not page.quick_btn.isChecked()
    assert page.settings.value("ftp/quick", True, type=bool) is False
    page.resize(700, 600)
    app.processEvents()
    assert not page.quick_btn.isEnabled()
    page.resize(1350, 760)
    app.processEvents()
    assert page.quick.isHidden()                                  # a választás átméretezés után is marad
    page.quick_btn.click()
    app.processEvents()
    assert page.quick.isVisible()


def test_masolas_gombok_a_megnyitott_mappahoz_igazodnak(app, tmp, page):
    assert not page.remote.showing() and not page.up_btn.isEnabled()
    page.remote.open_place(tmp)                                  # a listából vagy a gyors elérésből
    assert _wait(app, lambda: page.up_btn.isEnabled() and page.down_btn.isEnabled())


@pytest.mark.parametrize("mode", ["rows", "details", "grid"])
def test_kijeloles_szokozzel(app, tmp, page, mode):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    folder = os.path.join(tmp, "jelol")
    for n in "abcde":
        _file(f"{folder}/{n}.txt")
    page.local.set_view(mode)
    page.local.open_place(folder)
    root = page.local.model.index(folder)
    assert _wait(app, lambda: [page.local.model.index(i, 0, root).data() for i in range(5)]
                 == [f"{n}.txt" for n in "abcde"])                # betöltődött és sorba is rendezte
    view, key = page.local.view(), Qt.Key
    view.setFocus()

    def names():
        return sorted(os.path.basename(p)[0] for p in page.local.selected())
    page.local.tree.selectionModel().clear()
    view.setCurrentIndex(page.local.model.index(f"{folder}/a.txt"))
    assert names() == ["a"]
    QTest.keyClick(view, key.Key_Space)                           # az elsőt megtartja, és továbblép
    QTest.keyClick(view, key.Key_Space)
    assert names() == ["a", "b"]
    QTest.keyClick(view, key.Key_Right if mode == "grid" else key.Key_Down)   # a c kimarad
    assert names() == ["a", "b"]
    QTest.keyClick(view, key.Key_Space)
    assert names() == ["a", "b", "d"]
    QTest.keyClick(view, key.Key_Home)
    QTest.keyClick(view, key.Key_Space)                           # újra megnyomva leveszi
    assert names() == ["b", "d"]
    QTest.keyClick(view, key.Key_Escape)
    assert names() == []


def test_szabad_hely_a_fejlecben(app, tmp, page, monkeypatch):
    from types import SimpleNamespace as N
    from kapocs import ftp_oldal
    real = os.statvfs
    sizes = {"blocks": 2 * 2**40 // 4096}

    def fake(path):
        if str(path).startswith(tmp):
            return N(f_blocks=sizes["blocks"], f_bavail=500 * 2**30 // 4096, f_frsize=4096)
        return real(path)
    monkeypatch.setattr(ftp_oldal.os, "statvfs", fake)
    page.resize(1900, 760)
    page.local.open_place(tmp)
    assert _wait(app, lambda: page.local._space == (500 * 2**30, 2 * 2**40))
    app.processEvents()
    assert page.local.space.isVisible() and "szabad /" in page.local.space.text()
    assert "Teljes:" in page.local.title.toolTip()
    seen = set()
    for width in range(1900, 620, -20):                           # szűkebb helyen csak a szabad
        page.resize(width, 760)
        app.processEvents()
        if page.local.space.isVisible():
            seen.add(page.local.space.text())
            assert page.local.space.width() >= page.local.space.sizeHint().width() - 1
    assert len(seen) == 2 and any(t.endswith("szabad") for t in seen)
    page.resize(620, 500)                                         # a legkeskenyebben csak a súgóban
    app.processEvents()
    assert page.local.space.isHidden() and "Teljes:" in page.local.title.toolTip()
    sizes["blocks"] = 2**50 // 4096                               # az rclone „nem tudom” értéke
    page.local.refresh()
    assert _wait(app, lambda: page.local._space is None)


def test_masolas_kerdese_es_atnevezes_menet_kozben(app, tmp, page):
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QMessageBox
    from kapocs.elemek import confirm
    from kapocs.utkozes import TransferDialog
    from kapocs.uvegkerdes import GlassConfirm
    left, right = os.path.join(tmp, "bal"), os.path.join(tmp, "jobb")
    for n in ("egy.txt", "ketto.txt", "harom.txt"):
        _file(f"{left}/{n}", n.encode())
    _file(f"{right}/foglalt.txt", b"regi")
    page.local.open_place(left)
    page.remote.open_place(right)
    page.set_active(page.local)
    assert _wait(app, lambda: page.local.model.rowCount(page.local.model.index(left)) == 3)
    seen = []

    def answer(kind, key, text=None):
        def run():
            box = next(w for w in QApplication.topLevelWidgets() if isinstance(w, kind) and w.isVisible())
            if kind is TransferDialog:
                seen.append((box.edit.text(), box.edit.selectedText(), box.yes.isDefault()))
                if text is not None:
                    QTest.keyClicks(box.edit, text)               # a kijelölt rész helyére, a kiterjesztés marad
                QTest.keyClick(box.edit, key)
            else:
                seen.append(next(b for b in (box.yes, box.no) if b.isDefault()).text())
                QTest.keyClick(box, key)
        QTimer.singleShot(100, run)

    def idle():
        """A művelet végén a lista frissül, és a kijelölés megszűnik: azt is meg kell várni."""
        return _wait(app, lambda: not page.ops.busy and "kész" in page.status.text())

    def pick(*names):
        assert _wait(app, lambda: all(page.local.model.index(f"{left}/{n}").isValid() for n in names))
        _pick(page.local, *names)
        assert len(page.local.selected()) == len(names)
        page.status.setText("")
    pick("egy.txt")
    answer(TransferDialog, Qt.Key.Key_Escape)
    page.fkeys["F6"].click()
    assert os.path.exists(f"{left}/egy.txt") and seen == [("egy.txt", "egy", True)]
    pick("egy.txt")
    answer(TransferDialog, Qt.Key.Key_Return, "elso")                # áthelyezés új néven
    page.fkeys["F6"].click()
    assert _wait(app, lambda: os.path.exists(f"{right}/elso.txt")) and idle()
    assert not os.path.exists(f"{left}/egy.txt") and not os.path.exists(f"{right}/egy.txt")
    pick("ketto.txt")
    answer(TransferDialog, Qt.Key.Key_Return)                       # név módosítása nélkül, Enterrel
    page.fkeys["F5"].click()
    assert _wait(app, lambda: os.path.exists(f"{right}/ketto.txt")) and idle()
    assert os.path.exists(f"{left}/ketto.txt")
    pick("ketto.txt")
    answer(TransferDialog, Qt.Key.Key_Return, "foglalt")             # az új név foglalt: rákérdez, nem írja felül

    def refuse():                                                    # lassú gépen később jelenik meg a kérdés
        for w in QApplication.topLevelWidgets():
            if isinstance(w, QMessageBox) and w.isVisible():
                asked.append(w)
                QTest.keyClick(w, Qt.Key.Key_Escape)
                return
        QTimer.singleShot(50, refuse)
    asked = []
    QTimer.singleShot(150, refuse)
    page.fkeys["F5"].click()
    assert len(asked) == 1
    assert open(f"{right}/foglalt.txt").read() == "regi" and sorted(os.listdir(right)) == [
        "elso.txt", "foglalt.txt", "ketto.txt"]
    d = TransferDialog(page, "Átmásolod", f"{left}/ketto.txt", right)
    for bad in ("", "  ", "..", "a/b"):
        d.edit.setText(bad)
        assert not d.yes.isEnabled()
    d.deleteLater()
    seen.clear()
    pick("ketto.txt", "harom.txt")                     # többnél a régi lista, ott is az Igen az alap
    answer(GlassConfirm, Qt.Key.Key_Escape)
    page.fkeys["F6"].click()
    answer(GlassConfirm, Qt.Key.Key_Return)                         # máshol (törlés) marad a Nem
    assert not confirm(page, "Törlöd?") and seen == ["Igen", "Nem"]


def test_f2_atnevezes(app, tmp, page, monkeypatch):
    from kapocs import ftp_oldal
    folder = os.path.join(tmp, "nevek")
    _file(f"{folder}/egy.txt", b"1")
    _file(f"{folder}/ketto.txt", b"2")
    page.local.open_place(folder)
    page.set_active(page.local)
    calls = []
    monkeypatch.setattr(ftp_oldal.FilePanel, "rename", lambda panel, path: calls.append((panel, path)))
    monkeypatch.setattr(page, "bulk_rename", lambda: calls.append("tomeges"))
    page.fkeys["F2"].click()
    assert not calls and "F2" in page.status.text()               # nincs kijelölés
    _pick(page.local, "egy.txt")
    page.fkeys["F2"].click()
    _pick(page.local, "egy.txt", "ketto.txt")
    page.fkeys["F2"].click()
    assert calls == [(page.local, f"{folder}/egy.txt"), "tomeges"]


def test_f2_billentyu_es_a_jobb_klikkes_menu(app, tmp, page, monkeypatch):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from kapocs import ftp_oldal
    folder = os.path.join(tmp, "nevek")
    _file(f"{folder}/egy.txt", b"1")
    _file(f"{folder}/ketto.txt", b"2")
    page.local.open_place(folder)
    page.set_active(page.local)
    calls, labels = [], []
    monkeypatch.setattr(ftp_oldal.FilePanel, "rename", lambda panel, path: calls.append(path))
    monkeypatch.setattr(page, "bulk_rename", lambda: calls.append("tomeges"))

    class Menu(ftp_oldal.QMenu):
        def exec(self, *_):
            action = next(a for a in self.actions() if "tnevezés" in a.text())
            labels.append(action.text())
            action.trigger()
    monkeypatch.setattr(ftp_oldal, "QMenu", Menu)
    page.show()
    page.window().activateWindow()
    view = page.local.view()
    view.setFocus()
    index = page.local.model.index(f"{folder}/egy.txt")
    assert _wait(app, lambda: view.hasFocus() and view.visualRect(index).isValid())
    for names, expected in ((["egy.txt"], f"{folder}/egy.txt"), (["egy.txt", "ketto.txt"], "tomeges")):
        _pick(page.local, *names)
        QTest.keyClick(view, Qt.Key.Key_F2)
        page.local._menu(view.visualRect(index).center())
        assert calls == [expected] * 2
        calls.clear()
    assert labels == ["Átnevezés…\tF2", "Tömeges átnevezés…\tF2"]


def test_nem_csatlakoztatott_szerverre_nem_ment(app, tmp, page):
    """A szerver csatolási mappája kapcsolat nélkül egy üres helyi mappa: oda nem kerülhet kép."""
    mp = os.path.join(tmp, "m", "NAS")
    os.makedirs(mp)
    assert not page._dest_ready(mp) and not page._dest_ready(os.path.join(mp, "Fotók"))
    assert page._dest_ready(tmp)
    assert page.share_link(f"{mp}/a b.jpg") == "sftp://192.168.1.10/a%20b.jpg" and page.share_link(f"{tmp}/x") == ""


def test_masolas_allapota(page):
    page._transfer_stats(dict(verb="Másolás", total=200, done=164, speed=1048576, eta=12, count=4, dest="/x/<b>"))
    text = page.status.text()
    assert "82%" in text and "1,0 MB/s" in text and "12 mp" in text and "&lt;b&gt;" in text
    assert page.bar.value() == 82 and not page.stop_btn.isHidden()
    page.transfer_panel.to_background()
    page._done("✅ Másolás kész (4 elem).")
    assert page.bar.isHidden() and page.status.text().startswith("✅")


def test_kedvencek(tmp, page):
    page.toggle_favorite(tmp)
    assert page.favorites() == [tmp]
    page.toggle_favorite(tmp)
    assert page.favorites() == []


def test_temavaltas(app, page):
    from kapocs.common import is_dark, set_dark
    old = is_dark()
    try:
        for dark in (True, False):
            set_dark(dark)
            page.apply_style()
            app.processEvents()
        assert page.body.styleSheet()
    finally:
        set_dark(old)
        page.apply_style()
