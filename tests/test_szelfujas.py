"""Végleges törlés: az ikon a helyén, balról jobbra porrá válik; csak a tényleg törölt fájl, és a végén rendeződik a lista."""
import os
import random
import time

import pytest
from PyQt6.QtCore import QRect, Qt
from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtWidgets import QWidget

from kapocs import szelfujas
from kapocs.fajlikonok import document_icon
from kapocs.szelfujas import Kep


def _shot(effect, u):
    for g in effect.glasses:
        g.t = u * szelfujas.WHOLE
    pix = QPixmap(effect.size())
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    for g in effect.glasses:
        g.paint(p)
    p.end()
    return pix.toImage()


def _ink(image, rect):
    return sum(image.pixelColor(x, y).alpha() for x in range(rect.left(), rect.right(), 3)
               for y in range(rect.top(), rect.bottom(), 3))


def test_balrol_jobbra_porlad(app):
    window = QWidget()
    window.resize(900, 400)
    kep = Kep.from_icon(document_icon("part"), QRect(140, 150, 96, 96), 1.0)
    effect = szelfujas.Szelfujas(window, [kep], seed=3)
    icon = kep.rect.translated(-effect.pos())
    right = QRect(icon.right() + 40, icon.top() - 40, 200, icon.height() + 80)
    start, middle, end = (_shot(effect, u) for u in (0.0, .5, .999))
    assert _ink(start, icon) > 1000 and _ink(start, right) == 0                   # először az ép ikon van ott
    left, rest = QRect(icon.left(), icon.top(), 30, 96), QRect(icon.right() - 38, icon.top(), 30, 96)
    early = _shot(effect, .3)
    assert _ink(early, left) < .5 * _ink(start, left) and _ink(early, rest) > .85 * _ink(start, rest)     # balról fogy
    same = QRect(icon.right() - 30, icon.top() + 4, 12, 20)                       # ami még ép, az képpontra a helyén van
    calm = szelfujas.Szelfujas(window, [kep], seed=3)
    glass, still = calm.glasses[0], QPixmap(calm.size())
    glass.t = .3 * szelfujas.WHOLE
    still.fill(Qt.GlobalColor.transparent)
    p = QPainter(still)
    glass._paint_body(p, .3)
    p.end()
    assert still.toImage().copy(same) == start.copy(same)
    assert _ink(middle, right) > 20 * 255                                         # a homok jobbra száll
    assert _ink(_shot(effect, 0.0), icon) == _ink(start, icon)                    # visszatekerve újra ép
    fronts = [effect.glasses[0].front(u / 20) for u in range(21)]
    assert fronts == sorted(fronts) and fronts[0] < 0 and fronts[-1] > 1
    assert _ink(end, end.rect()) < .02 * _ink(middle, middle.rect())              # a végén nem marad semmi


def test_hang():
    samples = szelfujas.wind_samples(.5, rnd=random.Random(1))
    n = len(samples)
    power = [sum(abs(v) for v in part) for part in (samples[:n // 8], samples[n * 3 // 8:n // 2], samples[-n // 8:])]
    assert max(map(abs, samples)) <= .33 and power[1] > 3 * power[0] and power[1] > 3 * power[2]


def test_a_hely_uresen_marad_amig_porlik(shared_ctrl, app, tmp, quiet, monkeypatch):
    from PyQt6.QtCore import QEvent, QPointF
    from PyQt6.QtGui import QMouseEvent
    monkeypatch.setattr(szelfujas, "LONG", 2.4)
    window, page = shared_ctrl.window, shared_ctrl.window.files_page
    folder = os.path.join(tmp, "hely")
    _fill(folder, [f"{c}.txt" for c in "abcde"])
    window.stack.setCurrentWidget(page)
    listed = page.icons.isHidden()
    page.set_view("icons") if hasattr(page, "set_view") else (page.tree.hide(), page.icons.show())
    page.go(folder)
    view, spot = page.icons, lambda c: page.icons.visualRect(page.model.index(f"{folder}/{c}.txt"))
    assert _wait(app, lambda: spot("e").height() > 0 and page.model.rowCount(page.model.index(folder)) == 5)
    _wait(app, lambda: False, .2)
    old = {c: spot(c) for c in "abcde"}
    try:
        page._delete_paths([f"{folder}/b.txt"])
        effect, = _effect(window)
        assert _wait(app, lambda: page.model.rowCount(page.model.index(folder)) == 4)
        _wait(app, lambda: False, .3)
        assert not effect.free and all(spot(c) == old[c] for c in "acde")          # senki nem csúszik a helyére
        assert not view.indexAt(old["b"].center()).isValid()                       # és arra kattint, amit lát
        assert page.model.filePath(view.indexAt(old["d"].center())) == f"{folder}/d.txt"
        view.viewport().grab()
        assert _wait(app, lambda: view.held is None) and spot("c") == old["b"] and spot("e") == old["d"]
        assert _wait(app, lambda: not _effect(window))
        page._delete_paths([f"{folder}/c.txt"])                                    # üres helyre kattintva azonnal rendeződik
        assert _wait(app, lambda: page.model.rowCount(page.model.index(folder)) == 3) and view.held
        at = QPointF(old["b"].center())
        press = QMouseEvent(QEvent.Type.MouseButtonPress, at, view.viewport().mapToGlobal(at),
                            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        view.mousePressEvent(press)
        assert view.held is None and spot("d") == old["b"]
    finally:
        window.select(window.home_index)
        if listed:
            page.icons.hide()
            page.tree.show()


def _wait(app, cond, secs=8):
    end = time.monotonic() + secs
    while not cond() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)
    return cond()


@pytest.fixture
def card(shared_ctrl, app, monkeypatch):
    from kapocs import duplikatum, szelfujas
    w = shared_ctrl.window
    size, card = w.size(), w.clean_page.dup
    monkeypatch.setattr(duplikatum, "load_thumb", lambda p: None)
    monkeypatch.setattr(duplikatum, "confirm", lambda *a: True)
    sounds = []
    monkeypatch.setattr(szelfujas, "play_sound", sounds.append)
    card.sounds = sounds
    w.resize(1500, 1200)
    w.stack.setCurrentWidget(w.clean_page)
    app.processEvents()
    yield card
    card._stop_breaking()
    card.tree.clear()
    card.tree.hide()
    card.actions.hide()
    card.build_gallery()
    for key in ("glass_break", "glass_break_sound"):
        shared_ctrl.settings.remove("opt/" + key)
    w.resize(size)
    w.select(w.home_index)
    app.processEvents()


def _groups(card, app, tmp, n):
    from PyQt6.QtWidgets import QScrollArea
    groups = []
    for g in range(n):
        data = os.urandom(3000)
        groups.append([os.path.join(tmp, f"{g}-{i}.jpg") for i in range(2)])
        for p in groups[-1]:
            with open(p, "wb") as f:
                f.write(data)
    card._done(groups)
    for _ in range(5):
        app.processEvents()
    # a lap többi kártyája még töltődhet, és közben lejjebb tolja a képeket: előbb nyugodjon meg
    last, since = None, time.monotonic()
    while time.monotonic() - since < 0.5:
        app.processEvents()
        time.sleep(0.005)
        now = card.mapTo(card.window().clean_page, card.rect().topLeft()), card.height()
        if now != last:
            last, since = now, time.monotonic()
    area = card.window().clean_page.findChild(QScrollArea)
    if area is not None:
        area.ensureWidgetVisible(card.prev_scroll)
    assert _wait(app, lambda: all(t.visibleRegion().boundingRect().height() > t.height() / 2 for t in card.tiles[:2]))
    return groups


def test_csak_a_torolt_torik_es_a_vegen_rendezodik(card, app, tmp, monkeypatch):
    from kapocs import szelfujas
    monkeypatch.setattr(szelfujas, "LONG", 0.5)
    (keep, gone), = _groups(card, app, tmp, 1)
    kept = card.tile_by_path[keep]
    place = kept.mapTo(card.window(), kept.rect().topLeft())
    card.remove()
    effect = card.breaking
    assert effect is not None and not os.path.exists(gone) and os.path.exists(keep)
    assert [g.kep.text[0] for g in effect.glasses] == ["+"] and card.sounds == [0.5]
    from PyQt6.QtCore import Qt
    assert effect.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    app.processEvents()
    assert kept.mapTo(card.window(), kept.rect().topLeft()) == place             # a másik kép közben a helyén marad
    assert _wait(app, lambda: effect.glasses[0].erased > 0)                      # már porlad
    assert _wait(app, lambda: card.breaking is None)
    assert not card.tiles and card.tree.topLevelItemCount() == 0                  # egy példány maradt: nincs csoport
    assert "1 fájl véglegesen törölve" in card.status.text()


def test_sikertelen_torles_kikapcsolas_es_oldalvaltas(card, app, tmp, shared_ctrl, monkeypatch):
    from kapocs import duplikatum, szelfujas
    _groups(card, app, tmp, 1)
    with monkeypatch.context() as m:
        m.setattr(duplikatum.os, "remove", lambda p: (_ for _ in ()).throw(OSError("védett")))
        card.remove()
    assert card.breaking is None and not card.sounds and len(card.tiles) == 2      # nem törlődött: nem törik
    shared_ctrl.settings.setValue("opt/glass_break", False)
    card.remove()
    assert card.breaking is None and not card.tiles
    shared_ctrl.settings.setValue("opt/glass_break", True)
    shared_ctrl.settings.setValue("opt/glass_break_sound", False)
    _groups(card, app, tmp, 2)
    card.remove()
    assert card.breaking is not None and len(card.breaking.glasses) >= 1 and not card.sounds
    w = card.window()
    w.select(w.home_index)                                                         # ott ne hulljon tovább
    assert _wait(app, lambda: card.breaking is None) and not card.tiles


def test_kiprobalas_a_beallitasokbol(shared_ctrl, app, monkeypatch):
    from kapocs import szelfujas
    monkeypatch.setattr(szelfujas, "LONG", 0.3)
    sounds = []
    monkeypatch.setattr(szelfujas, "play_sound", sounds.append)
    shared_ctrl.show_settings("glass")
    form = shared_ctrl.window.settings_form
    app.processEvents()
    form.break_try.click()
    effect = shared_ctrl.window.findChild(szelfujas.Szelfujas)
    assert effect is not None and not form.break_try.isEnabled() and sounds == [0.3]
    assert _wait(app, lambda: form.break_try.isEnabled())
    form.glass_break.setChecked(False)
    assert form.glass_break_sound.isEnabled()                                     # az áthelyezésnek is van hangja
    form.move_dust.setChecked(False)
    assert not form.glass_break_sound.isEnabled()
    form.accept()
    assert shared_ctrl.opt("glass_break", True) is False
    shared_ctrl.settings.remove("opt/glass_break")
    assert shared_ctrl.opt("move_dust", True) is False
    shared_ctrl.settings.remove("opt/move_dust")
    shared_ctrl.settings.remove("opt/glass_break_sound")


def test_masolas_kiprobalasa(shared_ctrl, app, monkeypatch):
    from kapocs import atvitel, porszallas, uveglap
    monkeypatch.setattr(atvitel.ProbaPanel, "LENGTH", 0.4)
    monkeypatch.setattr(atvitel.ProbaPanel, "STAY", 50)
    monkeypatch.setattr(porszallas, "LONG", .6)
    monkeypatch.setattr(porszallas, "BORN", .6)
    sounds = []
    monkeypatch.setattr(porszallas, "play_sound", sounds.append)
    saved = (uveglap.text_ink(), uveglap.icon_ink(), *uveglap.tint())
    shared_ctrl.show_settings("glass")
    form = shared_ctrl.window.settings_form
    app.processEvents()
    form.own_tint = "Sárga"
    form._set_ink("#112233", "#445566")
    for button, title in ((form.copy_try, "Másolás"), (form.move_try, "Áthelyezés")):
        button.click()
        panel = form._demo_panel
        assert panel.isVisible() and title in panel.title.text() and panel.moving == (title == "Áthelyezés")
        assert uveglap.text_ink() == "#112233" and uveglap.tint()[0] == "Sárga"     # a mentetlen színek látszanak
        assert not form.break_try.isEnabled()
        assert _wait(app, lambda: form._demo_effect is not None)                     # lefut, és a porhatás jön
        item, = form._demo_effect.items
        assert not panel.isVisible() and item.keep == (title == "Másolás") and item.src is not None
        assert uveglap.text_ink() == "#112233" and not button.isEnabled()
        assert _wait(app, lambda: form._demo_effect is None)
        assert (uveglap.text_ink(), uveglap.icon_ink(), *uveglap.tint()) == saved and button.isEnabled()
    assert len(sounds) == 2
    form.pack_try.click()                                                            # csomagolás: ablak nélkül, a semmiből
    assert form._demo_panel is None and form._demo_effect.items[0].src is None and len(sounds) == 3
    assert _wait(app, lambda: form._demo_effect is None) and form.pack_try.isEnabled()
    form.move_dust.setChecked(False)
    form.move_try.click()                                                            # kikapcsolt porhatásnál csak az ablak
    assert _wait(app, lambda: form.move_try.isEnabled()) and len(sounds) == 3
    form.move_dust.setChecked(True)
    monkeypatch.setattr(atvitel.ProbaPanel, "LENGTH", 60)
    form.copy_try.click()
    form._demo_panel.cancel_btn.click()                                              # Mégse
    assert form._demo_panel is None and form._demo_effect is None and uveglap.tint()[0] == saved[2]
    form.copy_try.click()
    panel = form._demo_panel
    form.reject()                                                                    # a Beállítások bezárása is leállítja
    assert not panel.isVisible() and form._demo_effect is None and uveglap.text_ink() == saved[0]


def _fill(folder, names):
    for n in names:
        path = os.path.join(folder, n)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"x" * 2048)


def _effect(window):
    from kapocs.szelfujas import Szelfujas
    return [e for e in window.findChildren(Szelfujas) if not e._over]


@pytest.fixture
def quiet(monkeypatch):
    from kapocs import szelfujas
    sounds = []
    monkeypatch.setattr(szelfujas, "play_sound", sounds.append)
    monkeypatch.setattr(szelfujas, "LONG", 0.5)
    monkeypatch.setattr(szelfujas, "SHORT", 0.4)
    return sounds


def test_fajlkezelo_torlese(shared_ctrl, app, tmp, quiet, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox
    from kapocs import fajlkezelo
    w, page = shared_ctrl.window, shared_ctrl.window.files_page
    folder = os.path.join(tmp, "m")
    _fill(folder, [f"{c}.txt" for c in "abcdef"] + ["mappa/x.bin"])
    w.stack.setCurrentWidget(page)
    page.go(folder)
    view = page.icons if page.icons.isVisible() else page.tree
    row = lambda n: view.visualRect(page.model.index(f"{folder}/{n}"))             # noqa: E731
    assert _wait(app, lambda: page.model.rowCount(page.model.index(folder)) == 7 and row("f.txt").height() > 0)
    _wait(app, lambda: False, 0.2)
    page._delete_paths([f"{folder}/{n}" for n in ("a.txt", "b.txt", "d.txt", "mappa")])
    effect, = _effect(w)
    assert [g.kep.text for g in effect.glasses if g.kep.text] == ["+8,0 KB"] and len(quiet) == 1
    assert "8,0 KB felszabadult" in page.status.text()
    assert _wait(app, lambda: not _effect(w))
    assert sorted(os.listdir(folder)) == ["c.txt", "e.txt", "f.txt"]
    # Kuka: a hely még nem szabadult fel, ezt ki is írja
    monkeypatch.setattr(fajlkezelo, "confirm", lambda *a, **k: True)
    monkeypatch.setattr(fajlkezelo, "move_to_trash", lambda p: os.remove(p) or True)
    monkeypatch.setattr(page, "selected", lambda: [f"{folder}/c.txt"])
    _wait(app, lambda: False, 0.2)
    page.trash()
    assert not _effect(w) and len(quiet) == 1                                       # a Kukába kerülő fájl nem válik porrá
    assert "Kuka ürítésekor" in page.status.text()
    page._delete_paths([f"{folder}/f.txt"])
    assert _effect(w)
    w.select(w.home_index)                                                          # másik oldal: abbamarad
    assert not _effect(w)
    # ami nem törlődött, az nem törik; kikapcsolva semmi
    w.stack.setCurrentWidget(page)
    _wait(app, lambda: False, 0.2)
    with monkeypatch.context() as m:
        m.setattr(QMessageBox, "warning", lambda *a, **k: None)
        m.setattr(fajlkezelo.os, "remove", lambda p: (_ for _ in ()).throw(OSError("védett")))
        page._delete_paths([f"{folder}/e.txt"])
    assert not _effect(w)
    shared_ctrl.settings.setValue("opt/glass_break", False)
    page._delete_paths([f"{folder}/e.txt"])
    shared_ctrl.settings.remove("opt/glass_break")
    assert not _effect(w) and "2,0 KB felszabadult" in page.status.text()
    w.select(w.home_index)


@pytest.mark.parametrize("mode", ["rows", "grid"])
def test_nas_oldal_torlese(shared_ctrl, app, tmp, quiet, monkeypatch, mode):
    from kapocs import ftp_oldal
    w, page = shared_ctrl.window, shared_ctrl.window.ftp_page
    folder = os.path.join(tmp, "n")
    _fill(folder, [f"{c}.txt" for c in "abcdef"])
    w.stack.setCurrentWidget(page)
    panel = page.local
    before = panel.mode
    panel.set_view(mode)
    panel.open_place(folder)
    panel.set_view(mode)
    assert _wait(app, lambda: panel.view().visualRect(panel.model.index(f"{folder}/a.txt")).height() > 0)
    _wait(app, lambda: False, 0.2)
    monkeypatch.setattr(ftp_oldal, "confirm", lambda *a, **k: True)
    page._delete(panel, [f"{folder}/a.txt", f"{folder}/b.txt"])
    effect, = _effect(w)
    # Egy törött fájlikon minden eltűnt elemhez, az ikonon kívül átlátszó.
    assert len(effect.glasses) == 2 and len(quiet) == 1
    for glass in effect.glasses:
        image = glass.kep.pix.toImage()
        assert image.pixelColor(0, 0).alpha() == 0
        assert image.pixelColor(image.width()//2, image.height()//2).alpha() > 0
        assert glass.cells and glass.grains
    assert panel.freed == 4096 and not os.path.exists(f"{folder}/a.txt")
    assert _wait(app, lambda: not _effect(w))
    panel.set_view(before)
    w.select(w.home_index)
