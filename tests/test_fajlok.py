"""Fájlkezelő: tömörítés, kibontás, veszélyes archívum, jelszavas és darabolt 7z."""
import os
import shutil
import subprocess
import zipfile

import pytest


def _src(tmp):
    os.makedirs(os.path.join(tmp, "src", "Projekt", "al"))
    open(os.path.join(tmp, "src", "Projekt", "a.txt"), "w").write("hello")
    open(os.path.join(tmp, "src", "Projekt", "al", "b.txt"), "w").write("world")
    return os.path.join(tmp, "src", "Projekt")


@pytest.mark.parametrize("fmt,ext", [("zip", ".zip"), ("tar.gz", ".tar.gz")])
def test_tomorites_es_kibontas(app, tmp, fmt, ext):
    from kapocs.fajlkezelo import make_archive, extract_archive
    src = _src(tmp)
    arc = os.path.join(tmp, "a" + ext)
    make_archive([src], arc, fmt)
    extract_archive(arc, os.path.join(tmp, "ki"))
    assert open(os.path.join(tmp, "ki", "Projekt", "al", "b.txt")).read() == "world"


def test_veszelyes_zip_elutasitva(app, tmp):
    from kapocs.fajlkezelo import extract_archive
    evil = os.path.join(tmp, "evil.zip")
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("../../kitores.txt", "x")
    with pytest.raises(ValueError):
        extract_archive(evil, os.path.join(tmp, "ki"))
    assert not os.path.exists(os.path.join(os.path.dirname(tmp), "kitores.txt"))


def test_darabolt_nevek(app, tmp):
    from kapocs.fajlkezelo import first_volume, archive_stem
    for n in ("film.part01.rar", "film.part02.rar", "doku.7z.001", "doku.7z.002"):
        open(os.path.join(tmp, n), "w").close()
    assert first_volume(os.path.join(tmp, "film.part02.rar")).endswith("film.part01.rar")
    assert first_volume(os.path.join(tmp, "doku.7z.002")).endswith("doku.7z.001")
    assert archive_stem("film.part02.rar") == "film" and archive_stem("x.tar.gz") == "x"


@pytest.mark.skipif(not shutil.which("7z"), reason="nincs 7z")
def test_jelszavas_7z(app, tmp):
    from kapocs.fajlkezelo import extract_archive, PasswordNeeded
    src = _src(tmp)
    arc = os.path.join(tmp, "v.7z")
    subprocess.run(["7z", "a", "-bd", "-ptitok", "-mhe=on", arc, src], check=True, capture_output=True)
    for pw in (None, "rossz"):
        with pytest.raises(PasswordNeeded):
            extract_archive(arc, os.path.join(tmp, "k1"), pw)
    extract_archive(arc, os.path.join(tmp, "k2"), "titok")
    assert os.path.isfile(os.path.join(tmp, "k2", "Projekt", "a.txt"))


def _ops_run(app, ops, paths, dest, move, cancel_at=None):
    import time as _t
    done, pcts, texts = [], [], []
    ops.sig_done.connect(done.append)
    ops.sig_percent.connect(pcts.append)
    ops.sig_progress.connect(texts.append)
    if cancel_at is not None:                      # a másolószálban, determinisztikusan „nyomja meg” a Mégsét
        orig = ops._tick

        def tick(verb, name):
            orig(verb, name)
            if ops._total and ops._done_b * 100 >= cancel_at * ops._total:
                ops.cancel()
        ops._tick = tick
    ops.run(paths, dest, move)
    end = _t.time() + 20
    while not done and _t.time() < end:
        app.processEvents()
        _t.sleep(0.01)
    return done, pcts, texts


def test_masolas_szazalekkal(app, tmp):
    from kapocs.fajlkezelo import FileOps
    src = os.path.join(tmp, "forras")
    os.makedirs(os.path.join(src, "al"))
    open(os.path.join(src, "nagy.bin"), "wb").write(os.urandom(9 * 1024 * 1024))
    open(os.path.join(src, "al", "kicsi.txt"), "w").write("szia")
    dest = os.path.join(tmp, "cel")
    os.makedirs(dest)
    ops = FileOps()
    ops.CHUNK = 1024 * 1024
    done, pcts, texts = _ops_run(app, ops, [src], dest, False)
    assert done and done[0].startswith("✅")
    assert pcts and pcts[-1] == 100 and 0 in pcts
    assert any("Másolás… " in t and "%" in t for t in texts)
    assert open(os.path.join(dest, "forras", "al", "kicsi.txt")).read() == "szia"
    assert os.path.getsize(os.path.join(dest, "forras", "nagy.bin")) == 9 * 1024 * 1024


def test_masolas_megszakitasa(app, tmp, monkeypatch):
    from kapocs.fajlkezelo import FileOps
    monkeypatch.setattr(FileOps, "_same_fs", staticmethod(lambda a, b: False))   # pl. a NAS-ra
    f = os.path.join(tmp, "film.mkv")
    open(f, "wb").write(os.urandom(12 * 1024 * 1024))
    dest = os.path.join(tmp, "cel")
    os.makedirs(dest)
    ops = FileOps()
    ops.CHUNK = 512 * 1024
    done, pcts, _ = _ops_run(app, ops, [f], dest, True, cancel_at=20)   # áthelyezés közben Mégse
    assert done and done[0].startswith("⛔")
    assert os.path.exists(f)                       # az eredeti megmaradt
    assert os.listdir(dest) == []                  # félkész fájl nem maradt


def test_athelyezes_masik_meghajtora(app, tmp, monkeypatch):
    from kapocs.fajlkezelo import FileOps
    monkeypatch.setattr(FileOps, "_same_fs", staticmethod(lambda a, b: False))   # mintha másik lemez lenne
    src = os.path.join(tmp, "mappa")
    os.makedirs(src)
    open(os.path.join(src, "a.txt"), "w").write("x" * 5000)
    dest = os.path.join(tmp, "cel")
    os.makedirs(dest)
    done, pcts, _ = _ops_run(app, FileOps(), [src], dest, True)
    assert done[0].startswith("✅") and pcts[-1] == 100
    assert not os.path.exists(src) and open(os.path.join(dest, "mappa", "a.txt")).read() == "x" * 5000


def test_athelyezes_ugyanazon_a_meghajton_azonnali(app, tmp):
    from kapocs.fajlkezelo import FileOps
    f = os.path.join(tmp, "a.txt")
    open(f, "w").write("x")
    dest = os.path.join(tmp, "cel")
    os.makedirs(dest)
    cancellable = []
    ops = FileOps()
    ops.sig_cancellable.connect(cancellable.append)
    done, pcts, _ = _ops_run(app, ops, [f], dest, True)
    assert done[0].startswith("✅") and os.path.exists(os.path.join(dest, "a.txt"))
    assert cancellable == [False, False] and pcts == []      # átnevezés: nincs csík, nincs Mégse
