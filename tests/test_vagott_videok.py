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


def test_majdnem_egyforma_par_is_latszik():
    """Ugyanakkora és ugyanolyan hosszú, de pár bájt más benne: a tartalom szerinti keresés nem találja, ezért itt a
    helye. A valódi pontos másolat viszont továbbra is csak ott szerepel."""
    from kapocs.vagott_videok import group_cuts
    film = _film(3)
    pair = [_print("jó", film, 600), _print("hibás", dict(list(film.items())[:-1]), 600)]
    rows = group_cuts(pair, exact=[])
    assert [[p["path"] for p, _ in g] for g in rows] == [["hibás", "jó"]]
    assert "nem bájtra egyforma" in rows[0][1][1]
    assert group_cuts(pair, exact=[["jó", "hibás"]]) == []


def test_mintavetel_helye():
    """A mintákkal együtt a film bármelyik részéből kivágott, legalább két és fél perces darabba esik egy teljes minta."""
    from kapocs.vagott_videok import REGION, SAMPLE, STEP, sample_starts
    assert sample_starts(300) == sample_starts(REGION * 1.2) == []
    for duration in (721, 900, 1500.5, 2400, 7200, 20000):
        first = (duration - REGION) / 2
        spans = sorted([(first, first + REGION)] + [(s, s + SAMPLE) for s in sample_starts(duration)])
        assert spans[0][0] >= 0 and spans[-1][1] <= duration
        edges = [0.0] + [x for span in spans for x in span] + [duration]
        assert all(0 <= edges[n + 1] - edges[n] <= STEP for n in range(0, len(edges), 2)), duration


def _sampled(film, duration):
    """Amit egy hosszú filmből beolvas: a közepe és a minták."""
    from kapocs.vagott_videok import REGION, SAMPLE, sample_starts
    first = (duration - REGION) / 2
    spans = sorted([[first, first + REGION]] + [[s, s + SAMPLE] for s in sample_starts(duration)])
    return dict(marks={n: t for n, t in film.items() if any(lo <= t <= hi for lo, hi in spans)}, spans=spans)


def test_hosszu_film_barmelyik_resze():
    from kapocs.vagott_videok import group_cuts, offset_of
    r = random.Random(5)
    film = {r.getrandbits(64): t * 0.7 for t in range(int(2400 / 0.7))}
    logo = {n: t for n, t in film.items() if t < 25}
    full = {**_print("film", {}, 2400), **_sampled(film, 2400)}
    for start in (0, 300, 700, 1500, 2100):                        # a középső tíz perc 900-nál kezdődik
        piece = _print("resz", _cut(film, start, start + 240), 240)
        assert abs(offset_of(full, piece) + start) < 0.1, start
    late = {n: t - 1000 for n, t in film.items() if t >= 1000}     # két hosszú példány: egyik sincs végig beolvasva
    assert abs(offset_of(full, {**_print("vege", {}, 1400), **_sampled(late, 1400)}) + 1000) < 0.1
    other = {r.getrandbits(64): t * 0.7 for t in range(40, int(2400 / 0.7))}
    same_intro = {**_print("masik", {}, 2400), **_sampled({**other, **logo}, 2400)}
    outro = _print("vegen a focim", {**{n: t * .1 for n, t in other.items()}, **{n: t + 600 for n, t in logo.items()}}, 625)
    assert group_cuts([full, same_intro]) == [] and offset_of(outro, full) is None      # közös főcím még nem ugyanaz


def _long_film(ff, tmp):
    """25 perces kis film, és egy részlet az elejéről, amely nem ér bele a középső tíz percbe."""
    ff("-f", "lavfi", "-i", "testsrc2=s=128x72:r=10:d=1500,noise=alls=12:allf=t", "-c:v", "mpeg4", "-g", "50", "-b:v", "150k",
       "file:" + f"{tmp}/hosszu.mp4")
    ff("-i", f"{tmp}/hosszu.mp4", "-t", "300", "-c", "copy", f"{tmp}/eleje.mp4")


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="nincs ffmpeg")
def test_regi_gyorsitotar_bovitese(tmp, monkeypatch):
    """A középső rész már megvolt: csak a mintákat olvassa hozzá, és ugyanaz lesz belőle, mint teljes olvasással."""
    from kapocs import vagott_videok as vv

    def ff(*args):
        subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True, timeout=120)
    _long_film(ff, tmp)
    path = f"{tmp}/hosszu.mp4"
    monkeypatch.setattr(vv, "cache_dir", lambda: tmp)
    fresh = vv.fingerprint(path)
    assert len(fresh["spans"]) > 5 and vv.known(path)
    st = os.stat(path)
    os.remove(vv._cache_path(path, st))
    middle = {n: t for n, t in fresh["marks"].items() if 450 <= t <= 1050}
    earlier = vv._cache_path(path, st, vv.MIDDLE_ONLY)
    vv._save(earlier, dict(duration=fresh["duration"], width=128, height=72), middle)
    assert not vv.known(path)
    asked, probe = [], vv._probe
    monkeypatch.setattr(vv, "_probe", lambda args, p, stop=None: asked.append(args) or probe(args, p, stop))
    grown = vv.fingerprint(path)
    assert grown["marks"].keys() == fresh["marks"].keys() and len(grown["spans"]) == len(fresh["spans"])
    where = next(a[a.index("-read_intervals") + 1] for a in asked if "-read_intervals" in a)
    assert f"%+{vv.REGION}" not in where and vv.known(path) and not os.path.exists(earlier)
    groups, notes, unread = vv.find_cuts([path, f"{tmp}/eleje.mp4"], exact=[])
    assert groups == [[path, f"{tmp}/eleje.mp4"]] and not unread and "20 perccel hamarabb" in notes[f"{tmp}/eleje.mp4"]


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
        assert "már ismert" not in card.status.text()
        ran = []
        monkeypatch.setattr(vv, "_probe", lambda args, path, stop=None: ran.append(os.path.basename(path)) or "")
        search()                                                  # másodszorra a gyorsítótárból
        assert card.tree.topLevelItemCount() == 1 and set(ran) == {"serult.mp4"}
        assert "5 videóból 4 már ismert volt" in card.status.text()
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
