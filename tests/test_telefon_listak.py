"""Listák a telefon böngészőjében: pipálás és új tétel visszaírva a jegyzetbe, kapcsolat nélkül is, kétszer soha."""
import http.client
import json
import os
import re
import ssl
import threading
import time

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QPoint, Qt, QUrl
from PyQt6.QtGui import QTextCursor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLabel, QMenu, QMessageBox

from kapocs import jegyzetek
from kapocs.telefon_listak import read_ops

PORT = 53437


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
    shared_ctrl.settings.remove("opt/notes")


def op(nid, kind, text, n=None, done=False, mark=None):
    op.count = getattr(op, "count", 0) + 1
    return {"id": mark or f"m{op.count}", "list": nid, "kind": kind, "text": text, "n": n, "done": done}


def shop(notes, text="tej\nkenyér\nsajt", opened=True, **more):
    note = notes.new("shop", text=text, **more).note
    if not opened:
        notes.hide(note["id"])
    return note


def rows(answer, at=0):
    return [(text, done) for _n, text, done in answer["lists"][at]["rows"]]


# ---------------------------------------------------------------- visszaírás
@pytest.mark.parametrize("opened", (True, False))
def test_pipa_es_uj_tetel_a_jegyzetbe_kerul(notes, opened):
    """Ugyanúgy, akár kint van a kártya az asztalon, akár nincs."""
    note = shop(notes, "tej\nkenyér\n\nsajt\n\n", opened, done=[3])
    answer = notes.from_phone([op(note["id"], "check", "kenyér", 1, True), op(note["id"], "add", "vaj"),
                               op(note["id"], "check", "sajt", 3, False), op(note["id"], "check", "vaj", None, True)])
    assert rows(answer) == [("tej", False), ("kenyér", True), ("sajt", False), ("vaj", True)] and answer["missed"] == 0
    assert note["text"] == "tej\nkenyér\n\nsajt\nvaj\n\n" and note["done"] == [1, 4]
    if opened:
        card = notes.cards[note["id"]]
        assert card.body.toPlainText() == note["text"] and card.body.done() == [1, 4] and card.count.text() == "2/4"
    notes.finish()
    assert jegyzetek.load_notes(notes.path)[0]["done"] == [1, 4]                  # már a lemezen is


def test_ugyanaz_a_kuldes_ketszer_sem_ir_ketszer(notes):
    note = shop(notes, "tej")
    sent = [op(note["id"], "add", "vaj"), op(note["id"], "check", "tej", 0, True)]
    notes.from_phone(sent)
    notes.set(note["id"], done=[])
    assert rows(notes.from_phone(sent)) == [("tej", False), ("vaj", False)]
    notes.finish()
    notes.notes = {n["id"]: n for n in jegyzetek.load_notes(notes.path)}          # újraindítás után is emlékszik
    notes.rebuild()
    assert rows(notes.from_phone(sent)) == [("tej", False), ("vaj", False)]


def test_a_gepen_kozben_atirt_lista(notes):
    """A sorok elcsúszhattak: a szöveg dönt. A közben törölt vagy átírt tétel kimarad, és ezt a telefon megtudja."""
    note = shop(notes, "alma\ntej\nkenyér\ntej")
    assert rows(notes.from_phone([op(note["id"], "check", "kenyér", 1, True)]))[2] == ("kenyér", True)
    assert rows(notes.from_phone([op(note["id"], "check", "tej", 4, True)])) == [
        ("alma", False), ("tej", False), ("kenyér", True), ("tej", True)]         # két egyforma közül a közelebbi
    notes.set(note["id"], text="alma\ntej 2 l", done=[])
    answer = notes.from_phone([op(note["id"], "check", "tej", 1, True), op("nincs", "check", "alma", 0, True),
                               op(note["id"], "check", "alma", 0, True)])
    assert answer["missed"] == 2 and rows(answer) == [("alma", True), ("tej 2 l", False)]
    notes.set(note["id"], list=False)
    assert notes.from_phone([op(note["id"], "add", "vaj")])["missed"] == 1 and note["text"] == "alma\ntej 2 l"


def test_a_gepen_epp_gepelo_kurzora_a_helyen_marad(notes, app):
    note = shop(notes, "tej\nken")
    body = notes.cards[note["id"]].body
    body.moveCursor(QTextCursor.MoveOperation.End)
    notes.from_phone([op(note["id"], "add", "vaj"), op(note["id"], "check", "tej", 0, True)])
    QTest.keyClicks(body, "yer")
    assert note["text"] == "tej\nkenyer\nvaj" and note["done"] == [0]
    body.selectAll()
    notes.from_phone([op(note["id"], "add", "só")])
    assert body.textCursor().selectedText().split("\u2029") == ["tej", "kenyer", "vaj"]
    notes.set(note["id"], text="tej\n", done=[0])                                 # az üres, utolsó sorban áll
    body.moveCursor(QTextCursor.MoveOperation.End)
    notes.from_phone([op(note["id"], "add", "vaj")])
    QTest.keyClicks(body, "sajt")
    assert note["text"] == "tej\nvaj\nsajt" and note["done"] == [0]
    notes.set(note["id"], text="", done=[])
    notes.from_phone([op(note["id"], "add", "vaj")])
    QTest.keyClicks(body, "sajt")
    assert note["text"] == "vaj\nsajt" and note["done"] == []


def test_csak_a_listak_mennek_ki(notes, shared_ctrl):
    notes.new(text="titkos szöveg")
    gone, note = shop(notes, "régi"), shop(notes, "tej", title=" ")
    notes.delete(gone["id"])
    [seen] = notes.from_phone()["lists"]
    assert seen["title"] == "Lista" and seen["rows"] == [[0, "tej", False]] and re.fullmatch(r"rgb\(\d+,\d+,\d+\)", seen["color"])
    shared_ctrl.settings.setValue("opt/notes", False)
    answer = notes.from_phone([op(note["id"], "add", "vaj")])
    assert answer["off"] and answer["lists"] == [] and note["text"] == "tej"


def test_zarolt_kapocsnal_is_mukodik(notes, shared_ctrl, monkeypatch):
    """A boltban otthon zárolva is lehet a gép: a kártyák nem látszanak, a párosított telefon mégis eléri a listát."""
    note = shop(notes, "tej")
    monkeypatch.setattr(shared_ctrl, "locked", True)
    notes.apply()
    assert not notes.cards
    assert rows(notes.from_phone([op(note["id"], "check", "tej", 0, True)])) == [("tej", True)] and not notes.cards
    monkeypatch.setattr(shared_ctrl, "locked", False)
    notes.apply()
    assert notes.cards[note["id"]].body.done() == [0]


def test_hibas_kuldes(tmp):
    good = op("a", "add", " sok\n\tsor\u2028és\x00 jel\x7f ")
    assert read_ops(json.dumps({"ops": [good]}).encode())[0]["text"] == "sok sor és jel"
    assert read_ops(json.dumps({"ops": [dict(good, text="á" * 900)]}).encode())[0]["text"] == "á" * 500
    family = "👨\u200d👩\u200d👧 torta"
    assert read_ops(json.dumps({"ops": [dict(good, text=family)]}).encode())[0]["text"] == family
    for bad in (b"", b"\xff", b"[]", b'{"ops": 3}', json.dumps({"ops": [good] * 201}).encode(),
                *(json.dumps({"ops": [dict(good, **x)]}).encode() for x in
                  ({"kind": "delete"}, {"id": ""}, {"id": "x" * 41}, {"list": 5}, {"text": None}, {"text": ""}))):
        with pytest.raises(ValueError):
            read_ops(bad)


# ---------------------------------------------------------------- a weboldal
@pytest.fixture
def web(shared_ctrl, notes, tmp):
    from kapocs.web import WebCompanion
    w = WebCompanion(shared_ctrl, os.path.join(tmp, "data"))
    w.st().remove("web/sessions")
    assert w.start(PORT) == ""
    yield w
    w.stop()
    w.st().remove("web/sessions")


def request(app, method, path, body=None, headers=None):
    """A kérés külön szálon fut, közben a főszál kiszolgálja."""
    out = []

    def run():
        c = http.client.HTTPSConnection("127.0.0.1", PORT, context=ssl._create_unverified_context(), timeout=20)
        c.request(method, path, body=body, headers=headers or {})
        r = c.getresponse()
        out.append((r.status, dict(r.getheaders()), r.read().decode()))
        c.close()
    t = threading.Thread(target=run)
    t.start()
    while t.is_alive():
        app.processEvents()
        t.join(.005)
    return out[0]


def pair(app, web):
    head = request(app, "POST", "/parositas", f"pin={web.pin()}&name=Teszt",
                   {"Content-Type": "application/x-www-form-urlencoded"})[1]
    cookie = re.search(r"kapocs=([^;]+)", head["Set-Cookie"]).group(1)
    page = request(app, "GET", "/listak", headers={"Cookie": f"kapocs={cookie}"})[2]
    return cookie, re.search(r'name="csrf" content="([0-9a-f]+)"', page).group(1)


def test_jogosultsag(web, notes, app, monkeypatch):
    from kapocs import web as module
    note = shop(notes, "tej")
    body = json.dumps({"ops": [op(note["id"], "check", "tej", 0, True)]})
    assert request(app, "GET", "/api/listak")[0] == 303 and request(app, "POST", "/api/listak", body)[0] == 403
    cookie, csrf = pair(app, web)
    me = {"Cookie": f"kapocs={cookie}"}
    assert request(app, "POST", "/api/listak", body, me)[0] == 403 and note["done"] == []        # CSRF nélkül nem
    status, _h, answer = request(app, "POST", "/api/listak", body, dict(me, **{"X-CSRF": csrf}))
    assert status == 200 and rows(json.loads(answer)) == [("tej", True)] and note["done"] == [0]
    assert request(app, "POST", "/api/listak", "{}", dict(me, **{"X-CSRF": csrf}))[0] == 400
    assert json.loads(request(app, "GET", "/api/listak", headers=me)[2])["lists"][0]["id"] == note["id"]
    away = dict(me, **{"X-Forwarded-For": "100.100.1.1", "X-CSRF": csrf})                          # Tailscale-en
    assert request(app, "GET", "/api/listak", headers=away)[0] == 200                              # alapból mehet
    web.st().setValue("tailscale/lists", False)
    try:
        assert request(app, "GET", "/api/listak", headers=away)[0] == 403
        assert request(app, "POST", "/api/listak", body, away)[0] == 403
        assert "/listak" not in request(app, "GET", "/", headers=away)[2]
        assert request(app, "GET", "/api/listak", headers=me)[0] == 200                            # otthon igen
    finally:
        web.st().remove("tailscale/lists")
    monkeypatch.setattr(notes, "over", True)                                                       # épp kilép
    assert request(app, "GET", "/api/listak", headers=me)[0] == 503


@pytest.fixture
def phone(web, notes, app):
    """Valódi böngészőmotor, telefon méretű lappal, párosítva."""
    from PyQt6.QtNetwork import QNetworkCookie
    from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
    from PyQt6.QtWebEngineWidgets import QWebEngineView

    class Page(QWebEnginePage):
        def javaScriptConsoleMessage(self, _level, text, line, _source):
            view.said.append(f"{line}: {text}")

    profile = QWebEngineProfile()
    view = QWebEngineView()
    view.said = []
    page = Page(profile, view)
    page.certificateError.connect(lambda error: error.acceptCertificate())
    view.setPage(page)
    view.resize(390, 780)
    cookie = QNetworkCookie(b"kapocs", pair(app, web)[0].encode())
    cookie.setSecure(True)
    base = QUrl(f"https://127.0.0.1:{PORT}/")
    profile.cookieStore().setCookie(cookie, base)

    def js(code):
        out = []
        page.runJavaScript(code, out.append)
        wait(lambda: out)
        return out[0]

    def wait(ready, seconds=25):
        end = time.monotonic() + seconds
        while not ready():
            assert time.monotonic() < end, view.said
            app.processEvents()
            time.sleep(.005)

    def tap(code):
        """Valódi kattintás az elem közepére."""
        x, y = js(f"(()=>{{const e={code};e.scrollIntoView({{block:'center'}});const r=e.getBoundingClientRect();"
                  "return [r.x+r.width/2,r.y+r.height/2]})()")
        QTest.qWait(60)
        QTest.mouseClick(view.focusProxy(), Qt.MouseButton.LeftButton, pos=QPoint(round(x), round(y)))

    view.js, view.wait, view.tap = js, wait, tap
    view.show()
    view.load(QUrl(base.toString() + "listak"))
    wait(lambda: js("document.querySelectorAll('.note').length") or 0)
    yield view
    view.close()
    view.setPage(None)
    sip.delete(page)
    view.deleteLater()
    profile.deleteLater()
    app.processEvents()


ROWS = "[...document.querySelectorAll('.li')].map(e=>[e.textContent,e.firstChild.checked])"


@pytest.fixture
def first(notes):
    """A lista a lap megnyitása előtt már megvan."""
    return shop(notes, "tej\n<b>kenyér</b>\nsajt")


def test_telefonon_pipalva_es_beirva(first, phone, notes, app):
    assert phone.js(ROWS) == [["tej", False], ["<b>kenyér</b>", False], ["sajt", False]]
    phone.tap("document.querySelectorAll('.li')[1]")
    phone.wait(lambda: first["done"] == [1])
    phone.tap("document.querySelector('.note form input')")
    QTest.keyClicks(phone.focusProxy(), "vaj  es\ttojas")
    QTest.keyClick(phone.focusProxy(), Qt.Key.Key_Return)
    phone.wait(lambda: first["text"].startswith("tej\n<b>kenyér</b>\nsajt\nvaj es"))
    phone.wait(lambda: phone.js("document.querySelector('.head span').textContent") == "1/4")
    assert phone.js("document.querySelector('.note form input').value") == ""
    assert phone.js("document.activeElement===document.querySelector('.note form input')")        # jöhet a következő
    # visszafelé: amit a gépen módosítanak, magától megjelenik
    # A telefonablakra kattintás összecsukhatta a megosztott listát.
    card = notes.show(first["id"])
    assert card is not None
    card.body.mark(0, True)
    phone.wait(lambda: phone.js(ROWS)[0] == ["tej", True])
    assert phone.js("document.documentElement.scrollWidth<=innerWidth") and not phone.said


def test_kapcsolat_nelkul_is_pipalhato(first, phone, web, notes):
    """A boltban nincs kapcsolat: a pipák és az új tétel a telefonon várnak, aztán egyszer és sorban megérkeznek."""
    notes.hide(first["id"])
    place = "document.querySelector('.li').getBoundingClientRect().top"
    before = phone.js(place)
    web.stop()
    phone.tap("document.querySelectorAll('.li')[0]")
    phone.wait(lambda: not phone.js("document.getElementById('st').hidden"))
    assert phone.js(place) == before                                                               # az üzenet nem tolja el a sorokat
    phone.tap("document.querySelectorAll('.li')[2]")
    phone.tap("document.querySelectorAll('.li')[2]")                                               # meggondolta magát
    phone.tap("document.querySelector('.note form input')")
    QTest.keyClicks(phone.focusProxy(), "vaj")
    QTest.keyClick(phone.focusProxy(), Qt.Key.Key_Return)
    phone.wait(lambda: len(phone.js(ROWS)) == 4)
    phone.tap("document.querySelectorAll('.li')[3]")
    phone.wait(lambda: "5 változás vár" in phone.js("document.getElementById('st').textContent"))
    assert phone.js(ROWS) == [["tej", True], ["<b>kenyér</b>", False], ["sajt", False], ["vaj", True]]
    assert first["done"] == [] and len(json.loads(phone.js("localStorage.getItem('kapocs-listak')"))) == 5
    notes.set(first["id"], text="liszt\n" + first["text"])                                         # a gépen közben írtak bele
    assert web.start(PORT) == ""
    phone.wait(lambda: first["done"] == [1, 4])
    assert first["text"] == "liszt\ntej\n<b>kenyér</b>\nsajt\nvaj"
    phone.wait(lambda: phone.js("document.getElementById('st').hidden && localStorage.getItem('kapocs-listak')==='[]'"))
    assert phone.js(ROWS)[0] == ["liszt", False] and len(phone.js(ROWS)) == 5


def test_megszunt_parositas(first, phone, web):
    web.save_sessions({})
    phone.tap("document.querySelectorAll('.li')[0]")
    phone.wait(lambda: "párosítása megszűnt" in phone.js("document.getElementById('st').textContent"))
    assert first["done"] == [] and len(json.loads(phone.js("localStorage.getItem('kapocs-listak')"))) == 1


# ---------------------------------------------------------------- a gépen
def test_qr_kod_a_lista_cimere(notes, web, app, shared_ctrl, monkeypatch):
    from PyQt6.QtWidgets import QDialog
    from kapocs import web as module
    note, codes, seen, asked = shop(notes, ""), [], [], []
    monkeypatch.setattr(shared_ctrl, "web", web)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: asked.append(self.text()))
    monkeypatch.setattr(QDialog, "exec", lambda self: seen.append(self.findChildren(QLabel)[-1].text()))
    monkeypatch.setattr(module, "qr_pixmap", lambda text, px=0: codes.append(text))
    menu = QMenu()
    notes.send_menu(menu, note["id"])
    action = next(a for a in menu.actions() if a.text().startswith("Pipálható lista"))
    action.trigger()
    assert "párosítani" in asked[0] and not codes                                                  # előbb párosítás
    pair(app, web)
    action.trigger()
    assert codes[-1] == f"{module.lan_url(PORT)}/listak#{note['id']}" and "/listak" in seen[-1]
    web.save_sessions({"a": {"ip": "100.90.1.2", "last": time.time() + 5}})                        # a telefon Tailscale-en jár
    monkeypatch.setattr(module, "tailscale_ipv4", lambda *_: "100.80.0.1")
    action.trigger()
    assert codes[-1] == f"https://100.80.0.1:{PORT}/listak#{note['id']}"
    plain = QMenu()
    notes.send_menu(plain, notes.new(text="szöveg").note["id"])
    assert not any(a.text().startswith("Pipálható") for a in plain.actions())
