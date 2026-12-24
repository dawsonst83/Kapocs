"""Az ikonnézet mozgásai (fajlmozgas.py)."""
import os
import random
import time

import pytest
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtTest import QTest

from kapocs import fajlmozgas
from test_fajlpanelek import folders, page, shot, wait  # noqa: F401
from test_fajluveg import changed, lab  # noqa: F401


def picture(page):  # noqa: F811
    return page.icons.viewport().grab().toImage()


def click(page, rect):  # noqa: F811
    QTest.mouseClick(page.icons.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())


def test_repedes_szamitasa():
    arms = fajlmozgas.crack_arms(random.Random(1))
    assert sum(deep == 0 for _points, deep in arms) == 7
    points = [QPointF(0, 0), QPointF(10, 0), QPointF(10, 10)]
    assert fajlmozgas.part_of(points, 0)[1] == points[0] and fajlmozgas.part_of(points, 1)[1] == points[2]
    assert fajlmozgas.part_of(points, .75)[1] == QPointF(10, 5)
    assert fajlmozgas.crack_state(0) == (0, False) and fajlmozgas.crack_state(fajlmozgas.GROW + .1) == (1, False)
    assert fajlmozgas.crack_state(99) == (0, True)


@pytest.mark.parametrize("key, field", [("fWave", "waves"), ("fIris", "hairs")])
def test_kattintasra_indul_es_megall(lab, key, field):  # noqa: F811
    page, motion = lab.page, lab.page.glass.motion  # noqa: F811
    lab()
    click(page, lab.cell("adat.bin"))
    assert not getattr(motion, field) and not page.glass.timer.isActive()       # kikapcsolva nem dolgozik
    plain = lab(key)
    click(page, lab.cell("adat.bin"))
    assert getattr(motion, field) and page.glass.timer.isActive()
    QTest.qWait(300)
    moving = picture(page)
    shot(page, "50_" + key)
    assert changed(plain, moving, lab.cell("adat.bin")) and not changed(plain, moving, lab.cell("táj.png"))
    assert wait(lambda: not getattr(motion, field) and not page.glass.timer.isActive())
    assert picture(page) == plain                                               # nyom nélkül eltűnik


def test_szomszedok_megkoccannak(lab):  # noqa: F811
    page, motion = lab.page, lab.page.glass.motion  # noqa: F811
    lab("fNeigh")
    names = sorted(os.listdir(lab.root), key=lambda n: (lab.cell(n).top(), lab.cell(n).left()))
    click(page, lab.cell(names[0]))
    assert lab.path(names[1]) in motion.shakes and lab.path(names[0]) not in motion.shakes
    assert len(motion.shakes) <= 3
    first = motion.shakes[lab.path(names[1])]
    assert first[1] == 1 and first[2] == 1
    before = picture(page)
    QTest.qWait(270)                                                            # a koccanás késve ér oda
    assert changed(before, picture(page), lab.cell(names[1]))
    assert wait(lambda: not motion.shakes and not page.glass.timer.isActive())


def test_repedes(lab):  # noqa: F811
    page, motion, view = lab.page, lab.page.glass.motion, lab.page.icons  # noqa: F811
    plain, spot = lab("fHeal"), lab.cell("adat.bin").center()
    view.selectionModel().clearSelection()
    click(page, lab.cell("adat.bin"))
    assert not motion.cracks                                                    # a rövid kattintástól nem
    motion.pressed(spot)
    motion.press = (spot, time.monotonic() - fajlmozgas.HARD)
    motion.released(spot + QPoint(40, 0))
    assert not motion.cracks                                                    # a húzástól sem
    motion.press = (spot, time.monotonic() - fajlmozgas.HARD)
    motion.released(spot)
    assert lab.path("adat.bin") in motion.cracks
    view.selectionModel().clearSelection()
    QTest.qWait(260)
    broken = picture(page)
    shot(page, "51_repedes")
    assert changed(plain, broken, lab.cell("adat.bin"))
    assert wait(lambda: not motion.cracks and not page.glass.timer.isActive())
    motion.crack(QPoint(view.viewport().width() - 2, view.viewport().height() - 2))
    assert not motion.cracks                                                    # üres helyen nincs mit törni


def test_csokkentett_mozgasnal_nincs(lab, monkeypatch):  # noqa: F811
    from kapocs import felulet
    monkeypatch.setitem(felulet.VALUES, "quiet", True)
    page, motion = lab.page, lab.page.glass.motion  # noqa: F811
    lab("fWave", "fNeigh", "fIris", "fHeal")
    click(page, lab.cell("adat.bin"))
    motion.crack(lab.cell("adat.bin").center())
    assert not (motion.waves or motion.shakes or motion.hairs or motion.cracks)


def test_mappavaltaskor_nem_marad(lab):  # noqa: F811
    page, motion = lab.page, lab.page.glass.motion  # noqa: F811
    lab("fWave", "fNeigh", "fIris", "fHeal")
    click(page, lab.cell("Projekt"))
    motion.crack(lab.cell("Projekt").center())
    page.go(lab.path("Projekt"))
    assert not (motion.waves or motion.shakes or motion.hairs or motion.cracks)


# --- húzás, törlés, bezárás
def drag(page, name, *spots, over=None):  # noqa: F811
    """A húzás mozdulatai a valódi húzás nélkül: a helyek a nézet koordinátáiban."""
    view, path = page.icons, os.path.join(page.current(), name)
    for spot in spots:
        index = view.indexAt(spot)
        target = page.model.filePath(index) if index.isValid() and os.path.isdir(page.model.filePath(index)) else ""
        page.fx.hover(view, page.model, spot, target, view.visualRect(index), [path], False)


def test_folyadek_kileng(lab):  # noqa: F811
    page, motion = lab.page, lab.page.glass.motion  # noqa: F811
    plain, glass = lab(), lab("fSlosh")
    assert changed(plain, glass, lab.cell("Projekt")) and not changed(plain, glass, lab.cell("adat.bin"))
    assert not page.glass.timer.isActive()                                      # nyugalomban álló folyadék
    motion.scrolled(0)
    motion.scrolled(240)
    assert motion.sway[1] > 0 and page.glass.timer.isActive()
    assert wait(lambda: abs(motion.tilt(lab.path("Projekt"))) > .02, 2)
    shot(page, "52_folyadek")
    assert changed(glass, picture(page), lab.cell("Projekt"))
    assert wait(lambda: not any(motion.sway) and not page.glass.timer.isActive())
    assert picture(page) == glass                                               # vízszintesen áll meg
    drag(page, "adat.bin", lab.cell("Projekt").center())
    assert lab.path("Projekt") in motion.kicks and lab.path("Számtan") not in motion.kicks
    page.fx.leave()
    assert wait(lambda: not motion.kicks)
    lab()
    motion.scrolled(0)
    motion.scrolled(500)
    assert not any(motion.sway)


def test_szin_atdereng(lab):  # noqa: F811
    page, motion = lab.page, lab.page.glass.motion  # noqa: F811
    plain, cell = lab("fTint"), lab.cell("jegyzet.txt")
    drag(page, "táj.png", QPoint(cell.center().x(), cell.bottom() - 20))
    QTest.qWait(60)
    tinted = picture(page)
    shot(page, "53_szinszuro")
    assert changed(plain, tinted, cell) and not changed(plain, tinted, lab.cell("Projekt"))
    page.fx.leave()
    assert motion.tint is None
    QTest.qWait(60)
    assert picture(page) == plain
    drag(page, "jegyzet.txt", QPoint(cell.center().x(), cell.bottom() - 20))     # a saját feliratát nem festi
    QTest.qWait(60)
    assert not changed(plain, picture(page), cell)
    page.fx.leave()


def test_tarsak():
    from kapocs.fajljelenetek import companion
    names = ["terv v1.odt", "terv v2.odt", "terv v2.pdf", "másik.odt", "kép.png"]
    assert companion("terv v2.odt", names) == ["terv v1.odt", "terv v2.pdf"]
    assert companion("kép.png", names) == [] and companion("új.png", names) == ["kép.png"]
    assert companion("nincs", ["a.txt"]) == []


def test_pattano_szal(lab):  # noqa: F811
    page, scenes = lab.page, lab.page.fx.scenes  # noqa: F811
    with open(lab.path("jegyzet.md"), "w") as f:
        f.write("x")
    assert wait(lambda: page.model.rowCount(page.icons.rootIndex()) == 6)
    start = lab.cell("jegyzet.txt").center()
    lab()
    drag(page, "jegyzet.txt", start)
    assert scenes.strand is None
    page.fx.leave()
    lab("fSnap")
    drag(page, "adat.bin", start)
    assert scenes.strand is None                                                # nincs társa
    page.fx.leave()
    drag(page, "jegyzet.txt", start + QPoint(0, 60))
    assert scenes.strand and page.fx.isVisible()
    QTest.qWait(80)
    shot(page, "54_szal")
    drag(page, "jegyzet.txt", start + QPoint(300, 600))
    assert scenes.strand is None and scenes.snaps and page.fx.sparks
    QTest.qWait(90)
    shot(page, "55_szal_pattan")
    drag(page, "jegyzet.txt", start + QPoint(0, 60))
    assert scenes.strand is None                                                # egy húzásban egyszer
    page.fx.leave()
    assert wait(lambda: not scenes.active() and not page.fx.isVisible())


def test_vagas_torleskor(lab, monkeypatch):  # noqa: F811
    page, scenes = lab.page, lab.page.fx.scenes  # noqa: F811
    monkeypatch.setattr(page.ctrl, "opt", lambda key, default=None, real=page.ctrl.opt: False if key == "glass_break" else real(key, default))
    lab("fCut")
    scenes.prepare_cut(page, [lab.path("adat.bin"), lab.path("jegyzet.txt")])
    assert len(scenes.ready) == 2
    os.remove(lab.path("adat.bin"))
    scenes.cut()
    assert len(scenes.cuts) == 1 and not scenes.ready                           # ami megmaradt, azt nem vágja
    assert wait(lambda: not scenes.active())
    page._delete_paths([lab.path("jegyzet.txt")])
    assert len(scenes.cuts) == 1 and not os.path.exists(lab.path("jegyzet.txt"))
    QTest.qWait(330)
    shot(page, "56_vagas")
    assert wait(lambda: not scenes.active() and not page.fx.isVisible())
    lab()
    page._delete_paths([lab.path("táj.png")])
    assert not scenes.cuts


def test_mappa_bezarasa(lab):  # noqa: F811
    page, scenes = lab.page, lab.page.fx.scenes  # noqa: F811
    for n in range(6):
        with open(os.path.join(lab.path("Projekt"), f"belső {n}.txt"), "w") as f:
            f.write("x")
    lab("fEvap", "fAfter")
    page.go(lab.path("Projekt"))
    assert not scenes.active()                                                  # befelé nem
    assert wait(lambda: page.model.rowCount(page.icons.rootIndex()) == 6)
    page.up()
    assert len(scenes.mists) == 6 and scenes.puffs and scenes.waiting
    assert wait(lambda: scenes.echoes, 3)
    shot(page, "57_bezaras")
    pix, rect, _start = scenes.echoes[0]
    cell = page.fx._place(page.icons, lab.cell("Projekt"))
    assert not pix.isNull() and cell.contains(rect.center())
    assert wait(lambda: not scenes.active() and not page.fx.isVisible())
    lab()
    page.go(lab.path("Projekt"))
    page.up()
    assert not scenes.active()


def test_huzas_utan_minden_leall(lab, monkeypatch):  # noqa: F811
    from kapocs import felulet
    page, motion = lab.page, lab.page.glass.motion  # noqa: F811
    keys = ("fSlosh", "fSnap", "fTint", "fCut", "fEvap", "fAfter")
    lab(*keys)
    drag(page, "táj.png", *(QPoint(60 + n * 40, 60) for n in range(12)))
    page.fx.leave()
    assert wait(lambda: not page.fx.timer.isActive() and not page.glass.timer.isActive())
    monkeypatch.setitem(felulet.VALUES, "quiet", True)
    drag(page, "táj.png", *(QPoint(60 + n * 40, 60) for n in range(12)))
    page.go(lab.path("Projekt"))
    page.up()
    page.fx.leave()
    assert not (motion.kicks or motion.tint or page.fx.scenes.active())


# --- rámutatás, kijelölés, folyamatos mozgás
def move(page, pos):  # noqa: F811
    """Egérmozgás a nézet fölött; None: elhagyta."""
    page.glass.material.pointer(pos)
    page.glass.point(pos)


def test_magneses_vonzas(lab):  # noqa: F811
    page, motion, cell = lab.page, lab.page.glass.motion, lab.cell("adat.bin")  # noqa: F811
    move(page, None)
    plain = lab("fMag")
    move(page, cell.center() + QPoint(25, 0))
    assert wait(lambda: motion.leans.get(lab.path("adat.bin"), [0])[0] > 2)
    assert changed(plain, picture(page), cell) and not changed(plain, picture(page), lab.cell("Projekt"))
    assert abs(motion.leans[lab.path("adat.bin")][0]) < 5
    move(page, None)
    assert wait(lambda: not motion.leans and not page.glass.timer.isActive())
    assert picture(page) == plain


def test_felrehuzodo_sor(lab):  # noqa: F811
    page, motion = lab.page, lab.page.glass.motion  # noqa: F811
    move(page, None)
    plain = lab("fDrift")
    names = sorted(os.listdir(lab.root), key=lambda n: lab.cell(n).left())
    move(page, lab.cell(names[2]).center())
    assert wait(lambda: len(motion.drifts) == 4 and not page.glass.timer.isActive())
    left, right, far = (motion.drifts[lab.path(names[n])] for n in (1, 3, 4))
    assert left[0] < 0 < far[0] < right[0] and lab.path(names[2]) not in motion.drifts
    shot(page, "60_felrehuzodo")
    assert not changed(plain, picture(page), lab.cell(names[2]).adjusted(8, 0, -8, 0))
    move(page, None)
    assert wait(lambda: not motion.drifts and not page.glass.timer.isActive())
    assert picture(page) == plain


def test_hangvilla(lab):  # noqa: F811
    page, motion, cell = lab.page, lab.page.glass.motion, lab.cell("jegyzet.txt")  # noqa: F811
    lab("fTune")
    move(page, cell.center())
    QTest.qWait(700)
    move(page, cell.center() + QPoint(9, 0))                                    # a mozdulat újraindítja a várakozást
    QTest.qWait(500)
    assert not motion.tunes
    assert wait(lambda: lab.path("jegyzet.txt") in motion.tunes, 2)
    QTest.qWait(180)
    shot(page, "61_hangvilla")
    assert wait(lambda: not motion.tunes)
    QTest.qWait(1200)
    assert not motion.tunes and not motion.rest.isActive()                      # ugyanott állva csak egyszer
    move(page, None)


def test_lebeges_megall(lab):  # noqa: F811
    page, glass = lab.page, lab.page.glass  # noqa: F811
    lab("fFloat")
    move(page, QPoint(500, 500))
    before = picture(page)
    QTest.qWait(700)
    assert picture(page) != before and glass.timer.interval() >= 90             # ritkán rajzol
    glass.material.moved -= fajlmozgas.CALM
    assert wait(lambda: not glass.timer.isActive())


@pytest.mark.parametrize("keys, icons_move", [(("fBrz",), True), (("fWsh",), False), (("fWsh", "fCast"), False)])
def test_szellokes(lab, keys, icons_move):  # noqa: F811
    page, motion = lab.page, lab.page.glass.motion  # noqa: F811
    move(page, None)
    lab()
    motion.blow()
    assert motion.wind is None
    plain = lab(*keys)
    page.glass.material.moved = time.monotonic() - fajlmozgas.AWAKE - 1
    motion.blow()
    assert motion.wind is None                                                  # nincs itt senki
    page.glass.material.moved = time.monotonic()
    motion.blow()
    assert motion.wind is not None and motion.clock.interval() == 60000
    QTest.qWait(330)
    windy = picture(page)
    shot(page, "62_szel_" + "_".join(keys))
    cell = lab.cell("Projekt")
    caption = cell.adjusted(16, cell.height() - 36, -16, -8)
    assert changed(plain, windy, cell) and changed(plain, windy, caption) == icons_move
    assert wait(lambda: motion.wind is None and not page.glass.timer.isActive())
    assert picture(page) == plain


def test_fenymagnes_hid(lab):  # noqa: F811
    from PyQt6.QtCore import QItemSelectionModel
    page, fx = lab.page, lab.page.fx  # noqa: F811

    def select(*names):
        pick = page.icons.selectionModel()
        pick.clearSelection()
        for name in names:
            pick.select(page.model.index(lab.path(name)), QItemSelectionModel.SelectionFlag.Select)
    lab("fBridge")
    select("Projekt", "jegyzet.txt")
    assert wait(lambda: fx.glow == 1.0)
    assert len(fx.nets) == 1 and len(fx.nets[0][4]) == 2
    shot(page, "63_hid")
    select("Projekt", "jegyzet.txt", "adat.bin")                                # háromhoz nem híd kell
    assert wait(lambda: not fx.nets and not fx.isVisible())
    lab("fBridge", "fThread")
    select("Projekt", "jegyzet.txt", "adat.bin")
    assert wait(lambda: fx.glow == 1.0) and fx.nets[0][4] is None and len(fx.nets[0][0]) == 3
    select()
    assert wait(lambda: not fx.isVisible())
    near = fx._bridge_line(QPointF(0, 0), QPointF(100, 0), 1)
    far = fx._bridge_line(QPointF(0, 0), QPointF(700, 0), 1)
    assert near[1] > far[1] and near[0].y() < 0 and far[0].y() < 0


def test_folyamatos_hatasok_koltsege(lab):  # noqa: F811
    """Sok fájlnál, minden új hatással együtt is gyors marad egy kirajzolás."""
    for n in range(160):
        with open(lab.path(f"fájl {n:03}.{('pdf', 'txt', 'mp3', 'zip')[n % 4]}"), "wb") as f:
            f.write(b"x" * n * 900)
    page = lab.page  # noqa: F811
    assert wait(lambda: page.model.rowCount(page.icons.rootIndex()) == 165)
    keys = ("fFloat", "fMag", "fDrift", "fTune", "fBrz", "fWsh", "fWave", "fNeigh", "fIris", "fHeal", "fSlosh", "fTint")

    def cost(*on):
        lab(*on, pause=300)
        times = []
        for _ in range(12):
            if on:
                page.glass.motion.wind = time.monotonic() - .5
            start = time.perf_counter()
            picture(page)
            times.append((time.perf_counter() - start) * 1000)
        return sorted(times)[len(times) // 2]
    plain, full = cost(), cost(*keys)
    print(f"egy kirajzolás: {plain:.1f} ms nélküle, {full:.1f} ms széllökés közben, minden mozgással")
    assert full < 60
