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
