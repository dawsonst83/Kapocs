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
    assert "sudo mount /mnt/nas" in H.reconnect("/mnt/nas", False)


def test_mounted_drives_nem_kerdezi_a_halott_nast(app, monkeypatch):
    """Ha a NAS nem elérhető, a mounted_drives nem nyúl hozzá (különben elakadhatna)."""
    from kapocs import meghajtok as M
    monkeypatch.setattr(M, "network_mounts", lambda: [dict(dev="//192.168.50.8/video", path="/mnt/nas",
                                                           fs="cifs", host="192.168.50.8", port=445,
                                                           mounted=False, online=False)])
    ds = {d.key: d for d in M.mounted_drives()}
    assert "/mnt/nas" in ds and not ds["/mnt/nas"].usable and not ds["/mnt/nas"].mounted
    assert "/mnt/nas" not in {d.key for d in M.usable_drives()}
