"""Tisztítás: méretek értelmezése, biztonságos parancs, és hogy a saját gyorsítótár megmarad."""
import os


def test_meret_ertelmezes():
    from kapocs.tisztitas import parse_size
    assert parse_size("1.5", "GiB") == int(1.5 * 1024 ** 3)
    assert parse_size("512", "KiB") == 512 * 1024
    assert parse_size("2,5", "M") == int(2.5 * 1024 ** 2)
    assert parse_size("x", "MiB") == 0


def test_rendszer_parancs_biztonsagos():
    from kapocs.tisztitas import system_script
    s = system_script({"pkgcache", "orphans", "journal"}, {"orphans": ["libfoo", "bar;rm -rf /"]})
    assert "paccache -rk1" in s and "journalctl --vacuum-time=" in s
    assert ";rm" not in s and " /" not in s.split("pacman -Rns --noconfirm", 1)[1].split(";")[0]
    assert system_script(set(), {}) == ""


def test_sajat_mappa_tisztitas(tmp, monkeypatch):
    from kapocs import tisztitas as t
    cache = os.path.join(tmp, "cache")
    data = os.path.join(tmp, "data")
    for d in ("valami", "kapocs-profil", "thumbnails/normal"):
        os.makedirs(os.path.join(cache, d))
    open(os.path.join(cache, "valami", "a.bin"), "wb").write(b"x" * 5000)
    open(os.path.join(cache, "kapocs-profil", "keep"), "wb").write(b"x")
    os.makedirs(os.path.join(data, "Trash", "files"))
    open(os.path.join(data, "Trash", "files", "regi.txt"), "w").write("x")
    monkeypatch.setenv("XDG_CACHE_HOME", cache)
    monkeypatch.setenv("XDG_DATA_HOME", data)
    assert t.dir_usage(os.path.join(cache, "valami")) > 0
    t.clean_home({"cache", "trash"}, {})
    assert not os.path.exists(os.path.join(cache, "valami"))
    assert os.path.exists(os.path.join(cache, "kapocs-profil", "keep"))      # a futó Kapocsé marad
    assert os.path.exists(os.path.join(cache, "thumbnails"))                 # külön tétel
    assert os.listdir(os.path.join(data, "Trash", "files")) == []


def test_rendszer_parancs_az_elso_hibanal_megall():
    from kapocs.tisztitas import system_script
    s = system_script({"pkgcache", "journal"}, {})
    assert s == "paccache -rk1 && paccache -ruk0 && journalctl --vacuum-time=" + s.rsplit("=", 1)[1]
    assert ";" not in s


def test_kuka_mappameret_gyorsitotar_is_torlodik(tmp, monkeypatch):
    from kapocs import tisztitas as t
    data = os.path.join(tmp, "data")
    trash = os.path.join(data, "Trash")
    os.makedirs(os.path.join(trash, "files"))
    open(os.path.join(trash, "directorysizes"), "w").write("123 456 regi%20mappa\n")
    monkeypatch.setenv("XDG_DATA_HOME", data)
    t.clean_home({"trash"}, {})
    assert not os.path.exists(os.path.join(trash, "directorysizes"))


def test_regi_letoltesek_merese_nem_koveti_a_linket(tmp, monkeypatch):
    """A Letöltésekben lévő link a nagy mappára: csak a link mérete számít (azt törli a tisztítás)."""
    from kapocs import tisztitas as t
    big = os.path.join(tmp, "nagy")
    os.makedirs(big)
    open(os.path.join(big, "f.bin"), "wb").write(b"x" * 500000)
    dl = os.path.join(tmp, "Letöltések")
    os.makedirs(dl)
    link = os.path.join(dl, "parancsikon")
    os.symlink(big, link)
    broken = os.path.join(dl, "torott")
    os.symlink(os.path.join(tmp, "nincs"), broken)
    monkeypatch.setattr(t, "old_downloads", lambda: [link, broken])
    item = [i for i in t.measure() if i["key"] == "downloads"][0]
    assert item["size"] < 1000                     # nem a 500 KB-os célmappa
    t.clean_home({"downloads"}, {"downloads": [link, broken]})
    assert not os.path.lexists(link) and not os.path.lexists(broken)
    assert os.path.exists(os.path.join(big, "f.bin"))     # a cél megmaradt


def test_tisztitas_gombok_meres_kozben(shared_ctrl, app):
    import time
    page = shared_ctrl.window.clean_page
    page.remeasure()
    assert not page.go_btn.isEnabled() and not page.again_btn.isEnabled()
    end = time.time() + 30
    while page.cleaner.busy and time.time() < end:
        app.processEvents()
        time.sleep(0.05)
    app.processEvents()
    assert page.go_btn.isEnabled() and page.again_btn.isEnabled() and page.checks


def test_meres_hiba_utan_ujraprobalhato(app, monkeypatch):
    from PyQt6.QtTest import QSignalSpy
    from kapocs import tisztitas as t

    def broken():
        raise OSError("próbahiba")

    cleaner = t.Cleaner()
    done = QSignalSpy(cleaner.measured)
    monkeypatch.setattr(t, "measure", broken)
    cleaner.measure()
    assert done.wait(3000) and not cleaner.busy and not cleaner.items
    monkeypatch.setattr(t, "measure", lambda: [{"key": "cache"}])
    cleaner.measure()
    assert done.wait(3000) and not cleaner.busy and cleaner.items == [{"key": "cache"}]
