"""Router: a cím kitalálása, helyi cím felismerése, önaláírt tanúsítvány (csak helyben, kérdés után),
jelszóablak, és a Router oldal a bal sávban."""
import os
import tempfile


ROUTE = ("Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT\n"
         "wlan0\t00000000\t0101A8C0\t0003\t0\t0\t600\t00000000\t0\t0\t0\n"
         "eth0\t00000000\t0100000A\t0003\t0\t0\t100\t00000000\t0\t0\t0\n"
         "eth0\t0000000A\t00000000\t0001\t0\t0\t100\t00FFFFFF\t0\t0\t0\n")


def test_atjaro_kitalalasa():
    from kapocs.router import default_gateway
    assert default_gateway(ROUTE) == "10.0.0.1"                   # a kisebb metrikájú (vezetékes) nyer
    assert default_gateway(ROUTE.replace("\t100\t00000000", "\t900\t00000000")) == "192.168.1.1"
    assert default_gateway("Iface\tDestination\n") == "" and default_gateway("") == ""


def test_helyi_cim():
    from kapocs.router import is_local_host
    for h in ("192.168.1.1", "10.0.0.138", "172.16.5.1", "fritz.box", "router.lan", "nas.local",
              "localhost", "[fe80::1]", "routerlogin"):
        assert is_local_host(h), h
    for h in ("8.8.8.8", "google.com", "bank.hu", "", "1.1.1.1"):
        assert not is_local_host(h), h


class FakeErr:
    def __init__(self, host, overridable=True):
        from PyQt6.QtCore import QUrl
        self._url = QUrl(f"https://{host}/")
        self.der = b"router-certificate"
        self.over, self.result, self.deferred = overridable, None, False

    def url(self):
        return self._url

    def isOverridable(self):
        return self.over

    def certificateChain(self):
        from types import SimpleNamespace
        return [SimpleNamespace(toDer=lambda: self.der)]

    def description(self):
        return "önaláírt"

    def defer(self):
        self.deferred = True

    def acceptCertificate(self):
        self.result = "ok"

    def rejectCertificate(self):
        self.result = "no"


def test_onalairt_tanusitvany_csak_helyben_es_kerdes_utan(app):
    from kapocs.common import QSettings
    from kapocs.router import handle_certificate, trusted_certificates
    st = QSettings(os.path.join(tempfile.mkdtemp(), "x.ini"), QSettings.Format.IniFormat)
    asked = []

    def ask(_p, host, _d, answer=True):
        asked.append(host)
        return answer
    e = FakeErr("bank.hu")                                           # internetes oldal: soha
    handle_certificate(None, e, ask=ask, settings=st)
    assert e.result == "no" and asked == []
    e = FakeErr("192.168.1.1", overridable=False)                   # nem felülbírálható hiba: nem
    handle_certificate(None, e, ask=ask, settings=st)
    assert e.result == "no"
    e = FakeErr("192.168.1.1")
    handle_certificate(None, e, ask=lambda *a: ask(*a, answer=False), settings=st)
    assert e.result == "no" and trusted_certificates(st) == {}             # nem bízott meg benne
    e = FakeErr("192.168.1.1")
    handle_certificate(None, e, ask=ask, settings=st)
    assert e.result == "ok" and e.deferred and list(trusted_certificates(st)) == ["192.168.1.1:443"]
    n = len(asked)
    e = FakeErr("192.168.1.1")
    handle_certificate(None, e, ask=ask, settings=st)                # másodszor már nem kérdez
    assert e.result == "ok" and len(asked) == n
    e = FakeErr("192.168.1.1")
    e.der = b"replacement-certificate"
    handle_certificate(None, e, ask=lambda *a: ask(*a, answer=False), settings=st)
    assert e.result == "no" and len(asked) == n + 1


def test_jelszoablak(app):
    from PyQt6.QtCore import QUrl
    from kapocs.router import handle_auth

    class Auth:
        user = pw = None

        def realm(self):
            return "TP-Link"

        def setUser(self, u):
            self.user = u

        def setPassword(self, p):
            self.pw = p
    a = Auth()
    assert handle_auth(QUrl("http://192.168.0.1/"), a, ask=lambda *_: ("admin", "titok"))
    assert (a.user, a.pw) == ("admin", "titok")
    b = Auth()
    assert not handle_auth(QUrl("http://192.168.0.1/"), b, ask=lambda *_: None)   # Mégse: nem tölti ki
    assert b.user is None


def test_router_oldal_a_bal_savban(shared_ctrl, app):
    from kapocs.router import URL_KEY
    w = shared_ctrl.window
    shared_ctrl.settings.setValue(URL_KEY, "http://127.0.0.1:9/")
    assert w.stack.widget(w.router_index) is w.router_page
    w.select(w.router_index)
    app.processEvents()
    assert w.stack.currentIndex() == w.router_index
    assert w.router_page.view.url().toString().startswith("http://127.0.0.1:9")
    w.router_page.addr.setText("192.168.88.1")
    w.router_page._addr_entered()
    assert shared_ctrl.settings.value(URL_KEY) == "http://192.168.88.1/"   # helyi cím: ez lesz a kezdőoldal
    shared_ctrl.settings.setValue(URL_KEY, "")
    w.select(w.home_index)


def test_router_gomb_a_beallitasok_folott(shared_ctrl, app):
    w = shared_ctrl.window
    w.show()
    app.processEvents()
    r, g = w.router_btn, w.gear_btn
    assert r.y() < g.y()
    others = [b for b in w.group.buttons() if b is not r and b.isVisible()]
    assert all(b.y() < r.y() for b in others)                         # alatta már csak a Beállítások


def test_download_master(shared_ctrl, app):
    from kapocs.router import download_master_url, URL_KEY
    assert download_master_url("192.168.50.1") == "http://192.168.50.1:8081/"
    w = shared_ctrl.window
    shared_ctrl.settings.setValue(URL_KEY, "http://127.0.0.1:9/")
    w.router_page.open_download_master()
    assert w.router_page.view.url().toString().startswith("http://127.0.0.1:8081")
    shared_ctrl.settings.setValue(URL_KEY, "")
