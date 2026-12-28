"""Épülő homok: a kilencedik indulási effekt a videokártyával és nélküle, a választója és az indulás."""
import time

import pytest
from PyQt6.QtCore import QRectF, QSettings, QSize, Qt
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QScrollArea

from kapocs import homokepites, homokfuvas
from kapocs.prizma import BUILD, EFFECTS, GUST, LAYERED, SAND, SHINE, EffectPanel, GlassIntro, duration, sand_maker
from test_homokfuvas import _parts, _seen

SIZE = QSize(600, 400)


class OpenGLEpites(homokepites.Epites):
    """A shaderpróbák Mesa szoftveres OpenGL-lel is lefuthatnak."""
    require_hardware = False


def _make(kind, parts=None, seconds=30, light=False):
    if kind == "rajzolt":
        return homokepites.RajzoltEpites(parts or _parts(), SIZE, 1.0, seconds, light)
    try:
        return OpenGLEpites(parts or _parts(), SIZE, 1.0, kind, seconds, light)
    except Exception as error:  # noqa: BLE001
        pytest.skip(f"nincs videokártya: {error}")


@pytest.fixture(params=["little", "big", "rajzolt"])
def sand(request, app):
    one = _make(request.param)
    yield one
    one.close()


def _ready(image, left, color, step=7):
    """A kártya kész képpontjai."""
    return sum(image.pixelColor(x, y) == QColor(color) for x in range(left, left + 250, step) for y in range(62, 358, step))


def test_ures_keppel_indul_es_a_vegen_pontosan_a_kezdolap(sand):
    assert _seen(sand.image(0), 2) <= 12                         # az első szemek épp csak belépnek
    last = sand.image(1)
    assert last.size() == SIZE
    want = QImage(SIZE, QImage.Format.Format_ARGB32_Premultiplied)
    want.fill(Qt.GlobalColor.transparent)
    p = QPainter(want)
    parts = _parts()
    for rect, pix in (parts[0], *parts[2:], parts[1]):           # a bal sáv legfelül
        p.drawPixmap(rect.topLeft(), pix)
    p.end()
    last = last.copy().convertToFormat(want.format())
    assert all(last.pixelColor(x, y) == want.pixelColor(x, y) for x in range(0, 600, 3) for y in range(0, 400, 3))


def test_jobbrol_balra_epul_a_helyen(sand):
    halves = []
    for k in (.2, .35, .5):
        image = sand.image(k).copy()
        left, right = _ready(image, 60, "#20a040"), _ready(image, 330, "#8040c0")
        halves.append((left, right))
        if right:                                                # egy kártyán belül is a jobb széle kész előbb
            inner = [sum(image.pixelColor(x, y) == QColor("#8040c0") for x in range(a, a + 80, 4) for y in range(62, 358, 7))
                     for a in (330, 495)]
            assert inner[1] > inner[0]
    assert halves[0][1] > halves[0][0]
    assert halves[0][1] < halves[1][1] < halves[2][1]


def test_a_homok_jobbrol_jon_es_mind_beepul(sand):
    def outside(k):
        """A kártyáktól jobbra eső sávban szálló szemek; itt semmi nem épül fel."""
        image = sand.image(k).copy()
        return sum(image.pixelColor(x, y).alpha() > 20 for x in range(592, 600) for y in range(0, 400))
    middle = sum(outside(k) for k in (.2, .3, .4))
    assert middle > 5 and sum(outside(k) for k in (.96, .98, 1)) < middle * .3 and outside(1) == 0


@pytest.mark.parametrize("seconds", homokfuvas.SECONDS)
@pytest.mark.parametrize("kind", ["little", "rajzolt"])
def test_minden_hossznal_kesz_a_vegere(app, seconds, kind):
    one = _make(kind, seconds=seconds)
    early, last = one.image(.1), one.image(1)
    assert _ready(early, 60, "#20a040") < 20
    assert last.pixelColor(100, 200) == QColor("#20a040") and last.pixelColor(20, 380 // 2) == QColor("#2060c0")
    one.close()


def test_kozben_atrendezodo_kartyak(sand):
    parts = _parts()
    parts[3] = (QRectF(330, 60, 250, 100), parts[3][1].copy(0, 0, 250, 100))
    sand.move(parts)
    last = sand.image(1)
    assert last.pixelColor(450, 100).alpha() == 255 and last.pixelColor(450, 330).alpha() == 0


@pytest.mark.parametrize("kind", ["little", "rajzolt"])
@pytest.mark.parametrize("count", [1, 2, 3])
def test_keves_kartyaval_is_megy(app, kind, count):
    """Kártya nélkül, illetve egyetlen kártyával sem áll el."""
    one = _make(kind, _parts()[:count])
    assert _seen(one.image(.5)) > 0 and one.image(1).pixelColor(300, 20) == QColor("#c03020")
    one.close()


def test_vilagos_hatteren_sotetebb_a_homok(app):
    def tone(light):
        one = _make("rajzolt", light=light)
        out = [sum(grain[-1]) for part in one.parts for grain in part.grains]
        return sum(out) / len(out)
    assert tone(True) < tone(False) - 80


def test_elveszett_videokartya_utan_a_rajzolt_folytatja(app):
    class Rossz(homokepites.RajzoltEpites):
        def image(self, _k):
            raise RuntimeError("elveszett")
    target = QImage(SIZE, QImage.Format.Format_ARGB32_Premultiplied)
    p = QPainter(target)
    left = homokfuvas.paint(p, Rossz(_parts(), SIZE, 1.0, 10, True), 1)
    p.end()
    assert type(left) is homokepites.RajzoltEpites and (left.seconds, left.light, left.size) == (10, True, SIZE)
    assert target.pixelColor(180, 200) == QColor("#20a040")


def test_lassu_videokartyan_ritkul_a_homok(app, monkeypatch):
    one = _make("little")
    monkeypatch.setattr(homokepites, "LATE", 0)                  # minden kép lassúnak számít
    for n in range(7):
        one.image(.3 + n / 1000)
    assert one.thin == 1                                         # néhány lassú kép még nem számít
    for n in range(7, 20):
        one.image(.3 + n / 1000)
    assert .4 < one.thin < .8
    monkeypatch.setattr(homokepites, "LATE", 10)                 # újra bírja a gép: visszajön a sűrű homok
    for n in range(90):
        one.image(.4 + n / 1000)
    assert one.thin == 1 and one.image(1).pixelColor(180, 200) == QColor("#20a040")
    one.close()


def test_a_hatter_vilagossaga(app, monkeypatch):
    got = []
    monkeypatch.setattr(homokepites, "make", lambda *args: got.append(args[-1]))
    from PyQt6.QtGui import QPixmap
    for color in ("#e8eef8", "#101418"):
        pix = QPixmap(40, 30)
        pix.fill(QColor(color))
        for bg in (pix, QColor(color)):
            sand_maker(BUILD, _parts(), SIZE, 1.0, "little", 30, False, bg)
    assert got == [True, True, False, False]


def test_valaszto(app):
    st = QSettings("kapocs-teszt", "epites")
    st.clear()
    assert EFFECTS[8] == BUILD == "Épülő homok" and BUILD in LAYERED and EFFECTS[6] == SAND
    panel = EffectPanel(st)
    panel.resize(820, 620)
    panel.show()
    app.processEvents()
    button = panel.effects.button(8)
    top = panel.effects.button(EFFECTS.index(GUST))
    others = [panel.effects.button(i) for i in range(len(EFFECTS)) if EFFECTS[i] != GUST]
    assert all(top.y() < one.y() for one in others) and top.width() > others[0].width() * 1.8            # a kiemelt effekt legfelül
    assert button in others and len({(one.x(), one.y()) for one in others}) == len(others) == len(EFFECTS) - 1    # nem takarják egymást
    button.click()
    assert not panel.sand_row.isHidden() and panel.veils.isHidden() and panel.speeds.button(0).isHidden()
    panel.lengths.button(1).click()                              # a hossz átállítása nem vált át a Homokfúvásra
    assert panel.preview.effect == BUILD and panel.slider.maximum() == 10000 + SHINE == duration(BUILD, 10)
    panel.slider.setValue(4000)
    half = panel.preview.grab().toImage()
    assert isinstance(panel.preview.sand, (homokepites.Epites, homokepites.RajzoltEpites))
    panel.slider.setValue(10000)
    assert panel.preview.grab().toImage() != half
    panel.effects.button(6).click()
    panel.slider.setValue(4000)
    panel.preview.grab()
    assert not panel.veils.isHidden()
    assert not isinstance(panel.preview.sand, (homokepites.Epites, homokepites.RajzoltEpites))
    button.click()
    panel.save(st)
    assert st.value("glass/effect") == BUILD and homokfuvas.options(st)[1] == 10
    assert EffectPanel(st).preview.effect == BUILD
    panel.close()
    panel.deleteLater()


def test_a_valaszto_az_uveghatas_lap_tetejen(shared_ctrl, app):
    from kapocs.beallitasok import SettingsDialog
    dialog = SettingsDialog(shared_ctrl)
    try:
        page = next(dialog.tabs.widget(i) for i in range(dialog.tabs.count()) if dialog.tabs.tabText(i) == "Üveghatás")
        area = page if isinstance(page, QScrollArea) else page.findChild(QScrollArea)
        assert area.widget().layout().itemAt(0).widget() is dialog.effects
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_inditaskor(shared_ctrl, app, monkeypatch):
    winds = []

    class Wind:
        def __init__(self, seconds):
            self.seconds, self.stopped = seconds, False
            winds.append(self)

        def stop(self):
            self.stopped = True
    monkeypatch.setattr(homokfuvas, "Szel", Wind)
    monkeypatch.delenv("KAPOCS_NO_INTRO", raising=False)
    win, st = shared_ctrl.window, shared_ctrl.settings
    values = {"glass/effect": BUILD, "glass/intro_choice": True, "glass/reduced": False, "glass/speed": "0.1",
              "glass/sand_grain": "big", "glass/sand_seconds": 10, "glass/classic_intro": False,
              "opt/intro": True, "opt/intro_sound": True, "opt/glass": True}
    before = {key: st.value(key) for key in values}

    def wait(done):
        until = time.monotonic() + 8
        while not done() and time.monotonic() < until:
            QTest.qWait(20)
        return done()
    try:
        for key, value in values.items():
            st.setValue(key, value)
        win.show()
        win.select(win.home_index)
        app.processEvents()
        shared_ctrl._play_intro()
        layer, = [w for w in win.findChildren(GlassIntro) if w.isVisible()]
        assert wait(lambda: layer.t > 0)
        assert isinstance(layer.sand, (homokepites.Epites, homokepites.RajzoltEpites)) and layer.sand.seconds == 10
        assert layer.t < .3 and winds[0].seconds == pytest.approx(10 / layer.speed)      # a lassítás (0.1×) erre nem hat
        wide = layer.width()
        win.resize(win.width() + 14, win.height())
        assert wait(lambda: layer.width() != wide and layer.sand is not None
                    and layer.sand.size == homokfuvas.pixels(layer.size(), layer.devicePixelRatioF()))
        layer._clock = type("Ora", (), {"elapsed": lambda self: 60000})()
        layer._tick()
        assert not layer.isVisible() and layer.sand is None and not winds[0].stopped
        win.resize(win.width() - 14, win.height())
    finally:
        for one in win.findChildren(GlassIntro):
            if one.isVisible():
                one.finish()
        for key, value in before.items():
            st.remove(key) if value is None else st.setValue(key, value)
