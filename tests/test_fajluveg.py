"""A „Letisztult” csomag üveghatásai a fájlkezelőben (fajluveg.py) és a belemerülés (fajleffektek.py)."""
import json
import os
import time

import pytest
from PyQt6.QtCore import QEvent, QItemSelectionModel, QPoint, QRect, Qt
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from kapocs import extra_uveg, fajluveg
from test_fajlpanelek import folders, page, shot, wait  # noqa: F401


@pytest.fixture
def lab(page, folders, shared_ctrl):  # noqa: F811
    """look(hatások): beállítja a hatásokat, és visszaadja az ikonnézet képét."""
    st = shared_ctrl.settings
    old = st.value(extra_uveg.KEY)

    def look(*on, pause=60):
        st.setValue(extra_uveg.KEY, json.dumps({"on": list(on), "sound": False}))
        page.light.refresh()
        QTest.qWait(pause)
        return page.icons.viewport().grab().toImage()
    look.page, look.root = page, folders.left
    look.cell = lambda name: page.icons.visualRect(page.model.index(os.path.join(page.current(), name)))
    look.path = lambda name: os.path.join(folders.left, name)
    old_stamp = time.time() - 40 * 86400
    for name in os.listdir(folders.left):
        os.utime(os.path.join(folders.left, name), (old_stamp, old_stamp))
    look()
    assert wait(lambda: page.model.rowCount(page.view.rootIndex()) == 5)
    page.glass._forget()
    yield look
    page.glass.set_xray(False)
    page.main.search.clear()
    st.remove(extra_uveg.KEY) if old is None else st.setValue(extra_uveg.KEY, old)
    page.light.refresh()


def changed(one, other, rect):
    """Különbözik-e a két kép a megadott cellán belül."""
    return one.copy(rect) != other.copy(rect)


def test_szamitasok(tmp_path):
    assert fajluveg.thickness(0) == fajluveg.thickness(900) == 0 and fajluveg.thickness(1 << 40) == 1
    assert 0 < fajluveg.thickness(1 << 20) < fajluveg.thickness(1 << 28) < 1
    now = time.time()
    assert fajluveg.freshness(now, now) == 1 and fajluveg.freshness(now - 2 * 86400, now) == 0
    assert 0 < fajluveg.freshness(now - 7200, now) < fajluveg.freshness(now - 600, now) < 1
    assert fajluveg.freshness(now + 9999, now) == fajluveg.freshness(0, now) == 0       # hibás dátum
    assert fajluveg.darken(True, 1) > fajluveg.darken(True, .6) > 0
    assert fajluveg.darken(True, .1) == fajluveg.darken(False, 1) == fajluveg.darken(True, None) == 0
    for name, size in (("a.txt", 10), ("b.mp4", 4000), ("c.png", 700), ("d.zip", 90), (".rejtett", 9000)):
        (tmp_path / name).write_bytes(b"x" * size)
    assert [name for name, _size in fajluveg.largest(tmp_path)[0]] == ["b.mp4", "c.png", "d.zip"]
    assert fajluveg.largest(tmp_path / "nincs") == ((), ())
    for sizes in ([5], [9, 1], [100, 30, 2], [1, 1, 1]):
        parts = fajluveg.tiles(QRect(0, 0, 60, 40), sizes)
        assert len(parts) == len(sizes) and all(p.width() > 0 and p.height() > 0 for p in parts)
        assert not any(a.intersects(b) for a in parts for b in parts if a is not b)


@pytest.mark.parametrize("key", ["fEtch", "fDeep"])
def test_felirat_uvege(lab, key):
    plain = lab()
    glass = lab(key)
    assert all(changed(plain, glass, lab.cell(name)) for name in ("jegyzet.txt", "Projekt", "táj.png"))
    assert not lab.page.glass.timer.isActive()                                  # állóképek
    assert lab() == plain                                                       # kikapcsolva nyoma sem marad


def test_onallo_sotetites(lab, monkeypatch):
    glass = lab.page.glass
    monkeypatch.setattr(glass, "brightness", lambda strip: .95)
    monkeypatch.setattr(fajluveg, "darken", lambda light, b, real=fajluveg.darken: real(True, b))
    plain, dark = lab(), lab("fAuto")
    rect = lab.cell("jegyzet.txt")
    foot = QPoint(rect.center().x() - 24, rect.bottom() - 12)
    assert changed(plain, dark, rect) and dark.pixelColor(foot).lightness() < plain.pixelColor(foot).lightness()
    monkeypatch.setattr(glass, "brightness", lambda strip: .1)
    assert lab("fAuto") == lab()


def test_hatter_fenyessege(shared_ctrl):
    """A valódi főablak hátteréből olvassa ki."""
    window = shared_ctrl.window
    glass = window.files_page.glass
    value = glass.brightness(QRect(10, 10, 60, 30))
    assert (value is None) == (not window.central.enabled) and (value is None or 0 <= value <= 1)


def test_meret_szerinti_uveg(lab):
    page = lab.page
    with open(lab.path("nagy.bin"), "wb") as f:
        f.truncate(3 << 30)                                                     # ritka fájl: nem foglal helyet
    assert wait(lambda: page.model.rowCount(page.icons.rootIndex()) == 6)
    assert wait(lambda: page.glass.info(page.model.index(lab.path("nagy.bin"))).size == 3 << 30 or page.glass._forget())
    plain, thick = lab(), lab("fSize")
    assert changed(plain, thick, lab.cell("nagy.bin"))
    assert not changed(plain, thick, lab.cell("jegyzet.txt")) and not changed(plain, thick, lab.cell("Projekt"))


def test_frissessegi_csik(lab):
    os.utime(lab.path("jegyzet.txt"))
    page = lab.page
    index = page.model.index(lab.path("jegyzet.txt"))
    assert wait(lambda: page.glass.info(index).changed > time.time() - 60 or page.glass._forget())
    plain, fresh = lab(), lab("fFresh")
    assert changed(plain, fresh, lab.cell("jegyzet.txt")) and not changed(plain, fresh, lab.cell("adat.bin"))


def test_osszeolvado_kijeloles(lab):
    page = lab.page
    cells = sorted((lab.cell(n) for n in os.listdir(lab.root)), key=lambda r: (r.top(), r.left()))
    first, second, third = cells[:3]
    assert first.top() == second.top() == third.top()
    pick = page.icons.selectionModel()

    def choose(*rects):
        pick.clearSelection()
        for rect in rects:
            pick.select(page.icons.indexAt(rect.center()), QItemSelectionModel.SelectionFlag.Select)
    gap = QRect(first.right() - 5, first.top(), second.left() - first.right() + 10, first.height())
    choose(first, second)
    plain, joined = lab(), lab("fJoin")
    assert changed(plain, joined, gap) and not changed(plain, joined, third)
    choose(first, third)                                                        # nem szomszédok
    assert lab("fJoin") == lab()
    choose(first)
    assert lab("fJoin") == lab()


def test_kinyilo_mappa(lab):
    for n, name in enumerate(("a.pdf", "b.xlsx", "c.png")):
        with open(os.path.join(lab.path("Projekt"), name), "wb") as f:
            f.write(b"x" * (n + 1) * 1000)
    page, glass = lab.page, lab.page.glass
    before = lab("fPeek")
    glass.point(lab.cell("jegyzet.txt").center())
    assert not glass.over                                                       # fájl nem nyílik
    glass.point(lab.cell("Projekt").center())
    path = lab.path("Projekt")
    assert wait(lambda: glass.peeks.get(path) == 1.0 and not glass.timer.isActive())
    assert wait(lambda: len(glass.inside.get(path, ((), ()))[1]) == 3)
    opened = page.icons.viewport().grab().toImage()
    assert changed(before, opened, lab.cell("Projekt")) and not changed(before, opened, lab.cell("Számtan"))
    shot(page, "30_kinyilo_mappa")
    glass.point(None)
    assert wait(lambda: not glass.peeks and not glass.timer.isActive())
    assert page.icons.viewport().grab().toImage() == before
    lab()
    glass.point(lab.cell("Projekt").center())
    assert not glass.over


def alt(view, down):
    kind = QEvent.Type.KeyPress if down else QEvent.Type.KeyRelease
    QApplication.sendEvent(view, QKeyEvent(kind, Qt.Key.Key_Alt, Qt.KeyboardModifier.NoModifier))


def test_rontgen(lab):
    for name, size in (("nagy.iso", 90000), ("közepes.zip", 40000), ("kicsi.txt", 9000)):
        with open(os.path.join(lab.path("Projekt"), name), "wb") as f:
            f.write(b"x" * size)
    page, glass = lab.page, lab.page.glass
    plain = lab("fXray")
    alt(page.icons, True)
    assert glass.xray
    assert wait(lambda: page.grab() and lab.path("Projekt") in glass.inside)
    QTest.qWait(60)
    seen = page.icons.viewport().grab().toImage()
    assert all(changed(plain, seen, lab.cell(name)) for name in ("Projekt", "jegyzet.txt"))
    shot(page, "31_rontgen")
    alt(page.icons, False)
    assert not glass.xray and page.icons.viewport().grab().toImage() == plain
    alt(page.icons, True)
    QApplication.sendEvent(page.icons, QEvent(QEvent.Type.Hide))                # ablakváltáskor se ragadjon be
    assert not glass.xray
    lab()
    alt(page.icons, True)
    assert not glass.xray


def test_fagyasztott_zar(lab):
    if os.geteuid() == 0:
        pytest.skip("rendszergazdaként minden írható")
    page, glass = lab.page, lab.page.glass
    path = lab.path("adat.bin")
    os.chmod(path, 0o444)
    index = page.model.index(path)
    assert wait(lambda: glass.info(index).locked or glass._forget())
    plain, ice = lab(), lab("fLock")
    assert changed(plain, ice, lab.cell("adat.bin")) and not changed(plain, ice, lab.cell("jegyzet.txt"))
    shot(page, "32_zar")
    QTest.mouseClick(page.icons.viewport(), Qt.MouseButton.LeftButton, pos=lab.cell("adat.bin").center())
    assert path in glass.thaws and glass.timer.isActive()
    assert wait(lambda: not glass.timer.isActive())                             # felolvadt, és megállt
    page.icons.clearSelection()
    assert not os.access(path, os.W_OK)                                         # a jogosultsághoz nem nyúl
    glass.writable = False                                                      # nem írható mappában nem jelöl
    glass.thaws.clear()
    assert not glass.frozen(glass.info(index))
    glass.writable = True


def test_keresesi_fokusz(lab):
    page = lab.page
    lab("fFind")
    page.main.search.setText("a")
    QTest.qWait(300)
    names = [page.model.index(r, 0, page.icons.rootIndex()).data()
             for r in range(page.model.rowCount(page.icons.rootIndex()))]
    assert "adat.bin" in names
    print("a keresés után látszik:", names)
    on = lab("fFind")
    shot(page, "33_kereses")
    off = lab()
    assert changed(on, off, lab.cell("adat.bin"))
    page.main.search.clear()
    QTest.qWait(200)
    assert lab("fFind") == lab()


def test_uveg_emlekezet_athelyezeskor(lab, folders, monkeypatch):  # noqa: F811
    page, glass = lab.page, lab.page.glass
    monkeypatch.setattr(fajluveg, "alone", lambda _ctrl: False)                 # kikapcsolt porhatásnál
    lab("fGhost")
    assert page.ops.run([lab.path("jegyzet.txt")], folders.right, True)
    assert wait(lambda: glass.ghosts)
    assert os.path.exists(os.path.join(folders.right, "jegyzet.txt")) and glass.timer.isActive()
    shot(page, "34_szellemkep")
    ghost = page.icons.viewport().grab().toImage()
    glass.ghosts = [(icon, rect, start - fajluveg.GHOST) for icon, rect, start in glass.ghosts]
    assert wait(lambda: not glass.ghosts and not glass.timer.isActive())
    assert page.icons.viewport().grab().toImage() != ghost
    os.remove(lab.path("adat.bin"))                                             # a törlés nem áthelyezés
    assert wait(lambda: page.model.rowCount(page.icons.rootIndex()) == 3)
    QTest.qWait(100)
    assert not glass.ghosts


def test_uveg_emlekezet_visszalepeskor(lab):
    page, glass = lab.page, lab.page.glass
    lab("fGhost")
    page.go(lab.path("Projekt"))
    assert glass.visited is None
    page.go(lab.root)
    assert glass.visited[0] == lab.path("Projekt") and glass.timer.isActive()
    QTest.qWait(150)
    ring = page.icons.viewport().grab().toImage()
    glass.visited = (glass.visited[0], time.monotonic() - fajluveg.GHOST)
    assert wait(lambda: glass.visited is None and not glass.timer.isActive())
    assert changed(ring, page.icons.viewport().grab().toImage(), lab.cell("Projekt"))


def test_belemerules(lab):
    page, fx = lab.page, lab.page.fx
    lab("fDive")
    page._open_path(lab.path("Projekt"))
    assert page.current() == lab.path("Projekt") and len(fx.dives) == 1 and fx.isVisible()
    QTest.qWait(140)
    shot(page, "35_belemerules")
    assert wait(lambda: not fx.dives and not fx.isVisible() and not fx.timer.isActive())
    page.go(lab.root)
    page.set_mode("details")
    page._open_path(lab.path("Projekt"))
    assert not fx.dives                                                         # listanézetben nincs mi nőjön
    page.go(lab.root)
    page.set_mode("icons")
    lab()
    page._open_path(lab.path("Projekt"))
    assert not fx.dives and page.current() == lab.path("Projekt")


def test_csokkentett_mozgas(lab, monkeypatch):
    from kapocs import felulet
    monkeypatch.setitem(felulet.VALUES, "quiet", True)
    page, glass = lab.page, lab.page.glass
    lab("fPeek", "fDive")
    glass.point(lab.cell("Projekt").center())
    glass.step()
    assert glass.peeks[lab.path("Projekt")] == 1.0                              # animáció nélkül, azonnal
    page._open_path(lab.path("Projekt"))
    assert not page.fx.dives


def test_teljes_alapcsomag(lab):
    """Az alapcsomag együtt: nem dob hibát, és sok fájlnál is gyors marad."""
    for n in range(160):
        with open(lab.path(f"fájl {n:03}.{('pdf', 'txt', 'mp3', 'zip')[n % 4]}"), "wb") as f:
            f.write(b"x" * n * 900)
    page = lab.page
    assert wait(lambda: page.model.rowCount(page.icons.rootIndex()) == 165)

    def cost(*on):
        lab(*on, pause=300)
        times = []
        for _ in range(12):
            start = time.perf_counter()
            page.icons.viewport().grab()
            times.append((time.perf_counter() - start) * 1000)
        return sorted(times)[len(times) // 2]
    plain, full = cost(), cost(*extra_uveg.DEFAULT)
    print(f"egy kirajzolás: {plain:.1f} ms nélküle, {full:.1f} ms az alapcsomaggal")
    shot(page, "36_alapcsomag")
    assert full < max(60, 10 * plain)                                           # lassú gépen az alapja is lassabb
