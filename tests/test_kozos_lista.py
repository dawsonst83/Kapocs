"""Közös bevásárlólista két gép között: összeolvasztás, a jegyzet átírása, a kapcsolat és a jogosultság."""
import itertools
import os
import random
import time

import pytest
from PyQt6.QtCore import QSettings
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import QWidget

from kapocs import jegyzetek, kozos_lista as k


def wait(app, ready, seconds=15):
    end = time.monotonic() + seconds
    while not ready() and time.monotonic() < end:
        app.processEvents()
        time.sleep(.01)
    assert ready()


def first(*rows):
    """Egy még sosem egyeztetett lista: ("tej", True) = kipipálva."""
    return k.noticed([text for text, _on in rows], {n for n, (_text, on) in enumerate(rows) if on}, {}, 1000)


def shown(state):
    return {item[0]: item[2] for item in state.values() if item[1]}


# ---------------------------------------------------------------- összeolvasztás
def test_ami_egyezik_egyszer_ami_nem_abbol_mindketto():
    a, b = first(("tej", False), ("Kenyér", True)), first(("  kenyér ", False), ("alma", False), ("tej", True))
    both = k.merged(a, b)
    assert {t.casefold(): on for t, on in shown(both).items()} == {"tej": False, "kenyér": False, "alma": False}
    assert both == k.merged(b, a) == k.merged(both, a) == k.merged(b, both)     # bármelyik gépen, bármennyiszer ugyanaz
    assert shown(k.merged(first(("sajt", True)), first(("sajt", True)))) == {"sajt": True}


def test_pipanal_es_torlesnel_a_kesobbi_szamit():
    base = k.merged(first(("tej", False), ("vaj", False)), {})
    tick = k.noticed(["tej", "vaj"], {0}, base, 5000)                           # az egyik kipipálta
    drop = k.noticed(["vaj"], set(), base, 6000)                                # a másik később törölte
    assert shown(k.merged(tick, drop)) == {"vaj": False}
    again = k.noticed(["tej", "vaj"], set(), k.merged(tick, base), 7000)
    assert shown(k.merged(again, k.merged(tick, base))) == {"tej": False, "vaj": False}
    late = k.noticed(["tej", "vaj"], {1}, base, 9000)                           # a törlés után pipált másik tétel megmarad
    assert shown(k.merged(late, drop)) == {"vaj": True}


def test_atirt_tetel_nem_vesz_el_ha_a_masik_gepen_toroltek():
    base = k.merged(first(("tej", False)), {})
    changed, dropped = k.noticed(["tej 1,5 %"], set(), base, 5000), k.noticed([], set(), base, 9000)
    assert shown(k.merged(changed, dropped)) == {"tej 1,5 %": False}


def test_elteres_az_orak_kozott_nem_szamit():
    base = k.merged(first(("tej", False)), {})
    ahead = k.noticed(["tej"], {0}, base, 90_000_000)                           # az egyik gép órája egy nappal siet
    back = k.noticed(["tej"], set(), k.merged(ahead, base), 4000)               # a másik ezt látva veszi le a pipát
    assert shown(k.merged(ahead, back)) == {"tej": False}


def test_uj_osszekapcsolaskor_regi_torles_nem_visz_el_semmit():
    old = k.noticed([], set(), k.merged(first(("tej", False)), {}), 5000)       # a másik gép egyszer már törölte
    both = k.merged(old, first(("tej", False)))
    assert shown(both) == {"tej": False} == shown(k.merged(first(("tej", False)), old))
    assert shown(k.merged(k.noticed([], set(), both, 1), both)) == {}           # utána viszont már törölhető


def test_veletlen_modositasok_utan_ugyanaz_mindket_gepen():
    for seed in range(60):
        rnd, words, clock = random.Random(seed), ["tej", "vaj", "sajt", "alma", "só"], itertools.count(1000, 10)
        sides = [first(*[(w, rnd.random() < .5) for w in rnd.sample(words, 3)]) for _ in range(2)]
        for _ in range(25):
            side = rnd.randrange(2)
            rows = [[t, on] for t, on in shown(sides[side]).items()]
            for row in rows:
                if rnd.random() < .3:
                    row[1] = not row[1]
            rows = [r for r in rows if rnd.random() > .15]
            if rnd.random() < .5:
                word = rnd.choice(words)
                rows += [] if word in [r[0] for r in rows] else [[word, False]]
            sides[side] = k.noticed([r[0] for r in rows], {n for n, r in enumerate(rows) if r[1]}, sides[side], next(clock))
            if rnd.random() < .3:                                               # néha elérik egymást
                reply = k.merged(sides[1], sides[0])
                sides = [k.merged(sides[0], reply), reply]
                assert sides[0] == sides[1]


def test_ismetlodo_sor_es_ures_lista():
    base = k.merged(first(("tej", False)), {})
    twice = k.noticed(["tej", "", "Tej"], {2}, base, 5000)                      # ugyanaz kétszer: bármelyiket pipálja, kész
    assert shown(twice) == {"tej": True} and k.changes(["tej", "", "Tej"], {2}, twice) == ({0: True}, [], [])
    assert k.changes([""], set(), base) == ({}, [], [("tej", False)])


@pytest.mark.parametrize("rows", [None, {}, [["tej", True, False]], [["tej", 1, False, 5]], [[5, True, False, 5]],
                                  [["tej", True, False, -1]], [["tej", True, False, True]], [["x", True, False, 1]] * 2001])
def test_hibas_adatot_nem_fogad_el(rows):
    with pytest.raises(ValueError):
        k.read(rows)
    assert k.read([["  tej\n1 l ", True, True, 5]]) == {"tej 1 l": ("tej 1 l", True, True, 5)}


def test_a_toroltek_listaja_nem_no_a_vegtelensegig():
    state = {f"x{n}": (f"x{n}", False, False, n + 1) for n in range(k.MOST_ROWS)}
    both = k.merged(state, first(("tej", False), ("vaj", False)))
    assert len(both) == k.MOST_ROWS and "x0" not in both and shown(both) == {"tej": False, "vaj": False}
    assert k.merged(both, state) == k.merged(state, both)


# ---------------------------------------------------------------- a jegyzet átírása
@pytest.fixture
def notes(shared_ctrl, app, tmp):
    n = shared_ctrl.notes
    old = n.path
    n.notes, n.path, n.saved = {}, os.path.join(tmp, "adat", "jegyzetek.json"), jegyzetek.packed([])
    n.apply()
    yield n
    n.notes = {}
    n.apply()
    n.timer.stop()
    n.finish()
    n.path, n.saved = old, jegyzetek.packed([])


@pytest.mark.parametrize("folded", [False, True])
def test_jegyzet_atirasa_nyitva_es_csukva(notes, app, folded):
    card = notes.new("shop", text="tej\nvaj\nsajt\n", done=[1])
    nid = card.note["id"]
    if folded:
        notes.fold(nid)
    notes.arrange(nid, {0: True, 1: False}, [2], [("alma", False), ("só", True)])
    note = notes.notes[nid]
    rows = [(line, n in note["done"]) for n, line in enumerate(note["text"].split("\n")) if line]
    assert rows == [("tej", True), ("vaj", False), ("alma", False), ("só", True)]
    notes.arrange(nid, {}, [0, 1], [])
    assert [line for line in notes.notes[nid]["text"].split("\n") if line] == ["alma", "só"]
    assert [notes.notes[nid]["text"].split("\n")[n] for n in notes.notes[nid]["done"]] == ["só"]


@pytest.mark.parametrize("n,left,done", [(0, "b\nc", [1]), (1, "a\nc", [1]), (2, "a\nb", [])])
def test_sor_torlese_a_tobbi_pipaja_marad(notes, n, left, done):
    card = notes.new("shop", text="a\nb\nc", done=[2])
    card.body.moveCursor(QTextCursor.MoveOperation.End)
    card.body.drop_row(n)
    assert card.note["text"] == left and card.note["done"] == done
    card.body.drop_row(0)
    card.body.drop_row(0)
    assert card.note["text"] == "" and card.note["done"] == []


# ---------------------------------------------------------------- két gép, valódi titkosított kapcsolattal
class Notes:
    """A jegyzetkezelőből annyi, amennyi a közös listához kell, kártyák nélkül."""
    arrange = jegyzetek.Jegyzetek.arrange

    def __init__(self):
        self.notes, self.cards, self.listener = {}, {}, None

    def alive(self): return [n for n in self.notes.values() if not n["deleted"]]
    def enabled(self): return True
    def apply(self): pass
    def set(self, nid, **values): self.notes[nid].update(values)

    def later(self):
        if self.listener is not None:
            self.listener.later()


class Quiet:
    def __getattr__(self, name): return lambda *a, **kw: None


class Gep:
    def __init__(self, tmp, name):
        from kapocs.localsend import LocalSendCore, LSDevice
        self.window, self.notes, self.locked = QWidget(), Notes(), False
        self.settings = QSettings(os.path.join(tmp, name + ".ini"), QSettings.Format.IniFormat)
        self.ls_core = LocalSendCore(name, tmp, os.path.join(tmp, name), Quiet(), port=0, multicast=False)
        self.shared = self.notes.listener = k.KozosLista(self)
        self.ls_core.lists = self.shared
        self.ls_core.start()
        assert self.ls_core.server_ok
        self.dev = LSDevice(dict(alias=name, deviceType="desktop", fingerprint=self.ls_core.fingerprint, port=self.ls_core.port,
                                 protocol="https"), "127.0.0.1")

    def opt(self, key, default): return self.settings.value("opt/" + key, default, type=bool)

    def add(self, *rows, **more):
        note = jegyzetek.fresh("shop", text="\n".join(rows), **more)
        self.notes.notes[note["id"]] = note
        return note

    def rows(self):
        note = self.shared.note()
        return {line: n in note["done"] for n, line in enumerate(note["text"].split("\n")) if line} if note else None

    def write(self, text, done=()):
        self.shared.note().update(text=text, done=list(done))
        self.notes.later()

    def close(self):
        self.shared.shutdown()
        self.ls_core.stop()


@pytest.fixture
def gepek(app, tmp, monkeypatch):
    monkeypatch.setattr(k.KozosLista.later, "__defaults__", (60,))
    monkeypatch.setattr(k, "AGAIN_MS", 300)
    monkeypatch.setattr(k, "MOST_MS", 1000)
    both = [Gep(tmp, "asztali"), Gep(tmp, "laptop")]
    yield both
    for gep in both:
        gep.close()


def test_ket_gep_egy_lista(app, gepek):
    a, b = gepek
    a.add("tej", "kenyér", done=[1])
    a.add("csavar", title="Barkács")                                  # másik lista: nem megy át
    b.add("Kenyér", "alma")
    a.shared.tick(b.dev, True)
    wait(app, lambda: a.shared.said.get(b.ls_core.fingerprint.upper()) == "tick")
    assert a.shared.words(b.dev)[0] == "A másik gépen is pipáld be"
    assert b.notes.alive()[0]["text"] == "Kenyér\nalma"               # amíg ott nem pipálták be, semmi nem megy át
    b.shared.tick(a.dev, True)
    wait(app, lambda: a.rows() == {"tej": False, "kenyér": False, "alma": False} and b.rows() == {"Kenyér": False, "alma": False, "tej": False})
    wait(app, lambda: a.shared.words(b.dev)[0] == b.shared.words(a.dev)[0] == "Húzz ide fájlt a küldéshez")
    b.write("Kenyér\nalma\ntej\nvaj", done=[0])                       # pipa és új tétel az egyiken
    wait(app, lambda: a.rows() == {"tej": False, "kenyér": True, "alma": False, "vaj": False})
    a.write("tej\nalma\nvaj")                                         # „Kipipáltak törlése” a másikon
    wait(app, lambda: b.rows() == {"alma": False, "tej": False, "vaj": False})
    assert [n["text"] for n in b.notes.alive() if n["title"] == "Barkács"] == []
    wait(app, lambda: not any((a.shared.busy, b.shared.busy, a.shared.asking, b.shared.asking)))


def test_kikapcsolt_gep_kesobb_egyeztet(app, gepek):
    a, b = gepek
    a.add("tej"), b.add("alma")
    a.shared.tick(b.dev, True), b.shared.tick(a.dev, True)
    wait(app, lambda: a.rows() == {"tej": False, "alma": False} and b.rows() == {"alma": False, "tej": False})
    b.ls_core.stop()
    a.write("tej\nalma\nsó", done=[0])
    wait(app, lambda: a.shared.said[b.ls_core.fingerprint.upper()] == "away")
    b.shared.note().update(text="alma")                               # közben a kikapcsolt gép oldalán a tejet törölték
    b.notes.notes[b.shared.note()["id"]]["done"] = []
    b.ls_core.start()
    wait(app, lambda: a.shared.said[b.ls_core.fingerprint.upper()] == "ok" and a.rows() == b.rows())
    assert a.rows()["alma"] is False and a.rows()["só"] is False


def test_ha_nincs_lista_a_felso_savba_keszul_es_a_torles_csak_itt_szunteti_meg(app, gepek):
    a, b = gepek
    a.add("tej")
    b.shared.tick(a.dev, True), a.shared.tick(b.dev, True)
    wait(app, lambda: b.rows() == {"tej": False})
    assert b.shared.note()["top"] and b.shared.note()["title"] == "Bevásárlólista"
    b.shared.note().update(deleted=time.time())
    b.notes.later()
    wait(app, lambda: not b.shared.peers)
    assert not b.shared.ticked(a.dev) and a.rows() == {"tej": False}
    a.write("tej\nvaj")
    wait(app, lambda: a.shared.said[b.ls_core.fingerprint.upper()] == "tick")
    assert b.rows() is None


def test_beallitasban_kikapcsolhato(app, gepek):
    a, b = gepek
    a.add("tej"), b.add("alma")
    a.shared.tick(b.dev, True), b.shared.tick(a.dev, True)
    wait(app, lambda: a.rows() == {"tej": False, "alma": False})
    b.shared.switch(False)
    a.write("tej\nalma\ntitok")
    wait(app, lambda: a.shared.said[b.ls_core.fingerprint.upper()] == "tick")
    assert "titok" not in b.rows() and b.shared.ticked(a.dev)          # a listája és a kipipált gép megmarad
    b.shared.switch(True)
    wait(app, lambda: "titok" in b.rows())


def test_idegen_gep_nem_olvashatja_es_nem_irhatja(app, gepek, tmp):
    from kapocs.localsend import ls_http_json
    a, b = gepek
    idegen = Gep(tmp, "idegen")
    try:
        a.add("tej"), b.add("tej")
        a.shared.tick(b.dev, True), b.shared.tick(a.dev, True)
        wait(app, lambda: a.shared.said.get(b.ls_core.fingerprint.upper()) == "ok")
        rows = [["méreg", True, False, 5]]

        def ask(info, nonce="x" * 32):
            box = []
            import threading
            threading.Thread(target=lambda: box.append(ls_http_json(a.dev, "POST", k.PATH, dict(info=info, nonce=nonce, items=rows)))).start()
            wait(app, lambda: box)
            return box[0]
        assert ask(idegen.ls_core.info()) == (403, None)              # nincs kipipálva
        assert ask(b.ls_core.info()) == (403, None)                   # a másik gépnek adja ki magát: az nem ismeri el a kérést
        assert ask(dict(b.ls_core.info(), port=idegen.ls_core.port)) == (403, None)      # és a saját kapuján sem fogadja el a visszakérdezést
        assert ask(dict(b.ls_core.info(), protocol="http")) == (403, None)
        a.ls_core.policy = {b.ls_core.fingerprint.upper(): "deny"}
        assert ask(b.ls_core.info()) == (403, None)
        assert a.rows() == {"tej": False}
    finally:
        idegen.close()


# ---------------------------------------------------------------- felület
def test_pipa_a_gep_kartyajan(shared_ctrl, notes, app):
    from kapocs.localsend import LSDevice
    page, shared = shared_ctrl.window.nearby_page, shared_ctrl.shared_list
    pc = LSDevice(dict(alias="Laptop", deviceModel="Linux", deviceType="desktop", fingerprint="AB" * 32, protocol="https"), "192.0.2.7")
    phone = LSDevice(dict(alias="Telefon", deviceType="mobile", fingerprint="CD" * 32, protocol="https"), "192.0.2.8")
    try:
        page.add_device(pc), page.add_device(phone)
        card, other = (page.list.itemWidget(page.list.item(n)) for n in range(2))
        assert other.share is None and card.share.text() == "Bevásárlólista" and not card.share.isChecked()
        card.share.click()
        assert shared.ticked(pc) and shared.note()["top"] and [n["shared"] for n in notes.alive()] == [True]
        shared.timer.stop()
        page.add_device(pc)                                           # újra jelentkezett: a pipa marad
        card = page.list.itemWidget(page.list.item(0))
        assert card.share.isChecked()
        shared._say("AB" * 32, "tick")
        assert card.hint.text() == "A másik gépen is pipáld be" and card.share.text() == "Bevásárlólista"
        for width in (700, 1000, 1400):                               # a sor vége sehol nem vágódhat le
            page.list.resize(width, 200)
            app.processEvents()
            assert page.list.item(0).sizeHint().width() >= card.minimumSizeHint().width(), width
        shared.switch(False)
        assert card.share.isHidden() and card.dot.isHidden() and shared.ticked(pc)
        shared.switch(True)
        assert not card.share.isHidden()
        nid = notes.new("shop", title="Másik", text="x").note["id"]
        action = next(a for a in notes.menu(notes.cards[nid]).actions() if a.text() == "Ez legyen a két gép közös listája")
        action.trigger()
        assert shared.note()["id"] == nid and sum(n["shared"] for n in notes.alive()) == 1
        card.share.click()
        assert not shared.ticked(pc) and len(notes.alive()) == 2      # a pipa levétele után a listák megmaradnak
    finally:
        shared.peers, shared.said, shared.agreed = {}, {}, {}
        shared._save()
        shared.timer.stop()
        shared_ctrl.settings.remove("opt/shared_list")
        shared.on = True
        page.clear_devices()


@pytest.mark.parametrize("folded", [False, True])
def test_a_telefonon_tett_pipa_is_atmegy_a_masik_gepre(shared_ctrl, notes, folded):
    shared = shared_ctrl.shared_list
    nid = notes.new("shop", text="tej\nvaj").note["id"]
    if folded:
        notes.fold(nid)
    try:
        shared.share(nid)
        shared.peers = {"AB" * 32: {"name": "Laptop", "ip": "192.0.2.7", "port": 53317}}
        shared.timer.stop()
        notes.from_phone([dict(id="p1", list=nid, kind="check", text="vaj", n=1, done=True)])
        assert shared.timer.isActive() and shown(shared._state(shared.note())) == {"tej": False, "vaj": True}
    finally:
        shared.peers = {}
        shared.timer.stop()


def test_kapcsolo_az_altalanos_lapon(shared_ctrl, app, monkeypatch):
    from kapocs import beallitasok
    assert beallitasok._skip(k.KEY)                                   # a gépek azonosítói ne kerüljenek a beállításmentésbe
    monkeypatch.setattr(shared_ctrl, "set_autostart", lambda *_: None)
    win, shared = shared_ctrl.window, shared_ctrl.shared_list
    try:
        for on in (False, True):
            win.open_settings()
            form = win.settings_form
            assert form.shared_list.isChecked() is not on and form.shared_list.isVisibleTo(form.tabs.widget(0))
            form.shared_list.setChecked(on)
            form.save()
            assert shared.on is on and shared_ctrl.opt("shared_list", True) is on
    finally:
        if win.settings_form is not None:
            win.settings_form.reject()
        shared.on = True
        shared_ctrl.settings.remove("opt/shared_list")
