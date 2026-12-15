"""Porszívó (Xiaomi felhő): RC4 és aláírás, bejelentkezés (álszerverrel: siker, kétlépcsős
azonosítás, képes kód, rossz jelszó), titkosított hívás oda-vissza, a típusleírás feldolgozása,
és az oldal a bal sávban (álfelhővel)."""
import base64
import json
import os
import stat
import time
import urllib.parse

import pytest


def test_rc4_ismert_ertekkel():
    from kapocs.porszivo import rc4
    assert rc4(b"Key", b"Plaintext").hex() == "bbf316e8d940af0ad3"        # a szabványos próbaérték
    assert rc4(b"Secret", b"Attack at dawn").hex() == "45a01f645fc35b383552544b9bf5"


def test_titkositas_es_alairas():
    from kapocs.porszivo import encrypt_rc4, decrypt_rc4, make_nonce, signed_nonce, enc_params, enc_signature
    key = base64.b64encode(b"0123456789abcdef").decode()
    assert decrypt_rc4(key, encrypt_rc4(key, "árvíztűrő")).decode() == "árvíztűrő"
    n = make_nonce(1_700_000_000_000, b"\x01" * 8)
    raw = base64.b64decode(n)
    assert len(raw) == 12 and raw[:8] == b"\x01" * 8 and int.from_bytes(raw[8:], "big") == 1_700_000_000_000 // 60000
    ssec = base64.b64encode(b"ssecurity-kulcs!").decode()
    sn = signed_nonce(ssec, n)
    url = "https://de.api.io.mi.com/app/home/device_list"
    p = enc_params(url, "POST", sn, n, {"data": '{"a":1}'}, ssec)
    assert set(p) == {"data", "rc4_hash__", "signature", "ssecurity", "_nonce"}
    assert decrypt_rc4(sn, p["data"]).decode() == '{"a":1}'
    assert p["signature"] == enc_signature(url, "POST", sn, {k: p[k] for k in ("data", "rc4_hash__")})
    assert enc_signature(url, "POST", sn, {"x": "1"}) == enc_signature(url.replace("/app/", "/"), "POST", sn, {"x": "1"})


class FakeHttp:
    """A Xiaomi szervereinek egyszerű utánzata."""

    def __init__(self, mode="ok"):
        self.mode, self.cookies_, self.calls = mode, {}, []
        self.ssecurity = base64.b64encode(b"titkos-ssecurity").decode()
        self.last_headers = {}
        self.polls = 0

    def set_cookie(self, name, value, domain):
        self.cookies_[name] = value

    def cookie(self, name):
        return self.cookies_.get(name, "")

    def cookies(self, name):
        v = self.cookies_.get(name)
        return [v, "42"] if v else ["42"]

    def request(self, method, url, params=None, data=None, headers=None, cookies=None, follow=True, timeout=20):
        self.calls.append((method, url, dict(params or {}), dict(data or {})))
        self.last_headers = {}
        for k, v in (cookies or {}).items():
            self.cookies_[k] = v
        A = "https://account.xiaomi.com"
        if url.startswith(A + "/identity/authStart"):
            self.cookies_["ick"] = "ICK"
            return 200, b"<html>", ""
        if url == A + "/identity/list":
            assert params["context"] == "CTX"
            return 200, b'&&&START&&&{"code":0,"flag":8,"options":[8,4]}', ""
        if url == A + "/identity/auth/sendEmailTicket":
            assert data["ick"] == "ICK"
            return 200, b'{"code":0}', ""
        if url == A + "/identity/auth/verifyEmail":
            if data["ticket"] != "123456":
                return 200, b'&&&START&&&{"code":70014}', ""
            return 200, b'&&&START&&&{"code":0,"location":"https://account.xiaomi.com/identity/result/check?x=1"}', ""
        if url.startswith(A + "/identity/result/check"):
            return 302, b"", "https://account.xiaomi.com/pass/serviceLoginAuth2/end?y=2"
        if url.startswith(A + "/pass/serviceLoginAuth2/end"):
            self.last_headers = {"extension-pragma": json.dumps({"ssecurity": self.ssecurity})}
            return 302, b"", "https://sts.api.io.mi.com/sts?z=3"
        if url == A + "/longPolling/loginUrl":
            return 200, b'&&&START&&&{"qr":"https://account.xiaomi.com/qr.png","lp":"https://lp.account.xiaomi.com/lp/1",' \
                        b'"loginUrl":"https://account.xiaomi.com/l","timeout":5}', ""
        if url == A + "/qr.png":
            return 200, b"\x89PNG qr", ""
        if url.startswith("https://lp.account.xiaomi.com"):
            self.polls += 1
            if self.polls < 2:
                raise TimeoutError()
            return 200, ('&&&START&&&' + json.dumps({"ssecurity": self.ssecurity, "userId": 42,
                                                     "location": "https://sts.api.io.mi.com/sts?q"})).encode(), ""
        if url.endswith("/pass/serviceLogin"):
            return 200, b'&&&START&&&{"_sign":"ALAIRAS"}', ""
        if url.endswith("/pass/serviceLoginAuth2"):
            if self.mode == "2fa":
                return 200, b'&&&START&&&{"notificationUrl":"/identity/authStart?x=1","code":0}', ""
            if self.mode == "captcha" and not params.get("captCode"):
                return 200, b'&&&START&&&{"captchaUrl":"/pass/getCode?icodeType=login","code":87001}', ""
            if self.mode == "rossz":
                return 200, b'&&&START&&&{"code":70016,"desc":"wrong password"}', ""
            assert params["_sign"] == "ALAIRAS" and params["hash"] == "9D6C48E8A3C8C7AF2AEE2FB0EF4C8A80"[:0] + params["hash"]
            return 200, ('&&&START&&&' + json.dumps({"ssecurity": self.ssecurity, "userId": 42, "code": 0,
                                                     "location": "https://sts.api.io.mi.com/sts?x"})).encode(), ""
        if url.startswith("https://sts.api.io.mi.com"):
            self.cookies_["serviceToken"] = "SZOLGALTATAS"
            return 200, b"ok", ""
        if "/pass/getCode" in url:
            return 200, b"\x89PNG kep", ""
        if "api.io.mi.com/app/" in url:
            from kapocs.porszivo import signed_nonce, decrypt_rc4, encrypt_rc4
            sn = signed_nonce(self.ssecurity, params["_nonce"])
            req = json.loads(decrypt_rc4(sn, params["data"]))
            self.last_api = (url.split("/app", 1)[1], req)
            if url.endswith("/home/device_list"):
                res = {"code": 0, "result": {"list": [
                    {"did": "111", "name": "Xiaomi Robot Vacuum X20+", "model": "xiaomi.vacuum.c102gl", "isOnline": True},
                    {"did": "222", "name": "Lámpa", "model": "yeelink.light.x", "isOnline": True}]}}
            elif url.endswith("/miotspec/prop/get"):
                res = {"code": 0, "result": [dict(p, code=0, value={(2, 1): 1, (3, 1): 87, (2, 2): 0}.get(
                    (p["siid"], p["piid"]), 0)) for p in req["params"]]}
            else:
                res = {"code": 0, "result": {"code": 0}}
            return 200, encrypt_rc4(sn, json.dumps(res)).encode(), ""
        return 404, b"", ""


def test_bejelentkezes_es_hivasok():
    from kapocs.porszivo import XiaomiCloud, vacuums
    h = FakeHttp()
    c = XiaomiCloud("de", http=h)
    assert h.cookies_["sdkVersion"] and h.cookies_["deviceId"] == c.device_id
    assert c.login("pezo@example.com", "jelszo")
    assert c.logged_in and c.user_id == "42" and c.service_token == "SZOLGALTATAS"
    auth = [x for x in h.calls if x[1].endswith("serviceLoginAuth2")][0][2]
    import hashlib
    assert auth["hash"] == hashlib.md5(b"jelszo").hexdigest().upper() and "jelszo" not in json.dumps(auth)
    devs = vacuums(c.devices())
    assert [d["did"] for d in devs] == ["111"] and devs[0]["online"]
    assert h.last_api[0] == "/home/device_list"
    vals = c.get_props("111", [(2, 1), (3, 1)])
    assert vals == {(2, 1): 1, (3, 1): 87}
    c.action("111", 2, 1)
    assert h.last_api == ("/miotspec/action", {"params": {"did": "111", "siid": 2, "aiid": 1, "in": []}})
    st = c.state()                                                    # mentés → visszatöltés
    c2 = XiaomiCloud("de", http=FakeHttp(), state=st)
    assert c2.logged_in and c2.device_id == c.device_id
    assert "jelszo" not in json.dumps(st)                             # a jelszó nem kerül bele


def test_ketlepcsos_azonositas_a_kapocsban():
    from kapocs.porszivo import XiaomiCloud, NeedVerification, XiaomiError
    h = FakeHttp("2fa")
    c = XiaomiCloud("de", http=h)
    with pytest.raises(NeedVerification) as e:
        c.login("pezo@example.com", "jelszo")
    url = e.value.url.replace("authStart?x=1", "authStart?context=CTX")
    assert c.start_verification(url) == "e-mail"
    with pytest.raises(XiaomiError, match="Hibás vagy lejárt"):
        c.finish_verification("000000")
    assert c.finish_verification("123456")
    assert c.logged_in and c.ssecurity == h.ssecurity and c.service_token == "SZOLGALTATAS" and c.user_id == "42"
    verify = [x for x in h.calls if x[1].endswith("verifyEmail")][-1]
    assert verify[3]["trust"] == "true"                               # ezt a gépet megjegyzi a Xiaomi
    assert [d["did"] for d in c.devices()] == ["111", "222"]


def test_qr_kodos_belepes():
    from kapocs.porszivo import XiaomiCloud
    h = FakeHttp()
    c = XiaomiCloud("de", http=h)
    img, link = c.qr_start()
    assert img.startswith(b"\x89PNG") and link == "https://account.xiaomi.com/l"
    assert c.qr_wait()                                                # az első várakozás lejár, a második sikeres
    assert c.logged_in and c.user_id == "42" and c.service_token == "SZOLGALTATAS"


def test_bejelentkezes_hibak():
    from kapocs.porszivo import XiaomiCloud, NeedVerification, NeedCaptcha, XiaomiError
    with pytest.raises(NeedVerification) as e:
        XiaomiCloud("de", http=FakeHttp("2fa")).login("a", "b")
    assert e.value.url.startswith("https://account.xiaomi.com/identity/")
    c = XiaomiCloud("de", http=FakeHttp("captcha"))
    with pytest.raises(NeedCaptcha) as e2:
        c.login("a", "b")
    assert e2.value.image.startswith(b"\x89PNG")
    assert c.login("a", "b", captcha="X7K2")                         # a kóddal már beenged
    with pytest.raises(XiaomiError, match="Hibás felhasználónév vagy jelszó"):
        XiaomiCloud("de", http=FakeHttp("rossz")).login("a", "b")
    with pytest.raises(XiaomiError):
        XiaomiCloud("de", http=FakeHttp()).login("", "b")
    with pytest.raises(XiaomiError, match="Nincs bejelentkezve"):
        XiaomiCloud("de", http=FakeHttp()).devices()


SPEC = {"type": "urn:miot-spec-v2:device:vacuum:0000A006:xiaomi-c102gl:1", "services": [
    {"iid": 2, "type": "urn:miot-spec-v2:service:vacuum:00007810:xiaomi-c102gl:1",
     "properties": [
         {"iid": 1, "type": "urn:miot-spec-v2:property:status:00000007:xiaomi-c102gl:1",
          "value-list": [{"value": 1, "description": "Sweeping"}, {"value": 2, "description": "Idle"},
                         {"value": 6, "description": "Charging"},
                         {"value": 4, "description": "Error"}, {"value": 13, "description": "Charging Completed"}]},
         {"iid": 2, "type": "urn:miot-spec-v2:property:fault:00000009:xiaomi-c102gl:1",
          "value-list": [{"value": 0, "description": "No Faults"}, {"value": 3, "description": "Wheel Stuck"}]},
         {"iid": 4, "type": "urn:miot-spec-v2:property:room-ids:00000063:xiaomi-c102gl:1"}],
     "actions": [{"iid": 1, "type": "urn:miot-spec-v2:action:start-sweep:00002804:xiaomi-c102gl:1", "in": []},
                 {"iid": 2, "type": "urn:miot-spec-v2:action:stop-sweeping:00002805:xiaomi-c102gl:1", "in": []},
                 {"iid": 3, "type": "urn:miot-spec-v2:action:start-room-sweep:0000280A:xiaomi-c102gl:1", "in": [4]}]},
    {"iid": 4, "type": "urn:xiaomi-spec:service:vacuum-extend:00007801:xiaomi-c102gl:1",
     "properties": [{"iid": 10, "type": "urn:xiaomi-spec:property:clean-extend-data:0000000a:xiaomi-c102gl:1"}],
     "actions": [{"iid": 1, "type": "urn:xiaomi-spec:action:start-clean:00002801:xiaomi-c102gl:1", "in": [10]}]},
    {"iid": 3, "type": "urn:miot-spec-v2:service:battery:00007805:xiaomi-c102gl:1",
     "properties": [{"iid": 1, "type": "urn:miot-spec-v2:property:battery-level:00000014:xiaomi-c102gl:1"},
                    {"iid": 2, "type": "urn:miot-spec-v2:property:charging-state:00000015:xiaomi-c102gl:1"}],
     "actions": [{"iid": 1, "type": "urn:miot-spec-v2:action:start-charge:00002802:xiaomi-c102gl:1", "in": []}]},
    {"iid": 6, "type": "urn:miot-spec-v2:service:identify:00007802:xiaomi-c102gl:1",
     "actions": [{"iid": 1, "type": "urn:miot-spec-v2:action:identify:00002801:xiaomi-c102gl:1", "in": []}]}]}


def test_tipusleiras():
    from kapocs.porszivo import parse_spec, status_text
    ids = parse_spec(SPEC)
    assert ids["status"] == (2, 1) and ids["fault"] == (2, 2) and ids["battery"] == (3, 1)
    assert ids["charging"] == (3, 2) and ids["start"] == (2, 1) and ids["stop"] == (2, 2)
    assert ids["dock"] == (3, 1) and ids["find"] == (6, 1) and "pause" not in ids
    assert status_text(ids["status_names"], 1) == "Takarít" and status_text(ids["status_names"], 6) == "Tölt"
    assert status_text(ids["status_names"], 99) == "állapot 99"


def test_tipusleiras_letoltese_es_mentese(tmp):
    from kapocs.porszivo import fetch_spec

    class SpecHttp:
        def __init__(self):
            self.n = 0

        def request(self, method, url, **kw):
            self.n += 1
            if "instances" in url:
                return 200, json.dumps({"instances": [
                    {"model": "xiaomi.vacuum.c102gl", "type": "urn:regi:1", "version": 1},
                    {"model": "xiaomi.vacuum.c102gl", "type": SPEC["type"], "version": 2}]}).encode(), ""
            assert urllib.parse.unquote(url.split("type=", 1)[1]) == SPEC["type"]       # a legújabb
            return 200, json.dumps(SPEC).encode(), ""
    h = SpecHttp()
    assert fetch_spec("xiaomi.vacuum.c102gl", http=h, cache_dir=tmp) == SPEC
    assert fetch_spec("xiaomi.vacuum.c102gl", http=h, cache_dir=tmp) == SPEC and h.n == 2   # másodszor a gépről


def test_mentes_csak_a_tulajdonose(tmp):
    from kapocs.porszivo import save_store, load_store, forget_store
    p = os.path.join(tmp, "p.json")
    save_store({"cloud": {"service_token": "x"}}, p)
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o600 and load_store(p)["cloud"]["service_token"] == "x"
    forget_store(p)
    assert load_store(p) == {}


# ---------------------------------------------------------------- az oldal, álfelhővel
class FakeCloud:
    def __init__(self, region, state=None):
        self.region, self.st = region, dict(state or {})
        self.actions = []

    def state(self):
        return dict(self.st, ssecurity="s", service_token="t", region=self.region)

    def login(self, user, pw, captcha=""):
        if pw == "2fa":
            from kapocs.porszivo import NeedVerification
            raise NeedVerification("https://account.xiaomi.com/identity/authStart?context=CTX")
        if pw == "rossz":
            from kapocs.porszivo import XiaomiError
            raise XiaomiError("Hibás felhasználónév vagy jelszó.")

    def devices(self):
        return [dict(did="111", name="X20+", model="xiaomi.vacuum.c102gl", online=True)]

    def get_props(self, did, pairs):
        return {(2, 1): 1, (3, 1): 64, (3, 2): 1, (2, 2): 3}

    def start_verification(self, url):
        return "e-mail"

    def finish_verification(self, code):
        if code != "123456":
            from kapocs.porszivo import XiaomiError
            raise XiaomiError("Hibás vagy lejárt kód. Kérj újat.")

    def qr_start(self):
        return b"", "https://account.xiaomi.com/l"

    def qr_wait(self, cancelled=lambda: False):
        return True

    reject = ()

    def action(self, did, siid, aiid, args=None):
        if args and any(a["value"] in self.reject for a in args):
            from kapocs.porszivo import XiaomiError
            raise XiaomiError("A porszívó nem fogadta el a parancsot (kód: -9999).")
        self.actions.append((siid, aiid) if not args else (siid, aiid, args))


def _wait(app, cond, secs=5):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_porszivo_oldal(app, tmp):
    from kapocs.porszivo_oldal import VacuumPage
    clouds = []

    def factory(region, state=None):
        clouds.append(FakeCloud(region, state))
        return clouds[-1]
    store = os.path.join(tmp, "p.json")
    page = VacuumPage(None, store_path=store, cloud_factory=factory, spec_loader=lambda m: SPEC)
    assert page.stack.currentIndex() == 0                               # még nincs belépés
    page.user.setText("pezo@example.com")
    page.pw.setText("rossz")
    page.login()
    assert _wait(app, lambda: not page.busy)
    assert "Hibás" in page.status.text() and page.stack.currentIndex() == 0
    page.pw.setText("jo")
    page.login()
    assert _wait(app, lambda: page.stack.currentIndex() == 2 and page.ids and not page.busy)
    assert _wait(app, lambda: page.state_lbl.text() == "Takarít")
    assert page.batt.value() == 64 and page.charging.text() == "⚡" and "Wheel Stuck" in page.fault.text()
    page.ids = dict(page.ids, fault_names={})                          # leírás nélküli kód, nem hibás állapot
    page._props({(2, 1): 13, (3, 1): 100, (2, 2): 68}, None)
    assert page.fault.text() == "" and page.state_lbl.text() in ("Feltöltve", "állapot 13")
    page._props({(2, 1): 4, (3, 1): 50, (2, 2): 68}, None)              # tényleg hiba
    assert "68" in page.fault.text()
    assert page.pw.text() == "" and "jo" not in open(store).read()     # a jelszó nem marad meg
    assert page.act_btns["start"].isEnabled() and not page.act_btns["pause"].isEnabled()   # nincs ilyen művelet
    page.do_action("dock")
    assert _wait(app, lambda: clouds[-1].actions == [(3, 1)])
    page2 = VacuumPage(None, store_path=store, cloud_factory=factory, spec_loader=lambda m: SPEC)
    assert _wait(app, lambda: page2.stack.currentIndex() == 2 and page2.ids)     # újraindítás után is


def test_porszivo_a_telefon_oldal_aljan(shared_ctrl, app):
    w = shared_ctrl.window
    w.show()
    try:
        w.select(w.vacuum_index)
        app.processEvents()
        assert w.stack.currentWidget() is w.phone_page
        assert w.phone_page.lay.indexOf(w.vacuum_page) > w.phone_page.lay.indexOf(w.phone_page.web_card)
        shared_ctrl.settings.setValue("opt/show_vacuum", False)
        w.update_sidebar()
        assert w.vacuum_page.isHidden()
        shared_ctrl.settings.setValue("opt/show_vacuum", True)
        w.update_sidebar()
        assert not w.vacuum_page.isHidden()
        assert w.phone_btn.isChecked()
        assert w.group.button(w.vacuum_index) is None
    finally:
        w.select(w.home_index)


def test_http_kliens_sutik_es_atiranyitas():
    """A valódi HTTP-kliens: az átirányításon kapott sütit megjegyzi (így jön a serviceToken)."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from kapocs.porszivo import Http
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            seen.append((self.path, self.headers.get("Cookie", "")))
            if self.path.startswith("/sts"):
                self.send_response(302)
                self.send_header("Set-Cookie", "serviceToken=TOKEN123; Path=/")
                self.send_header("Location", "/vege")
                self.end_headers()
            else:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        h = Http()
        st, body, _ = h.request("GET", f"http://127.0.0.1:{srv.server_port}/sts?x=1", cookies={"userId": "42"})
        assert st == 200 and body == b"ok" and h.cookie("serviceToken") == "TOKEN123"
        assert seen[0][0] == "/sts?x=1" and seen[1][0] == "/vege"
    finally:
        srv.shutdown()


def test_porszivo_oldal_ketlepcsos_es_qr(app, tmp):
    from kapocs.porszivo_oldal import VacuumPage
    page = VacuumPage(None, store_path=os.path.join(tmp, "a.json"), cloud_factory=lambda r, state=None: FakeCloud(r, state),
                      spec_loader=lambda m: SPEC)
    page.user.setText("pezo@example.com")
    page.pw.setText("2fa")
    page.login()
    assert _wait(app, lambda: not page.code_row.isHidden() and not page.busy)
    assert "e-mail" in page.verify_box.text()
    page.code.setText("000000")
    page.verify_code()
    assert _wait(app, lambda: not page.busy) and "Hibás vagy lejárt" in page.status.text()
    page.code.setText("123456")
    page.verify_code()
    assert _wait(app, lambda: page.stack.currentIndex() == 2 and page.ids)
    page2 = VacuumPage(None, store_path=os.path.join(tmp, "b.json"), cloud_factory=lambda r, state=None: FakeCloud(r, state),
                       spec_loader=lambda m: SPEC)
    page2.qr_login()
    assert _wait(app, lambda: page2.stack.currentIndex() == 2 and page2.ids)


def test_szobak_parancsa():
    from kapocs.porszivo import parse_spec, room_command, room_methods
    ids = parse_spec(SPEC)
    assert ids["room"] == (2, 3, 4) and ids["room_ext"] == (4, 1, 10, None)
    assert room_methods(ids) == ["lista", "vesszo", "dreame"]
    assert room_command(ids, [3, 5], "lista") == (2, 3, [{"piid": 4, "value": "[3,5]"}])
    assert room_command(ids, [3, 5], "vesszo") == (2, 3, [{"piid": 4, "value": "3,5"}])
    s, a, args = room_command(ids, [3, 5], "dreame")
    assert (s, a) == (4, 1) and json.loads(args[0]["value"]) == {"selects": [[3, 1, 1, 2, 1], [5, 1, 1, 2, 2]]}
    assert room_methods({}) == []


def test_porszivo_szobak(app, tmp, monkeypatch):
    from kapocs.porszivo_oldal import VacuumPage
    clouds = []

    def factory(region, state=None):
        clouds.append(FakeCloud(region, state))
        return clouds[-1]
    store = os.path.join(tmp, "s.json")
    page = VacuumPage(None, store_path=store, cloud_factory=factory, spec_loader=lambda m: SPEC)
    page.user.setText("x")
    page.pw.setText("jo")
    page.login()
    assert _wait(app, lambda: page.stack.currentIndex() == 2 and page.ids and not page.busy)
    assert not page.rooms_box.isHidden() and len(page.room_btns) == 6
    assert page.room_btns[2].text() == "3. szoba"
    page.clean_rooms()
    assert "Jelölj ki" in page.status.text()
    cloud = clouds[-1]
    cloud.reject = ("[3]",)                                         # az első formát nem fogadja el
    page.room_btns[2].setChecked(True)
    page.clean_rooms()
    assert _wait(app, lambda: not page.busy and cloud.actions)
    assert cloud.actions[-1] == (2, 3, [{"piid": 4, "value": "3"}])  # a második formával ment
    assert json.load(open(store))["room_method"] == "vesszo"
    page.next_room_method()                                         # „nem indult el”: a következő forma
    assert _wait(app, lambda: not page.busy and len(cloud.actions) == 2)
    assert cloud.actions[-1][:2] == (4, 1) and json.load(open(store))["room_method"] == "dreame"
    page.room_count.setValue(8)
    assert len(page.room_btns) == 8 and page.rooms()[-1]["id"] == 8
    rs = page.rooms()
    rs[2]["name"] = "Nappali"
    page.store["rooms"] = rs
    page._build_rooms()
    assert page.room_btns[2].text() == "Nappali"


def test_dreame_ketparameteres_szobatakaritas():
    """A legtöbb Dreame / X20+: start-clean(mód, clean-extend-data) – előbb a mód (18: szoba)."""
    from kapocs.porszivo import parse_spec, room_command, room_methods
    svc = {"iid": 4, "type": "urn:dreame-spec:service:vacuum-extend:00007802:dreame-r2228o:1",
           "properties": [{"iid": 1, "type": "urn:dreame-spec:property:status:00000001:dreame-r2228o:1"},
                          {"iid": 10, "type": "urn:dreame-spec:property:clean-extend-data:0000000a:dreame-r2228o:1"}],
           "actions": [{"iid": 1, "type": "urn:dreame-spec:action:start-clean:00002801:dreame-r2228o:1",
                        "in": [1, 10]}]}
    ids = parse_spec({"services": [svc]})
    assert ids["room_ext"] == (4, 1, 10, 1) and ids["room_mode"] == 18
    assert room_methods(ids) == ["dreame"]
    s, a, args = room_command(ids, [4], "dreame")
    assert (s, a) == (4, 1)
    assert args == [{"piid": 1, "value": 18}, {"piid": 10, "value": '{"selects":[[4,1,1,2,1]]}'}]
    # ha a leírás megnevezi a szobatakarítás módját, azt használja (nem a 18-at)
    svc["properties"][0]["value-list"] = [{"value": 19, "description": "Zone Cleaning"},
                                          {"value": 24, "description": "Room Cleaning"}]
    ids = parse_spec({"services": [svc]})
    assert ids["room_mode"] == 24 and room_command(ids, [4], "dreame")[2][0] == {"piid": 1, "value": 24}
    # három bemenet: nem tudjuk, mit várna – nem hívjuk
    svc["actions"][0]["in"] = [1, 10, 11]
    assert "room_ext" not in parse_spec({"services": [svc]})


def test_tipuslista_nagyobb_idokorlattal(tmp):
    from kapocs.porszivo import fetch_spec, SPEC_LIST_TIMEOUT, HTTP_TIMEOUT
    seen = []

    class H:
        def request(self, method, url, timeout=HTTP_TIMEOUT, **kw):
            seen.append((url, timeout))
            if "instances" in url:
                return 200, json.dumps({"instances": [{"model": "m.x", "type": "urn:x", "version": 1}]}).encode(), ""
            return 200, b"{}", ""
    fetch_spec("m.x", http=H(), cache_dir=tmp)
    assert seen[0][1] == SPEC_LIST_TIMEOUT > HTTP_TIMEOUT and seen[1][1] == HTTP_TIMEOUT


def test_szamos_azonosito_minden_belepesnel():
    """A sima jelszavas és a QR-kódos belépésnél is a süti számos userId-ja kerül a fiókba."""
    from kapocs.porszivo import XiaomiCloud

    class H:
        def request(self, *a, **kw):
            return 200, b"", ""

        def cookie(self, name):
            return "tok" if name == "serviceToken" else ""

        def cookies(self, name):
            return ["abc", "123456789"] if name == "userId" else []
    c = XiaomiCloud.__new__(XiaomiCloud)
    c.http, c.user_id, c.agent, c.device_id = H(), "", "x", "y"
    c._headers = lambda: {}
    c._finish_location("https://sts.api.io.mi.com/sts?x")
    assert c.user_id == "123456789" and c.service_token == "tok"
