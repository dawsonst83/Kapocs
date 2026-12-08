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


@pytest.fixture
def web(app, tmp, monkeypatch):
    from kapocs.web import WebCompanion
    w = WebCompanion(FakeCtrl(app), os.path.join(tmp, "data"))
    monkeypatch.setattr(w, "roots", lambda: [("Teszt", os.path.join(tmp, "gyoker"))])
    os.makedirs(os.path.join(tmp, "gyoker", "al"))
    open(os.path.join(tmp, "titok.txt"), "w").write("nem szabad")
    w.st().setValue("web/pin", "123456")
    w.st().remove("web/sessions")
    assert w.start(53431) == ""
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
    st, _, body = req("GET", "/api/status", headers=ck)
    assert st == 200 and "cpu" in json.loads(body)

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

    # kijelentkezés után a süti érvénytelen
    req("GET", "/kilepes", headers=ck)
    st, h, _ = req("GET", "/", headers=ck)
    assert st == 303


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
