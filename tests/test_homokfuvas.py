"""Homokfúvás: a hetedik indulási effekt a videokártyával és nélküle, a beállításai és a hangja."""
import time

import pytest
from PyQt6.QtCore import QRectF, QSettings, QSize, Qt
from PyQt6.QtGui import QColor, QPainter, QPixmap
from PyQt6.QtTest import QTest

from kapocs import homokfuvas
from kapocs.prizma import EFFECTS, SAND, SHINE, EffectPanel, GlassIntro, duration, sand_time


class OpenGLHomok(homokfuvas.Homok):
    """A shaderpróbák Mesa szoftveres OpenGL-lel is lefuthatnak."""
    require_hardware = False


def _parts():
    """Fejléc, bal sáv és két kártya, mindegyik a maga színével."""
    out = []
    for rect, color in ((QRectF(60, 5, 530, 40), "#c03020"), (QRectF(5, 5, 45, 380), "#2060c0"),
                        (QRectF(60, 60, 250, 300), "#20a040"), (QRectF(330, 60, 250, 300), "#8040c0")):
        pix = QPixmap(rect.size().toSize())
        pix.fill(QColor(color))
        out.append((rect, pix))
    return out


def _seen(image, step=7):
    image = image.copy()
    return sum(image.pixelColor(x, y).alpha() > 20 for x in range(0, image.width(), step)
               for y in range(0, image.height(), step))


@pytest.fixture(params=["little", "big", "rajzolt"])
def sand(request, app):
    if request.param == "rajzolt":
        one = homokfuvas.RajzoltHomok(_parts(), QSize(600, 400))
    else:
        try:
            one = OpenGLHomok(_parts(), QSize(600, 400), 1.0, request.param)
        except Exception as error:  # noqa: BLE001
            pytest.skip(f"nincs videokártya: {error}")
    yield one
    one.close()


def test_a_kep_homokbol_osszeall(sand):
    amounts = [_seen(sand.image(k)) for k in (0, .5, .999)]
    assert amounts[0] < amounts[1] * .7 and amounts[1] > 0
    last = sand.image(.999)
    assert last.size() == QSize(600, 400)
    for x, y, color in ((300, 20, "#c03020"), (25, 200, "#2060c0"), (180, 200, "#20a040"), (450, 330, "#8040c0")):
        got, want = last.pixelColor(x, y), QColor(color)         # a végén minden képpont az eredeti, és jól áll
        assert abs(got.red() - want.red()) + abs(got.green() - want.green()) + abs(got.blue() - want.blue()) <= 6
    assert last.pixelColor(320, 200).alpha() == 0                # a kártyák közt az asztal látszik


def test_balrol_jobbra_epul(sand):
    def place(k, step=3):
        """→ (a szemek jobb széle, a bal és a jobb kártya kész képpontjai)"""
        image = sand.image(k).copy()
        far = max((x for x in range(0, 600, step) for y in range(0, 400, step) if image.pixelColor(x, y).alpha() > 60),
                  default=-1)
        whole = [sum(image.pixelColor(x, y) == QColor(color) for x in range(left, left + 250, 7)
                     for y in range(60, 360, 7)) for left, color in ((60, "#20a040"), (330, "#8040c0"))]
        return far, whole
    assert _seen(sand.image(0), 2) == 0                          # üres képpel kezdődik
    first = next(n / 100 for n in range(1, 60) if place(n / 100)[0] >= 0)
    assert place(first)[0] < 200                                 # a homok a bal szélről jön be
    half = next(n / 50 for n in range(1, 50) if place(n / 50)[1][0] > 700)
    left, right = place(half)[1]
    assert right < left * .5                                     # előbb a bal oldal áll össze
    after = sand.image(.92)                                      # kész a kép, de még száll rajta a homok
    assert after.pixelColor(575, 200).alpha() == 255 and after != sand.image(.94)
    end = sand.image(1)
    assert all(end.pixelColor(x, y).alpha() == 0 for x in range(591, 600) for y in range(0, 400, 5))


def test_a_kinyilt_bal_sav_a_kartyak_folott(sand):
    parts = _parts()
    parts[2] = (QRectF(20, 60, 250, 300), parts[2][1])
    sand.move(parts)
    last = sand.image(.999)
    assert last.pixelColor(35, 200).blue() > 150 and last.pixelColor(120, 200).green() > 120


def test_kozben_atrendezodo_kartyak(sand):
    parts = _parts()
    parts[3] = (QRectF(330, 60, 250, 100), parts[3][1].copy(0, 0, 250, 100))
    sand.move(parts)
    last = sand.image(.999)
    assert last.pixelColor(450, 100).alpha() == 255 and last.pixelColor(450, 330).alpha() == 0


def test_a_little_szeme_egy_keppont(app):
    try:
        one = OpenGLHomok(_parts(), QSize(600, 400), 1.0, "little")
    except Exception as error:  # noqa: BLE001
        pytest.skip(f"nincs videokártya: {error}")
    assert one.grain == homokfuvas.SIZE["little"] == 1 and one.count > 100000
    one.close()


def test_a_homok_surusodik_majd_elfogy(sand):
    def grains(k):
        """A kártyákon kívüli sávban szálló szemek; itt semmi nem épül fel."""
        return sum(_strip(sand.image(at), 384, 400) for at in (k - .015, k, k + .015))
    start, middle, late, end = grains(.06), grains(.5), grains(.86), grains(.97)
    assert start < middle * .5 and end < late < middle


def test_a_szemek_vizszintesen_szallnak(app):
    pix = QPixmap(12, 1)
    pix.fill(QColor("#20a040"))
    try:
        one = OpenGLHomok([(QRectF(560, 200, 12, 1), pix)], QSize(600, 400), 1.0, "little")
    except Exception as error:  # noqa: BLE001
        pytest.skip(f"nincs videokártya: {error}")
    rows, places, paces = set(), set(), []
    for n in range(1, 40):
        image = one.image(n / 40).copy()
        spots = {(x, y) for x in range(550) for y in range(400) if image.pixelColor(x, y).alpha() > 60}
        new = {y: x for x, y in spots}
        if n > 1:
            paces += [x - old[y] for y, x in new.items() if y in old and y != 200 and x > old[y]]
        old = new
        rows |= {y for _x, y in spots}
        places |= spots
    one.close()
    assert len(places) > 20 and len(rows) <= 13                  # tizenkét szem: mind a maga sorában marad
    assert len(paces) > 10 and max(paces) - min(paces) <= 1      # és mind egyforma gyorsan halad


@pytest.mark.parametrize("drawn", [False, True])
def test_minden_szem_beepulhet(app, drawn):
    """Kérésre egy szem sem száll át: a kártyákon kívüli sáv végig üres, a kész kép ugyanaz."""
    def make(settle):
        if drawn:
            return homokfuvas.RajzoltHomok(_parts(), QSize(600, 400), settle=settle)
        try:
            return OpenGLHomok(_parts(), QSize(600, 400), 1.0, "little", False, settle)
        except Exception as error:  # noqa: BLE001
            pytest.skip(f"nincs videokártya: {error}")
    usual, settled = make(False), make(True)
    steps = [n / 20 for n in range(1, 20)]
    assert sum(_strip(usual.image(k), 386, 400) for k in steps) > 0
    assert sum(_strip(settled.image(k), 386, 400) for k in steps) == 0
    assert _seen(settled.image(0), 2) == 0 and _seen(settled.image(.4)) > 0
    assert settled.image(1) == usual.image(1)
    settled.move(_parts())                                       # átrendeződés és a kártya elvesztése után is így marad
    left = homokfuvas.again(settled)
    assert left.settle and sum(_strip(left.image(k), 386, 400) for k in steps) == 0
    usual.close()
    left.close()


def test_a_szelfatylak_valaszthatok(app):
    def make(wind):
        try:
            return OpenGLHomok(_parts(), QSize(600, 400), 1.0, "little", wind)
        except Exception as error:  # noqa: BLE001
            pytest.skip(f"nincs videokártya: {error}")
    plain, windy = make(False), make(True)
    assert plain.image(.5) == make(False).image(.5) and plain.soft is None
    assert windy.image(.5) != plain.image(.5)
    veils = windy.wind
    windy.move(_parts())                                         # átrendeződés után is ugyanaz a szél fúj
    assert windy.wind is veils
    for k in (0, 1):                                             # az elején és a végén nyoma sincs
        assert windy.image(k) == plain.image(k)
    plain.close()
    windy.close()


def _strip(image, top, bottom):
    image = image.copy()
    return sum(image.pixelColor(x, y).alpha() > 60 for x in range(600) for y in range(top + 2, bottom))


def test_elveszett_videokartya_utan_a_rajzolt_folytatja(app):
    class Rossz(homokfuvas.RajzoltHomok):
        def image(self, k):
            raise RuntimeError("elveszett")
    target = QPixmap(600, 400)
    p = QPainter(target)
    left = homokfuvas.paint(p, Rossz(_parts(), QSize(600, 400)), .999)
    p.end()
    assert type(left) is homokfuvas.RajzoltHomok
    assert target.toImage().pixelColor(180, 200) == QColor("#20a040")


def test_beallitasok(app):
    st = QSettings("kapocs-teszt", "homok")
    st.clear()
    assert homokfuvas.options(st) == ("little", 60) and EFFECTS[6] == SAND == "Homokfúvás"
    st.setValue("glass/sand_seconds", "x")
    st.setValue("glass/sand_grain", "x")
    assert homokfuvas.options(st) == ("little", 60)
    panel = EffectPanel(st)
    panel.show()
    assert len(panel.effects.buttons()) == len(EFFECTS) == len(set(EFFECTS))                 # minden effektnek saját gombja van
    assert panel.sand_row.isHidden() and not panel.speeds.button(0).isHidden()
    panel.effects.button(6).click()
    assert not panel.sand_row.isHidden() and panel.speeds.button(0).isHidden()
    assert panel.slider.maximum() == 60000 + SHINE and panel.timer.isActive() and panel.timer.interval() == 10
    assert homokfuvas.SECONDS == (5, 10, 15, 30, 60, 90, 120) and len(panel.lengths.buttons()) == 7
    for i, seconds in enumerate(homokfuvas.SECONDS):
        panel.lengths.button(i).click()
        assert panel.slider.maximum() == 1000 * seconds + SHINE == duration(SAND, seconds)
    assert not panel.preview.veils and not panel.veils.isChecked()
    panel.veils.click()
    assert panel.preview.veils
    panel.lengths.button(3).click()
    panel.grains.button(0).click()
    assert panel.timer.interval() == 16                          # Big: 60 kocka másodpercenként
    panel.slider.setValue(9000)
    panel.preview.grab()
    assert panel.preview.sand is not None
    panel.slider.setValue(30000)                                # összeállt, még nincs rajta fény
    ready = panel.preview.grab().toImage()
    panel.slider.setValue(30000 + SHINE // 2)
    shining = panel.preview.grab().toImage()
    assert shining != ready
    panel.slider.setValue(panel.slider.maximum())
    assert panel.preview.grab().toImage() == ready
    panel.save(st)
    assert homokfuvas.options(st) == ("big", 30) and st.value("glass/effect") == SAND
    assert homokfuvas.windy(st)
    st.remove("glass/sand_wind")
    assert not homokfuvas.windy(st)                              # alapból nincs szél
    panel.effects.button(3).click()
    assert panel.sand_row.isHidden() and panel.preview.sand is None and panel.slider.maximum() == 1560
    panel.close()
    panel.deleteLater()


def test_a_feny_a_homok_utan_fut_vegig():
    assert sand_time(2500, 5) == (.5, 0) and sand_time(5000, 5) == (1, 0)
    k, light = sand_time(5000 + SHINE / 2, 5)
    assert k == 1 and light == pytest.approx(.5)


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
    values = {"glass/effect": SAND, "glass/intro_choice": True, "glass/reduced": False, "glass/speed": "0.1",
              "glass/sand_grain": "big", "glass/sand_seconds": 10, "glass/classic_intro": False,
              "opt/intro": True, "opt/intro_sound": True, "opt/glass": True}
    before = {key: st.value(key) for key in values}

    def wait(done):                                             # lassú gépen később indul és később méri újra
        until = time.monotonic() + 8
        while not done() and time.monotonic() < until:
            QTest.qWait(20)
        return done()

    def start():
        shared_ctrl._play_intro()
        layers = [w for w in win.findChildren(GlassIntro) if w.isVisible()]
        assert len(layers) == 1 and wait(lambda: layers[0].t > 0)
        return layers[0]
    try:
        for key, value in values.items():
            st.setValue(key, value)
        win.show()
        win.select(win.home_index)
        app.processEvents()
        layer = start()
        assert layer.sand is not None and 0 < layer.t < .3      # a lassítás (0.1×) erre nem hat
        assert winds[0].seconds == pytest.approx(10 / layer.speed) and not winds[0].stopped
        assert layer.sand.size == homokfuvas.pixels(layer.size(), layer.devicePixelRatioF())
        wide = layer.width()
        win.resize(win.width() + 14, win.height())
        assert wait(lambda: layer.width() != wide and layer.sand is not None
                    and layer.sand.size == homokfuvas.pixels(layer.size(), layer.devicePixelRatioF()))
        assert layer.isVisible()
        QTest.mouseClick(layer, Qt.MouseButton.LeftButton)      # kattintásra azonnal kész, és a szél is elhallgat
        assert not layer.isVisible() and layer.sand is None and winds[0].stopped
        app.processEvents()
        layer = start()
        layer._timer.stop()
        layer.t = 10000 / duration(SAND, 10)
        ready = layer.grab().toImage()
        layer.t = (10000 + SHINE / 2) / duration(SAND, 10)
        assert layer.grab().toImage() != ready                  # az összeállt Kezdőlapon végigfut a fény
        layer._clock = type("Ora", (), {"elapsed": lambda self: 60000})()
        layer._tick()
        assert not layer.isVisible() and layer.sand is None and not winds[1].stopped
        win.resize(win.width() - 14, win.height())
    finally:
        for key, value in before.items():
            st.remove(key) if value is None else st.setValue(key, value)


def test_a_weblap_nem_latszik_at_a_homokon(shared_ctrl, app, monkeypatch):
    """Szabad asztali módban a réteg átlátszó, a böngésző képe pedig az ablak többi része alatt van: a homok előtt
    a kész webkártya villant fel. A pillanatképen viszont rajta kell lennie a weblapnak."""
    from kapocs import prizma_inditas
    monkeypatch.delenv("KAPOCS_NO_INTRO", raising=False)
    win, st = shared_ctrl.window, shared_ctrl.settings
    home = win.home_page
    monkeypatch.setattr(win.central, "transparent_home", True, raising=False)
    values = {"glass/effect": SAND, "glass/intro_choice": True, "glass/reduced": False, "glass/sand_seconds": 10,
              "glass/classic_intro": False, "opt/intro": True, "opt/intro_sound": False, "opt/glass": True}
    before = {key: st.value(key) for key in values}
    places, real = [], prizma_inditas.capture

    def capture(window):
        places.append(card.view.pos())
        return real(window)

    def wait(done):
        until = time.monotonic() + 8
        while not done() and time.monotonic() < until:
            QTest.qWait(20)
        return done()
    monkeypatch.setattr(prizma_inditas, "capture", capture)
    card = home.add_webcard("http://localhost:9/homok", "Homok")
    try:
        for key, value in values.items():
            st.setValue(key, value)
        win.show()
        win.select(win.home_index)
        QTest.qWait(200)
        own, inside = card.view.geometry(), card.tabs.rect()
        assert inside.intersects(own)
        shared_ctrl._play_intro()
        layer, = [w for w in win.findChildren(GlassIntro) if w.isVisible()]
        assert not inside.intersects(card.view.geometry())       # már az első képkocka előtt sincs ott
        assert card.view.isVisible()                             # de nem áll le a lap
        assert wait(lambda: layer.t > 0)
        assert places and places[0] == own.topLeft()
        assert not inside.intersects(card.view.geometry())
        card.view.setGeometry(own)                               # az elrendezés közben visszatette
        assert wait(lambda: not inside.intersects(card.view.geometry()))
        taken = len(places)
        card.view.loadFinished.emit(True)                        # a most betöltött lappal újra elkészül a kép
        assert wait(lambda: len(places) > taken) and places[-1] == own.topLeft()
        layer.finish()
        assert card.view.geometry() == own
    finally:
        for one in win.findChildren(GlassIntro):
            if one.isVisible():
                one.finish()
        home.remove_webcard(card.data["id"])
        for key, value in before.items():
            st.remove(key) if value is None else st.setValue(key, value)
        app.processEvents()


def test_a_szel_elhallgattathato(monkeypatch, tmp):
    monkeypatch.setattr(homokfuvas.intro, "player", lambda: ["sleep", "30", "#"])
    monkeypatch.setattr(homokfuvas.tempfile, "mkstemp", _in(tmp))
    made = []
    real = homokfuvas.subprocess.Popen

    def start(cmd, *args, **more):                              # más háttérszál is indíthat közben programot: azt nem figyeli
        if list(cmd[:2]) != ["sleep", "30"]:
            return real(cmd, *args, **more)
        made.append(real(["sleep", "30"], **more))
        return made[-1]
    monkeypatch.setattr(homokfuvas.subprocess, "Popen", start)
    wind = homokfuvas.Szel(.2)
    until = time.monotonic() + 5
    while not made and time.monotonic() < until:
        time.sleep(.01)
    time.sleep(.05)
    wind.stop()
    assert made[0].wait(timeout=3) is not None
    until = time.monotonic() + 3
    import os
    while os.listdir(tmp) and time.monotonic() < until:
        time.sleep(.01)
    assert not os.listdir(tmp)                                   # az ideiglenes hangfájl nem marad ott


def _in(folder):
    import tempfile
    real = tempfile.mkstemp
    return lambda **more: real(dir=folder, **more)
