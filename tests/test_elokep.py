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
