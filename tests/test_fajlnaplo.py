"""Az üveghatások adatai: hőtérkép, tegnapi utókép, szinkronpulzus (fajlnaplo.py)."""
import json
import os
import threading
import time
from types import SimpleNamespace

import pytest
from PyQt6.QtTest import QTest

from kapocs import extra_uveg, fajlkezelo, fajlnaplo
from test_fajlmozgas import move, picture
from test_fajlpanelek import choose, folders, page, shot, wait  # noqa: F401
from test_fajluveg import changed, lab  # noqa: F401

DAY = 86400


def traces(tmp_path, *on):
    return fajlnaplo.Traces(SimpleNamespace(on=lambda key: key in on), str(tmp_path / "adat" / "nyomok.json"))


@pytest.fixture(autouse=True)
def tiszta(request):
    """Ne maradjon adat a következő próbának."""
    yield
    if os.path.exists(fajlnaplo.STORE):
        os.remove(fajlnaplo.STORE)


def test_hasznalat_szamitasa(tmp_path, monkeypatch):
    log = traces(tmp_path, "fHeat")
    assert log.heat("/a/b") == 0
    for _ in range(5):
        log.opened("/a/b/")
    assert log.heat("/a/b") > .75 and log.heat("/a/c") == 0
    text = open(log.store, encoding="utf-8").read()
    assert "/a/b" not in text and os.stat(log.store).st_mode & 0o777 == 0o600    # az útvonal nem olvasható ki
    assert traces(tmp_path).heat("/a/b") == pytest.approx(log.heat("/a/b"), abs=.01)
    log.renamed([("/a/b", "/a/új")])
    assert log.heat("/a/b") == 0 and log.heat("/a/új") > .75
    real = time.time
    monkeypatch.setattr(fajlnaplo.time, "time", lambda: real() + 60 * DAY)
    assert log.heat("/a/új") < .05                                              # idővel kihűl
    monkeypatch.undo()
    for n in range(fajlnaplo.MOST + 20):
        log.heats[str(n)] = [.001, time.time()]
    log.opened("/a/új")
    assert len(log.heats) == fajlnaplo.MOST and log.heat("/a/új") > .75


def test_kikapcsolva_nem_gyujt(tmp_path, shared_ctrl):
    off = traces(tmp_path)
    off.opened("/a/b")
    off.renamed([("/a/b", "/a/c")])
    assert not off.heats and not off.names and not os.path.exists(off.store)
    log, st = traces(tmp_path, "fHeat", "fStamp"), shared_ctrl.settings
    log.opened("/a/b")
    log.renamed([("/a/c", "/a/d")])
    old = st.value(extra_uveg.KEY)
    try:
        st.setValue(extra_uveg.KEY, json.dumps({"on": ["fStamp"], "sound": False}))
        log.tidy(st)
        assert not log.heats and log.names                                      # csak a kikapcsolté törlődik
        st.setValue(extra_uveg.KEY, json.dumps({"on": [], "sound": False}))
        log.tidy(st)
        assert not log.names and not os.path.exists(log.store)
    finally:
        st.remove(extra_uveg.KEY) if old is None else st.setValue(extra_uveg.KEY, old)


def test_serult_adat(tmp_path):
    os.makedirs(tmp_path / "adat")
    for text in ("nem json", "[]", '{"heat": {"a": 3}, "names": {}}', '{"heat": {}}', '{"heat": {"a": []}, "names": {}}'):
        (tmp_path / "adat" / "nyomok.json").write_text(text)
        log = traces(tmp_path, "fHeat")
        assert log.heats == {} and log.names == {}


def test_tegnapi_nev(tmp_path, monkeypatch):
    log = traces(tmp_path, "fStamp")
    log.renamed([("/m/egy.txt", "/m/kettő.txt")])
    log.renamed([("/m/kettő.txt", "/m/három.txt")])
    assert log.yesterday("/m/három.txt") == "egy.txt" and not log.yesterday("/m/kettő.txt")
    log.renamed([("/m/három.txt", "/m/egy.txt")])                               # visszakapta a nevét
    assert not log.names
    log.renamed([("/m/a", "/m/b"), ("/m/b", "/m/a")])                           # névcsere
    assert log.yesterday("/m/b") == "a" and log.yesterday("/m/a") == "b"
    log.names["/m/b"][1] -= 3 * DAY
    assert not log.yesterday("/m/b") and log.yesterday("/m/a") == "b"
    log.renamed([("/m/x", "/m/y")])
    assert "/m/b" not in log.names                                              # a régiek kiesnek


def test_hoterkep_latszik(lab):  # noqa: F811
    page = lab.page  # noqa: F811
    move(page, None)
    stamp = time.time() - 200 * DAY
    os.utime(lab.path("Számtan"), (stamp, stamp))
    assert wait(lambda: page.glass.info(page.model.index(lab.path("Számtan"))).changed < time.time() - 100 * DAY or page.glass._forget())
    plain, cool = lab(), lab("fHeat")
    assert changed(plain, cool, lab.cell("Számtan")) and not changed(plain, cool, lab.cell("adat.bin"))
    for _ in range(4):
        page.traces.opened(lab.path("adat.bin"))
        page.traces.opened(lab.path("táj.png"))
    warm = lab("fHeat")
    shot(page, "70_hoterkep")
    for name in ("adat.bin", "táj.png"):
        center = page.glass.icon_box(page.model.index(lab.path(name))).center()
        assert warm.pixelColor(center).red() > plain.pixelColor(center).red() or changed(plain, warm, lab.cell(name))
    page._open_path(lab.path("Projekt"))
    assert page.traces.heat(lab.path("Projekt")) > 0
    page._open_path(lab.path("Projekt"))


def test_atnevezes_utan_latszik(lab, monkeypatch):  # noqa: F811
    page, scenes = lab.page, lab.page.fx.scenes  # noqa: F811
    lab("fStamp")
    choose(page, "jegyzet.txt")
    monkeypatch.setattr(fajlkezelo, "ask_name", lambda *a, **k: ("napló.txt", True))
    page.rename()
    assert page.traces.yesterday(lab.path("napló.txt")) == "jegyzet.txt"
    assert wait(lambda: lab.cell("napló.txt").isValid() and page.icons.indexAt(lab.cell("napló.txt").center()).data() == "napló.txt")
    move(page, None)
    move(page, lab.cell("napló.txt").center())
    assert wait(lambda: scenes.stamps)
    assert scenes.stamps[0][0] == "tegnap: jegyzet.txt"
    QTest.qWait(600)
    shot(page, "71_tegnapi")
    assert wait(lambda: not scenes.active() and not page.fx.isVisible())
    move(page, None)
    move(page, lab.cell("napló.txt").center())
    QTest.qWait(250)
    assert not scenes.stamps                                                    # nem villog folyton
    move(page, None)
    monkeypatch.setattr("kapocs.fajleszkozok.confirm", lambda *a, **k: True)
    page.tools.revert()
    assert os.path.exists(lab.path("jegyzet.txt")) and not page.traces.names    # visszavonva nincs mit mutatni


@pytest.mark.parametrize("dust", [True, False])
def test_fajlmuveletnel_nincs_regi_hatas(lab, folders, shared_ctrl, monkeypatch, dust):  # noqa: F811
    """Másolás, várakozás és csomagolás közben sem gyűrű, sem megtelő névsáv: kikapcsolt porhatásnál sem jön vissza."""
    page, sync, ops, fill = lab.page, lab.page.sync, lab.page.ops, lab.page.fill  # noqa: F811
    shared_ctrl.settings.setValue("opt/move_dust", dust)
    move(page, None)
    plain, gate, percents = lab("fSync", "fLoad"), threading.Event(), []
    real = ops._copy_file
    monkeypatch.setattr(ops, "_copy_file", lambda *a: gate.wait(10) and real(*a))
    ops.sig_percent.connect(percents.append)
    try:
        ops.run([lab.path("adat.bin")], folders.right, False)
        ops.run([lab.path("jegyzet.txt")], os.path.join(folders.right, "Mentés"), False)
        assert wait(lambda: ops.busy and ops.queued)
        QTest.qWait(200)
        assert not sync.states and not sync.timer.isActive() and not fill.loads
        busy = picture(page)
        assert not any(changed(plain, busy, lab.cell(name)) for name in ("adat.bin", "jegyzet.txt", "Projekt"))
        gate.set()
        assert wait(lambda: not ops.busy)
        percents.clear()
        ops.compress([lab.path("adat.bin")], lab.path("csomag.zip"), "zip")
        assert wait(lambda: percents and not ops.busy and os.path.exists(lab.path("csomag.zip")))
        assert not sync.states and not fill.loads
    finally:
        gate.set()
        ops.sig_percent.disconnect(percents.append)
        shared_ctrl.settings.remove("opt/move_dust")


def test_szinkron_letoltesbol(lab):  # noqa: F811
    page, sync = lab.page, lab.page.sync  # noqa: F811
    lab("fSync")
    item = SimpleNamespace(state="queued", part=lab.path("adat.bin"), path=lab.path("film.mp4"), total=0, done=0)
    old, sync.downloads = sync.downloads, SimpleNamespace(items=[item])
    try:
        sync._downloaded(item)
        assert sync.states == {lab.path("adat.bin"): "wait"}
        item.state = "running"
        sync._downloaded(item)
        assert sync.states == {lab.path("adat.bin"): "move"}
        item.state = "done"
        sync._downloaded(item)
        assert sync.states == {lab.path("film.mp4"): "done"}
        lab()
        assert wait(lambda: not sync.states and not sync.timer.isActive())      # kikapcsolva eltűnik
        item.state = "running"
        sync._downloaded(item)
        assert not sync.states
    finally:
        sync.downloads = old
        sync.refresh()


def test_minden_hatas_egyutt(lab):  # noqa: F811
    """Mind a 61 hatás bekapcsolva: hiba nélkül rajzol, és gyors marad."""
    page, html = lab.page, extra_uveg.PAGE.read_text(encoding="utf-8")  # noqa: F811
    assert len(extra_uveg.LIVE) == len(set(extra_uveg.LIVE)) == 61 and all(f'id="{key}"' in html for key in extra_uveg.LIVE)
    for n in range(160):
        with open(lab.path(f"fájl {n:03}.{('pdf', 'txt', 'mp3', 'zip')[n % 4]}"), "wb") as f:
            f.write(b"x" * n * 900)
    assert wait(lambda: page.model.rowCount(page.icons.rootIndex()) == 165)
    lab(*extra_uveg.LIVE, pause=400)
    page.glass.material.moved = time.monotonic()
    page.glass.motion.blow()
    times = []
    for _ in range(15):
        page.glass.motion.wind = time.monotonic() - .5
        start = time.perf_counter()
        picture(page)
        times.append((time.perf_counter() - start) * 1000)
    shot(page, "74_mind")
    print(f"egy kirajzolás minden hatással: {sorted(times)[7]:.1f} ms")
    move(page, lab.cell("Projekt").center())
    page.go(lab.path("Projekt"))
    page.up()
    QTest.qWait(400)
    move(page, None)


def test_utem_a_gephez_igazodik(lab):  # noqa: F811
    glass = lab.page.glass
    glass.cost = 2.0
    assert glass.pace(True) == 33 and glass.pace(False) == 90
    glass.cost = 60.0
    assert glass.pace(True) == 90 and glass.pace(False) == 300                  # lassú rajznál ritkul
    glass.cost = 900.0
    assert glass.pace(True) == 120 and glass.pace(False) == 400


@pytest.mark.parametrize("suffix", ["", ".download", ".crdownload"])
def test_szinkron_bongeszomotorral(lab, monkeypatch, suffix):  # noqa: F811
    """A böngészőmotor „.part.crdownload” néven ír: a jel azon is ott van, újra is rajzolódik, máson nem jelenik meg."""
    page, sync = lab.page, lab.page.sync  # noqa: F811
    final = lab.path("film.mp4")
    part, shown, other = final + ".part", final + ".part" + suffix, lab.path("mas.crdownload")
    for name in (shown, other):
        open(name, "wb").close()
    assert wait(lambda: page.model.index(shown).isValid() and page.model.index(other).isValid())
    item = SimpleNamespace(state="running", part=part, path=final, total=0, done=0)
    old = sync.downloads
    try:
        lab("fSync", pause=300)
        plain = picture(page)
        sync.downloads = SimpleNamespace(items=[item])
        sync._downloaded(item)
        assert sync.states == {part: "move"}
        QTest.qWait(80)
        assert wait(lambda: changed(plain, picture(page), lab.cell(os.path.basename(shown))))
        assert not changed(plain, picture(page), lab.cell(os.path.basename(other)))
        if suffix:
            shot(page, f"szinkron_bongeszo{suffix}")
        drawn, real = [], page.icons.visualRect
        monkeypatch.setattr(page.icons, "visualRect", lambda i: (drawn.append(page.model.filePath(i)), real(i))[1])
        sync._repaint([part])
        assert shown in drawn and other not in drawn
    finally:
        sync.downloads = old
        sync.refresh()
