"""A háttérszálak saját nyitott fájljai: egy megakadt hálózati fájlt a segédprogramok ne örököljenek meg."""
import os
import sys
import threading

import pytest

pytestmark = pytest.mark.skipif(sys.version_info < (3, 12), reason="az os.unshare a Python 3.12-ben jelent meg")


def _names() -> set:
    out = set()
    for number in os.listdir("/proc/self/fd"):
        try:
            out.add(os.readlink(f"/proc/self/fd/{number}"))
        except OSError:
            pass
    return out


def test_a_szal_fajljai_a_foszalbol_nem_latszanak(tmp):
    from kapocs.sajat_fajlok import separate_files
    assert separate_files() is False                       # a főszálon nem csinál semmit
    path, seen = os.path.join(tmp, "film.mkv"), {}
    open(path, "w").close()
    reader, writer = os.pipe()
    opened, done = threading.Event(), threading.Event()

    def work():
        seen["ok"] = separate_files()
        with open(path):
            opened.set()
            done.wait(10)
    thread = threading.Thread(target=work)
    thread.start()
    try:
        assert opened.wait(10) and seen["ok"]
        assert path not in _names()                        # a főszálból indított program sem örökli meg
        os.close(writer)                                   # a szál a főszál csővezetékét sem tartja nyitva
        assert os.read(reader, 1) == b""
    finally:
        done.set()
        thread.join(10)
        os.close(reader)


def test_masolas_kozben_a_forras_nem_oroklodik(app, tmp, monkeypatch):
    """A FileOps másolószála: a megnyitott forrás a főszálból nem látszik, a jelzések mégis megérkeznek."""
    import time
    from kapocs.fajlkezelo import FileOps
    source, dest = os.path.join(tmp, "film.mkv"), os.path.join(tmp, "cel")
    os.makedirs(dest)
    with open(source, "wb") as f:
        f.write(b"x" * 100_000)
    ops, reading, go, done = FileOps(), threading.Event(), threading.Event(), []
    monkeypatch.setattr(ops, "_wait_if_paused", lambda: (reading.set(), go.wait(10)))
    ops.sig_done.connect(done.append)
    ops.run([source], dest, False)
    assert reading.wait(10)
    assert source not in _names()
    go.set()
    end = time.monotonic() + 10
    while not done and time.monotonic() < end:
        app.processEvents()
        time.sleep(.01)
    assert done and done[0].startswith("✅") and os.path.getsize(os.path.join(dest, "film.mkv")) == 100_000


def test_elokep_szalai_is_sajat_fajlokkal_dolgoznak(app):
    from kapocs.elokep import ThumbLoader
    loader = ThumbLoader(workers=1)
    reader, writer = os.pipe()
    try:
        inherited = loader.pool.submit(lambda: os.path.exists(f"/proc/thread-self/fd/{writer}")).result(10)
        assert not inherited
    finally:
        os.close(reader)
        os.close(writer)
        loader.shutdown()


def test_feed_darabok_hiba_es_megszakitas(tmp):
    from io import BytesIO
    from kapocs.sajat_fajlok import Feed
    data = os.urandom(1_000_003)
    with Feed(lambda: BytesIO(data), 65536) as feed:
        assert b"".join(iter(feed.read, b"")) == data
    with Feed(lambda: open(os.path.join(tmp, "nincs"), "rb"), 10) as feed, pytest.raises(FileNotFoundError):
        feed.read()
    waiting = threading.Event()

    class Stuck(BytesIO):                                  # nem válaszoló szerver
        def read(self, *_size):
            waiting.wait(10)
            return b""
    with Feed(Stuck, 10) as feed:
        assert feed.read(lambda: True) == b""              # a Mégse nem vár a szerverre
    waiting.set()
