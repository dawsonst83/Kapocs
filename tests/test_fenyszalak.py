"""Fényszálak + Aurora: a nyolcadik indulási effekt rajza, beállítása és indulása."""
import time

import pytest
from PyQt6.QtCore import QPointF, QRectF, QSettings, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap
from PyQt6.QtTest import QTest

from kapocs import fenyszalak
from kapocs.prizma import EFFECTS, FIBER, LAYERED, EffectPanel, GlassIntro, duration

W, H = 600, 400
PLACES = ((QRectF(60, 5, 530, 40), "#c03020"), (QRectF(5, 5, 45, 380), "#2060c0"),
          (QRectF(60, 60, 200, 300), "#20a040"), (QRectF(360, 60, 220, 300), "#8040c0"))


def _parts(dpr=1.0):
    out = []
    for rect, color in PLACES:
        pix = QPixmap((rect.size() * dpr).toSize())
        pix.setDevicePixelRatio(dpr)
        pix.fill(QColor(color))
        out.append((rect, pix))
    return out


def _image(t, parts=None, dpr=1.0):
    image = QImage(round(W * dpr), round(H * dpr), QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(dpr)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    fenyszalak.paint(p, _parts(dpr) if parts is None else parts, W, H, t)
    p.end()
    return image


def _whole(image, rect, color):
    """A kártya kész (eredeti színű, teljesen fedő) mintapontjainak aránya."""
    want, points = QColor(color), [(x, y) for x in range(int(rect.left()) + 3, int(rect.right()) - 2, 7)
                                   for y in range(int(rect.top()) + 3, int(rect.bottom()) - 2, 7)]
    good = 0
    for x, y in points:
        c = image.pixelColor(x, y)
        good += c.alpha() > 250 and max(abs(c.red() - want.red()), abs(c.green() - want.green()),
                                        abs(c.blue() - want.blue())) <= 4
    return good / len(points)


def test_a_szal_a_kartya_szeleig_er(app):
    for rect, _color in PLACES:
        points = fenyszalak.wire(rect, W, H)
        assert points[0] == QPointF(W / 2, H / 2)
        end = points[-1]
        assert end.x() in (rect.left(), rect.right()) or end.y() in (rect.top(), rect.bottom())
        assert all(a.x() == b.x() or a.y() == b.y() for a, b in zip(points, points[1:]))     # derékszögben törik
        length = fenyszalak._length(points)
        half = fenyszalak._until(points, length / 2)
        assert fenyszalak._length(half) == pytest.approx(length / 2)
        assert fenyszalak._until(points, length * 2)[-1] == end
    assert len(fenyszalak.wire(QRectF(100, 100, 400, 200), W, H)) == 1       # ami középen van, ahhoz nem kell szál


def test_elobb_a_szalak_aztan_a_sarki_feny(app):
    start = _image(0)
    assert not any(start.pixelColor(x, y).alpha() for x in range(0, W, 9) for y in range(0, H, 9))
    early = _image(.12)
    assert early.pixelColor(W // 2, H // 2).alpha() > 100                    # középen világít
    assert not early.pixelColor(2, 2).alpha() and not early.pixelColor(W - 2, H - 2).alpha()
    left, right = PLACES[2], PLACES[3]
    faint = _image(fenyszalak.RUN[1] + .06)                                   # minden szál odaért, halvány kártyák
    assert .2 < faint.pixelColor(560, 340).alphaF() < .9 and not _whole(faint, *right)
    passing = _image(.70)                                                     # balról jobbra készül el
    assert _whole(passing, *left) > _whole(passing, *right)
    for t in (fenyszalak.AURORA[1], .999, 1):
        last = _image(t)
        assert all(_whole(last, *place) == 1 for place in PLACES)             # a végén nincs ugrás
        assert not last.pixelColor(310, 200).alpha()                          # a kártyák közt az asztal látszik


def test_nincs_res_a_darabok_kozt(app):
    """Nagyított (1,25×) képernyőn se maradjon csík az áthaladó sarki fény sávjai közt."""
    for dpr in (1.0, 1.25, 1.5):
        image = QImage(round(W * dpr), round(H * dpr), QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(dpr)
        image.fill(Qt.GlobalColor.transparent)
        rect, pic = _parts(dpr)[0]
        p = QPainter(image)
        fenyszalak._card(p, rect, pic, .4, 400, 200)
        p.end()
        row = [image.pixelColor(x, round(20 * dpr)).alpha() for x in range(round(62 * dpr), round(588 * dpr))]
        assert all(b <= a + 1 and a - b <= 12 for a, b in zip(row, row[1:])), dpr
        assert row[0] == 255 and row[-1] == pytest.approx(102, abs=2)


def test_ures_es_apro_kep(app):
    for t in (0, .2, .5, .9, 1):
        _image(t, [])
        p = QPainter(small := QImage(1, 1, QImage.Format.Format_ARGB32_Premultiplied))
        fenyszalak.paint(p, _parts(), 1, 1, t)
        p.end()
        assert not small.isNull()


def test_beallitasok(app):
    st = QSettings("kapocs-teszt", "fenyszalak")
    st.clear()
    assert EFFECTS[7] == FIBER == "Fényszálak + Aurora" and FIBER in LAYERED
    assert duration(FIBER) == fenyszalak.LENGTH == 5000
    panel = EffectPanel(st)
    panel.show()
    panel.effects.button(7).click()
    assert not panel.effects.button(7).icon().isNull()
    assert panel.sand_row.isHidden() and not panel.speeds.button(0).isHidden() and panel.slider.maximum() == 5000
    panel.stop()
    seen = []
    for ms in (0, 1200, 3000, 4999, 5000):
        panel.slider.setValue(ms)
        seen.append(panel.preview.grab().toImage())
    assert seen[0] != seen[1] != seen[2] != seen[4]
    panel.save(st)
    assert st.value("glass/effect") == FIBER
    panel.close()
    panel.deleteLater()


def test_inditaskor(shared_ctrl, app, monkeypatch):
    from kapocs import prizma_inditas
    sounds = []
    monkeypatch.setattr(prizma_inditas, "start_audio", lambda parent: sounds.append(parent))
    monkeypatch.delenv("KAPOCS_NO_INTRO", raising=False)
    win, st = shared_ctrl.window, shared_ctrl.settings
    values = {"glass/effect": FIBER, "glass/intro_choice": True, "glass/reduced": False, "glass/speed": "1.0",
              "glass/classic_intro": False, "opt/intro": True, "opt/intro_sound": True, "opt/glass": True}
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
        assert layer.parts and layer.sand is None and layer.soft is None
        assert not sounds                                        # az üvegkártyák 10 mp-es hangja nem illik hozzá
        layer._timer.stop()
        pictures = []
        for t in (.2, .6, .99):
            layer.t = t
            pictures.append(layer.grab().toImage())
        assert pictures[0] != pictures[1] != pictures[2]
        QTest.mouseClick(layer, Qt.MouseButton.LeftButton)       # kattintásra azonnal kész
        assert not layer.isVisible()
    finally:
        for one in win.findChildren(GlassIntro):
            if one.isVisible():
                one.finish()
        for key, value in before.items():
            st.remove(key) if value is None else st.setValue(key, value)
        app.processEvents()
