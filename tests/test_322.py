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


def test_masolas_gombok_a_megnyitott_mappahoz_igazodnak(app, tmp, page):
    assert not page.remote.showing() and not page.up_btn.isEnabled()
    page.remote.open_place(tmp)                                  # a listából vagy a gyors elérésből
    assert _wait(app, lambda: page.up_btn.isEnabled() and page.down_btn.isEnabled())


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
