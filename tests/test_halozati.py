"""Hálózati meghajtók (NAS): felismerés, elérhetőség, és hogy egy kikapcsolt NAS ne akassza meg."""
import socket
import threading


def test_mounts_ertelmezese():
    from kapocs.halozati import parse_mounts, server_of
    txt = ("//192.168.50.8/video /mnt/nas cifs rw,vers=3.0 0 0\n"
           "# megjegyzés\n"
           "nas.local:/export/Saját\\040fotók /mnt/fotok nfs4 rw 0 0\n"
           "/dev/nvme0n1p2 / btrfs rw 0 0\n")
    m = parse_mounts(txt)
    assert m[0] == ("//192.168.50.8/video", "/mnt/nas", "cifs", "rw,vers=3.0")
    assert m[1][1] == "/mnt/fotok" and m[1][0] == "nas.local:/export/Saját fotók"
    assert server_of("//192.168.50.8/video", "cifs") == "192.168.50.8"
    assert server_of("nas.local:/export", "nfs4") == "nas.local"
    assert server_of("pezo@szerver:/home", "fuse.sshfs") == "szerver"


def test_halozati_meghajtok_listaja(monkeypatch):
    from kapocs import halozati as H
    up = {"192.168.50.8": False, "10.0.0.5": True}
    monkeypatch.setattr(H.STATUS, "is_up", lambda host, port: up.get(host, False))
    mounts = "//192.168.50.8/video /mnt/nas cifs rw 0 0\n/dev/sda1 /mnt/x ext4 rw 0 0\n"
    fstab = ("UUID=abc / ext4 defaults 0 1\n"
             "//192.168.50.8/video /mnt/nas cifs credentials=/etc/x,_netdev,nofail 0 0\n"
             "//10.0.0.5/photo /mnt/nas-foto cifs credentials=/etc/x,noauto 0 0\n")
    got = {n["path"]: n for n in H.network_mounts(mounts, fstab)}
    assert set(got) == {"/mnt/nas", "/mnt/nas-foto"}
    assert got["/mnt/nas"]["mounted"] and not got["/mnt/nas"]["online"] and got["/mnt/nas"]["port"] == 445
    assert not got["/mnt/nas-foto"]["mounted"] and got["/mnt/nas-foto"]["online"]


def test_elerhetoseg_gyors():
    """Elérhető port: igen; nem létező: gyorsan (a megadott időn belül) nem."""
    import time
    from kapocs.halozati import reachable
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    threading.Thread(target=lambda: srv.accept(), daemon=True).start()
    assert reachable("127.0.0.1", port)
    srv.close()
    t = time.monotonic()
    assert not reachable("10.255.255.1", 445, timeout=0.5)
    assert time.monotonic() - t < 2


def test_meghajto_allapota():
    from kapocs.meghajtok import Drive
    d = Drive("/mnt/nas", "/mnt/nas", "nas", True, network="192.168.50.8", online=False)
    assert not d.usable and "nem elérhető" in d.describe() and "192.168.50.8" in d.describe()
    assert Drive("/mnt/x", "/mnt/x", "x").usable


def test_ujracsatolas_pkexec_nelkul(monkeypatch):
    from kapocs import halozati as H
    monkeypatch.setattr(H.shutil, "which", lambda n: None)
    fail = type("R", (), {"returncode": 32, "stderr": "mount: only root can do that", "stdout": ""})()
    monkeypatch.setattr(H.subprocess, "run", lambda *a, **k: fail)
    assert "sudo mount /mnt/nas" in H.reconnect("/mnt/nas", False)


def test_ujracsatolas_elobb_felhasznalokent(monkeypatch):
    """sshfs / user-opciós sor: a felhasználó nevében csatol (saját SSH-kulcs), jelszókérés nélkül."""
    from kapocs import halozati as H
    calls = []
    ok = type("R", (), {"returncode": 0, "stderr": "", "stdout": ""})()
    monkeypatch.setattr(H.subprocess, "run", lambda cmd, **k: calls.append(cmd) or ok)
    assert H.reconnect("/mnt/sshfs", True) == ""
    assert len(calls) == 1 and calls[0][0] == "sh"                    # nem pkexec


def test_port_ipv6_es_sshfs_elotag():
    from kapocs.halozati import server_of, port_of
    assert server_of("sshfs#pezo@nas:/home", "fuse.sshfs") == "nas"
    assert server_of("sshfs#nas:/home", "fuse.sshfs") == "nas"
    assert server_of("//[fd00::1]/share", "cifs") == "fd00::1"
    assert server_of("[fd00::2]:/export", "nfs4") == "fd00::2"
    assert port_of("fuse.sshfs", "rw,port=2222,_netdev") == 2222
    assert port_of("cifs", "port=4445") == 4445
    assert port_of("cifs", "rw") == 445 and port_of("cifs", "port=99999") == 445


def test_ismeretlen_szerver_nem_varakoztat(monkeypatch):
    """Egy még ismeretlen szervernél (lassú DNS, .local) a hívó nem vár: a háttérszál nézi meg."""
    import time
    from kapocs import halozati as H
    slow = threading.Event()

    def reach(host, port, timeout=0.8):
        slow.wait(3)
        return True
    monkeypatch.setattr(H, "reachable", reach)
    st = H.NetStatus()
    t = time.monotonic()
    assert st.is_up("nas.local", 445) is False
    assert time.monotonic() - t < 0.2
    slow.set()
    end = time.monotonic() + 3
    while not st.is_up("nas.local", 445) and time.monotonic() < end:
        time.sleep(0.02)
    assert st.is_up("nas.local", 445)


def test_leszakadt_sshfs_ujracsatolast_kinal(monkeypatch):
    import errno
    from kapocs import halozati as H
    monkeypatch.setattr(H.STATUS, "is_up", lambda host, port: True)
    real = H.os.stat

    def fake_stat(p, *a, **k):
        if p == "/mnt/ssh":
            raise OSError(errno.ENOTCONN, "Transport endpoint is not connected")
        return real(p, *a, **k)
    monkeypatch.setattr(H.os, "stat", fake_stat)
    got = {n["path"]: n for n in H.network_mounts("pezo@nas:/home /mnt/ssh fuse.sshfs rw 0 0\n", "")}
    assert got["/mnt/ssh"]["mounted"] is False and got["/mnt/ssh"]["port"] == 22


def test_mounted_drives_nem_kerdezi_a_halott_nast(app, monkeypatch):
    """Ha a NAS nem elérhető, a mounted_drives nem nyúl hozzá (különben elakadhatna)."""
    from kapocs import meghajtok as M
    monkeypatch.setattr(M, "network_mounts", lambda: [dict(dev="//192.168.50.8/video", path="/mnt/nas",
                                                           fs="cifs", host="192.168.50.8", port=445,
                                                           mounted=False, online=False)])
    ds = {d.key: d for d in M.mounted_drives()}
    assert "/mnt/nas" in ds and not ds["/mnt/nas"].usable and not ds["/mnt/nas"].mounted
    assert "/mnt/nas" not in {d.key for d in M.usable_drives()}
