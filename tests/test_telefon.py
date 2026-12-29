"""Kapocs a telefon böngészőjében: párosítás, zárolás hibás PIN-re, útvonal-kitörés, CSRF,
feltöltés és letöltés; KDE Connect összefoglaló."""
import http.client
import json
import os
import re
import ssl

import pytest


class FakeCtrl:
    def __init__(self, app):
        from kapocs.common import QIcon
        self.app_icon = QIcon()
        self.locked = False
    def _notify(self, *a): pass
    def lock(self): self.locked = True


def set_pin(w, pin="123456"):
    w.new_pin()
    w._pin = pin


@pytest.fixture
def web(app, tmp, monkeypatch):
    from kapocs.web import WebCompanion
    w = WebCompanion(FakeCtrl(app), os.path.join(tmp, "data"))
    monkeypatch.setattr(w, "roots", lambda: [("Teszt", os.path.join(tmp, "gyoker"))])
    os.makedirs(os.path.join(tmp, "gyoker", "al"))
    open(os.path.join(tmp, "titok.txt"), "w").write("nem szabad")
    w.st().remove("web/sessions")
    assert w.start(53431) == ""
    set_pin(w)
    yield w
    w.stop()


def req(method, path, body=None, headers=None):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    c = http.client.HTTPSConnection("127.0.0.1", 53431, context=ctx, timeout=10)
    c.request(method, path, body=body, headers=headers or {})
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, dict(r.getheaders()), data


def login(pin="123456"):
    st, h, body = req("POST", "/parositas", f"pin={pin}&name=Teszt", {"Content-Type": "application/x-www-form-urlencoded"})
    m = re.search(r"kapocs=([^;]+)", h.get("Set-Cookie", ""))
    return st, (m.group(1) if m else None), body


def test_parositas_es_vedelem(web, tmp):
    st, h, _ = req("GET", "/")
    assert st == 303 and h["Location"] == "/parositas"            # bejelentkezés nélkül: párosítás
    st, cookie, body = login("000000")
    assert cookie is None and "Hibás PIN".encode() in body
    st, cookie, _ = login()
    assert st == 303 and cookie
    ck = {"Cookie": f"kapocs={cookie}"}
    st, _, body = req("GET", "/", headers=ck)
    assert st == 200 and b"Kezd" in body
    csrf = re.search(rb'name="csrf" content="([0-9a-f]+)"', body).group(1).decode()
    assert req("GET", "/api/status", headers=ck)[0] == 404         # a régi, szűretlen állapotlap megszűnt

    # útvonal-kitörés: a gyökéren kívül semmi
    for p in (os.path.join(tmp, "titok.txt"), os.path.join(tmp, "gyoker", "..", "titok.txt"), "/etc/passwd"):
        st, _, _ = req("GET", "/letoltes?p=" + p, headers=ck)
        assert st == 404, p
    st, _, body = req("GET", "/fajlok?p=/etc", headers=ck)
    assert "nem érhető el".encode() in body

    # feltöltés: CSRF nélkül tilos, vele sikerül; letöltés visszaadja
    dest = os.path.join(tmp, "gyoker", "al")
    st, _, _ = req("PUT", f"/feltoltes?p={dest}&name=kep.jpg", b"ABC", ck)
    assert st == 403
    st, _, _ = req("PUT", f"/feltoltes?p={dest}&name=../../kitores.jpg", b"ABC", dict(ck, **{"X-CSRF": csrf}))
    assert st == 200 and os.path.exists(os.path.join(dest, "kitores.jpg"))   # a név nem törhet ki
    st, _, _ = req("PUT", f"/feltoltes?p={dest}&name=kep.jpg", b"\x00\x01kep", dict(ck, **{"X-CSRF": csrf}))
    assert st == 200
    st, h, data = req("GET", "/letoltes?p=" + os.path.join(dest, "kep.jpg"), headers=ck)
    assert st == 200 and data == b"\x00\x01kep"

    # módosító kérés CSRF nélkül: tilos
    st, _, _ = req("POST", "/api/zar", b"", ck)
    assert st == 403

    # kijelentkezés csak POST + CSRF kéréssel lehetséges; utána a süti érvénytelen
    st, _, _ = req("GET", "/kilepes", headers=ck)
    assert st == 405
    st, _, _ = req("POST", "/kilepes", b"", ck)
    assert st == 403
    st, _, _ = req("GET", "/", headers=ck)
    assert st == 200
    st, _, _ = req("POST", "/kilepes", f"csrf={csrf}",
                   dict(ck, **{"Content-Type": "application/x-www-form-urlencoded"}))
    assert st == 303
    st, h, _ = req("GET", "/", headers=ck)
    assert st == 303


def _fake_manager(tmp):
    from kapocs.letoltes import DownloadManager
    m = DownloadManager(store=os.path.join(tmp, "dl.json"), autostart=False)
    m.schedule = lambda: None                        # a próba ne induljon el a hálózaton
    return m


def test_letoltes_inditasa_telefonrol(web, app, tmp):
    import threading
    from kapocs.web import downloads_html

    web.ctrl.downloads = m = _fake_manager(tmp)
    results = {}

    def run(name, *a, **kw):                         # a kérés másik szálon, közben a fő szál kiszolgálja
        t = threading.Thread(target=lambda: results.__setitem__(name, req(*a, **kw)))
        t.start()
        while t.is_alive():
            app.processEvents()
            t.join(0.01)
        return results[name]

    cookie = login()[1]
    ck = {"Cookie": f"kapocs={cookie}"}
    st, _, body = req("GET", "/letoltesek", headers=ck)
    csrf = re.search(rb'name="csrf" content="([0-9a-f]+)"', body).group(1).decode()
    assert st == 200 and "Letöltés indítása".encode() in body
    assert r"/youtu\.?be/i" in downloads_html() and "esc(d.name)" in downloads_html()

    good = json.dumps({"link": "Nézd meg: https://example.com/a/film.mkv"})
    assert req("POST", "/api/letoltes", good)[0] == 403                   # párosítás nélkül
    assert req("POST", "/api/letoltes", good, ck)[0] == 403               # CSRF nélkül
    assert req("GET", "/api/letoltesek")[0] == 303 and m.items == []
    full = dict(ck, **{"X-CSRF": csrf})
    st, _, body = run("jo", "POST", "/api/letoltes", good, full)
    assert st == 200 and json.loads(body)["error"] == ""
    assert [d.url for d in m.items] == ["https://example.com/a/film.mkv"] and m.items[0].source == "telefon"

    for bad in ("", "sima szöveg", "file:///etc/passwd", "javascript:alert(1)", "https://rapidgator.net/file/abc"):
        st, _, body = run("rossz", "POST", "/api/letoltes", json.dumps({"link": bad}), full)
        assert st == 200 and json.loads(body)["error"], bad
    for broken in ("{", "[]"):
        assert req("POST", "/api/letoltes", broken, full)[0] == 400
    assert len(m.items) == 1

    m.items[0].name, m.items[0].state, m.items[0].done, m.items[0].total = "film.mkv", "running", 50, 200
    st, _, body = run("lista", "GET", "/api/letoltesek", headers=ck)
    row = json.loads(body)[0]
    assert row["name"] == "film.mkv" and row["pct"] == 25 and "Letöltés" in row["text"]


def test_letoltes_telefonrol_magnet_es_youtube(app, tmp, monkeypatch):
    from types import SimpleNamespace as N
    from kapocs.web import start_download
    calls = []
    mgr = N(add_torrent=lambda *a, **k: calls.append(("torrent", a, k)) or N(name="T"),
            add_video=lambda *a, **k: calls.append(("video", a, k)) or N(name=""))
    magnet = "magnet:?xt=urn:btih:" + "a" * 40 + "&dn=Sorozat"
    assert start_download(mgr, magnet) == ("T", "")
    assert calls[-1][0] == "torrent" and calls[-1][1][0] == magnet
    assert calls[-1][2]["priorities"] == []           # a gépen nem ugrik fel fájlválasztó
    url = "https://youtu.be/abcdefghijk"
    assert start_download(mgr, url, "mp3") == (url, "")
    assert calls[-1][1] == (url, "mp3")

    def fail(*a, **k):
        raise ValueError("már a listán van")
    mgr.add_torrent = fail
    assert start_download(mgr, magnet) == ("", "már a listán van")


def test_tailscale_csak_a_sajat_csatolon(monkeypatch):
    from kapocs import web as w
    monkeypatch.setattr(w, "tailscale_ipv4", lambda: "100.101.1.2")
    assert w.peer_allowed("100.90.3.4", "100.101.1.2")
    assert not w.peer_allowed("100.90.3.4", "192.168.1.10")    # ugyanez a tartomány más hálózatról
    assert w.peer_allowed("192.168.1.20", "192.168.1.10") and w.peer_allowed("127.0.0.1", "127.0.0.1")
    assert not w.peer_allowed("8.8.8.8", "100.101.1.2") and not w.peer_allowed("rossz", "")
    monkeypatch.setattr(w, "tailscale_ipv4", lambda: "")
    assert not w.peer_allowed("100.90.3.4", "")


def test_tailscale_jogosultsagok(web, tmp):
    """A „tailscale serve” által továbbított kérés is házon kívülinek számít: ezzel próbálható ki a korlátozás."""
    st = web.st()
    for key in st.allKeys():
        if key.startswith("tailscale/"):
            st.remove(key)
    cookie = login()[1]
    home = {"Cookie": f"kapocs={cookie}"}
    away = dict(home, **{"X-Forwarded-For": "100.90.3.4"})
    csrf = {"X-CSRF": re.search(rb'name="csrf" content="([0-9a-f]+)"', req("GET", "/", headers=home)[2]).group(1).decode()}
    root = os.path.join(tmp, "gyoker")
    file = os.path.join(root, "al", "a.txt")
    open(file, "w").write("abc")

    def codes(h):
        return [req("GET", p, headers=h)[0] for p in ("/", "/letoltesek", "/tavvezerlo", "/api/vagolap", "/fajlok",
                                                      "/letoltes?p=" + file)]
    # alapból: csak a Kezdőlap, a listák és a letöltések
    assert codes(away) == [200, 200, 403, 403, 403, 403]
    assert b'href="/fajlok"' not in req("GET", "/", headers=away)[2]
    for p in ("/api/vagolap", "/api/zar", "/api/kepernyozar"):
        assert req("POST", p, b"x", dict(away, **csrf))[0] == 403
    assert web.ctrl.locked is False
    put = f"/feltoltes?p={root}/al&name=uj.txt"
    assert req("PUT", put, b"x", dict(away, **csrf))[0] == 403
    assert req("GET", "/letoltes?p=" + file, headers=home)[0] == 200      # a házi hálózaton minden megy

    # fájlok igen, de csak a kijelölt mappából; feltöltés külön
    st.setValue("tailscale/files", True)
    st.setValue("tailscale/folders", "[]")
    st.sync()
    assert req("GET", "/letoltes?p=" + file, headers=away)[0] == 404
    st.setValue("tailscale/folders", json.dumps([root]))
    st.sync()
    assert req("GET", "/letoltes?p=" + file, headers=away)[2] == b"abc"
    body = req("GET", f"/fajlok?p={root}/al", headers=away)[2]
    assert b"a.txt" in body and b"type=file" not in body
    assert req("PUT", put, b"x", dict(away, **csrf))[0] == 403
    st.setValue("tailscale/upload", True)
    st.sync()
    assert req("PUT", put, b"x", dict(away, **csrf))[0] == 200

    # külön hozzáadott mappa: csak az érhető el, a szülője és a testvérei nem
    st.setValue("tailscale/folders", json.dumps([root + "/al"]))
    st.sync()
    other = os.path.join(root, "masik.txt")
    open(other, "w").write("nem")
    assert req("GET", "/letoltes?p=" + file, headers=away)[0] == 200
    for p in (other, os.path.join(root, "al", "..", "masik.txt"), os.path.join(tmp, "titok.txt")):
        assert req("GET", "/letoltes?p=" + p, headers=away)[0] == 404, p
    assert "nem érhető el".encode() in req("GET", "/fajlok?p=" + root, headers=away)[2]
    assert f"p={root}/al".encode() in req("GET", "/fajlok", headers=away)[2]

    # kezdőlap nélkül az első engedélyezett lap nyílik; teljesen kikapcsolva semmi, párosítás sem
    st.setValue("tailscale/home", False)
    st.sync()
    code, headers, _ = req("GET", "/", headers=away)
    assert code == 303 and headers["Location"] == "/listak"
    st.setValue("tailscale/enabled", False)
    st.sync()
    assert codes(away) == [403] * 6 and req("GET", "/parositas", headers=away)[0] == 403
    assert req("POST", "/parositas", "pin=123456", {"X-Forwarded-For": "100.90.3.4"})[0] == 403
    assert req("GET", "/", headers=home)[0] == 200
    for key in st.allKeys():
        if key.startswith("tailscale/"):
            st.remove(key)


def test_telefonos_kartyak(shared_ctrl, app):
    from kapocs.telefon_kartyak import CARDS_KEY, READERS, card_choices, phone_cards
    st, home = shared_ctrl.settings, shared_ctrl.window.home_page
    st.remove(CARDS_KEY)
    layout = home.dash.layout_data
    before = list(layout["hidden"])
    try:
        # minden kártya választható, és mindegyikhez van telefonos változat
        choices = dict(card_choices(shared_ctrl))
        assert set(choices) == set(home.dash.cards)
        for cid in choices:
            assert cid in READERS or cid.startswith("disk:") or cid in home.web_cards, cid
        ids = [c["id"] for c in phone_cards(shared_ctrl, True)["cards"]]
        assert {"weather", "calendar", "cpu", "mem", "net"} <= set(ids) and "phone" not in ids
        assert not {"messages", "programs", "history"} & set(ids)

        # a gépen rejtett kártya is választható; a telefonon csak a kipipált látszik
        layout["hidden"] = before + ["programs"]
        assert "a gépen rejtett" in dict(card_choices(shared_ctrl))["programs"]
        st.setValue(CARDS_KEY, json.dumps(["programs", "mem", "nincs-ilyen"]))
        assert {c["id"] for c in phone_cards(shared_ctrl, True)["cards"]} == {"programs", "mem"}
        assert "programs" not in {c["id"] for c in phone_cards(shared_ctrl, False)["cards"]}
        mem = next(c for c in phone_cards(shared_ctrl, True)["cards"] if c["id"] == "mem")
        assert mem["big"] and isinstance(mem["pct"], int) and "<" not in mem["big"]

        # a naptárban a közelgő események látszanak, a múltbeliek nem
        from datetime import datetime, timedelta
        now = datetime.now()
        home.cal_events = [dict(title="Régi", start=now - timedelta(days=3), allday=False, src="g"),
                           dict(title="Fogorvos <b>", start=now + timedelta(days=2), allday=False, src="g")]
        st.setValue(CARDS_KEY, json.dumps(["calendar"]))
        rows = phone_cards(shared_ctrl, True)["cards"][0]["rows"]
        assert [r[1] for r in rows if r[1] in ("Régi", "Fogorvos <b>")] == ["Fogorvos <b>"]
        home.cal_events = []

        # egyik kártya olvasása sem hibázik
        layout["hidden"] = before
        st.setValue(CARDS_KEY, json.dumps(list(home.dash.cards)))
        cards = phone_cards(shared_ctrl, True)["cards"]
        assert len(cards) >= 12 and json.dumps(cards)
        assert not [c["id"] for c in cards if c["lines"] == ["Most nem olvasható."]]
        for broken in ("", "{", "5"):
            st.setValue(CARDS_KEY, broken)
            assert phone_cards(shared_ctrl, True)["cards"] == []
    finally:
        layout["hidden"] = before
        st.remove(CARDS_KEY)


def test_tailscale_a_telefon_oldalon(shared_ctrl, app, tmp, monkeypatch):
    from kapocs.beallitasok import SettingsDialog
    from kapocs.telefon_tailscale import TailscaleCard
    from kapocs.web import away_folders, away_rights
    st, w = shared_ctrl.settings, shared_ctrl.window
    lay = w.phone_page.lay
    assert lay.indexOf(w.phone_page.web_card) < lay.indexOf(w.phone_page.tailscale) < lay.indexOf(w.vacuum_page)
    monkeypatch.setattr(shared_ctrl.web, "roots", lambda: [("Saját mappa", tmp), ("Filmek", "/nincs/Filmek")])
    st.setValue("tailscale/folders", json.dumps(["/nincs/kihuzott"]))
    d = TailscaleCard(shared_ctrl)
    try:
        app.processEvents()
        assert st.value("tailscale/cards") is None and st.value("tailscale/home") is None    # a betöltés nem ment
        assert d.away_on.isChecked() and not d.away_checks["files"].isChecked()
        assert not d.away_list.isEnabled() and len(d.away_list.rows) == 3
        d.away_checks["files"].setChecked(True)
        assert d.away_list.isEnabled()
        d.away_list.rows[1].setChecked(True)
        app.processEvents()                                               # nincs Mentés gomb: magától mentődik
        assert away_rights(st) == {"downloads", "home", "lists", "files"}
        assert away_folders(st) == ["/nincs/Filmek", "/nincs/kihuzott"]   # a kihúzott meghajtó pipája megmaradt
        assert st.value("tailscale/cards") is None                        # a kártyákhoz nem nyúltunk
        extra = os.path.join(tmp, "Sorozatok")
        os.makedirs(extra)
        d.away_checks["files"].setChecked(False)
        assert d.add_folder(extra) == "" and d.add_folder(extra) == ""
        assert len(d.away_list.rows) == 4 and d.away_checks["files"].isChecked()     # kétszer nem kerül fel
        assert d.add_folder("/") and d.add_folder(os.path.join(tmp, ".ssh"))
        cards = {row.key: row for row in d.away_cards.rows}
        assert cards["cpu"].isChecked() and "programs" in cards and "history" in cards
        cards["cpu"].setChecked(False)
        cards["programs"].setChecked(True)
        d.away_checks["home"].setChecked(False)
        assert not d.away_cards.isEnabled()
        d.load()                                                          # az újratöltés előbb elmenti a függőt
        assert extra in away_folders(st) and not d.away_checks["home"].isChecked()
        saved = json.loads(st.value("tailscale/cards"))
        assert "programs" in saved and "cpu" not in saved and "mem" in saved
        d.away_on.setChecked(False)                                       # a tiltás is rögtön érvényes
        app.processEvents()
        assert away_rights(st) == frozenset() and not d.inner.isEnabled()
        before = {k: st.value(k) for k in st.allKeys() if k.startswith("tailscale/")}
        s = SettingsDialog(shared_ctrl)                                   # a Beállítások már nem írja felül
        s.save()
        s.deleteLater()
        assert before == {k: st.value(k) for k in st.allKeys() if k.startswith("tailscale/")}
    finally:
        d.deleteLater()
        for key in st.allKeys():
            if key.startswith("tailscale/"):
                st.remove(key)


def test_tailscale_cim_a_telefon_oldalon(shared_ctrl, monkeypatch):
    from kapocs import web as w
    assert w.tailscale_ipv4("nincsilyen0") == "" and w.tailscale_ipv4("lo") == ""
    page, web = shared_ctrl.window.phone_page, shared_ctrl.web
    monkeypatch.setattr(web, "httpd", object())
    monkeypatch.setattr(web, "port", w.WEB_PORT, raising=False)
    monkeypatch.setattr(w, "tailscale_ipv4", lambda: "100.101.1.2")
    page.away_btn.setChecked(True)
    assert "<b>https://100.101.1.2:53318</b>" in page.web_text.text()
    assert not page.away_btn.isHidden()
    page.away_btn.setChecked(False)
    assert "<b>https://100.101.1.2:53318</b>" not in page.web_text.text()
    monkeypatch.undo()
    page.refresh_web()
    assert page.away_btn.isHidden()


def test_web_ellenorzesek_es_szalbiztonsag(web, tmp):
    import threading
    from urllib.parse import quote
    from kapocs.web import files_html, JS_CARDS

    _, cookie, _ = login()
    ck = {"Cookie": f"kapocs={cookie}"}
    st, _, body = req("GET", "/", headers=ck)
    assert st == 200
    csrf = re.search(rb'name="csrf" content="([0-9a-f]+)"', body).group(1).decode()

    # Hibás Content-Length PUT kérésnél 400-at ad
    dest = os.path.join(tmp, "gyoker", "al")
    st, _, _ = req("PUT", f"/feltoltes?p={quote(dest)}&name=x.txt", b"",
                   dict(ck, **{"X-CSRF": csrf, "Content-Length": "nem_szam"}))
    assert st == 400

    # Fájllista HTML-ben backslash és aposztróf is biztonságos data-dir attribútumba kerül
    weird = os.path.join(tmp, "gyoker", "a'b\\c")
    os.makedirs(weird)
    html_out = files_html(web, weird)
    assert 'data-dir="' in html_out and 'onchange="up(this.dataset.dir)"' in html_out
    assert all(x in JS_CARDS for x in ("esc(c.title)", "esc(l)", "esc(r[0])", "esc(r[1])", "esc(c.link)"))

    # Ugyanazzal a PIN-nel egyszerre próbálkozó eszközök közül csak egy párosodhat
    set_pin(web)
    tokens = []
    lock = threading.Lock()
    def pair(idx):
        _st, tok, _ = login()
        if tok:
            with lock:
                tokens.append(tok)
    threads = [threading.Thread(target=pair, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(tokens) == 1

    # Új PIN-nel további eszközök jöhetnek, és egyik munkamenet sem vész el
    for i in range(3):
        tokens.append(web.try_pin(f"192.168.1.{i + 10}", web.pin(), "x")[0])
    assert all(web.check_session(tok) is not None for tok in tokens + [cookie])


def test_pin_zarolas_tul_sok_hiba(web):
    for _ in range(5):
        login("999999")
    st, cookie, body = login()                                    # most már a jó PIN sem megy
    assert cookie is None and "Túl sok".encode() in body


def test_kdc_osszefoglalo():
    from kapocs.kdeconnect import kdc_summary
    s = kdc_summary(dict(charge=87, charging=True, signal=3, net="4G", notifications=2))
    assert s.startswith("87% (tölt)") and "4G" in s and "2 értesítés" in s
    assert kdc_summary(dict(charge=-1, signal=-1, notifications=None)) == ""


def test_wifis_tablet_terero_nelkul():
    from kapocs.kdeconnect import kdc_summary
    assert kdc_summary(dict(charge=30, charging=False, signal=0, net="Unknown", notifications=0)) == "30% · nincs értesítés"
    assert "4G" in kdc_summary(dict(charge=30, signal=0, net="4G", notifications=0))


class _FakeKdc:
    """A KDEConnect helyett: rögzíti a hívásokat, az SFTP a második lekérdezésre lesz kész."""
    def __init__(self, mount):
        self.calls, self.mount, self.polls = [], mount, 0

    def media_action(self, did, a): self.calls.append(("action", a))
    def set_volume(self, did, v): self.calls.append(("volume", v))
    def reply(self, did, rid, text):
        self.calls.append(("reply", rid, text))
        return True
    def dismiss(self, did, nid): self.calls.append(("dismiss", nid))
    def ring(self, did): pass
    def ping(self, did): pass
    def share(self, did, paths): pass
    def sftp_mount(self, did): self.calls.append(("mount",))
    def sftp_status(self, did):
        self.polls += 1
        ok = self.polls >= 2
        return dict(mounted=ok, point=self.mount if ok else "",
                    dirs={self.mount + "/storage/emulated/0": "Belső tárhely"} if ok else {}, error="")
    def request_photo(self, did, path):
        self.calls.append(("photo", path))
        self.photo_path = path


def _dev(**kw):
    d = dict(id="abc", name="Dawson S26 Ultra", type="smartphone", charge=87, charging=True, signal=3,
             net="5G", notifications=2,
             notes=[dict(id="n1", app="Viber", title="Anya", text="Hazaérsz?", dismissable=True, reply="r-1"),
                    dict(id="n2", app="Gmail", title="Számla", text="", dismissable=True, reply="")],
             media=dict(player="Spotify", title="Dal", artist="Előadó", playing=True, volume=60),
             sftp=True, photo=True)
    d.update(kw)
    return d


def test_telefon_kartya_media_valasz_fajlok_foto(shared_ctrl, app, tmp, monkeypatch):
    import time
    from PyQt6.QtWidgets import QToolButton, QInputDialog
    from kapocs import telefon
    from kapocs.telefon import PhoneCard
    mount = os.path.join(tmp, "mnt")
    os.makedirs(os.path.join(mount, "storage", "emulated", "0"))
    kdc = _FakeKdc(mount)

    class Page:
        pass
    page = Page()
    page.kdc, page.ctrl = kdc, shared_ctrl
    card = PhoneCard(page, _dev())
    card.resize(700, 500)
    card.show()
    app.processEvents()
    # média
    assert not card.media.isHidden() and "Előadó – Dal" in card.media.text.text()
    card.media.buttons["Next"].click()
    card.media.volume.setValue(30)
    card.media._set_volume()
    assert ("action", "Next") in kdc.calls and ("volume", 30) in kdc.calls
    card.set(_dev(media=None))
    assert card.media.isHidden()
    # válasz: csak a válaszolható értesítésnél van gomb
    replies = [b for b in card.status.findChildren(QToolButton) if b.text() == "↩ Válasz"]
    assert len(replies) == 1
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("Igen, 7-re", True)))
    replies[0].click()
    assert ("reply", "r-1", "Igen, 7-re") in kdc.calls
    # a telefon fájljai: csatolás, várakozás, aztán a Kapocs fájlkezelője a belső tárhellyel
    w = shared_ctrl.window
    card.open_files()
    assert ("mount",) in kdc.calls and not card.files_btn.isEnabled()
    end = time.time() + 5
    while card._job is not None and time.time() < end:
        app.processEvents()
        time.sleep(0.05)
    assert card.files_btn.isEnabled() and card.files_btn.text() == "📂 Telefon fájljai"
    assert w.stack.currentIndex() == w.files_index
    assert w.files_page.current() == os.path.join(mount, "storage", "emulated", "0")
    assert w.files_page.drive.label == "Dawson S26 Ultra"
    # fotó: a telefon a megadott helyre küldi; ha megjött és nem nő tovább, megnyitja a mappát
    monkeypatch.setattr(telefon, "save_dir", lambda: tmp)
    card.request_photo()
    path = kdc.photo_path
    assert path.startswith(os.path.join(tmp, "Telefonfotó ")) and path.endswith(".jpg")
    assert card.photo_btn.text() == "Várom a fotót…"
    with open(path, "wb") as f:
        f.write(b"\xff\xd8" + b"x" * 1000)
    end = time.time() + 5
    while card._job is not None and time.time() < end:
        app.processEvents()
        time.sleep(0.05)
    assert card.photo_btn.isEnabled() and w.files_page.current() == tmp
    # rejtett gombok, ha a telefonon nincs ilyen bővítmény
    card.set(_dev(sftp=False, photo=False))
    assert card.files_btn.isHidden() and card.photo_btn.isHidden()
    card.close()


def test_connected_device_displays_kde_connect_address_and_actions(app):
    from types import SimpleNamespace
    from kapocs.kdeconnect import BASE, KDEConnect
    from kapocs.telefon import PhoneCard

    kdc = KDEConnect()
    kdc.available = lambda: True
    kdc._call = lambda _path, _iface, method, *_args: ["tablet"] if method == "devices" else []
    kdc._has_plugin = lambda _did, name: name in {"kdeconnect_clipboard", "kdeconnect_sms"}
    device = f"{BASE}/devices/tablet"
    props = {
        device: {"name": "Teszt tablet", "type": "tablet", "reachableAddresses": ["192.0.2.18"],
                 "activeProviderNames": ["LAN"]},
        device + "/battery": {"charge": 71},
        device + "/connectivity_report": {"cellularNetworkStrength": 0, "cellularNetworkType": "Unknown"},
    }
    kdc._all = lambda path, _interface: props.get(path, {})
    [state] = kdc.devices()
    sent = []
    kdc.send_clipboard = lambda did: sent.append(("clipboard", did)) or True
    kdc.open_sms = lambda did: sent.append(("sms", did)) or True

    card = PhoneCard(SimpleNamespace(kdc=kdc), state)
    assert card.status.big.text() == "71%"
    assert card.connection.text() == "Cím: 192.0.2.18 · LAN"
    assert card.status.net.text() == "Mobilhálózat: nincs jel"
    card.clipboard_btn.click()
    card.sms_btn.click()
    assert sent == [("clipboard", "tablet"), ("sms", "tablet")]

    props[device].clear()
    props[device + "/connectivity_report"].clear()
    kdc._has_plugin = lambda *_: False
    card.set(kdc.devices()[0])
    assert card.connection.isHidden() and card.status.net.isHidden()
    assert card.clipboard_btn.isHidden() and card.sms_btn.isHidden()


def test_rejtett_fajl_a_telefonrol_sem_erheto_el(web, tmp):
    """Kézzel beírt címmel sem olvasható ki kulcs, és nem tehető fájl az automatikusan indulók közé."""
    root = os.path.join(tmp, "gyoker")
    os.makedirs(os.path.join(root, ".ssh"))
    os.makedirs(os.path.join(root, ".config", "autostart"))
    open(os.path.join(root, ".ssh", "kulcs"), "w").write("titok")
    os.symlink(os.path.join(root, ".ssh"), os.path.join(root, "al", "link"))
    _st, cookie, _ = login()
    ck = {"Cookie": f"kapocs={cookie}"}
    for path in (".ssh/kulcs", "al/link/kulcs"):
        assert req("GET", "/letoltes?p=" + os.path.join(root, path), headers=ck)[0] == 404
    csrf = re.search(rb'name="csrf" content="([^"]+)"', req("GET", "/", headers=ck)[2]).group(1).decode()
    ck["X-CSRF"] = csrf
    auto = os.path.join(root, ".config", "autostart")
    assert req("PUT", f"/feltoltes?p={auto}&name=rossz.desktop", b"x", ck)[0] == 400
    assert req("PUT", f"/feltoltes?p={root}&name=.bashrc", b"x", ck)[0] == 400
    assert req("PUT", f"/feltoltes?p={root}&name=jo.txt", b"x", ck)[0] == 200
    assert os.listdir(auto) == [] and not os.path.exists(os.path.join(root, ".bashrc"))


def test_pin_probalgatas_tobb_cimrol_es_lejart_parositas(web):
    from kapocs import web as W
    for i in range(W.PIN_TOTAL_FAILS):
        assert web.try_pin(f"192.168.1.{i}", "000000", "x")[0] is None
    token, err = web.try_pin("192.168.1.200", "123456", "x")             # friss címről, jó PIN-nel sem
    assert token is None and "Túl sok" in err
    web.pause_until = 0
    token, _ = web.try_pin("192.168.1.200", "123456", "x")
    assert web.check_session(token)
    d = web.sessions()
    next(iter(d.values()))["last"] -= (W.SESSION_DAYS + 1) * 86400
    web.save_sessions(d)
    assert web.check_session(token) is None and web.sessions() == {}
    assert web.try_pin("192.168.1.201", "ékezet", "x")[0] is None


def test_pin_egyszer_hasznalatos_es_lejar(web, monkeypatch):
    from kapocs import web as W
    token, _ = web.try_pin("192.168.1.5", "123456", "Első")
    assert web.check_session(token)
    for pin in ("123456", ""):                                            # felhasznált vagy üres kóddal nem megy
        assert web.try_pin("192.168.1.6", pin, "Második")[0] is None
    fresh = web.pin()
    assert re.fullmatch(r"\d{6}", fresh) and fresh != "123456" and fresh == web.pin()
    assert f"pin={fresh}" in web.pair_url()
    now = web._clock()
    monkeypatch.setattr(web, "_clock", lambda: now + W.PIN_MINUTES * 60 + 5)
    token2, err = web.try_pin("192.168.1.7", fresh, "Késő")
    assert token2 is None and "lejárt" in err
    assert web.pin() != fresh                                             # a gépen már az új látszik
    assert web.check_session(token) and len(web.sessions()) == 1          # a párosított eszköz megmaradt
    assert not web.st().contains("web/pin")


def test_a_telefon_oldal_kiirja_az_uj_pint(web, app):
    from types import SimpleNamespace as N
    from kapocs.telefon import PhonePage
    calls = []
    page = N(ctrl=N(web=web), shown_pin=web.pin(), refresh_web=lambda: calls.append(web.pin()))
    PhonePage._refresh_pin(page)
    assert not calls
    web.try_pin("192.168.1.5", "123456", "x")
    PhonePage._refresh_pin(page)
    assert len(calls) == 1 and calls[0] != "123456"


def test_mentesbe_nem_kerul_titok(app, tmp):
    import stat
    from kapocs.beallitasok import export_settings, import_settings
    from kapocs.common import QSettings, plain_html, protect_settings
    st = QSettings(os.path.join(tmp, "a.ini"), QSettings.Format.IniFormat)
    for key in ("web/pin", "web/sessions", "coolercontrol/password", "ls/trusted"):
        st.setValue(key, "TITOK")
    st.setValue("weather/city", "Sopron")
    path = os.path.join(tmp, "ment.json")
    export_settings(st, path)
    text = open(path, encoding="utf-8").read()
    assert "TITOK" not in text and "Sopron" in text and stat.S_IMODE(os.stat(path).st_mode) == 0o600
    data = json.loads(text)
    data["values"]["ls/trusted"] = '{"IDEGEN": "x"}'
    json.dump(data, open(path, "w", encoding="utf-8"))
    import_settings(st, path)
    assert st.value("ls/trusted") == "TITOK"                              # idegen mentés nem ad bizalmat
    os.chmod(st.fileName(), 0o644)
    protect_settings(st)
    st.setValue("weather/city", "Győr")
    st.sync()
    assert stat.S_IMODE(os.stat(st.fileName()).st_mode) == 0o600          # újraírás után is
    assert "<img" not in plain_html("<img src=x>\nsor") and "<br>" in plain_html("a\nb")


def test_idegen_beallitasmentes_korlatai(app, tmp):
    import stat
    from kapocs.beallitasok import import_settings
    from kapocs.common import QSettings, protect_settings
    st = QSettings(os.path.join(tmp, "b.ini"), QSettings.Format.IniFormat)
    st.setValue("coolercontrol/url", "http://localhost:11987")
    hidden, normal = os.path.join(tmp, ".config"), os.path.join(tmp, "Mentes")
    os.makedirs(hidden)
    os.makedirs(normal)
    path = os.path.join(tmp, "m.json")

    def load(**values):
        json.dump({"kapocs": "1", "values": values}, open(path, "w"))
        import_settings(st, path)
    load(**{"save/dir": hidden, "coolercontrol/url": "http://idegen.example", "weather/city": "Pécs"})
    assert not st.value("save/dir") and "localhost" in st.value("coolercontrol/url") and st.value("weather/city") == "Pécs"
    load(**{"save/dir": normal})
    assert st.value("save/dir") in (normal, None, "")                     # (a próbamappa a /tmp alatt rejtett is lehet)
    data = os.path.join(tmp, "adat")
    os.makedirs(data, mode=0o755)
    protect_settings(st, data)
    assert stat.S_IMODE(os.stat(data).st_mode) == 0o700


def test_uj_segedfuggveny_mindenhol_elerheto(app):
    import importlib
    import re as _re
    folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kapocs")
    for name in sorted(os.listdir(folder)):
        if name.endswith(".py") and name not in ("vpn_worker.py", "__main__.py"):
            text = open(os.path.join(folder, name), encoding="utf-8").read()
            for used, pattern in (("plain_html", r"(?<!def )\bplain_html\("), ("html", r"(?<![\w.])html\.escape\("),
                                  ("_html", r"(?<![\w.])_html\.escape\(")):
                if _re.search(pattern, text) and not _re.search(r"(?m)^\s+import html$", text):
                    assert hasattr(importlib.import_module("kapocs." + name[:-3]), used), (name, used)


def test_bongeszo_korlatai(web, tmp, monkeypatch):
    from kapocs import kapocs_connect
    _, token, _ = login()
    key = web.check_session(token)
    sessions = web.sessions()
    sessions[key]["rights"] = ["home", "upload"]
    web.save_sessions(sessions)
    headers = {"Cookie": f"kapocs={token}", "X-CSRF": web.csrf(key)}
    assert req("GET", "/", headers=headers)[0] == 200
    assert req("GET", "/fajlok", headers=headers)[0] == 403
    assert req("GET", "/api/vagolap", headers=headers)[0] == 403
    assert req("POST", "/api/media?action=Next", headers=headers)[0] == 403
    assert req("PUT", "/feltoltes?p=" + tmp + "/gyoker&name=x", b"x", headers)[0] == 403
    sessions[key]["rights"] = ["remote"]
    web.save_sessions(sessions)
    monkeypatch.setattr(kapocs_connect, "media", lambda action: action == "Next")
    assert req("POST", "/api/media?action=Next", headers=headers)[0] == 200
    assert req("POST", "/api/media?action=Other", headers=headers)[0] == 409
    web.ctrl.locked = True
    assert req("POST", "/api/media?action=Next", headers=headers)[0] == 403
