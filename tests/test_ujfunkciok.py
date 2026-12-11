"""Új funkciók: kisebb képmásolat küldéshez, tömeges átnevezés, helyfoglalás-elemző, Wake-on-LAN."""
import os
import time


def _img(path, w, h, fmt="PNG", alpha=False):
    from PyQt6.QtGui import QImage, QColor
    img = QImage(w, h, QImage.Format.Format_ARGB32 if alpha else QImage.Format.Format_RGB32)
    img.fill(QColor(30, 120, 200, 128 if alpha else 255))
    assert img.save(path, fmt)


def test_kisebb_kepmasolat(app, tmp):
    from PyQt6.QtGui import QImageReader
    from kapocs.kepkicsi import shrink_image, can_shrink, small_path
    big = os.path.join(tmp, "nyaralas.png")
    _img(big, 4000, 3000, alpha=True)
    out = shrink_image(big)
    assert out == os.path.join(tmp, "nyaralas (kicsi).jpg")
    r = QImageReader(out)
    assert r.format() == b"jpeg" and r.size().width() == 1920 and r.size().height() == 1440
    assert os.path.getsize(out) < os.path.getsize(big)
    assert small_path(big) == os.path.join(tmp, "nyaralas (kicsi 2).jpg")     # nem írja felül
    small = os.path.join(tmp, "ikon.png")
    _img(small, 64, 32)
    assert QImageReader(shrink_image(small)).size().width() == 64          # kicsit nem nagyít
    assert can_shrink(big) and not can_shrink(os.path.join(tmp, "x.txt"))
    open(os.path.join(tmp, "rossz.jpg"), "w").write("nem kép")
    import pytest
    with pytest.raises(ValueError):
        shrink_image(os.path.join(tmp, "rossz.jpg"))


def test_tomeges_atnevezes_terv_es_lanc(tmp):
    from kapocs.atnevezes import plan, apply
    names = ["IMG_10.jpg", "IMG_2.jpg", "IMG_1.jpg"]
    paths = []
    for i, n in enumerate(names):
        p = os.path.join(tmp, n)
        open(p, "w").write(n)
        os.utime(p, (1_700_000_000 + i, 1_700_000_000 + i))
        paths.append(p)
    rows = plan(paths, pattern="Balaton {sorszám}", start=1, digits=2)
    assert [os.path.basename(b) for _a, b, _e in rows] == ["Balaton 01.jpg", "Balaton 02.jpg", "Balaton 03.jpg"]
    assert [os.path.basename(a) for a, _b, _e in rows] == ["IMG_1.jpg", "IMG_2.jpg", "IMG_10.jpg"]  # természetes sorrend
    rows = plan(paths, find="IMG_", replace="kep-", case="upper")
    assert {os.path.basename(b) for _a, b, _e in rows} == {"KEP-1.jpg", "KEP-2.jpg", "KEP-10.jpg"}
    # ütközés: két fájl ugyanarra a névre → hibás, nem nevez át
    rows = plan(paths, pattern="ugyanaz")
    assert sum(1 for *_x, e in rows if e) == 2 and apply(rows)
    assert sorted(os.listdir(tmp)) == sorted(names)
    # lánc: 1→2, 2→3 (egymás nevét veszik fel) – két lépésben nem írják felül egymást
    seq = [os.path.join(tmp, n) for n in ("IMG_1.jpg", "IMG_2.jpg")]
    rows = [(seq[0], seq[1], ""), (seq[1], os.path.join(tmp, "IMG_3.jpg"), "")]
    assert apply(rows) == []
    assert open(os.path.join(tmp, "IMG_2.jpg")).read() == "IMG_1.jpg"
    assert open(os.path.join(tmp, "IMG_3.jpg")).read() == "IMG_2.jpg"
    # meglévő, nem érintett fájl neve: hiba
    rows = plan([os.path.join(tmp, "IMG_10.jpg")], pattern="IMG_3")
    assert rows[0][2] == "már van ilyen nevű fájl"
    assert "hibás" in plan([os.path.join(tmp, "IMG_10.jpg")], find="(", regex=True)[0][2]


def test_tomeges_atnevezes_ablak(app, tmp):
    from kapocs.atnevezes import BulkRenameDialog
    ps = []
    for n in ("b.txt", "a.txt"):
        ps.append(os.path.join(tmp, n))
        open(ps[-1], "w").close()
    d = BulkRenameDialog(ps)
    assert not d.ok.isEnabled()                      # nincs változás
    d.pattern.setText("Jegyzet {sorszám}")
    assert d.ok.isEnabled() and d.table.item(0, 1).text() == "Jegyzet 001.txt"
    d.pattern.setText("")                            # üres minta: {név}
    d.find.setText("a")
    d.repl.setText("b")                              # a.txt → b.txt ütközik b.txt-vel
    assert not d.ok.isEnabled() and "hibás" in d.info.text()
    d.find.setText("")
    d.pattern.setText("{név} {sorszám}")
    d.accept()
    assert sorted(os.listdir(tmp)) == ["a 001.txt", "b 002.txt"]


def test_helyfoglalas_osszesites(tmp):
    from kapocs.helyfoglalas import scan, children
    os.makedirs(os.path.join(tmp, "a", "b"))
    os.makedirs(os.path.join(tmp, "c"))
    with open(os.path.join(tmp, "a", "b", "nagy.bin"), "wb") as f:
        f.write(os.urandom(300_000))
    with open(os.path.join(tmp, "c", "kozepes.bin"), "wb") as f:
        f.write(os.urandom(100_000))
    with open(os.path.join(tmp, "kicsi.txt"), "w") as f:
        f.write("x")
    os.link(os.path.join(tmp, "a", "b", "nagy.bin"), os.path.join(tmp, "c", "ugyanaz.bin"))
    sizes, files, total = scan(tmp, skip=set())
    a, c = sizes[os.path.join(tmp, "a")], sizes[os.path.join(tmp, "c")]
    assert a >= 300_000 and sizes[os.path.join(tmp, "a", "b")] == a
    assert 100_000 <= c < 300_000                       # a hard link egyszer számít
    assert total == sizes[tmp]
    assert files[0][1].endswith("nagy.bin") and len(files) == 3
    kids = children(tmp, sizes)
    assert [os.path.basename(p) for _s, p, _d in kids][:2] == ["a", "c"]
    assert kids[0][2] is True and kids[-1][2] is False
    assert scan(tmp, stop=lambda: True, skip=set()) == ({}, [], 0)


def test_helyfoglalas_ablak(app, tmp):
    from PyQt6.QtCore import QCoreApplication
    from kapocs.helyfoglalas import UsageDialog
    os.makedirs(os.path.join(tmp, "mappa"))
    with open(os.path.join(tmp, "mappa", "f.bin"), "wb") as f:
        f.write(b"x" * 50_000)
    dlg = UsageDialog(tmp)
    end = time.time() + 10
    while not dlg.sizes and time.time() < end:
        QCoreApplication.processEvents()
        time.sleep(0.01)
    assert dlg.tree.topLevelItemCount() == 1 and dlg.files.topLevelItemCount() == 1
    assert not dlg.back_btn.isEnabled()
    dlg._activated(dlg.tree.topLevelItem(0))
    assert dlg.cur == os.path.join(tmp, "mappa") and dlg.back_btn.isEnabled()
    assert dlg.tree.topLevelItem(0).text(0) == "f.bin"
    dlg.go_up()
    assert dlg.cur == tmp
    dlg.close()


def test_wake_on_lan(tmp, monkeypatch):
    from kapocs import ebresztes as e
    monkeypatch.setenv("XDG_CONFIG_HOME", os.path.join(tmp, "cfg"))
    e._reset_cache()
    arp = ("IP address       HW type     Flags       HW address            Mask     Device\n"
           "192.168.1.20     0x1         0x2         AA:bb:cc:00:11:22     *        eth0\n"
           "192.168.1.30     0x1         0x0         00:00:00:00:00:00     *        eth0\n")
    assert e.parse_arp(arp) == {"192.168.1.20": "aa:bb:cc:00:11:22"}
    assert e.normalize_mac("AA-BB-CC-00-11-22") == "aa:bb:cc:00:11:22"
    assert e.normalize_mac("aabb.cc00.1122") == "aa:bb:cc:00:11:22"
    assert e.normalize_mac("ff:ff:ff:ff:ff:ff") == "" and e.normalize_mac("12:34") == ""
    pkt = e.magic_packet("aa:bb:cc:00:11:22")
    assert len(pkt) == 102 and pkt[:6] == b"\xff" * 6 and pkt[6:12] == bytes.fromhex("aabbcc001122")
    assert e.learn("192.168.1.20", arp=e.parse_arp(arp)) == "aa:bb:cc:00:11:22"
    assert e.learn("192.168.1.99", arp=e.parse_arp(arp)) == ""
    e._reset_cache()                                          # a fájlból olvassa vissza
    assert e.mac_for("192.168.1.20") == "aa:bb:cc:00:11:22"
    assert not e.remember("192.168.1.20", "aa:bb:cc:00:11:22")   # nem változott: nem ír
    sent, checks = [], iter([False, False, True])
    monkeypatch.setattr(e, "send_magic", lambda mac, host="": sent.append(mac) or 2)
    monkeypatch.setattr(e.time, "sleep", lambda s: None)
    assert e.wake("192.168.1.20", 445, check=lambda h, p: next(checks)) == ""
    assert sent == ["aa:bb:cc:00:11:22"]
    assert "MAC-címét" in e.wake("ismeretlen.local", 445, check=lambda h, p: True)
    clock = iter(range(0, 10_000, 50))
    monkeypatch.setattr(e.time, "monotonic", lambda: next(clock))
    assert "sem válaszolt" in e.wake("192.168.1.20", 445, wait=120, check=lambda h, p: False)
    e._reset_cache()


def test_telefon_a_ketpaneles_nezetben(app, tmp, monkeypatch):
    from kapocs import ftp_oldal
    phone = os.path.join(tmp, "telefon")
    inner = os.path.join(phone, "storage", "emulated", "0")
    os.makedirs(inner)

    class Kdc:
        mounted = False

        def sftp_devices(self):
            return [("abc", "Pixel")]

        def sftp_mount(self, did):
            Kdc.mounted = True

        def sftp_status(self, did):
            return dict(mounted=Kdc.mounted, point=phone if Kdc.mounted else "",
                        dirs={inner: "Belső tárhely"} if Kdc.mounted else {}, error="")

    class Ctrl:
        kdc = Kdc()
        window = None
    page = ftp_oldal.FtpPage(Ctrl(), servers_file=os.path.join(tmp, "s.json"), mount_root=os.path.join(tmp, "m"))
    names = [n for n, _p, _r in page.places()]
    assert "📱 Pixel – csatolás…" in names
    i = names.index("📱 Pixel – csatolás…")
    page.remote._place_chosen(i)                            # csatolja, aztán megnyitja
    assert page.busy
    page._phone_poll()
    assert not page.busy and page.remote.current() == inner and page.remote.root == phone
    assert ("📱 Pixel", inner, phone) in page.places()
    page.close()
