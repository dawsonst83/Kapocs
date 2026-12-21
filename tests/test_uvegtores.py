"""Üvegtörés törléskor: a szilánkok lefedik a képet, csak a tényleg törölt fájl törik, és a végén rendeződik a lista."""
import os
import random
import time
import wave

import pytest


def _wait(app, cond, secs=8):
    end = time.monotonic() + secs
    while not cond() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)
    return cond()


def test_szilankok_lefedik_a_kepet():
    from kapocs.uvegtores import area, shatter
    for seed in range(15):
        for spokes in (9, 15):
            _hit, cracks, shards = shatter(236, 290, random.Random(seed), spokes)
            assert cracks and 40 < len(shards) < 260
            assert abs(sum(area(s) for s in shards) - 236 * 290) < 0.02 * 236 * 290          # se lyuk, se átfedés
            assert all(-1e-6 <= x <= 236 + 1e-6 and -1e-6 <= y <= 290 + 1e-6 for s in shards for x, y in s)


def test_hang(tmp):
    from kapocs.intro import SR, write_wav
    from kapocs.uvegtores import BREAK, FAST, glass_samples
    s = glass_samples(FAST, rnd=random.Random(2))
    assert len(s) >= SR * FAST and 0.49 < max(map(abs, s)) <= 0.5001
    k = FAST / 3
    loud = lambda a, b: max(map(abs, s[int(a * k * SR):int(b * k * SR)]))      # noqa: E731
    assert loud(0, 0.14) == 0 and loud(BREAK, BREAK + 0.2) > loud(2.6, 2.95)    # csend, csattanás, elhalkulás
    write_wav(f"{tmp}/u.wav", s)
    with wave.open(f"{tmp}/u.wav") as w:
        assert w.getnframes() == len(s)


@pytest.fixture
def card(shared_ctrl, app, monkeypatch):
    from kapocs import duplikatum, uvegtores
    w = shared_ctrl.window
    size, card = w.size(), w.clean_page.dup
    monkeypatch.setattr(duplikatum, "load_thumb", lambda p: None)
    monkeypatch.setattr(duplikatum, "confirm", lambda *a: True)
    sounds = []
    monkeypatch.setattr(uvegtores, "play_sound", sounds.append)
    monkeypatch.setattr(uvegtores, "prepare_sound", lambda: None)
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
    from kapocs import uvegtores
    monkeypatch.setattr(uvegtores, "DURATION", 0.5)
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
    assert _wait(app, lambda: effect.glasses[0].t > uvegtores.BREAK + 0.9)
    glass = effect.glasses[0]
    assert any(s.y > glass.y + glass.h for s in glass.shards) or glass.dust
    assert _wait(app, lambda: card.breaking is None)
    assert not card.tiles and card.tree.topLevelItemCount() == 0                  # egy példány maradt: nincs csoport
    assert "1 fájl véglegesen törölve" in card.status.text()


def test_sikertelen_torles_kikapcsolas_es_oldalvaltas(card, app, tmp, shared_ctrl, monkeypatch):
    from kapocs import duplikatum, uvegtores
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
    from kapocs import uvegtores
    monkeypatch.setattr(uvegtores, "DURATION", 0.3)
    sounds = []
    monkeypatch.setattr(uvegtores, "play_sound", sounds.append)
    shared_ctrl.show_settings("glass")
    form = shared_ctrl.window.settings_form
    app.processEvents()
    form.break_try.click()
    effect = shared_ctrl.window.findChild(uvegtores.Uvegtores)
    assert effect is not None and not form.break_try.isEnabled() and sounds == [0.3]
    assert _wait(app, lambda: form.break_try.isEnabled())
    form.glass_break.setChecked(False)
    assert not form.glass_break_sound.isEnabled()
    form.accept()
    assert shared_ctrl.opt("glass_break", True) is False
    shared_ctrl.settings.remove("opt/glass_break")
    shared_ctrl.settings.remove("opt/glass_break_sound")


def test_masolas_kiprobalasa(shared_ctrl, app, monkeypatch):
    from kapocs import atvitel, uveglap
    monkeypatch.setattr(atvitel.ProbaPanel, "LENGTH", 0.4)
    monkeypatch.setattr(atvitel, "HIDE_AFTER_MS", 50)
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
        panel.autoclose.setChecked(True)
        assert _wait(app, lambda: form._demo_panel is None)                          # lefut és bezárul
        assert (uveglap.text_ink(), uveglap.icon_ink(), *uveglap.tint()) == saved and button.isEnabled()
    monkeypatch.setattr(atvitel.ProbaPanel, "LENGTH", 60)
    form.copy_try.click()
    form._demo_panel.cancel_btn.click()                                              # Mégse
    assert form._demo_panel is None and uveglap.tint()[0] == saved[2]
    form.copy_try.click()
    panel = form._demo_panel
    form.reject()                                                                    # a Beállítások bezárása is leállítja
    assert not panel.isVisible() and uveglap.text_ink() == saved[0]


def test_lapos_uveg_is_hezagmentes():
    from kapocs.uvegtores import area, shatter_strip
    for seed in range(15):
        for w, h in ((800, 24), (1400, 30), (500, 120)):
            _hit, cracks, shards = shatter_strip(w, h, random.Random(seed))
            assert cracks and 60 < len(shards) < 400
            assert abs(sum(area(s) for s in shards) - w * h) < 0.01 * w * h


def _fill(folder, names):
    for n in names:
        path = os.path.join(folder, n)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"x" * 2048)


def _effect(window):
    from kapocs.uvegtores import Uvegtores
    return [e for e in window.findChildren(Uvegtores) if not e._over]


@pytest.fixture
def quiet(monkeypatch):
    from kapocs import uvegtores
    sounds = []
    monkeypatch.setattr(uvegtores, "play_sound", sounds.append)
    monkeypatch.setattr(uvegtores, "DURATION", 0.5)
    monkeypatch.setattr(uvegtores, "FAST", 0.4)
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
    effect, = _effect(w)
    assert (effect.glasses[0].kep.text, effect.glasses[0].kep.note) == ("2,0 KB", "a Kukában")
    assert "Kuka ürítésekor" in page.status.text()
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
        assert glass.shards
    assert panel.freed == 4096 and not os.path.exists(f"{folder}/a.txt")
    assert _wait(app, lambda: not _effect(w))
    panel.set_view(before)
    w.select(w.home_index)
