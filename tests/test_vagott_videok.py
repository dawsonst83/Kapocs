"""Másképp vágott videók keresése: ugyanaz a felvétel más elejével és végével."""
import os
import random
import shutil
import subprocess
import threading
import time

import pytest


def _print(name, marks, duration, size=1000):
    return dict(path=name, size=size, duration=duration, width=1920, height=1080, marks=marks)


def _film(seed, seconds=600):
    r = random.Random(seed)
    return {r.getrandbits(64): float(t) for t in range(0, seconds, 2)}


def _cut(film, start, end):
    return {n: t - start for n, t in film.items() if start <= t <= end}


def test_parok_es_kulonbseg():
    from kapocs.vagott_videok import group_cuts, offset_of
    film, other = _film(1), _film(2)
    full = _print("teljes", film, 600, 900)
    cut = _print("vagott", _cut(film, 20, 535), 515, 700)
    copy = _print("masolat", dict(film), 600, 900)
    intro = dict(_cut(film, 0, 40))                                # csak a főcímük közös
    episode = _print("masik resz", {**{n: t + 60 for n, t in other.items()}, **intro}, 660)
    groups = group_cuts([cut, full, copy, episode, _print("mas", other, 600)])
    by_names = [[p["path"] for p, _ in rows] for rows in groups]
    assert ["teljes", "vagott"] in by_names                        # a pontos másolat kimarad, a főcím nem számít
    assert not any("masik resz" in g and "teljes" in g for g in by_names)
    note = dict((p["path"], n) for rows in groups for p, n in rows)
    assert note["vagott"] == "8:35 · 1920×1080 · 20 mp-cel később kezdődik, 1 perc 5 mp-cel hamarabb ér véget"
    assert "a leghosszabb" in note["teljes"]
    assert offset_of(full, _print("x", {}, 10)) is None


def test_egy_fajl_csak_egy_csoportban():
    from kapocs.duplikatum import KINDS, merge_groups
    notes = {"a": "a leghosszabb", "c": "vágott"}
    groups = merge_groups([["b", "a"], ["x", "y"]], [["a", "c"]], notes)
    assert groups == [["a", "b", "c"], ["x", "y"]] and notes["b"] == "pontos másolat: a" and "x" not in notes
    assert [k[0] for k in KINDS][:2] == ["Képek", "Videók"]


def test_csomagok_olvasasa():
    from kapocs.vagott_videok import parse_packets
    a, b, c = "00" * 16, "f1" * 16, "0a" * 16
    text = "\n".join([f"10.0,10.0,5000,K_,MD5:{b}", f"N/A,11.0,900,__,MD5:{a}", f"12.0,12.0,50,K_,MD5:{c}",
                      f"13.0,13.0,900,__,MD5:{'e2' * 16}", "szemét", f"rossz,,x,K_,MD5:{c}"])
    assert parse_packets(text, 1.0) == {int(b[:16], 16): 9.0, int(a[:16], 16): 10.0}
    assert len(parse_packets(f"10,10,5000,K__,MD5:{b.upper()},\n11,11,900,___,MD5:{a},,")) == 2     # újabb ffmpeg
    assert parse_packets(f"1,1,900,K_,MD5:{b}\n2,2,900,K_,MD5:{b}") == {}      # ismétlődő kép nem jellemző


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="nincs ffmpeg")
def test_valodi_videokkal_es_a_kartyan(shared_ctrl, app, tmp, monkeypatch):
    from PyQt6.QtCore import Qt
    from kapocs import duplikatum, vagott_videok as vv
    full = os.path.join(tmp, "-teljes film.mp4")                  # kötőjellel kezdődő név sem zavarja meg

    def ff(*args):
        subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True, timeout=120)
    ff("-f", "lavfi", "-i", "testsrc2=s=320x180:r=25:d=90,noise=alls=12:allf=t", "-c:v", "mpeg4", "-g", "25",
       "-b:v", "800k", "file:" + full)
    ff("-ss", "10", "-i", "file:" + full, "-t", "60", "-c", "copy", f"{tmp}/vagott.mkv")
    ff("-f", "lavfi", "-i", "testsrc2=s=320x180:r=25:d=70,noise=alls=12:allf=t:all_seed=7,hue=h=90", "-c:v", "mpeg4",
       "-b:v", "800k", f"{tmp}/masik.mp4")
    with open(f"{tmp}/serult.mp4", "wb") as f:
        f.write(b"nem video")
    monkeypatch.setattr(duplikatum, "load_thumb", lambda p: None)
    card = shared_ctrl.window.clean_page.dup
    card.path.setText(tmp)
    shutil.copy(full, f"{tmp}/masolat.mp4")
    card.kind.setCurrentText("Videók")

    def search():
        card.start()
        end = time.monotonic() + 60
        while not card.go.isEnabled() and time.monotonic() < end:
            app.processEvents()
            time.sleep(0.01)
    try:
        search()
        assert card.tree.topLevelItemCount() == 1                  # az egyforma és a vágott egy csoportban van
        top = card.tree.topLevelItem(0)
        rows = [top.child(i) for i in range(top.childCount())]
        assert [r.data(0, Qt.ItemDataRole.UserRole) for r in rows] [:1] + [f"{tmp}/vagott.mkv"] == [
            rows[0].data(0, Qt.ItemDataRole.UserRole), rows[2].data(0, Qt.ItemDataRole.UserRole)]
        assert all(r.checkState(0) == Qt.CheckState.Unchecked for r in rows) and not card._checked()
        assert "10 mp-cel később kezdődik" in rows[2].text(0) and "20 mp-cel hamarabb" in rows[2].text(0)
        assert {rows[0].data(0, Qt.ItemDataRole.UserRole), rows[1].data(0, Qt.ItemDataRole.UserRole)} == {
            full, f"{tmp}/masolat.mp4"} and "pontos másolat" in rows[1].text(0)
        assert "nincs kijelölve" in card.status.text() and "1 videót nem sikerült" in card.status.text()
        ran = []
        monkeypatch.setattr(vv, "_probe", lambda args, path, stop=None: ran.append(os.path.basename(path)) or "")
        search()                                                  # másodszorra a gyorsítótárból
        assert card.tree.topLevelItemCount() == 1 and set(ran) == {"serult.mp4"}
        def broken(*_a):
            raise OSError("próba")
        with monkeypatch.context() as m:
            m.setattr(vv, "find_cuts", broken)                    # hibánál sem marad örökre „futó” állapotban
            search()
        assert "hibával leállt" in card.status.text() and card.go.isEnabled()
        card.error = ""
        stop = threading.Event()
        stop.set()
        assert vv.find_cuts([full], stop=stop) == ([], {}, 0)
    finally:
        card.kind.setCurrentIndex(0)
        card.notes = {}
        card.tree.clear()
        card.tree.hide()
        card.actions.hide()
        card.build_gallery()
