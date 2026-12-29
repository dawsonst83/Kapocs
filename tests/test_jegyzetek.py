"""Lebegő jegyzetek: mentés, lista, emlékeztető, csatolt fájlok, küldés, elrejtés, törlés."""
import json
import os
import time
from datetime import datetime, timedelta

import pytest
from PyQt6.QtCore import QMimeData, QPoint, QPointF, QSize, Qt, QUrl
from PyQt6.QtGui import QDropEvent, QTextCursor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox

from kapocs import jegyzetek


def wait(app, ready, seconds=5):
    end = time.monotonic() + seconds
    while not ready() and time.monotonic() < end:
        app.processEvents()
        time.sleep(.01)
    assert ready()


@pytest.fixture
def notes(shared_ctrl, app, tmp):
    """Tiszta jegyzetkezelő, saját fájllal."""
    n = shared_ctrl.notes
    old = n.path
    n.notes, n.path, n.saved = {}, os.path.join(tmp, "adat", "jegyzetek.json"), jegyzetek.packed([])
    n.apply()
    yield n
    n.notes = {}
    n.apply()
    n.timer.stop()
    n.clock.stop()
    n.finish()
    n.path, n.saved = old, jegyzetek.packed([])
    shared_ctrl.settings.remove("opt/notes")


def on_disk(notes):
    notes.finish()
    with open(notes.path, encoding="utf-8") as f:
        return json.load(f)["notes"]


# ---------------------------------------------------------------- mentés
def test_iras_kozben_magatol_ment(notes, app):
    card = notes.new()
    assert card.isVisible() and card.title.text() == ""
    QTest.keyClicks(card.body, "tej, kenyer")
    wait(app, lambda: os.path.exists(notes.path) and on_disk(notes)[0]["text"] == "tej, kenyer")
    assert os.stat(notes.path).st_mode & 0o777 == 0o600
    card.title.setFocus()
    card.title.setText("")
    QTest.keyClicks(card.title, "Bolt")
    notes.store()
    assert on_disk(notes)[0]["title"] == "Bolt" and jegyzetek.name_of(card.note) == "Bolt"
    assert jegyzetek.load_notes(notes.path)[0]["text"] == "tej, kenyer"


def test_serult_fajl_helyett_az_elozo_mentes(tmp):
    path = os.path.join(tmp, "jegyzetek.json")
    first, second = jegyzetek.fresh(text="egy"), jegyzetek.fresh(text="kettő")
    jegyzetek.save_notes(path, jegyzetek.packed([first]))
    jegyzetek.save_notes(path, jegyzetek.packed([first, second]))
    with open(path, "w") as f:
        f.write('{"notes": [')
    assert [n["text"] for n in jegyzetek.load_notes(path)] == ["egy"]
    assert [n for n in os.listdir(tmp) if ".hibas-" in n]              # a sérült fájl is megmarad
    assert jegyzetek.load_notes(os.path.join(tmp, "nincs.json")) == []


def test_hibas_adatok_nem_akasztjak_meg(tmp):
    path = os.path.join(tmp, "j.json")
    rows = [{"id": "a", "text": 5, "done": ["x", 1], "links": [{"path": "rel"}, 3, {"path": "/a"}], "color": "zz", "w": "nagy",
             "remind": "holnap", "x": "1", "level": 9}, "rossz", {"text": "azonosító nélkül"}]
    with open(path, "w") as f:
        json.dump({"notes": rows}, f)
    [note] = jegyzetek.load_notes(path)
    assert note["text"] == "" and note["done"] == [1] and note["links"] == [{"path": "/a"}] and note["color"] == "glass"
    assert note["w"] == jegyzetek.USUAL.width() and note["remind"] == "" and "x" not in note and note["level"] == 0


def test_mentesi_hiba_szol_es_ujraprobalja(notes, app, monkeypatch):
    said = []
    monkeypatch.setattr(notes.ctrl, "notify", lambda title, body: said.append(title))
    notes.new(text="fontos")
    good = notes.path
    notes.path = "/proc/nincs/jegyzetek.json"
    notes.store()
    wait(app, lambda: said)
    assert notes.timer.isActive()
    notes.store()
    notes.finish()
    app.processEvents()
    assert len(said) == 1 and notes.broken                            # másodszor már nem szól
    notes.path = good
    notes.store()
    assert on_disk(notes)[0]["text"] == "fontos"
    wait(app, lambda: not notes.broken)


def test_lassu_lemez_nem_akasztja_meg_a_gepelest(notes, app, monkeypatch):
    import threading
    release, old = threading.Event(), jegyzetek.save_notes
    monkeypatch.setattr(jegyzetek, "save_notes", lambda *a: (release.wait(10), old(*a)))
    card = notes.new(text="a")
    start = time.monotonic()
    notes.store()
    QTest.keyClicks(card.body, "bc")
    notes.store()
    assert time.monotonic() - start < 2
    release.set()
    assert on_disk(notes)[0]["text"] == "abc"                         # a mentések sorrendje is megmarad


# ---------------------------------------------------------------- lista
def test_pipalas_egerrel_es_szamlalo(notes, app):
    card = notes.new("shop", text="tej\n\nkenyér\nalma")
    card.resize(300, 300)
    app.processEvents()
    assert card.count.text() == "0/3" and card.body.side.isVisible()
    rows = list(card.body.lines())
    QTest.mouseClick(card.body.side, Qt.MouseButton.LeftButton, pos=QPoint(12, int(rows[2][1] + rows[2][2] / 2)))
    assert card.note["done"] == [2] and card.count.text() == "1/3"
    QTest.mouseClick(card.body.side, Qt.MouseButton.LeftButton, pos=QPoint(12, int(rows[1][1] + rows[1][2] / 2)))
    assert card.note["done"] == [2]                                   # üres sort nem lehet kipipálni
    assert jegyzetek.as_text(card.note) == "Bevásárlólista\n☐ tej\n☑ kenyér\n☐ alma"
    notes.drop_done(card.note["id"])
    assert card.note["text"] == "tej\n\nalma" == card.body.toPlainText() and card.note["done"] == []
    assert not card.grab().toImage().isNull()


def test_pipa_a_szovegevel_marad_sortoreskor(notes, app):
    card = notes.new("todo", text="egy\nkettő", done=[1])
    body = card.body
    cursor = QTextCursor(body.document().findBlockByNumber(1))
    body.setTextCursor(cursor)
    QTest.keyClick(body, Qt.Key.Key_Return)                           # a kipipált sor elé szúrt új sor
    assert card.note["text"] == "egy\n\nkettő" and card.note["done"] == [2]
    body.moveCursor(QTextCursor.MoveOperation.End)
    QTest.keyClick(body, Qt.Key.Key_Return)
    QTest.keyClicks(body, "harom")
    assert card.note["done"] == [2]                                   # az új sor nincs kipipálva
    QTest.keyClick(body, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    assert card.note["text"] == "egy\n\nharom\nkettő" and card.note["done"] == [3]
    QTest.keyClick(body, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    assert card.note["done"] == [2, 3]


def test_atalakitas_oda_es_vissza(notes):
    card = notes.new("todo", text="a\nb", done=[0])
    notes.set(card.note["id"], list=False)
    assert not card.body.boxes and card.count.text() == "" and jegyzetek.as_text(card.note).endswith("a\nb")
    notes.set(card.note["id"], list=True)
    assert card.body.done() == [0]


# ---------------------------------------------------------------- hely, méret, láthatóság
def test_mozgatas_meretezes_es_megjegyzes(notes, app):
    card = notes.new(text="x")
    before = QPoint(card.spot)
    area = card.screen().geometry()
    assert area.contains(area.topLeft() + before)
    spot = QPoint(card.width() // 2, card.height() - 25)
    QTest.mousePress(card, Qt.MouseButton.LeftButton, pos=spot)
    QTest.mouseMove(card, spot + QPoint(-90, 60))
    app.processEvents()
    QTest.mouseMove(card, spot + QPoint(-90, 60))
    QTest.mouseRelease(card, Qt.MouseButton.LeftButton, pos=spot)
    assert card.spot != before and (card.note["x"], card.note["y"]) == (card.spot.x(), card.spot.y())
    size = card.size()
    corner = QPoint(card.width() - 4, card.height() - 4)
    QTest.mousePress(card, Qt.MouseButton.LeftButton, pos=corner)
    QTest.mouseMove(card, corner + QPoint(40, 30))
    QTest.mouseRelease(card, Qt.MouseButton.LeftButton, pos=corner + QPoint(40, 30))
    assert card.size() == size + QSize(40, 30) == QSize(card.note["w"], card.note["h"])
    corner = QPoint(card.width() - 4, card.height() - 4)
    QTest.mousePress(card, Qt.MouseButton.LeftButton, pos=corner)
    QTest.mouseMove(card, QPoint(5, 5))
    QTest.mouseRelease(card, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
    assert card.size() == jegyzetek.SMALLEST
    place = QPoint(card.spot)
    notes.rebuild()
    assert notes.cards[card.note["id"]].spot == place


def test_cim_huzhato_es_kattintva_szerkesztheto(notes, app):
    card = notes.new(title="Cím")
    card.body.setFocus()
    card.title.clearFocus()
    before, pos = QPoint(card.spot), QPoint(20, 8)
    QTest.mousePress(card.title, Qt.MouseButton.LeftButton, pos=pos)
    QTest.mouseMove(card.title, pos + QPoint(-70, 40))
    QTest.mouseRelease(card.title, Qt.MouseButton.LeftButton, pos=pos + QPoint(-70, 40))
    assert card.spot != before and not card.title.hasFocus()
    assert card.title.focusPolicy() == Qt.FocusPolicy.TabFocus        # különben a kattintás előbb a kurzort tenné bele
    QTest.mouseClick(card.title, Qt.MouseButton.LeftButton, pos=pos)
    QTest.keyClicks(card.title, "x")
    assert "x" in card.note["title"]


def test_uj_jegyzetek_nem_takarjak_egymast(notes):
    cards = [notes.new(text=str(n)) for n in range(5)]
    rects = [c.geometry() for c in cards]
    assert not any(a.intersects(b) for n, a in enumerate(rects) for b in rects[n + 1:])


def test_elrejtes_es_zarolas(notes, app, shared_ctrl, monkeypatch):
    card = notes.new(text="titok")
    nid = card.note["id"]
    monkeypatch.setattr(shared_ctrl, "locked", True)
    notes.apply()
    assert not notes.cards and notes.new() is None and notes.show(nid) is None
    monkeypatch.setattr(shared_ctrl, "locked", False)
    notes.apply()
    assert nid in notes.cards
    shared_ctrl.settings.setValue("opt/notes", False)
    notes.apply()
    assert not notes.cards and notes.notes[nid]["open"]
    shared_ctrl.settings.setValue("opt/notes", True)
    notes.hide(nid)
    assert not notes.cards and on_disk(notes)[0]["text"] == "titok"
    empty = notes.new()
    notes.hide(empty.note["id"])
    assert set(notes.notes) == {nid}                                  # az üresen bezárt jegyzet nem marad meg
    assert notes.show(nid).isVisible()


def test_asztali_modban_az_ablakban_es_csak_a_kezdolapon(notes, app, shared_ctrl, monkeypatch):
    window = shared_ctrl.window
    monkeypatch.setattr(notes, "_host", lambda screen, level: window if level == jegyzetek.DESKTOP else None)
    window.select(window.home_index)
    window.show()
    card = notes.new(text="asztalon")
    assert card.note["level"] == jegyzetek.DESKTOP
    assert card.parent() is window and card.isVisibleTo(window)
    window.select(window.downloads_index)
    assert not card.isVisibleTo(window)
    notes.show(card.note["id"])
    assert window.stack.currentIndex() == window.home_index and card.isVisibleTo(window)
    notes.set(card.note["id"], level=jegyzetek.EVERYTHING)
    assert notes.cards[card.note["id"]].parent() is None


# ---------------------------------------------------------------- törlés
def test_felso_savba_csukhato_es_lefele_nyilik(notes, app, shared_ctrl):
    window, home = shared_ctrl.window, shared_ctrl.window.home_page
    window.resize(1500, 900)
    window.select(window.home_index)
    window.show()
    home.home_scroll.verticalScrollBar().setValue(0)                  # egy korábbi próba legörgetve hagyhatta
    mouse = dict(name="MX Keys S", kind="keyboard", pct=70, charging=False, full=False)
    home._periph_done([mouse], kdc_devs=[])
    try:
        card = notes.new("shop", text="kenyér\ntej")
        nid = card.note["id"]
        QTest.mouseClick(card.roll, Qt.MouseButton.LeftButton)
        app.processEvents()
        tab = notes.tabs[nid]
        assert nid not in notes.cards and tab.isVisibleTo(window) and tab.sum == "0/2"
        assert [w for row in home.periph_groups for w in row] == [tab, home.periph_chips["MX Keys S"]]     # az akku előtt
        assert on_disk(notes)[0]["top"] is True                       # újraindítás után is a sávban lesz

        QTest.mouseClick(tab, Qt.MouseButton.LeftButton)              # lefelé kinyílik, és lehet bele írni
        app.processEvents()
        card = notes.cards[nid]

        def corner():
            return tab.mapTo(window, QPoint(tab.width(), 0))          # a kinyitott jegyzet jobb felső sarka is itt van

        wait(app, lambda: not notes.settle.isActive() and card.spot + QPoint(card.width(), 0) == corner())
        assert card.isVisibleTo(window)
        assert card.height() > tab.height() * 3
        card.body.moveCursor(QTextCursor.MoveOperation.End)
        QTest.keyClick(card.body, Qt.Key.Key_Return)
        QTest.keyClicks(card.body, "vaj")
        card.body.mark(0, True)                                       # a telefonról jövő pipa is ezen az úton érkezik
        assert card.note["text"] == "kenyér\ntej\nvaj" and tab.sum == "1/3" == card.count.text()
        home._periph_done([mouse, dict(mouse, name="MX Master 3S")], kdc_devs=[])                    # új eszköznél a füllel együtt mozog
        wait(app, lambda: not notes.settle.isActive() and card.spot + QPoint(card.width(), 0) == corner())
        before = corner()
        home.periph_rows.setContentsMargins(60, 0, 0, 0)              # a fejléc szélességétől függetlenül biztosan arrébb megy
        wait(app, lambda: card.spot + QPoint(card.width(), 0) == corner() != before)
        spot = QPoint(card.spot)
        QTest.mousePress(card.title, Qt.MouseButton.LeftButton, pos=QPoint(20, 8))
        QTest.mouseMove(card.title, QPoint(120, 200))
        QTest.mouseRelease(card.title, Qt.MouseButton.LeftButton, pos=QPoint(120, 200))
        assert card.spot == spot                                      # innen nem húzható el

        QTest.mouseClick(card.roll, Qt.MouseButton.LeftButton)        # vissza a sávba
        app.processEvents()
        assert nid not in notes.cards and notes.tabs[nid] is tab and tab.isVisibleTo(window)
        notes.from_phone([dict(id="p1", list=nid, kind="add", text="alma", n=None, done=False)])      # csukva is frissül
        assert tab.sum == "1/4"
        QTest.mouseClick(tab, Qt.MouseButton.LeftButton)
        QTest.keyClick(notes.cards[nid], Qt.Key.Key_Escape)
        assert nid not in notes.cards
        notes.drop_done(nid)
        assert tab.sum == "0/3" and notes.notes[nid]["text"] == "tej\nvaj\nalma"

        shared_ctrl.locked = True                                     # zárolva a címe se látszódjon
        notes.apply()
        assert not notes.tabs and not home.note_tabs
        shared_ctrl.locked = False
        notes.apply()
        assert list(notes.tabs) == [nid]
        notes.set(nid, level=jegyzetek.DESKTOP, top=False)            # vissza az asztalra
        assert not notes.tabs and nid in notes.cards and not home.note_tabs
    finally:
        shared_ctrl.locked = False
        notes.notes = {}
        notes.apply()
        home.periph_rows.setContentsMargins(0, 0, 0, 0)
        home._periph_done([], kdc_devs=[])


def test_felso_sav_helye_a_menuben(notes, app):
    first, second = notes.new("shop", text="tej"), notes.new("todo", text="posta")
    level = next(a.menu() for a in notes.menu(first).actions() if a.menu() and a.text() == "Hol látszódjon?")
    level.actions()[0].trigger()
    notes.fold(second.note["id"])
    assert list(notes.tabs) == [first.note["id"], second.note["id"]]
    notes.show(first.note["id"])
    notes.show(second.note["id"])                                     # egyszerre egy lóg le
    assert list(notes.cards) == [second.note["id"]]
    level = next(a.menu() for a in notes.menu(notes.tabs[first.note["id"]]).actions() if a.menu() and a.text() == "Hol látszódjon?")
    assert [a.isChecked() for a in level.actions()] == [True, False, False, False]
    level.actions()[-1].trigger()
    assert not notes.notes[first.note["id"]]["top"] and list(notes.tabs) == [second.note["id"]]
    assert jegyzetek.checked({"id": "régi", "text": "x"})["top"] is False


def test_torles_visszahozas_es_vegleges(notes, monkeypatch):
    card = notes.new(text="megbántam")
    nid = card.note["id"]
    notes.delete(nid)
    assert not notes.cards and not notes.alive() and on_disk(notes)[0]["deleted"]
    side = notes.side_menu(None)
    trash = next(a.menu() for a in side.actions() if a.menu())
    trash.actions()[0].trigger()
    assert nid in notes.cards and notes.alive()[0]["text"] == "megbántam"
    notes.delete(nid)
    answers = [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes]
    monkeypatch.setattr(QMessageBox, "exec", lambda self: answers.pop(0))
    notes.empty_trash()
    assert nid in notes.notes
    notes.empty_trash()
    assert not notes.notes and on_disk(notes) == []
    assert not os.path.exists(notes.path + ".elozo")                  # a tartalék mentésben sem marad ott


def test_regi_torolt_jegyzet_eltunik(tmp):
    path = os.path.join(tmp, "j.json")
    old, new = jegyzetek.fresh(deleted=time.time() - 31 * 86400), jegyzetek.fresh(deleted=time.time() - 86400)
    jegyzetek.save_notes(path, jegyzetek.packed([old, new]))
    assert [n["id"] for n in jegyzetek.load_notes(path)] == [new["id"]]


# ---------------------------------------------------------------- csatolt fájlok
def test_csatolas_rahuzassal_nyitas_es_atnevezes(notes, app, tmp, shared_ctrl, monkeypatch):
    folder, file = os.path.join(tmp, "Mappa"), os.path.join(tmp, "terv.pdf")
    os.makedirs(folder)
    open(file, "w").close()
    card = notes.new()
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(p) for p in (folder, file, file)])
    event = QDropEvent(QPointF(20, 20), Qt.DropAction.CopyAction | Qt.DropAction.MoveAction, md, Qt.MouseButton.LeftButton,
                       Qt.KeyboardModifier.NoModifier)
    card.dropEvent(event)
    assert event.dropAction() == Qt.DropAction.CopyAction              # áthelyezésnek sosem számít
    wait(app, lambda: card.note["links"] == [{"path": folder, "folder": True}, {"path": file, "folder": False}])
    assert card.grid.count() == 2 and card.chips.isVisible()
    card.body.insertFromMimeData(md)                                  # a szövegre ejtve is csatol, nem címet ír be
    assert card.body.toPlainText() == "" and len(card.note["links"]) == 2
    opened, shown, said = [], [], []
    monkeypatch.setattr(type(shared_ctrl.window.files_page.pane()), "_open_path", lambda self, p: opened.append(p))
    monkeypatch.setattr(type(shared_ctrl.extras), "show_file", lambda self, p: shown.append(p))
    monkeypatch.setattr(shared_ctrl, "show_window", lambda *a: None)
    monkeypatch.setattr(shared_ctrl, "notify", lambda title, body: said.append(body))
    notes.open_link(file)
    notes.open_link(folder)
    wait(app, lambda: opened and shown)
    assert opened == [file] and shown == [folder]
    shared_ctrl.window.files_page.traces.renamed([(tmp, tmp + "-uj")])
    assert card.note["links"][1]["path"] == tmp + "-uj/terv.pdf"
    notes.open_link(tmp + "-uj/terv.pdf")
    wait(app, lambda: said)
    notes.detach(card.note["id"], tmp + "-uj/Mappa")
    assert len(card.note["links"]) == 1


def test_fajlkezelo_menuje(notes, tmp):
    from PyQt6.QtWidgets import QMenu
    file = os.path.join(tmp, "a & b.txt")
    open(file, "w").close()
    menu = QMenu()
    notes.fill(menu, [file])
    part = menu.actions()[0].menu()
    assert [a.text() for a in part.actions()] == ["Új jegyzet ehhez"]
    part.actions()[0].trigger()
    [note] = notes.alive()
    assert note["title"] == "a & b.txt" and note["links"][0]["path"] == file
    menu = QMenu()
    notes.fill(menu, [file])
    assert menu.actions()[0].text() == "Jegyzetek (1)" and menu.actions()[0].menu().actions()[1].text() == "a && b.txt"


# ---------------------------------------------------------------- emlékeztető
def test_emlekezteto_szol_es_kiemel(notes, app, shared_ctrl, monkeypatch):
    said = []
    monkeypatch.setattr(shared_ctrl, "_notify", lambda title, body, *a, **k: said.append((title, body)))
    card = notes.new(title="Orvos", text="igazolvány")
    nid = card.note["id"]
    assert not notes.clock.isActive()                                 # emlékeztető nélkül nem jár az óra
    notes.set_reminder(nid, datetime.now() + timedelta(hours=2))
    assert notes.clock.isActive() and notes.clock.interval() == jegyzetek.REMIND_MS and card.bell.isVisible()
    notes.remind()
    assert not said
    notes.hide(nid)
    notes.set_reminder(nid, datetime.now() - timedelta(minutes=3))    # közben lejárt, pl. kikapcsolt gépnél
    notes.remind()
    notes.remind()
    assert said == [("🔔 Orvos", "igazolvány")] and not notes.clock.isActive()
    card = notes.cards[nid]                                           # az elrejtett jegyzet is előkerült
    assert card.note["due"] and card.bell.text().startswith("⏰")
    card.bell.click()
    assert not card.note["remind"] and not card.note["due"] and not card.bell.isVisible()


def test_emlekezteto_zarolva_nem_arul_el_semmit(notes, shared_ctrl, monkeypatch):
    said = []
    monkeypatch.setattr(shared_ctrl, "_notify", lambda title, body, *a, **k: said.append((title, body)))
    nid = notes.new(title="Titkos").note["id"]
    notes.set_reminder(nid, datetime.now() - timedelta(minutes=1))
    monkeypatch.setattr(shared_ctrl, "locked", True)
    notes.remind()
    assert said == [("🔔 Emlékeztető", "")] and not notes.cards


def test_ora_a_kovetkezo_idopontra(notes):
    nid = notes.new(text="x").note["id"]
    notes.notes[nid]["remind"] = (datetime.now() + timedelta(seconds=5)).isoformat()
    notes._pace()
    assert 4000 < notes.clock.interval() < 5500


# ---------------------------------------------------------------- küldés, menük, keresés
def test_kuldes_telefonra(notes, shared_ctrl, monkeypatch):
    from types import SimpleNamespace
    from PyQt6.QtWidgets import QMenu
    sent = []
    monkeypatch.setattr(shared_ctrl, "ls_core", SimpleNamespace(devices={"x": SimpleNamespace(alias="Telefon")}))
    monkeypatch.setattr(shared_ctrl, "send_nearby", lambda dev, paths, text=None: sent.append((dev.alias, paths, text)))
    monkeypatch.setattr(type(shared_ctrl.kdc), "devices", lambda self: [{"id": "k", "name": "Régi"}])
    monkeypatch.setattr(type(shared_ctrl.kdc), "share_text", lambda self, did, text: sent.append((did, text)))
    nid = notes.new("shop", text="tej\nsajt", done=[1]).note["id"]
    menu = QMenu()
    notes.send_menu(menu, nid)
    words = "Bevásárlólista\n☐ tej\n☑ sajt"
    menu.actions()[0].trigger()
    menu.actions()[1].trigger()
    assert sent == [("k", words), ("Telefon", None, words)] and "QR" in menu.actions()[2].text()


def test_qr_kod_hosszu_szovegnel_a_vagolapra(notes, monkeypatch):
    from PyQt6.QtWidgets import QDialog, QLabel
    seen = []
    monkeypatch.setattr(QDialog, "exec", lambda self: seen.append([x.text() for x in self.findChildren(QLabel)]))
    nid = notes.new(text="á" * 3000).note["id"]
    notes.show_code(nid)
    assert "túl hosszú" in seen[0][0] and QApplication.clipboard().text() == "á" * 3000
    notes.set(nid, text="rövid")
    notes.show_code(nid)
    assert len(seen) == 2


def test_menuk_es_kereso(notes, app):
    card = notes.new("todo", text="porszívó szerviz")
    menu = notes.menu(card)
    texts = [a.text() for a in menu.actions() if a.text()]
    for wanted in ("Emlékeztető", "Fájl csatolása…", "Küldés telefonra", "Szín", "Áttetszőség", "Jegyzet törlése"):
        assert wanted in texts
    color = next(a.menu() for a in menu.actions() if a.text() == "Szín")
    next(a for a in color.actions() if a.text() == "Lila").trigger()
    assert card.note["color"] == "purple"
    notes.hide(card.note["id"])
    side = notes.side_menu(None)
    action = next(a for a in side.actions() if a.text() == "Tennivalók")
    assert not action.isChecked()
    action.trigger()
    assert notes.cards
    from kapocs.kereso import Hit, rank
    [hit] = rank(notes.hits(Hit, lambda name: None), ["porszivo"])
    assert hit.kind == "Jegyzet" and hit.title == "Tennivalók"


def test_parancssor(notes, shared_ctrl, tmp):
    from kapocs.main import command_from_argv
    file = os.path.join(tmp, "a.txt")
    open(file, "w").close()
    assert command_from_argv(["--jegyzet", file, "/nincs"]) == ("note", [file])
    shared_ctrl.handle_command("note", [file])
    assert notes.alive()[0]["links"][0]["path"] == file
