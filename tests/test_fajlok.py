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
