"""Az üveg anyaga és fényei a fájlkezelő ikonnézetében (fajlanyag.py)."""
import os
import time
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtTest import QTest

from kapocs import extra_uveg, fajlanyag
from test_fajlpanelek import folders, page, shot, wait  # noqa: F401
from test_fajluveg import changed, lab  # noqa: F401

ALL = ("Projekt", "Számtan", "adat.bin", "jegyzet.txt")


def picture(page):  # noqa: F811
    return page.icons.viewport().grab().toImage()


def age(lab, name, days):  # noqa: F811
    stamp = time.time() - days * 86400
    os.utime(lab.path(name), (stamp, stamp))
    glass, index = lab.page.glass, lab.page.model.index(lab.path(name))
    assert wait(lambda: abs(glass.info(index).changed - stamp) < 2 or glass._forget())


def test_felmeres(tmp_path):
    for name in ("a.jpg", "b.mp4", "c.txt"):
        (tmp_path / name).write_bytes(b"x" * 1000)
    (tmp_path / "belső").mkdir()
    (tmp_path / "belső" / "d.bin").write_bytes(b"x" * 5000)
    os.symlink(tmp_path, tmp_path / "belső" / "vissza")                         # körbemutató hivatkozás
    assert fajlanyag.survey(str(tmp_path), False) == (True, None)
    assert fajlanyag.survey(str(tmp_path), True) == (True, 8000)
    assert fajlanyag.survey(str(tmp_path / "belső"), True) == (False, 5000)
    assert fajlanyag.survey(str(tmp_path / "nincs"), True) == (False, 0)
    start = time.monotonic()
    fajlanyag.survey("/usr", True, stop=.2, most=10 ** 9)
    assert time.monotonic() - start < 1                                         # nagy mappánál is megáll
    assert fajlanyag.level(0) == 0 and fajlanyag.level(1 << 50) == 1
    assert 0 < fajlanyag.level(1 << 20) < fajlanyag.level(1 << 30) < 1


@pytest.mark.parametrize("key", ["fGrain", "fPane", "fSoap", "fRefr", "fSplit", "fLami", "fDew", "fWorn", "fObs", "fCast"])
def test_minden_elemen_latszik(lab, key):  # noqa: F811
    lab.page.glass.material.pointer(None)
    lab.page.glass.material.moved = 0                                           # a mozgók is álljanak
    plain, glass = lab(), lab(key)
    assert all(changed(plain, glass, lab.cell(name)) for name in ALL)
    assert lab(key) == glass and lab() == plain                                 # állandó minta, és nyom nélkül eltűnik


def test_fekete_uveg_betuje(lab):  # noqa: F811
    dark = lab("fObs")
    rect = lab.cell("jegyzet.txt")
    strip = [dark.pixelColor(x, rect.bottom() - 26).lightness() for x in range(rect.left() + 24, rect.right() - 24)]
    assert min(strip) < 60 and max(strip) > 170                                 # sötét üvegen világos betű


def test_szappanhartya_megall(lab):  # noqa: F811
    glass, view = lab.page.glass, lab.page.icons
    lab("fSoap")
    glass.material.pointer(QPoint(300, 400))
    assert glass.timer.isActive()
    before = picture(lab.page)
    QTest.qWait(500)
    assert picture(lab.page) != before
    glass.material.moved -= fajlanyag.CALM
    assert wait(lambda: not glass.timer.isActive())
    view.viewport().update()
    QTest.qWait(120)
    assert not glass.timer.isActive()


def test_peremfeny_az_egerrel_szemben(lab):  # noqa: F811
    material, rect = lab.page.glass.material, lab.cell("adat.bin")
    lab("fRim")
    material.pointer(None)
    QTest.qWait(40)
    plain = picture(lab.page)
    material.pointer(QPoint(rect.left() - 20, rect.bottom() - 20))
    QTest.qWait(40)
    lit = picture(lab.page)

    def gain(x):
        return sum(abs(lit.pixelColor(x + dx, rect.bottom() - 22).lightness()
                       - plain.pixelColor(x + dx, rect.bottom() - 22).lightness()) for dx in range(-4, 5))
    # a névsáv jobb széle világít (világos üvegen kéken), a bal nem
    box = rect.center().x()
    assert gain(box + 33) > gain(box - 33)
    material.pointer(None)
    QTest.qWait(40)
    assert picture(lab.page) == plain


def test_karcok_a_fenyben(lab):  # noqa: F811
    material, rect = lab.page.glass.material, lab.cell("adat.bin")
    material.pointer(None)
    far = lab("fWorn")
    material.pointer(rect.center())
    QTest.qWait(40)
    assert changed(far, picture(lab.page), rect)


def test_vizcseppek_leperegnek(lab):  # noqa: F811
    page, material = lab.page, lab.page.glass.material  # noqa: F811
    lab("fDew")
    QTest.mouseClick(page.icons.viewport(), Qt.MouseButton.LeftButton, pos=lab.cell("adat.bin").center())
    assert list(material.falls) == [lab.path("adat.bin")] and page.glass.timer.isActive()
    assert wait(lambda: not page.glass.timer.isActive())
    page.icons.clearSelection()
    page.icons.setCurrentIndex(page.model.index(""))
    dry, plain = lab("fDew"), lab()
    assert not changed(dry, plain, lab.cell("adat.bin")) and changed(dry, plain, lab.cell("jegyzet.txt"))


def test_suruseg_a_meretet_mutatja(lab):  # noqa: F811
    plain, dense = lab(), lab("fDens")
    assert changed(plain, dense, lab.cell("adat.bin")) and not changed(plain, dense, lab.cell("Projekt"))


def test_paras_mappa_letorolheto(lab):  # noqa: F811
    material = lab.page.glass.material
    age(lab, "Projekt", 200)
    material.pointer(None)
    plain, fog = lab(), lab("fFog")
    assert changed(plain, fog, lab.cell("Projekt")) and not changed(plain, fog, lab.cell("Számtan"))     # az csak 40 napos
    middle = lab.cell("Projekt").center() - QPoint(0, 26)
    for dx in range(-20, 21, 4):
        material.pointer(middle + QPoint(dx, 0))
    QTest.qWait(40)
    wiped = picture(lab.page)
    assert len(material.wiped[lab.path("Projekt")]) > 5
    shot(lab.page, "40_para")
    # Az áttetsző mappán a pára kontrasztja a háttértől függ.
    # A törlés után a képpont térjen vissza az eredeti színhez.
    original = plain.pixelColor(middle).getRgb()[:3]
    def distance(image):
        return sum(abs(a - b) for a, b in zip(original, image.pixelColor(middle).getRgb()[:3]))
    assert distance(wiped) * 2 < distance(fog)
    lab.page.go(lab.path("Számtan"))
    assert not material.wiped


def test_ho_a_regi_mappakon(lab):  # noqa: F811
    page, material = lab.page, lab.page.glass.material  # noqa: F811
    age(lab, "Számtan", 2)
    plain, snow = lab(), lab("fSnow")
    assert changed(plain, snow, lab.cell("Projekt"))
    assert not changed(plain, snow, lab.cell("Számtan")) and not changed(plain, snow, lab.cell("adat.bin"))
    page.glass.clicked(page.model.index(lab.path("adat.bin")))
    assert not material.falls
    page.glass.clicked(page.model.index(lab.path("Projekt")))
    assert wait(lambda: not page.glass.timer.isActive())
    assert not changed(plain, picture(page), lab.cell("Projekt"))               # elfújta a szél


def test_akvarium_es_folyadek(lab):  # noqa: F811
    page, glass = lab.page, lab.page.glass  # noqa: F811
    for name in ("a.jpg", "b.png", "c.mp4"):
        with open(os.path.join(lab.path("Projekt"), name), "wb") as f:
            f.write(b"x" * 300000)
    plain = lab()
    lab("fAqua")
    assert wait(lambda: picture(page) and lab.path("Projekt") in glass.inside and lab.path("Számtan") in glass.inside)
    assert glass.inside[lab.path("Projekt")][3] is None                         # az almappákat csak a folyadék járja be
    assert changed(plain, picture(page), lab.cell("Projekt")) and not changed(plain, picture(page), lab.cell("Számtan"))
    lab("fVol")
    assert wait(lambda: picture(page) and (glass.inside.get(lab.path("Projekt")) or (0,) * 4)[3] == 900000)
    assert changed(plain, picture(page), lab.cell("Projekt")) and not changed(plain, picture(page), lab.cell("Számtan"))


def test_lelegzo_keret(lab):  # noqa: F811
    page, glass, material = lab.page, lab.page.glass, lab.page.glass.material  # noqa: F811
    material.moved = 0
    plain = lab()
    assert lab("fBreath") == plain and not material.breathing                   # minden régi
    age(lab, "jegyzet.txt", 0)
    material.opened_now(lab.path("adat.bin"))
    material.pointer(QPoint(5, 500))
    lab("fBreath")
    assert set(material.breathing) == {lab.path("jegyzet.txt"), lab.path("adat.bin")}
    assert changed(plain, picture(page), lab.cell("adat.bin")) and glass.timer.isActive()
    material.moved -= fajlanyag.CALM
    assert wait(lambda: not glass.timer.isActive())                             # nyugalomban megáll


def test_arnyek_iranya(lab, monkeypatch):  # noqa: F811
    glass, material = lab.page.glass, lab.page.glass.material
    sky = QImage(64, 36, QImage.Format.Format_RGB32)
    sky.fill(QColor("#102030"))
    for x in range(58, 64):
        for y in range(4):
            sky.setPixelColor(x, y, QColor("white"))                            # fényes folt a jobb felső sarokban
    central = SimpleNamespace(width=lambda: 1280, height=lambda: 720)
    monkeypatch.setattr(glass, "backdrop", lambda: (sky, central))
    monkeypatch.setattr(material, "view", SimpleNamespace(viewport=lambda: SimpleNamespace(mapTo=lambda _c, at: at)))
    glass.star = None
    way = material.shade_way(QPointF(200, 500))
    assert way.x() < -.5 and way.y() > .2                                       # balra lefelé dől
    monkeypatch.setattr(glass, "backdrop", lambda: (None, None))
    assert material.shade_way(QPointF(9, 9)) == QPointF(.6, .8)


def test_minden_hatas_egyutt(lab):  # noqa: F811
    for n in range(160):
        with open(lab.path(f"fájl {n:03}.{('pdf', 'txt', 'mp3', 'zip')[n % 4]}"), "wb") as f:
            f.write(b"x" * n * 900)
    page = lab.page  # noqa: F811
    assert wait(lambda: page.model.rowCount(page.icons.rootIndex()) == 165)

    def cost(*on):
        lab(*on, pause=200)
        page.glass.material.pointer(QPoint(400, 300))
        times = []
        for _ in range(10):
            start = time.perf_counter()
            picture(page)
            times.append((time.perf_counter() - start) * 1000)
        return sorted(times)[5]
    keys = [k for k in extra_uveg.LIVE]
    base, every = cost(), cost(*keys)
    print(f"\nnélküle {base:.1f} ms; minden élő hatás: {every:.1f} ms")
    assert every < max(120, 10 * base)                                          # a GitHub gépe háromszor lassabb


@pytest.mark.parametrize("light", [True, False])
def test_a_rajzolat_mindket_temaban_latszik(lab, light):  # noqa: F811
    """A feliraton lévő minták elüssenek az üvegtől, de a homokfúvás ne nyomja el a betűket."""
    from PyQt6.QtCore import QRectF
    from PyQt6.QtGui import QPainter
    from kapocs.folyekony_uveg import caption
    glass, material = lab.page.glass, lab.page.glass.material
    info = glass.info(lab.page.model.index(lab.path("adat.bin")))
    rect = QRectF(10, 10, 100, 42)

    def draw(*on):
        lab(*on, pause=5)
        material.mouse = QPoint(0, 0)
        image = QImage(120, 70, QImage.Format.Format_RGB32)
        image.fill(QColor("#17566a" if light else "#eef4f7"))
        p = QPainter(image)
        caption(p, rect.toRect(), light)
        material.over_caption(p, info, None, rect, 15, light)
        p.end()
        return [image.pixelColor(x, y).lightness() for y in range(11, 51) for x in range(11, 109)]
    plain = draw()
    for key, least in (("fLami", 30), ("fDens", 30), ("fWorn", 30), ("fRim", 15)):
        assert max(abs(a - b) for a, b in zip(plain, draw(key))) >= least, key
    if not light:
        assert max(abs(a - b) for a, b in zip(plain, draw("fGrain"))) < 50
