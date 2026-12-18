"""Torrent: a segédfüggvények (libtorrent nélkül is), és ha van libtorrent, egy valódi letöltés a gépen
belül: egy saját munkamenet feltölt (seed), a Kapocs letöltéskezelője letölti."""
import os
import time

import pytest


def test_magnet_felismerese_es_adatai():
    from kapocs.torrent import is_magnet, magnet_name, magnet_hash
    m = "magnet:?xt=urn:btih:9F3C0E1D2A4B5C6D7E8F9A0B1C2D3E4F5A6B7C8D&dn=ubuntu-24.04+desktop%2Fiso&tr=udp://x"
    assert is_magnet(m) and is_magnet("  " + m.upper())
    assert not is_magnet("https://example.com/a.torrent") and not is_magnet("magnet:?dn=semmi")
    assert magnet_name(m) == "ubuntu-24.04 desktop_iso"
    assert magnet_hash(m) == "9f3c0e1d2a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d"


def test_feltoltes_szabalyai():
    from kapocs.torrent import seed_goal_reached, seed_left
    stop = dict(mode="stop", ratio=1.0, minutes=60)
    ratio = dict(mode="ratio", ratio=1.0, minutes=60)
    always = dict(mode="always", ratio=1.0, minutes=60)
    assert seed_goal_reached(stop, 0, 0)
    assert not seed_goal_reached(always, 50, 10 ** 6)
    assert not seed_goal_reached(ratio, 0.5, 600)
    assert seed_goal_reached(ratio, 1.0, 0) and seed_goal_reached(ratio, 0.2, 3600)
    assert seed_goal_reached(dict(ratio, minutes=0), 1.2, 0) and not seed_goal_reached(dict(ratio, minutes=0), 0.2, 10 ** 6)
    # 1 GB, fél arány, 1 MB/s: a hátralévő fél GB kb. 500 mp, az időkorlátból még 3000 mp van
    assert abs(seed_left(ratio, 0.5, 600, 10 ** 9, 10 ** 6) - 500) < 1
    assert seed_left(always, 0.5, 600, 10 ** 9, 10 ** 6) == -1


def test_beallitasok_ervenyes_tartomanyban(app):
    from kapocs.common import QSettings
    from kapocs.torrent import seed_settings, SEED_MODE_KEY, SEED_RATIO_KEY, SEED_MINUTES_KEY
    st = QSettings("kapocs-teszt-torrent", "x")
    st.clear()
    assert seed_settings(st) == dict(mode="ratio", ratio=1.0, minutes=60)
    st.setValue(SEED_MODE_KEY, "valami")
    st.setValue(SEED_RATIO_KEY, "99")
    st.setValue(SEED_MINUTES_KEY, "-5")
    assert seed_settings(st) == dict(mode="ratio", ratio=10.0, minutes=0)
    st.clear()


def test_parancssor_magnet_es_torrent_fajl(tmp):
    from kapocs.main import command_from_argv
    f = os.path.join(tmp, "a.torrent")
    open(f, "wb").close()
    m = "magnet:?xt=urn:btih:abcdef&dn=x"
    assert command_from_argv([m]) == ("torrent", [m])
    assert command_from_argv([f]) == ("torrent", [f])
    assert command_from_argv([]) == ("show", [])


# ---------------------------------------------------------------- valódi letöltés (ha van libtorrent)
def _make_torrent(lt, folder, name, files):
    root = os.path.join(folder, name)
    os.makedirs(root)
    for fn, data in files.items():
        with open(os.path.join(root, fn), "wb") as f:
            f.write(data)
    if hasattr(lt, "list_files"):                    # 2.1
        ct = lt.create_torrent(lt.list_files(root), 16 * 1024)
    else:                                            # 2.0
        fs = lt.file_storage()
        lt.add_files(fs, root)
        ct = lt.create_torrent(fs, 16 * 1024)
    lt.set_piece_hashes(ct, folder)
    path = os.path.join(folder, name + ".torrent")
    with open(path, "wb") as f:
        f.write(lt.bencode(ct.generate()))
    return path


def _seeder(lt, torrent_path, folder):
    ses = lt.session({"listen_interfaces": "127.0.0.1:0", "enable_dht": False, "enable_lsd": False,
                      "enable_upnp": False, "enable_natpmp": False})
    atp = lt.add_torrent_params()
    atp.ti = lt.torrent_info(torrent_path)
    atp.save_path = folder
    atp.flags |= lt.torrent_flags.seed_mode
    h = ses.add_torrent(atp)
    return ses, h


@pytest.fixture(autouse=True)
def _veletlen_port(app):
    """A próbák munkamenetei ne a 6881-es porton versengjenek (a gépen futó Kapocs is azt használja)."""
    from kapocs.common import QSettings, APP_ID
    from kapocs.torrent import PORT_KEY
    st = QSettings(APP_ID, APP_ID)
    st.setValue(PORT_KEY, 0)
    yield
    st.remove(PORT_KEY)


def _connect(app, item, ses):
    """A letöltő munkamenet előbb elindul, aztán megmondjuk neki, hol a feltöltő (internet nélkül)."""
    _wait(app, lambda: False, 0.5)
    item.handle.connect_peer(("127.0.0.1", ses.listen_port()))


def _wait(app, cond, secs=40):
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_valodi_torrent_letoltes_fajlvalasztassal(app, tmp):
    lt = pytest.importorskip("libtorrent")
    from kapocs.common import QSettings, APP_ID
    from kapocs.letoltes import DownloadManager
    from kapocs.torrent import SEED_MODE_KEY, PRIO_NORMAL, PRIO_SKIP
    st = QSettings(APP_ID, APP_ID)
    st.setValue(SEED_MODE_KEY, "stop")              # letöltés után ne töltsön fel (a próba ne várjon)
    src, dst = os.path.join(tmp, "forras"), os.path.join(tmp, "cel")
    os.makedirs(src)
    os.makedirs(dst)
    a, b = os.urandom(200 * 1024), os.urandom(90 * 1024)
    tpath = _make_torrent(lt, src, "Csomag", {"a.bin": a, "b.bin": b})
    ses, sh = _seeder(lt, tpath, src)

    m = DownloadManager(store=os.path.join(tmp, "dl.json"), autostart=False)
    done = []
    m.completed.connect(done.append)
    # két fájl közül csak az „a.bin” kell
    from kapocs.torrent import files_of, file_count, full_priorities
    ti = lt.torrent_info(tpath)
    files = files_of(ti)                              # a kitöltő (.pad) fájlok nélkül
    assert sorted(os.path.basename(p) for _i, p, _s in files) == ["a.bin", "b.bin"]
    prios = full_priorities(file_count(ti), {i: PRIO_NORMAL if p.endswith("a.bin") else PRIO_SKIP
                                             for i, p, _s in files})
    item = m.add_torrent(tpath, dst, prios)
    assert item.kind == "torrent" and item.name == "Csomag" and item.state == "running"
    assert m.items[0] is item and os.path.isfile(item.torrent_file)
    with pytest.raises(ValueError):                 # ugyanaz kétszer nem kerül a listára
        m.add_torrent(tpath, dst)
    _connect(app, item, ses)
    assert _wait(app, lambda: item.state == "done"), (item.state, item.phase, item.error, item.done)
    assert done == [item] and item.handle is None, list(os.walk(dst))
    with open(os.path.join(dst, "Csomag", "a.bin"), "rb") as f:
        assert f.read() == a
    assert item.total == len(a) and not os.path.exists(item.torrent_file)
    d = item.to_dict()
    assert d["kind"] == "torrent" and d["state"] == "done"
    m.remove(item)
    assert os.path.isfile(os.path.join(dst, "Csomag", "a.bin"))           # levétel: a fájl marad
    m.shutdown()
    st.remove(SEED_MODE_KEY)
    del ses


def test_torrent_szunet_mentes_es_folytatas_ujrainditas_utan(app, tmp):
    lt = pytest.importorskip("libtorrent")
    from kapocs.letoltes import DownloadManager
    src, dst = os.path.join(tmp, "forras"), os.path.join(tmp, "cel")
    os.makedirs(src)
    os.makedirs(dst)
    data = os.urandom(64 * 1024)
    tpath = _make_torrent(lt, src, "Egy", {"x.bin": data})
    store = os.path.join(tmp, "dl.json")
    m = DownloadManager(store=store, autostart=False)
    item = m.add_torrent(tpath, dst)
    assert item.files_chosen                         # egy fájlnál nem kérdez
    item.pause()
    assert item.state == "paused"
    m.shutdown()                                     # elmenti a helyzetet
    m.deleteLater()
    m2 = DownloadManager(store=store, autostart=False)
    again = next(i for i in m2.items if getattr(i, "kind", "") == "torrent")
    assert again.id == item.id and again.state == "paused" and again.handle is not None
    ses, _h = _seeder(lt, tpath, src)
    again.resume_()
    assert again.state == "running"
    _connect(app, again, ses)
    assert _wait(app, lambda: again.complete), (again.state, again.phase, again.error)
    with open(os.path.join(dst, "Egy", "x.bin"), "rb") as f:
        assert f.read() == data
    again.stop_seeding()
    assert again.state == "done"
    m2.shutdown()
    del ses


def test_magnet_fajllista_utan_kerdez(app, tmp):
    """Magnetnél a fájllista a hálózatról jön; ha több fájl van, a torrent megáll és szól a felületnek."""
    lt = pytest.importorskip("libtorrent")
    from kapocs.letoltes import DownloadManager
    from kapocs.torrent import PRIO_NORMAL, PRIO_SKIP
    src, dst = os.path.join(tmp, "forras"), os.path.join(tmp, "cel")
    os.makedirs(src)
    os.makedirs(dst)
    tpath = _make_torrent(lt, src, "Ketto", {"egy.bin": os.urandom(40 * 1024), "ketto.bin": b"k" * 30000})
    ses, sh = _seeder(lt, tpath, src)
    magnet = lt.make_magnet_uri(lt.torrent_info(tpath))
    m = DownloadManager(store=os.path.join(tmp, "dl.json"), autostart=False)
    asked = []
    m.torrent_files.connect(asked.append)
    item = m.add_torrent(magnet, dst)
    assert item.kind == "torrent" and not item.files_chosen
    _connect(app, item, ses)
    assert _wait(app, lambda: asked), (item.phase, item.error)
    assert asked == [item] and item.num_files == 2 and item.name == "Ketto"
    item.set_files({i: PRIO_SKIP if p.endswith("egy.bin") else PRIO_NORMAL for i, p, _s in item.files()})
    assert _wait(app, lambda: item.complete), (item.state, item.phase, item.error)
    assert os.path.getsize(os.path.join(dst, "Ketto", "ketto.bin")) == 30000
    m.remove(item)
    m.shutdown()
    del ses


def test_torrent_kartya_a_letoltesek_oldalon(app, tmp):
    lt = pytest.importorskip("libtorrent")
    from kapocs.letoltes import DownloadManager, DownloadsPage, TorrentCard
    src, dst = os.path.join(tmp, "forras"), os.path.join(tmp, "cel")
    os.makedirs(src)
    os.makedirs(dst)
    tpath = _make_torrent(lt, src, "Kartya", {"k.bin": os.urandom(30 * 1024)})
    m = DownloadManager(store=os.path.join(tmp, "dl.json"), autostart=False)
    page = DownloadsPage(None, m)
    item = m.add_torrent(tpath, dst)
    card = page.cards_by_id[item.id]
    assert isinstance(card, TorrentCard) and card.badge.text() == "Torrent"
    _wait(app, lambda: item.phase, 3)
    card.refresh()
    assert card.pause_btn.text() == "Szünet" and card.close_btn.text() == "Mégse"
    item.pause()
    card.refresh()
    assert card.pause_btn.text() == "Folytatás" and "Szüneteltetve" in card.detail.text()
    item.state = "seeding"
    card.refresh()
    assert card.badge.text() == "Torrent" and card.pause_btn.text() == "Leállítás" and "feltölt" in card.detail.text()
    assert card.close_btn.text() == "Törlés" and "arány" in card.detail.text()
    item.state = "paused"
    m.remove(item)
    assert item.id not in page.cards_by_id
    m.shutdown()


def test_korlatlan_feltoltesi_arany(app, shared_ctrl):
    from kapocs.beallitasok import SettingsDialog
    from kapocs.torrent import SEED_RATIO_KEY, seed_goal_reached, seed_left, seed_settings
    cfg = dict(mode="ratio", ratio=0.0, minutes=60)
    assert not seed_goal_reached(cfg, 50.0, 0) and seed_goal_reached(cfg, 0.0, 3600)   # csak az idő számít
    assert seed_left(cfg, 50.0, 600, 10 ** 9, 10 ** 6) == 3000
    assert not seed_goal_reached(dict(cfg, minutes=0), 50.0, 10 ** 7)                   # időkorlát sincs
    st = shared_ctrl.settings
    old = st.value(SEED_RATIO_KEY)
    try:
        st.setValue(SEED_RATIO_KEY, 0.0)
        assert seed_settings(st)["ratio"] == 0
        d = SettingsDialog(shared_ctrl)
        assert d.seed_ratio.text() == "korlátlan"
        d.seed_ratio.stepUp()
        assert round(d.seed_ratio.value(), 1) == 0.1
        d.reject()
        d.deleteLater()
    finally:
        st.remove(SEED_RATIO_KEY) if old is None else st.setValue(SEED_RATIO_KEY, old)


def test_port_es_dht_beallitas(app, shared_ctrl):
    from kapocs.beallitasok import SettingsDialog
    from kapocs.torrent import DHT_KEY, LISTEN_PORT, PORT_KEY, dht_setting, port_setting
    st = shared_ctrl.settings
    try:
        st.remove(PORT_KEY)
        assert port_setting(st) == LISTEN_PORT and dht_setting(st)
        st.setValue(PORT_KEY, 50123)
        st.setValue(DHT_KEY, "false")                            # a beállításfájlból szövegként jön vissza
        assert port_setting(st) == 50123 and not dht_setting(st)
        d = SettingsDialog(shared_ctrl)
        assert d.torrent_port.value() == 50123 and not d.torrent_dht.isChecked()
        d.reject()
        d.deleteLater()
    finally:
        st.remove(DHT_KEY)


def test_port_es_dht_menet_kozben(app, tmp):
    """Az új port azonnal él, és a tracker is az új számot kapja meg."""
    import http.server
    import socket
    import threading
    from urllib.parse import parse_qs, urlsplit
    lt = pytest.importorskip("libtorrent")
    from kapocs.common import QSettings, APP_ID
    from kapocs.letoltes import DownloadManager
    from kapocs.torrent import DHT_KEY, PORT_KEY
    ports = []

    class Tracker(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            ports.append(int(parse_qs(urlsplit(self.path).query, encoding="latin1")["port"][0]))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(lt.bencode({b"interval": 1800, b"peers": b""}))

        def log_message(self, *_a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Tracker)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        new_port = s.getsockname()[1]
    st = QSettings(APP_ID, APP_ID)
    m = DownloadManager(store=os.path.join(tmp, "dl.json"), autostart=False)
    try:
        m.add_torrent("magnet:?xt=urn:btih:" + "a" * 40 + f"&tr=http://127.0.0.1:{server.server_port}/announce", tmp)
        assert _wait(app, lambda: ports) and new_port not in ports
        assert m.torrents.ses.get_settings()["enable_dht"]
        st.setValue(PORT_KEY, new_port)
        st.setValue(DHT_KEY, False)
        m.torrents.apply_network(st)
        assert _wait(app, lambda: new_port in ports), ports
        assert m.torrents.ses.listen_port() == new_port
        assert not m.torrents.ses.get_settings()["enable_dht"]
    finally:
        m.shutdown()
        server.shutdown()
        st.remove(DHT_KEY)
