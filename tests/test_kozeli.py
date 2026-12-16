"""LocalSend: küldés két Kapocs között, megbízható eszköz, hamisított ujjlenyomat."""
import os
import threading
import time


class Ev:
    def __init__(self, trust=False):
        self.trust, self.asked, self.done, self.texts, self.verified = trust, 0, [], [], None

    def device(self, d): pass
    def devices_cleared(self): pass
    def status(self, t): pass
    def recv_started(self, s): pass
    def recv_progress(self, s): pass
    def recv_done(self, s, ok, m): self.done.append(ok)
    def scan_done(self): pass
    def trust_added(self, d): pass
    def text(self, sender, text, trusted=False): self.texts.append((text, trusted))

    def incoming(self, req):
        self.asked += 1
        self.verified = req.verified
        req.trust = self.trust
        return True


class SendEv:
    def __init__(self): self.res, self.e = None, threading.Event()
    def state(self, t): pass
    def progress(self, a, b): pass
    def finished(self, ok, m): self.res = (ok, m); self.e.set()
    def need_pin(self, r): return None


def test_kuldes_megbizhato_es_hamisitott(app, tmp):
    from kapocs import localsend as ls
    from kapocs.localsend import LocalSendCore, LSDevice, LSSendJob, ls_items_from_paths
    evA = Ev(trust=True)
    A = LocalSendCore("A", os.path.join(tmp, "dl"), os.path.join(tmp, "a"), evA, port=53420, multicast=False)
    B = LocalSendCore("B", os.path.join(tmp, "dlb"), os.path.join(tmp, "b"), Ev(), port=53421, multicast=False)
    A.start(); B.start()
    try:
        f = os.path.join(tmp, "x.txt")
        open(f, "w").write("hello" * 1000)
        devA = LSDevice(dict(alias="A", fingerprint=A.fingerprint, port=53420, protocol="https"), "127.0.0.1")

        def send(items=None):
            ev = SendEv()
            LSSendJob(B, devA, items or ls_items_from_paths([f]), ev).start()
            assert ev.e.wait(30)
            time.sleep(0.3)
            return ev.res

        assert send()[0] and evA.asked == 1 and evA.verified       # első: rákérdez, megjelölhető
        assert send()[0] and evA.asked == 1                          # második: kérdés nélkül
        A.trusted = {"AB" * 32}
        real, B.fingerprint = B.fingerprint, "AB" * 32
        assert send()[0] and evA.asked == 2 and not evA.verified    # hamisított: újra kérdez
        B.fingerprint = real
        A.trusted = {real.upper()}
        assert send([ls.ls_text_item("vágólap teszt")]) is not None
        assert ("vágólap teszt", True) in evA.texts                  # megbízhatótól jött szöveg
        assert len(os.listdir(os.path.join(tmp, "dl"))) == 3
    finally:
        A.stop(); B.stop()


def test_tls_hianyaban_nem_indul_http_fogadas(monkeypatch, tmp_path):
    from kapocs import localsend

    monkeypatch.setattr(localsend, "ensure_cert", lambda _path: None)
    ev = Ev()
    status = []
    ev.status = status.append
    core = localsend.LocalSendCore("Próba", str(tmp_path), str(tmp_path), ev, multicast=False)
    core.start()
    assert not core.running and not core.server_ok and core.httpd is None
    assert "tanúsítvány" in status[-1]


def test_tobb_adat_vagy_internetes_kuldo_elutasitva(tmp_path):
    from types import SimpleNamespace as N
    from kapocs import localsend as L
    assert all(L.local_peer(ip) for ip in ("192.168.1.5", "10.0.0.2", "127.0.0.1", "100.64.0.1"))
    assert not L.local_peer("8.8.8.8")
    core = L.LocalSendCore("Próba", str(tmp_path), str(tmp_path), N(recv_progress=lambda s: None, recv_done=lambda *a: None),
                           multicast=False)
    core.running = True
    tmp = tmp_path / "resz"
    tmp.mkdir()
    item = dict(key="f", name="a.txt", parts=["a.txt"], size=4, type="", preview=None, sha256=None, metadata=None)
    s = L.LSSession("sid", "192.168.1.5", None, [item], str(tmp))
    s.tokens = {"f": "t"}
    core.session = s
    query = dict(sessionId="sid", fileId="f", token="t")
    import io
    big = N(headers={"Content-Length": "9"}, rfile=io.BytesIO(b"x" * 9))
    assert core._upload(big, query, "192.168.1.5") == 400
    chunked = N(headers={"Transfer-Encoding": "chunked"}, rfile=io.BytesIO(b"9\r\n" + b"x" * 9 + b"\r\n0\r\n\r\n"))
    assert core._upload(chunked, query, "192.168.1.5") == 500 and not list(tmp.iterdir())
    good = N(headers={"Content-Length": "4"}, rfile=io.BytesIO(b"jo!!"))
    assert core._upload(good, query, "192.168.1.5") == 200 and (tmp_path / "a.txt").read_bytes() == b"jo!!"
