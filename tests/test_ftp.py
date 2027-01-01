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
    monkeypatch.setattr(ftp_oldal, "is_mounted", lambda srv, text=None, root=None, **kw: True)
    page.remote.show_message("")
    page._server_changed()
    assert _wait(app, lambda: page.remote.current() == mp) and page.disconnect_btn.isEnabled()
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


def _two_servers(app, tmp, monkeypatch, bad=(), names=("NAS", "Router")):
    """Oldal több mentett szerverrel; a csatolás csak egy mappát hoz létre (hálózat és rclone nélkül)."""
    from kapocs import ftp_oldal
    from kapocs.ftp import save_servers, mount_point
    sf, root = os.path.join(tmp, "sz.json"), os.path.join(tmp, "ftp")
    servers = [_srv(id=f"sz{n}", name=name, host=f"10.0.0.{n + 1}", user="") for n, name in enumerate(names)]
    save_servers(servers, sf)
    online, warnings = set(), []

    def mount(s, password=None, root=None):
        if s["name"] in bad:
            return "A szerver nem válaszol"
        os.makedirs(mount_point(s, root), exist_ok=True)
        online.add(s["id"])
        return ""

    def unmount(s, root=None):
        online.discard(s["id"])
        os.rmdir(mount_point(s, root))
        return ""
    monkeypatch.setattr(ftp_oldal, "is_mounted", lambda s, text=None, root=None, **kw: s["id"] in online)
    monkeypatch.setattr(ftp_oldal, "mount", mount)
    monkeypatch.setattr(ftp_oldal, "unmount", unmount)
    monkeypatch.setattr(ftp_oldal, "ftp_available", lambda: True)
    monkeypatch.setattr(ftp_oldal, "learn_mac", lambda host: None)
    monkeypatch.setattr(ftp_oldal, "mac_for", lambda host: "")
    monkeypatch.setattr(ftp_oldal.QMessageBox, "warning", lambda *a, **k: warnings.append(a[-1]))
    page = ftp_oldal.FtpPage(None, servers_file=sf, mount_root=root)
    page.resize(1500, 800)
    page.show()
    app.processEvents()
    return page, [mount_point(s, root) for s in servers], warnings


def test_also_gombok_egyforma_szelesek(app, tmp, monkeypatch):
    page, _mounts, _warnings = _two_servers(app, tmp, monkeypatch)
    for width in (1500, 1190, 1100, 1000, 700, 1500):
        page.resize(width, 800)
        app.processEvents()
        app.processEvents()  # A lábléc új magasságát a szülő elrendezése is átveszi.
        keys = list(page.fkeys.values())
        assert [b.text() for b in keys] == [
            "F2 Átnevezés", "F3 Nézet", "F4 Szerkesztés", "F5 Másolás", "F6 Áthelyezés",
            "F7 Új mappa", "F8 Törlés", "F9 Terminál", "F10 Főoldal",
        ]
        assert {b.width() for b in keys} == {max(b.sizeHint().width() for b in keys)}, width
        for button in keys:
            assert button.width() >= button.fontMetrics().horizontalAdvance(button.text()) + 8, width
            assert page.rect().contains(button.mapTo(page, button.rect().bottomRight())), width
        if width == 700:
            assert keys[-1].y() > keys[0].y()
    page.hide()


def test_nas_es_router_egymas_mellett(app, tmp, monkeypatch):
    page, (nas, router), warnings = _two_servers(app, tmp, monkeypatch)
    page.set_dual(False)
    assert not page.beside_btn.isHidden()
    page.beside_btn.click()
    assert _wait(app, lambda: not page.busy and page.remote.showing() and page.remote.current() == router)
    assert page.dual and page.local.current() == nas and not warnings
    assert page.up_btn.isEnabled() and page.down_btn.isEnabled()
    # a gyors elérésben mindkettőnek saját sora és pontja van
    assert page.quick.buttons["nas"].text().strip() == "NAS"
    assert page.quick.buttons["srv:sz1"].text().strip() == "Router"
    assert not page.quick.dots["nas"].isHidden() and not page.quick.dots["srv:sz1"].isHidden()
    # közvetlenül egyikről a másikra
    with open(os.path.join(nas, "film.txt"), "w") as f:
        f.write("adat")
    page.upload([os.path.join(nas, "film.txt")])
    assert _wait(app, lambda: os.path.exists(os.path.join(router, "film.txt")))
    assert _wait(app, lambda: not page.ops.busy)
    # a bal oldali szerver bontása után a bal oldal a saját mappa, a jobb marad
    os.remove(os.path.join(nas, "film.txt"))
    page.combo.setCurrentIndex(page.combo.findData("sz0"))
    page.disconnect_server()
    assert _wait(app, lambda: not page.busy)
    assert page.local.showing() and page.local.current() == os.path.expanduser("~")
    assert page.remote.current() == router and page.quick.dots["nas"].isHidden()
    page.hide()


def test_nem_elerheto_nas_mellett_a_router_megnyilik(app, tmp, monkeypatch):
    page, (nas, router), warnings = _two_servers(app, tmp, monkeypatch, bad=("NAS",))
    page.show_beside()
    assert _wait(app, lambda: not page.busy and page.remote.showing() and page.remote.current() == router)
    assert len(warnings) == 1 and "NAS" in warnings[0]
    assert page.local.current() == os.path.expanduser("~")
    page.hide()


def test_nem_elerheto_router_nem_kettozi_a_nast(app, tmp, monkeypatch):
    page, (nas, router), warnings = _two_servers(app, tmp, monkeypatch, bad=("Router",))
    page.show_beside()
    assert _wait(app, lambda: bool(warnings) and not page.busy)
    assert page.local.current() == nas and not page.remote.showing()
    page.hide()


def test_szerver_a_panel_lenyilojabol(app, tmp, monkeypatch):
    page, (nas, router), _warnings = _two_servers(app, tmp, monkeypatch)
    labels = [page.local.places.itemText(i) for i in range(page.local.places.count())]
    row = next(i for i, text in enumerate(labels) if "Router" in text)
    assert labels[row].endswith("– csatlakozás…")
    page.local._place_chosen(row)                                        # a bal oldalon kérték, ott nyílik meg
    assert _wait(app, lambda: not page.busy and page.local.current() == router)
    assert not page.remote.showing()
    page.open_quick("nas")
    assert _wait(app, lambda: not page.busy and page.remote.showing() and page.remote.current() == nas)
    assert page.local.current() == router
    page.hide()


def test_harom_szervernel_kerdez_es_a_sorok_kovetik_a_listat(app, tmp, monkeypatch):
    from kapocs import ftp_oldal
    page, points, _warnings = _two_servers(app, tmp, monkeypatch, names=("NAS", "Router", "Pi & VPS"))
    shown = []

    def choose(menu, *_):
        shown.extend(a.text() for a in menu.actions())
        menu.actions()[2].trigger()
    monkeypatch.setattr(ftp_oldal.QMenu, "exec", choose)
    page.show_beside()
    assert shown == ["NAS  |  Router", "NAS  |  Pi && VPS", "Router  |  Pi && VPS"]
    assert _wait(app, lambda: not page.busy and page.remote.showing() and page.remote.current() == points[2])
    assert page.local.current() == points[1]
    assert page.quick.extra == ["srv:sz1", "srv:sz2"]
    del page.servers[1:]
    page._fill_combo()
    assert page.quick.extra == [] and "srv:sz1" not in page.quick.buttons and page.beside_btn.isHidden()
    page.apply_style()                                                   # a törölt sorokat már nem színezi
    page.hide()


def test_lassu_router(app, tmp, monkeypatch):
    import threading
    from PyQt6.QtCore import QTimer
    from kapocs import ftp_proba
    page, (_, router), _ = _two_servers(app, tmp, monkeypatch)
    panel = page.remote
    sub = os.path.join(router, "titkos-nev")
    os.makedirs(sub)
    log = os.path.join(tmp, "log")
    monkeypatch.setattr(ftp_proba, "LOG", log)
    monkeypatch.setattr(ftp_proba, "SLOW", 0.05)
    original = os.stat
    gate = threading.Event()
    entered = threading.Event()

    def delayed(path, *args, **kwargs):
        if path == sub:
            entered.set()
            gate.wait(2)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", delayed)
    for action in (lambda: panel.open_place(sub, router), page._server_changed):
        gate.clear()
        entered.clear()
        pulse = []
        QTimer.singleShot(100, lambda: pulse.append(True))
        start = time.monotonic()
        try:
            action()
            assert _wait(app, lambda: pulse and entered.is_set(), 1)
            assert time.monotonic() - start < 1.5
            if panel.current() == sub:
                panel.open_place(tmp)
        finally:
            gate.set()
        assert _wait(app, lambda: panel._pending is None)
        if action == page._server_changed:
            assert panel.current() == tmp
        else:
            assert panel.current() == sub
    assert _wait(app, lambda: os.path.exists(log) and open(log).read().count("– mappa") >= 2)
    with open(log) as f:
        text = f.read()
    assert "megnyitás" in text and "oldal frissítése" in text and "titkos-nev" not in text
    page.hide()


def test_halozati_naplo(app, tmp, monkeypatch):
    from pathlib import Path
    from kapocs import ftp_proba
    log = Path(tmp) / "hibanaplo.txt"
    monkeypatch.setattr(ftp_proba, "LOG", str(log))
    assert ftp_proba.probe(os.path.join(tmp, "titkos-nev"), "megnyitás", True) is None
    assert "errno=" in log.read_text() and "titkos-nev" not in log.read_text()
    watch = ftp_proba.TransferWatch("letöltés", delay=0.1)
    try:
        assert _wait(app, lambda: "nem érkezett" in log.read_text())
        watch.progress(1024)
        assert _wait(app, lambda: "újra halad, 1024 bájt" in log.read_text())
    finally:
        watch.finish(False)
    assert _wait(app, lambda: "megszakítva vagy hibás" in log.read_text())


def test_megszakadt_csatolas_kezi_helyreallitasa(app, tmp, monkeypatch):
    from kapocs import ftp_oldal
    page, mounts, warnings = _two_servers(app, tmp, monkeypatch)
    try:
        page.connect_server()
        assert _wait(app, lambda: not page.busy)
        original = ftp_oldal.is_mounted
        monkeypatch.setattr(ftp_oldal, "reachable", lambda *args: True)
        monkeypatch.setattr(ftp_oldal, "is_mounted", lambda s, **kw: not kw.get("check_stale", True))
        page._check_nas()
        assert _wait(app, lambda: not page._checking)
        assert page.connect_btn.isEnabled() and not page.disconnect_btn.isEnabled()
        monkeypatch.setattr(ftp_oldal, "is_mounted", original)
        page.connect_btn.click()
        assert _wait(app, lambda: not page.busy)
        assert page.disconnect_btn.isEnabled() and not warnings
    finally:
        page.close()


def test_beragadt_fuse_bontas(tmp, monkeypatch):
    from kapocs import ftp
    s = _srv()
    stuck = [True]
    monkeypatch.setattr(ftp, "is_mounted", lambda *a, **k: stuck[0] and not k.get("check_stale", True))
    monkeypatch.setattr(ftp, "is_stale", lambda mp: True)
    monkeypatch.setattr(ftp, "cleanup_stale", lambda mp: None)
    assert ftp.unmount(s, tmp)
    def detach(mp):
        stuck[0] = False
    monkeypatch.setattr(ftp, "cleanup_stale", detach)
    assert ftp.unmount(s, tmp) == ""
