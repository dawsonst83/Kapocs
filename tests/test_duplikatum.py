"""Duplikátumkereső: tartalom szerint, hard link és eltérő tartalom nélkül, a legrégebbi elöl."""
import os
import shutil


def _w(path, data, mtime=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    if mtime:
        os.utime(path, (mtime, mtime))


def test_duplikatumok(tmp):
    from kapocs.duplikatum import find_duplicates, IMAGE_EXT, VIDEO_EXT
    a = os.urandom(200_000)
    b = os.urandom(200_000)                                  # ugyanakkora, de más tartalom
    _w(f"{tmp}/Nyaralas/balaton.mp4", a, 1_600_000_000)
    _w(f"{tmp}/Mentes/masolat.mp4", a)
    _w(f"{tmp}/Mentes/mas.mp4", b)
    os.link(f"{tmp}/Mentes/mas.mp4", f"{tmp}/Mentes/hardlink.mp4")   # ugyanaz a fájl, nem másolat
    _w(f"{tmp}/Nyaralas/jegyzet.txt", a)                     # nem kép/videó
    groups = find_duplicates(tmp, IMAGE_EXT | VIDEO_EXT)
    assert groups == [[f"{tmp}/Nyaralas/balaton.mp4", f"{tmp}/Mentes/masolat.mp4"]]
    # „Minden fájl” módban a .txt is benne van
    allg = find_duplicates(tmp, None, 1)
    assert len(allg) == 1 and len(allg[0]) == 3


def test_vegleges_torles(tmp):
    from kapocs.duplikatum import trash_or_delete
    _w(f"{tmp}/x.jpg", b"123")
    ok, freed, errs = trash_or_delete([f"{tmp}/x.jpg", f"{tmp}/nincs.jpg"], permanent=True)
    assert ok == 1 and freed == 3 and len(errs) == 1 and not os.path.exists(f"{tmp}/x.jpg")


def test_megallitas(tmp):
    import threading
    from kapocs.duplikatum import find_duplicates
    _w(f"{tmp}/a.jpg", b"x" * 10)
    shutil.copy(f"{tmp}/a.jpg", f"{tmp}/b.jpg")
    ev = threading.Event()
    ev.set()
    assert find_duplicates(tmp, None, 1, stop=ev) == []
