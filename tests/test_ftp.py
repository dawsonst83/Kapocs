"""FTP / NAS: mentett szerverek, az rclone parancssora és környezete, hibaüzenetek, és a kétpaneles
oldal (másolás két meghajtó / mappa között, csatlakoztatott szerver a helyek között)."""
import os
import stat
import time

import pytest


def _srv(**kw):
    from kapocs.ftp import clean_server
    d = dict(name="NAS", proto="sftp", host="192.168.1.10", user="pezo", path="/volume1/video")
    d.update(kw)
    return clean_server(d)


def test_szerver_adatai_es_mentes(tmp):
    from kapocs.ftp import clean_server, load_servers, save_servers
    s = _srv()
    assert s["port"] == 22 and s["path"] == "/volume1/video" and len(s["id"]) == 8
    assert _srv(proto="ftp", port=None)["port"] == 21 and _srv(path="")["path"] == "/"
    for bad in (dict(host=""), dict(host="a b"), dict(host="x/y"), dict(proto="http")):
        assert _srv(**bad) is None
    assert clean_server("nem dict") is None
    f = os.path.join(tmp, "sz.json")
    save_servers([s, _srv(name="Másik", proto="ftps"), dict(host="")], f)
    assert stat.S_IMODE(os.stat(f).st_mode) == 0o600              # jelszó is lehet benne
    got = load_servers(f)
    assert [g["name"] for g in got] == ["NAS", "Másik"]
    with open(f, "w") as fh:
        fh.write("{rossz")
    assert load_servers(f) == [] and load_servers(os.path.join(tmp, "nincs.json")) == []


def test_rclone_kornyezet_es_parancssor():
    from kapocs.ftp import rclone_env, remote_name, check_args, mount_args, remote_spec
    s = _srv(secret="OBSC")
    env = rclone_env(s)
    pre = "RCLONE_CONFIG_" + remote_name(s).upper() + "_"
    assert env[pre + "TYPE"] == "sftp" and env[pre + "HOST"] == "192.168.1.10"
    assert env[pre + "USER"] == "pezo" and env[pre + "PASS"] == "OBSC" and env[pre + "PORT"] == "22"
    assert rclone_env(s, "MAS")[pre + "PASS"] == "MAS"                 # a most beírt jelszó előbbre való
    f = _srv(proto="ftps", insecure=True)
    pf = "RCLONE_CONFIG_" + remote_name(f).upper() + "_"
    ef = rclone_env(f)
    assert ef[pf + "TYPE"] == "ftp" and ef[pf + "EXPLICIT_TLS"] == "true" and ef[pf + "NO_CHECK_CERTIFICATE"] == "true"
    assert pf + "NO_CHECK_CERTIFICATE" not in rclone_env(_srv(proto="ftps", insecure=False))
    assert remote_spec(s).endswith(":/volume1/video")
    m = mount_args(s, "/x/NAS")
    assert remote_spec(s) in m and "/x/NAS" in m and "--daemon" in m and "--no-modtime" not in m
    assert "--no-modtime" in mount_args(_srv(proto="ftp"), "/x")
    assert "OBSC" not in " ".join(m + check_args(s))                     # a jelszó nincs a parancssorban


def test_csatolas_felismerese_es_hibak(tmp):
    from kapocs.ftp import is_mounted, mount_point, error_text
    s = _srv()
    mp = mount_point(s, tmp)
    text = f"proc /proc proc rw 0 0\nkapocsx: {mp} fuse.rclone rw 0 0\n"
    assert is_mounted(s, text, tmp)
    assert not is_mounted(s, f"/dev/sdb1 {mp} ext4 rw 0 0\n", tmp)
    assert "jelszó" in error_text("ssh: handshake failed: ssh: unable to authenticate")
    assert "elutasította" in error_text("dial tcp 1.2.3.4:22: connect: connection refused")
    assert "nem válaszol" in error_text("dial tcp: i/o timeout")
    assert "tanúsítvány" in error_text("x509: certificate signed by unknown authority")
    assert "Nem található" in error_text("lookup nas.local: no such host")


def test_valodi_rclone_ha_van(tmp):
    from kapocs.ftp import rclone_path, obscure, mount, ftp_available
    if not rclone_path():
        pytest.skip("nincs rclone")
    o = obscure("titok")
    assert o and o != "titok"
    if not ftp_available():
        pytest.skip("nincs fusermount")
    err = mount(_srv(host="127.0.0.1", port=1, user="x"), "rossz", tmp)   # nincs ott szerver
    assert err and not os.listdir(tmp) if os.path.isdir(tmp) else err


def _wait(app, cond, secs=10):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_ketpaneles_oldal_masolas_ket_mappa_kozott(app, tmp, monkeypatch):
    from kapocs import ftp_oldal
    from kapocs.ftp import save_servers, mount_point
    left, right = os.path.join(tmp, "bal"), os.path.join(tmp, "jobb")
    os.makedirs(left)
    os.makedirs(right)
    with open(os.path.join(left, "film.txt"), "w") as f:
        f.write("adat")
    sf, root = os.path.join(tmp, "sz.json"), os.path.join(tmp, "ftp")
    s = _srv()
    save_servers([s], sf)
    page = ftp_oldal.FtpPage(None, servers_file=sf, mount_root=root)
    page.resize(1100, 700)
    page.show()
    app.processEvents()
    # nincs kapcsolat: a jobb oldalon üzenet, a csatlakozás gomb aktív, a nyilak nem
    assert page.combo.count() == 1 and page.connect_btn.isEnabled() and not page.disconnect_btn.isEnabled()
    assert not page.remote.showing() and not page.up_btn.isEnabled()
    labels = [page.local.places.itemText(i) for i in range(page.local.places.count())]
    assert labels[0].endswith("Saját mappa")
    # két mappa (meghajtó) között is megy
    page.local.open_place(left)
    page.remote.open_place(right)
    page._server_changed()
    assert page.up_btn.isEnabled()
    page.upload([os.path.join(left, "film.txt")])
    assert _wait(app, lambda: os.path.exists(os.path.join(right, "film.txt")))
    monkeypatch.setattr("kapocs.utkozes.ask", lambda *args, **k: ("rename", False))
    page.download([os.path.join(right, "film.txt")])                  # vissza: ütközésnél új név
    assert _wait(app, lambda: sorted(os.listdir(left)) == ["film.txt", "filma.txt"])
    assert page.log.count() >= 2
    # „csatlakoztatott” szerver: megjelenik a helyek között, és a jobb oldalra kerül
    mp = mount_point(s, root)
    os.makedirs(mp)
    monkeypatch.setattr(ftp_oldal, "is_mounted", lambda srv, text=None, root=None: True)
    page.remote.show_message("")
    page._server_changed()
    assert page.remote.current() == mp and page.disconnect_btn.isEnabled()
    assert any("NAS" in page.remote.places.itemText(i) for i in range(page.remote.places.count()))
    page.remote.go(os.path.dirname(mp))                                  # a szerver gyökerénél feljebb nem
    assert page.remote.current() == mp
    page.hide()


def test_szerver_parbeszed(app):
    from kapocs.ftp_oldal import ServerDialog
    d = ServerDialog(None)
    d.host.setText("sftp://nas.local/")
    d.user.setText("pezo")
    d.remember.setChecked(False)
    d._ok()
    assert d.result_server["host"] == "nas.local" and d.result_server["name"] == "nas.local"
    assert d.result_server["port"] == 22 and d.result_server["secret"] == ""
    d2 = ServerDialog(None)
    d2.proto.setCurrentIndex(d2.proto.findData("ftp"))
    assert d2.port.value() == 21                                         # a port követi a protokollt
    d2._ok()
    assert d2.result_server is None and not d2.err.isHidden()            # cím nélkül nem jó


def test_ftp_a_bal_savban(shared_ctrl, app):
    w = shared_ctrl.window
    assert w.stack.widget(w.ftp_index) is w.ftp_page
    w.select(w.ftp_index)
    app.processEvents()
    assert w.stack.currentIndex() == w.ftp_index


def test_smb_a_router_usb_meghajtojahoz(app, monkeypatch):
    from kapocs.ftp import rclone_env, remote_name, mount_args, error_text, FTP_PORTS
    s = _srv(proto="smb", user="", path="")
    assert s["port"] == 445 == FTP_PORTS["smb"]
    pre = "RCLONE_CONFIG_" + remote_name(s).upper() + "_"
    env = rclone_env(s)
    assert env[pre + "TYPE"] == "smb" and env[pre + "USER"] == "guest"      # vendég megosztás
    u = _srv(proto="smb", user="pezo")
    assert rclone_env(u)["RCLONE_CONFIG_" + remote_name(u).upper() + "_USER"] == "pezo"
    assert "--no-modtime" not in mount_args(s, "/x")
    assert "jelszó" in error_text("smb2: STATUS_LOGON_FAILURE")
    assert "megosztás" in error_text("response error: STATUS_BAD_NETWORK_NAME")
    assert "SMB1" in error_text("smb2: negotiate failed")
    from kapocs import router
    from kapocs.ftp_oldal import ServerDialog
    monkeypatch.setattr(router, "default_gateway", lambda *a: "192.168.1.1")
    d = ServerDialog(None)
    d._fill_router()
    assert d.host.text() == "192.168.1.1" and d.proto.currentData() == "smb" and d.port.value() == 445
    assert d.name.text() == "Router USB"


def test_gyorsgombok_f3_f10(app, tmp, monkeypatch):
    """Total Commander-szerű F-gombok: az aktív panelre vonatkoznak, a cél a másik panel."""
    from kapocs import ftp_oldal, fajlkezelo
    from PyQt6.QtTest import QTest
    from PyQt6.QtCore import Qt
    left, right = os.path.join(tmp, "bal"), os.path.join(tmp, "jobb")
    os.makedirs(left)
    os.makedirs(right)
    for n in ("a.txt", "b.txt"):
        with open(os.path.join(left, n), "w") as f:
            f.write(n)

    class Win:
        home_index = 7
        picked = []

        def select(self, i):
            self.picked.append(i)

    class Ctrl:
        window = Win()
    page = ftp_oldal.FtpPage(Ctrl(), servers_file=os.path.join(tmp, "s.json"), mount_root=os.path.join(tmp, "m"))
    page.resize(1100, 700)
    page.show()
    page.local.open_place(left)
    page.remote.open_place(right)
    app.processEvents()
    assert [page.fkeys[k].text() for k in ("F3", "F5", "F10")] == ["F3 Nézet", "F5 Másolás", "F10 Főoldal"]
    monkeypatch.setattr(ftp_oldal, "confirm", lambda *a, **k: True)
    monkeypatch.setattr(ftp_oldal, "ask_transfer", lambda *a, **k: (True, ""))
    monkeypatch.setattr(fajlkezelo, "confirm", lambda *a: True)
    opened = []
    monkeypatch.setattr(ftp_oldal, "open_file", lambda p: opened.append(p) or True)

    def select(panel, name):
        panel.tree.selectionModel().clear()
        idx = panel.model.index(os.path.join(panel.current(), name))
        panel.tree.selectionModel().select(idx, panel.tree.selectionModel().SelectionFlag.Select
                                           | panel.tree.selectionModel().SelectionFlag.Rows)
    assert _wait(app, lambda: page.local.model.index(os.path.join(left, "a.txt")).isValid()
                 and page.local.model.rowCount(page.local.tree.rootIndex()) == 2)
    page.set_active(page.local)
    select(page.local, "a.txt")
    page.local.tree.setFocus()
    QTest.keyClick(page.local.tree, Qt.Key.Key_F3)                 # F3: nézet
    assert opened == [os.path.join(left, "a.txt")]
    QTest.keyClick(page.local.tree, Qt.Key.Key_F5)                 # F5: másolás a másik oldalra
    assert _wait(app, lambda: os.path.exists(os.path.join(right, "a.txt")))
    assert os.path.exists(os.path.join(left, "a.txt"))
    select(page.local, "b.txt")
    page.transfer(True)                                             # F6: áthelyezés
    assert _wait(app, lambda: os.path.exists(os.path.join(right, "b.txt")) and not os.path.exists(os.path.join(left, "b.txt")))
    monkeypatch.setattr(ftp_oldal, "ask_name", lambda *a, **k: ("Új könyvtár", True))
    page.make_dir()                                                 # F7
    assert os.path.isdir(os.path.join(left, "Új könyvtár"))
    page.set_active(page.remote)                                    # a jobb oldal lesz az aktív
    assert page.other() is page.local
    assert _wait(app, lambda: page.remote.model.rowCount(page.remote.tree.rootIndex()) == 2)
    select(page.remote, "b.txt")
    page.delete_selected()                                          # F8
    assert not os.path.exists(os.path.join(right, "b.txt"))
    started = []
    monkeypatch.setattr(ftp_oldal.QProcess, "startDetached", staticmethod(lambda *a: started.append(a) or True))
    monkeypatch.setattr(ftp_oldal.shutil, "which", lambda n: "/usr/bin/konsole" if n == "konsole" else None)
    page.open_terminal()                                            # F9: terminál a jobb oldal mappájában
    assert started and started[0][0] == "konsole" and right in started[0][1]
    page.go_home()                                                  # F10
    assert Win.picked == [7]
    log = "\n".join(page.log.item(i).text() for i in range(page.log.count()))
    assert "Másolás" in log and "Áthelyezés" in log and "Új könyvtár" in log and "Törölve" in log
    assert os.path.join(left, "Új könyvtár") in log
    # Tab: a másik panelre ugrik
    page.set_active(page.local)
    page.local.tree.setFocus()
    QTest.keyClick(page.local.tree, Qt.Key.Key_Tab)
    assert page.active is page.remote
    QTest.keyClick(page.remote.tree, Qt.Key.Key_Tab)
    assert page.active is page.local
    page.hide()


def test_leszakadt_csatolas_es_bontas(tmp, monkeypatch):
    """Leszakadt FUSE („Transport endpoint is not connected”): nem csatoltnak számít, és csatoláskor
    előbb lusta leválasztással eltakarítja; bontás után az üres csatolási mappa sem marad."""
    import errno
    from kapocs import ftp
    s = _srv()
    mp = ftp.mount_point(s, tmp)
    os.makedirs(mp)
    text = f"kapocsx: {mp} fuse.rclone rw 0 0\n"
    real_stat = os.stat
    dead = {"on": True}

    def fake_stat(p, *a, **k):
        if p == mp and dead["on"]:
            raise OSError(errno.ENOTCONN, "Transport endpoint is not connected")
        return real_stat(p, *a, **k)
    monkeypatch.setattr(ftp.os, "stat", fake_stat)
    assert not ftp.is_mounted(s, text, tmp)
    runs = []
    monkeypatch.setattr(ftp, "fusermount_path", lambda: "/usr/bin/fusermount3")
    monkeypatch.setattr(ftp.subprocess, "run", lambda cmd, **k: runs.append(cmd) or
                        type("R", (), {"returncode": 0, "stderr": "", "stdout": ""})())
    ftp.cleanup_stale(mp)
    assert runs == [["/usr/bin/fusermount3", "-uz", mp]]
    dead["on"] = False
    monkeypatch.setattr(ftp, "is_mounted", lambda *a, **k: True)
    assert ftp.unmount(s, tmp) == "" and not os.path.exists(mp)     # az üres mappa is eltűnt
    assert runs[-1] == ["/usr/bin/fusermount3", "-u", mp]


def test_port_es_smb_idokorlat():
    from kapocs.ftp import check_args, FTP_PORTS
    assert _srv(port=True)["port"] == FTP_PORTS["sftp"]              # a True nem 1-es port
    assert _srv(port="2222")["port"] == 2222 and _srv(port=-5)["port"] == FTP_PORTS["sftp"]
    smb = _srv(proto="smb", path="/")
    assert check_args(smb)[check_args(smb).index("--contimeout") + 1] == "15s"
    assert check_args(_srv())[check_args(_srv()).index("--contimeout") + 1] == "10s"


def test_sftp_szerver_azonosito(tmp, monkeypatch):
    """Az első kapcsolódáskor megjegyzi a szervert, később más azonosítóval nem küld jelszót."""
    import base64
    from types import SimpleNamespace as N
    from kapocs import ftp
    monkeypatch.setattr(ftp, "KNOWN_HOSTS", os.path.join(tmp, "kulcsok"))
    one, two = (base64.b64encode(b).decode() for b in (b"elso kulcs", b"masik kulcs"))
    shown, ran = {"out": f"# banner\nnas ssh-ed25519 {one}\n"}, []

    def run(cmd, **kw):
        ran.append(cmd[0])
        return N(stdout=shown["out"] if cmd[0] == "ssh-keyscan" else "", stderr="i/o timeout", returncode=1)
    monkeypatch.setattr(ftp.subprocess, "run", run)
    s, other = _srv(host="nas", port=2222), _srv(host="nas", port=22)
    assert ftp.check_host(s) == "" and ftp.known_keys(s) == {("ssh-ed25519", one)}
    assert open(ftp.KNOWN_HOSTS).read() == f"[nas]:2222 ssh-ed25519 {one}\n"
    assert stat.S_IMODE(os.stat(ftp.KNOWN_HOSTS).st_mode) == 0o600 and not ftp.known_keys(other)
    shown["out"] += "nas ssh-rsa AAAA\n"                                   # új kulcsfajta mellett a régi is egyezik
    assert ftp.check_host(s) == ""
    shown["out"] = f"nas ssh-ed25519 {two}\n"
    assert ftp.check_host(s) == ftp.HOST_KEY_CHANGED
    monkeypatch.setattr(ftp, "ftp_available", lambda: True)
    ran.clear()
    assert ftp.mount(s, "titok", tmp) == ftp.HOST_KEY_CHANGED and ran == ["ssh-keyscan"]   # az rclone el sem indult
    ftp.remember_host(s, ())
    assert ftp.check_host(s) == "" and ftp.known_keys(s) == {("ssh-ed25519", two)}
    shown["out"] = ""
    assert "nem válaszol" in ftp.check_host(s) and ftp.check_host(_srv(proto="smb")) == ""
    assert ftp.error_text("ssh: handshake failed: knownhosts: key mismatch") == ftp.HOST_KEY_CHANGED
    env = ftp.rclone_env(s)
    assert env["RCLONE_CONFIG_" + ftp.remote_name(s).upper() + "_KNOWN_HOSTS_FILE"] == ftp.KNOWN_HOSTS
    assert ftp.scan_host_keys(_srv(host="-oProxyCommand=x")) == set()


def test_megvaltozott_szerverre_rakerdez(app, tmp, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox
    from kapocs import ftp, ftp_oldal
    monkeypatch.setattr(ftp, "KNOWN_HOSTS", os.path.join(tmp, "kulcsok"))
    s = _srv()
    ftp.remember_host(s, {("ssh-ed25519", "QUJD")})
    page = ftp_oldal.FtpPage.__new__(ftp_oldal.FtpPage)
    monkeypatch.setattr(ftp_oldal.FtpPage, "window", lambda self: None)
    shown = []

    def choose(text):
        def run(box):
            shown.append(box.informativeText())
            assert box.defaultButton().text() == "Mégse"
            monkeypatch.setattr(QMessageBox, "clickedButton",
                                lambda b: next(x for x in b.buttons() if x.text() == text))
        return run
    monkeypatch.setattr(QMessageBox, "exec", lambda box: choose("Mégse")(box))
    assert not page._accept_new_key(s) and ftp.known_keys(s) and "SHA256:" in shown[0]
    monkeypatch.setattr(QMessageBox, "exec", lambda box: choose("Új azonosító elfogadása")(box))
    assert page._accept_new_key(s) and not ftp.known_keys(s)
