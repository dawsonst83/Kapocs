"""A szerverre feltöltés valódi állása: az rclone válasza, a számolás és az FTP / NAS oldal alsó sávja."""
import json
import os
import socketserver
import threading
from http.server import BaseHTTPRequestHandler

import pytest

from kapocs import ftp, ftp_oldal
from kapocs.ftp_feltoltes import Allas
from test_ftp import _srv, _two_servers
from test_szelfujas import _wait


def _file(n, size, done=0, on=None, tries=None):
    on = done > 0 if on is None else on
    return dict(id=n, name=f"{n}.bin", size=size, done=done, uploading=on, tries=int(on) if tries is None else tries)


def test_szazalek_sebesseg_hatralevo_ido():
    one = Allas(_srv(name="NAS"))
    one.update([_file(1, 60), _file(2, 40)], now=0)
    assert one.percent == 0 and one.text().startswith("mindjárt indul") and one.eta == -1
    one.update([_file(1, 60), _file(2, 40)], now=5)              # a várakozás ideje nem számít a sebességbe
    one.update([_file(1, 60, 30), _file(2, 40)], now=8)
    assert one.percent == 30 and one.speed == 10 and one.eta == 7
    assert "30%" in one.text() and "hátralévő idő: 7 mp" in one.text() and "még 2 fájl" in one.text()
    assert "még 7 mp" in one.text(wide=False)
    one.update([_file(2, 40, 20)], now=11)                       # az első felért
    assert one.percent == 80 and one.left == 1 and one.count == 2
    one.update([_file(2, 40, 40)], now=13)
    assert one.percent == 99 and "a szerver még menti" in one.text()      # 100% csak visszaigazolás után


def test_ujrakezdett_es_elutasitott_feltoltes():
    one = Allas(_srv(name="Router"))
    one.update([_file(1, 100, 80)], now=0)
    one.update([_file(1, 100, 10)], now=1)                       # elölről kezdte: a sebesség nem lehet negatív
    assert one.percent == 10 and one.speed == 0 and one.eta == -1
    one.update([_file(1, 100, on=False, tries=2)], "disk full", now=2)
    assert one.stuck and "újrapróbálom" in one.text() and "disk full" in one.text()
    one.update([_file(1, 100, 5)], "disk full", now=3)
    assert not one.stuck and "disk full" not in one.text()
    empty = Allas(_srv(name="NAS"))
    empty.update([_file(1, 0, on=True)], now=0)
    assert empty.percent == 0 and empty.text()


@pytest.fixture
def channel(socket_dir, monkeypatch):
    """Egy rclone helyett válaszoló csatorna: (csatolási pont, a válaszok)."""
    monkeypatch.setenv("XDG_RUNTIME_DIR", socket_dir)
    mp, answers = os.path.join(socket_dir, "NAS"), {}
    path = ftp.upload_socket(mp)
    os.makedirs(os.path.dirname(path))

    class Handler(BaseHTTPRequestHandler):
        def address_string(self):
            return "helyi"

        def log_message(self, *_args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))     # olvasatlan kéréssel zárva a kapcsolat megszakadna
            body = json.dumps(answers.get(self.path, {})).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    server = socketserver.ThreadingUnixStreamServer(path, Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield mp, answers
    server.shutdown()
    server.server_close()


def test_az_rclone_valasza(channel):
    mp, answers = channel
    assert ftp.pending_uploads(mp) is None                       # értelmetlen válasz: nem tudni
    answers["/vfs/queue"] = {"queue": []}
    assert ftp.pending_uploads(mp) == ([], "")
    answers["/vfs/queue"] = {"queue": [
        dict(name="a/film.mkv", id=3, size=100, uploading=True, tries=1), dict(name="b.txt", id=4, size=7, uploading=False, tries=0),
        dict(name="c.txt", id=5, size=9, uploading=True, tries=1)]}
    answers["/core/stats"] = {"lastError": "hiba", "transferring": [
        dict(name="a/film.mkv", bytes=40, srcFs=":local{x}:/tar"), dict(name="c.txt", bytes=8, srcFs="kapocsn1:/")]}
    files, error = ftp.pending_uploads(mp)
    assert [(f["id"], f["done"], f["uploading"]) for f in files] == [(3, 40, True), (4, 0, False), (5, 0, True)]
    assert error == "hiba"                                       # a c.txt-t épp olvassák is, az nem feltöltés
    assert ftp.pending_uploads(mp + "-mas") is None


def test_csatolas_csatornaval_es_nelkule(tmp, monkeypatch, socket_dir):
    monkeypatch.setenv("XDG_RUNTIME_DIR", socket_dir)
    s, runs, knows, fails = _srv(), [], ['"vfs/queue"'], []

    def run(cmd, **_kw):
        runs.append(cmd)
        text = knows[0] if "rc/list" in cmd else ""
        bad = "--rc" in cmd and fails
        return type("R", (), {"returncode": int(bool(bad)), "stdout": text, "stderr": f"bind {ftp.upload_socket(mp)}" if bad else ""})()
    monkeypatch.setattr(ftp.subprocess, "run", run)
    monkeypatch.setattr(ftp, "ftp_available", lambda: True)
    monkeypatch.setattr(ftp, "check_host", lambda s: "")
    monkeypatch.setattr(ftp, "is_mounted", lambda *a, **k: False)
    monkeypatch.setattr(ftp, "obscure", lambda password: f"{password}-{len(runs)}")
    monkeypatch.setattr(ftp, "_typed", {})
    mp = ftp.mount_point(s, tmp)
    path = ftp.upload_socket(mp)
    os.makedirs(os.path.dirname(path))
    open(path, "w").close()                                      # összeomlásból maradt
    assert ftp.mount(s, "titok", tmp) == ""
    assert runs[-1][-1] == "unix://" + path and not os.path.exists(path)
    assert os.stat(os.path.dirname(path)).st_mode & 0o077 == 0   # más felhasználó nem láthat bele
    fails.append(1)
    assert ftp.mount(s, "titok", tmp) == "" and "--rc" not in runs[-1]           # a csatorna hibája miatt ne maradjon el
    knows[0], fails[:] = "", []
    assert ftp.mount(s, "titok", tmp) == "" and "--rc" not in runs[-1]           # régi rclone
    # ugyanaz a jelszó mindig ugyanazt az alakot adja: ettől találja meg a félbeszakadt feltöltést
    assert ftp._same_secret(s, "titok") == ftp._same_secret(s, "titok") != ftp._same_secret(s, "másik")


def test_az_also_sav_a_valodi_allast_mutatja(app, tmp, monkeypatch, socket_dir):
    """Géptől a szerverig: beolvasás, feltöltés, és kész csak akkor, ha minden felért; bontás előtt rákérdez."""
    monkeypatch.setenv("XDG_RUNTIME_DIR", socket_dir)
    monkeypatch.setattr("kapocs.ftp_feltoltes.verify_uploads", lambda *_: "")
    answer = {"now": ([], "")}
    monkeypatch.setattr("kapocs.ftp_feltoltes.pending_uploads", lambda mp: answer["now"] if mp.endswith("Router") else ([], ""))
    page, (nas, router), _warnings = _two_servers(app, tmp, monkeypatch)
    page.uploads.timer.setInterval(20)
    page.beside_btn.click()
    assert _wait(app, lambda: not page.busy and page.remote.showing() and page.remote.current() == router)
    channel = ftp.upload_socket(router)
    os.makedirs(os.path.dirname(channel), exist_ok=True)
    open(channel, "w").close()
    assert page.uploads.server_at(router + "/mappa")["name"] == "Router"
    assert page.uploads.server_at(nas) is None and page.uploads.server_at(tmp) is None          # nem követhető, illetve helyi
    texts = []
    real = page.status.setText
    monkeypatch.setattr(page.status, "setText", lambda text: (texts.append(text), real(text)))
    answer["now"] = [_file(1, 1000)], ""
    with open(os.path.join(nas, "film.bin"), "wb") as f:
        f.write(b"x" * 3000000)
    page.upload([os.path.join(nas, "film.bin")])
    assert _wait(app, lambda: "mindjárt indul" in page.status.text())
    assert "✅ Beolvasva, a feltöltés a háttérben megy tovább" in texts and not any("Másolás kész" in t for t in texts)
    page._launched([], router, False)
    page.transfer_panel.begin()
    page._transfer_stats(dict(dest=router, done=50, total=100, speed=10.0, eta=5, count=1, verb="Másolás"))
    assert page.status.text().startswith("<b>Beolvasás a gépre, utána feltöltés:</b>") and "hátralévő" not in page.status.text()
    page._done("⚠ Másolás: 1 elem nem sikerült.")                # a hibát nem írja át
    assert "nem sikerült" in page.status.text() and not page._goes_up
    answer["now"] = [_file(1, 1000, 630)], ""
    assert _wait(app, lambda: "63%" in page.status.text())
    assert "Feltöltés ide: Router" in page.status.text() and page.bar.value() == 63 and not page.bar.isHidden()

    chosen, asked = ["Megvárom"], []
    box = ftp_oldal.QMessageBox
    monkeypatch.setattr(box, "exec", lambda b: asked.append(b.text()))
    monkeypatch.setattr(box, "clickedButton", lambda b: next(x for x in b.buttons() if x.text() == chosen[0]))
    page.combo.setCurrentIndex(page.combo.findData("sz1"))
    page.disconnect_server()
    assert "Router" in asked[0] and not page.busy and page.remote.current() == router

    answer["now"] = None                                         # egyszer nem felel: marad az előző állás
    _wait(app, lambda: False, .1)
    assert page.uploads.active and "63%" in page.status.text()
    page.hide()
    assert page.uploads.timer.isActive()                         # másik oldalról is végigkíséri
    page.show()
    answer["now"] = [], ""
    assert _wait(app, lambda: page.status.text().startswith("✅ Feltöltés kész: Router (1 fájl"))
    assert page.bar.isHidden() and any("Feltöltés kész" in page.log.item(n).text() for n in range(page.log.count()))
    os.remove(channel)
    page.disconnect_server()                                     # már nincs mit megvárni: nem kérdez
    assert _wait(app, lambda: not page.busy) and len(asked) == 1
    page.hide()
    assert _wait(app, lambda: not page.uploads.timer.isActive())


def test_router_meret(monkeypatch):
    server = _srv(name="Router")
    for item, ok in [(None, False), ({"Size": 1980000000}, False), ({"Size": 2200000000}, True)]:
        monkeypatch.setattr(ftp, "_ask", lambda *_: {"item": item})
        assert (ftp.verify_uploads("/mp", server, {"a.bin": 2200000000}) == "") == ok


def test_router_ujrakezdes():
    state = Allas(_srv(name="Router"))
    state.update([_file(1, 2200000000, 1980000000)], now=0)
    state.update([_file(1, 2200000000, 1, tries=2)], now=1)
    assert "1980.00 MB" in state.text() and "Újrapróbálkozások: 1" in state.text()


def test_router_meghajto():
    from unittest.mock import patch
    from kapocs.meghajtoadatok import facts_for
    router = _srv(name="Router", proto="ftp")
    with patch.object(ftp_oldal, "load_servers", return_value=[router]), \
            patch.object(ftp_oldal, "is_mounted", side_effect=[True, False]):
        drive, = ftp_oldal.ftp_drives()
        assert drive.label == "Router" and drive.network == router["host"]
        assert facts_for(drive, {}, {}, {}, {}).details[:2] == ["FTP / NAS", "FTP"]
        assert not ftp_oldal.ftp_drives()
