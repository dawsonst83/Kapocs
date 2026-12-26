"""Előképek a fájlkezelőben: kép kicsinyítése, a közös bélyegkép-tár használata, betöltés háttérben."""
import os
import time


def _png(path, w=1200, h=800, color=0xFF3366CC):
    from PyQt6.QtGui import QImage
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(color)
    assert img.save(path)


def test_kep_eloképe(app, tmp):
    from kapocs.elokep import make_thumb, SIZE, kind_of
    p = os.path.join(tmp, "foto.jpg")
    _png(p.replace(".jpg", ".png"))
    os.rename(p.replace(".jpg", ".png"), p)
    img = make_thumb(p)
    assert img is not None and max(img.width(), img.height()) == SIZE and img.width() > img.height()
    assert kind_of("a/b/Film.MKV") == "video" and kind_of("x.pdf") == ""


def test_kozos_tar_elonyben(app, tmp, monkeypatch):
    """Ha a Dolphin/Nemo már elkészítette (~/.cache/thumbnails), azt használja."""
    from kapocs import elokep
    monkeypatch.setenv("XDG_CACHE_HOME", os.path.join(tmp, "cache"))
    p = os.path.join(tmp, "film.mp4")
    open(p, "wb").write(b"nem igazi video")
    t = elokep.shared_thumb_paths(p)[0]
    os.makedirs(os.path.dirname(t))
    _png(t, 256, 144, 0xFF00AA00)
    img = elokep.make_thumb(p)
    assert img is not None and (img.width(), img.height()) == (256, 144)


def test_betolto_hatterben(app, tmp):
    from kapocs.elokep import ThumbLoader
    p = os.path.join(tmp, "kep.png")
    _png(p)
    ld = ThumbLoader()
    got = []
    ld.ready.connect(got.append)
    assert ld.get(p) is None                       # még nincs kész: háttérben készül
    end = time.time() + 10
    while not got and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    assert got == [p] and ld.get(p) is not None
    assert ld.get(os.path.join(tmp, "nincs.png")) is None
    ld.shutdown()


def test_fajlmodell_elokeppel(app, tmp):
    from kapocs.fajlkezelo import HuFileModel
    from kapocs.elokep import ThumbLoader
    from PyQt6.QtCore import Qt
    p = os.path.join(tmp, "kep.png")
    _png(p)
    m = HuFileModel()
    m.setRootPath(tmp)
    ld = ThumbLoader()
    m.set_thumbs(ld)
    changed = []
    m.dataChanged.connect(lambda a, b, roles: changed.append(a))
    end = time.time() + 10
    while time.time() < end:
        app.processEvents()
        idx = m.index(p)
        if idx.isValid():
            m.data(idx, Qt.ItemDataRole.DecorationRole)
        if changed:
            break
        time.sleep(0.01)
    assert changed and ld.known(p)
    ic = m.data(m.index(p), Qt.ItemDataRole.DecorationRole)
    assert ic is ld.get(p)
    ld.shutdown()


def test_video_eloképe(app, tmp, monkeypatch):
    import shutil
    import subprocess
    import pytest
    from kapocs.elokep import make_thumb
    if not shutil.which("ffmpeg"):
        pytest.skip("nincs ffmpeg")
    p = os.path.join(tmp, "proba.mp4")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=10",
                    "-t", "12", "-y", p], check=True)
    monkeypatch.setenv("XDG_CACHE_HOME", os.path.join(tmp, "cache"))
    img = make_thumb(p)
    assert img is not None and img.width() > img.height()


def test_kozos_tar_uri_zarojeles_nevnel(tmp):
    """A Dolphin / GLib a ( ) , + karaktereket nem %-kódolja az URI-ban: ugyanígy kell hashelni."""
    import hashlib
    from kapocs.elokep import shared_thumb_paths
    p = os.path.join(tmp, "Fotó (1), a+b.jpg")
    open(p, "w").close()
    real = os.path.realpath(p)
    want = "file://" + real.replace(" ", "%20").replace("ó", "%C3%B3")
    assert "(" in want and "%28" not in want
    h = hashlib.md5(want.encode()).hexdigest()
    assert os.path.basename(shared_thumb_paths(p)[0]) == h + ".png"


def test_elokep_sorrend_lifo_es_mappavaltas(app):
    """A legutóbb kért (most látható) előkép készül először; mappaváltáskor a várakozók kimaradnak."""
    from kapocs.elokep import ThumbLoader
    t = ThumbLoader(workers=1)
    started = []
    t.pool.submit = lambda fn, path: started.append(path)
    for i in range(5):
        t.get(f"/x/{i}.jpg")
    assert started == ["/x/0.jpg"]                      # egy szál: az első rögtön indul
    t._finish("/x/0.jpg", None)
    assert started[-1] == "/x/4.jpg"                    # utána a legutóbb kért
    t.clear_pending()
    t._finish("/x/4.jpg", None)
    assert started == ["/x/0.jpg", "/x/4.jpg"]          # a többi elmaradt
    t.get("/y/a.jpg")
    assert started[-1] == "/y/a.jpg"
    assert "/y/a.jpg" in t.pending
    t.shutdown()


def test_apro_kep_vaszna(app):
    from PyQt6.QtGui import QImage
    from kapocs.elokep import to_square
    img = QImage(32, 32, QImage.Format.Format_ARGB32)
    img.fill(0xFF336699)
    out = to_square(img)
    assert out.width() == out.height() == 64


def test_bélyegkép_tisztitas_a_kapocs_sajatjat_is(tmp, monkeypatch):
    from kapocs import tisztitas as t
    cache = os.path.join(tmp, "cache")
    for d in ("thumbnails/large", "kapocs/elokep", "kapocs/elonezet", "kapocs/QtWebEngine"):
        os.makedirs(os.path.join(cache, d))
        open(os.path.join(cache, d, "f"), "w").write("x" * 100)
    monkeypatch.setenv("XDG_CACHE_HOME", cache)
    t.clean_home({"thumbs"}, {})
    assert os.listdir(os.path.join(cache, "kapocs", "elokep")) == []
    assert os.listdir(os.path.join(cache, "kapocs", "elonezet")) == []
    assert os.path.exists(os.path.join(cache, "kapocs", "QtWebEngine", "f"))      # a többi marad


def test_temaikon_nem_nyomja_el_az_elokepet(app, tmp, monkeypatch):
    """KDE-n a témaikon (image-png) mindig van: az előkép mégis előtte jön."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QIcon, QPixmap
    from PyQt6.QtGui import QFileSystemModel
    from kapocs.fajlkezelo import HuFileModel
    from kapocs.elokep import ThumbLoader
    p = os.path.join(tmp, "kep.png")
    _png(p)
    pm = QPixmap(16, 16)
    pm.fill()
    theme = QIcon(pm)                                   # mint egy témaikon: nem üres, van mérete
    orig = QFileSystemModel.data
    monkeypatch.setattr(QFileSystemModel, "data", lambda self, idx, role=Qt.ItemDataRole.DisplayRole:
                        theme if role == Qt.ItemDataRole.DecorationRole else orig(self, idx, role))
    m = HuFileModel()
    m.setRootPath(tmp)
    ld = ThumbLoader()
    m.set_thumbs(ld)
    end = time.time() + 10
    while time.time() < end and not ld.known(p):
        app.processEvents()
        idx = m.index(p)
        if idx.isValid():
            m.data(idx, Qt.ItemDataRole.DecorationRole)
        time.sleep(0.01)
    assert m.data(m.index(p), Qt.ItemDataRole.DecorationRole) is ld.get(p)
    ld.shutdown()


def test_kicsomagolas_kozben_kert_elokep_utolag_elkeszul(app, tmp, monkeypatch):
    """A félkész fájlból nem lesz előkép; ha a fájl elkészült, magától meg kell jönnie."""
    from kapocs import elokep
    monkeypatch.setattr(elokep, "RECHECK", 0.3)
    full = os.path.join(tmp, "teljes.png")
    _png(full)
    with open(full, "rb") as f:
        data = f.read()
    path = os.path.join(tmp, "kep.png")
    loader, got = elokep.ThumbLoader(), []
    loader.ready.connect(got.append)

    def wait(check, limit=10):
        end = time.time() + limit
        while not check() and time.time() < end:
            app.processEvents()
            time.sleep(0.01)
        return check()

    with open(path, "wb") as f:
        f.write(data[:20])
        f.flush()
        loader.get(path)
        assert wait(lambda: loader.known(path)) and loader.get(path) is None and path in loader.watched
        f.write(data[20:])
    os.utime(path, (1_600_000_000, 1_600_000_000))   # a kicsomagoló visszaállítja az eredeti, régi dátumot
    assert wait(lambda: got == [path]) and loader.get(path) is not None
    # mappaváltás után a még figyelt, sikertelen előkép nem marad „nem készíthető”
    bad = os.path.join(tmp, "csonka.png")
    with open(bad, "wb") as f:
        f.write(data[:20])
    loader.get(bad)
    assert wait(lambda: loader.known(bad))
    loader.clear_pending()
    assert not loader.known(bad) and not loader.watched
    loader.shutdown()
