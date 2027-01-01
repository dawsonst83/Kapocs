"""Fájlkezelő: tömörítés, kibontás, veszélyes archívum, jelszavas és darabolt 7z."""
import os
import shutil
import subprocess
import zipfile

import pytest


def _src(tmp):
    os.makedirs(os.path.join(tmp, "src", "Projekt", "al"))
    open(os.path.join(tmp, "src", "Projekt", "a.txt"), "w").write("hello")
    open(os.path.join(tmp, "src", "Projekt", "al", "b.txt"), "w").write("world")
    return os.path.join(tmp, "src", "Projekt")


@pytest.mark.parametrize("fmt,ext", [("zip", ".zip"), ("tar.gz", ".tar.gz")])
def test_tomorites_es_kibontas(app, tmp, fmt, ext):
    from kapocs.fajlkezelo import make_archive, extract_archive
    src = _src(tmp)
    arc = os.path.join(tmp, "a" + ext)
    make_archive([src], arc, fmt)
    extract_archive(arc, os.path.join(tmp, "ki"))
    assert open(os.path.join(tmp, "ki", "Projekt", "al", "b.txt")).read() == "world"


def test_veszelyes_zip_elutasitva(app, tmp):
    from kapocs.fajlkezelo import extract_archive
    evil = os.path.join(tmp, "evil.zip")
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("../../kitores.txt", "x")
    with pytest.raises(ValueError):
        extract_archive(evil, os.path.join(tmp, "ki"))
    assert not os.path.exists(os.path.join(os.path.dirname(tmp), "kitores.txt"))


def test_darabolt_nevek(app, tmp):
    from kapocs.fajlkezelo import first_volume, archive_stem
    for n in ("film.part01.rar", "film.part02.rar", "doku.7z.001", "doku.7z.002"):
        open(os.path.join(tmp, n), "w").close()
    assert first_volume(os.path.join(tmp, "film.part02.rar")).endswith("film.part01.rar")
    assert first_volume(os.path.join(tmp, "doku.7z.002")).endswith("doku.7z.001")
    assert archive_stem("film.part02.rar") == "film" and archive_stem("x.tar.gz") == "x"


@pytest.mark.skipif(not shutil.which("7z"), reason="nincs 7z")
def test_jelszavas_7z(app, tmp):
    from kapocs.fajlkezelo import extract_archive, PasswordNeeded
    src = _src(tmp)
    arc = os.path.join(tmp, "v.7z")
    subprocess.run(["7z", "a", "-bd", "-ptitok", "-mhe=on", arc, src], check=True, capture_output=True)
    for pw in (None, "rossz"):
        with pytest.raises(PasswordNeeded):
            extract_archive(arc, os.path.join(tmp, "k1"), pw)
    extract_archive(arc, os.path.join(tmp, "k2"), "titok")
    assert os.path.isfile(os.path.join(tmp, "k2", "Projekt", "a.txt"))


def _ops_run(app, ops, paths, dest, move, cancel_at=None):
    import time as _t
    done, pcts, texts = [], [], []
    ops.sig_done.connect(done.append)
    ops.sig_percent.connect(pcts.append)
    ops.sig_progress.connect(texts.append)
    if cancel_at is not None:                      # a másolószálban, determinisztikusan „nyomja meg” a Mégsét
        orig = ops._tick

        def tick(verb, name):
            orig(verb, name)
            if ops._total and ops._done_b * 100 >= cancel_at * ops._total:
                ops.cancel()
        ops._tick = tick
    ops.run(paths, dest, move)
    end = _t.time() + 20
    while not done and _t.time() < end:
        app.processEvents()
        _t.sleep(0.01)
    return done, pcts, texts


def test_masolas_szazalekkal(app, tmp):
    from kapocs.fajlkezelo import FileOps
    src = os.path.join(tmp, "forras")
    os.makedirs(os.path.join(src, "al"))
    open(os.path.join(src, "nagy.bin"), "wb").write(os.urandom(9 * 1024 * 1024))
    open(os.path.join(src, "al", "kicsi.txt"), "w").write("szia")
    dest = os.path.join(tmp, "cel")
    os.makedirs(dest)
    ops = FileOps()
    ops.CHUNK = 1024 * 1024
    done, pcts, texts = _ops_run(app, ops, [src], dest, False)
    assert done and done[0].startswith("✅")
    assert pcts and pcts[-1] == 100 and 0 in pcts
    assert any("Másolás… " in t and "%" in t for t in texts)
    assert open(os.path.join(dest, "forras", "al", "kicsi.txt")).read() == "szia"
    assert os.path.getsize(os.path.join(dest, "forras", "nagy.bin")) == 9 * 1024 * 1024


def test_masolas_megszakitasa(app, tmp, monkeypatch):
    from kapocs.fajlkezelo import FileOps
    monkeypatch.setattr(FileOps, "_same_fs", staticmethod(lambda a, b: False))   # pl. a NAS-ra
    f = os.path.join(tmp, "film.mkv")
    open(f, "wb").write(os.urandom(12 * 1024 * 1024))
    dest = os.path.join(tmp, "cel")
    os.makedirs(dest)
    ops = FileOps()
    ops.CHUNK = 512 * 1024
    done, pcts, _ = _ops_run(app, ops, [f], dest, True, cancel_at=20)   # áthelyezés közben Mégse
    assert done and done[0].startswith("⛔")
    assert os.path.exists(f)                       # az eredeti megmaradt
    assert os.listdir(dest) == []                  # félkész fájl nem maradt


def test_athelyezes_masik_meghajtora(app, tmp, monkeypatch):
    from kapocs.fajlkezelo import FileOps
    monkeypatch.setattr(FileOps, "_same_fs", staticmethod(lambda a, b: False))   # mintha másik lemez lenne
    src = os.path.join(tmp, "mappa")
    os.makedirs(src)
    open(os.path.join(src, "a.txt"), "w").write("x" * 5000)
    dest = os.path.join(tmp, "cel")
    os.makedirs(dest)
    done, pcts, _ = _ops_run(app, FileOps(), [src], dest, True)
    assert done[0].startswith("✅") and pcts[-1] == 100
    assert not os.path.exists(src) and open(os.path.join(dest, "mappa", "a.txt")).read() == "x" * 5000


def test_athelyezes_ugyanazon_a_meghajton_azonnali(app, tmp):
    from kapocs.fajlkezelo import FileOps
    f = os.path.join(tmp, "a.txt")
    open(f, "w").write("x")
    dest = os.path.join(tmp, "cel")
    os.makedirs(dest)
    cancellable = []
    ops = FileOps()
    ops.sig_cancellable.connect(cancellable.append)
    done, pcts, _ = _ops_run(app, ops, [f], dest, True)
    assert done[0].startswith("✅") and os.path.exists(os.path.join(dest, "a.txt"))
    assert cancellable == [True, False] and pcts == []      # átnevezés előtt megszakítható, nincs csík


def test_masolas_szunet_es_adatok_a_panelnek(app, tmp, monkeypatch):
    """Szünet közben nem halad, utána befejezi; a panel adatokat kap (forrás, cél, sebesség, n/összes)."""
    import time as _t
    from kapocs.fajlkezelo import FileOps
    monkeypatch.setattr(FileOps, "_same_fs", staticmethod(lambda a, b: False))
    monkeypatch.setattr(FileOps, "CHUNK", 64 * 1024)
    src = os.path.join(tmp, "nagy.bin")
    with open(src, "wb") as f:
        f.write(os.urandom(8 * 1024 * 1024))
    dest = os.path.join(tmp, "cel")
    os.makedirs(dest)
    ops = FileOps()
    stats, done = [], []
    ops.sig_stats.connect(stats.append)
    ops.sig_done.connect(done.append)
    orig = ops._tick
    state = {"paused": False}

    def tick(verb, name):                    # félúton „megnyomja” a Szünetet (a másolószálban)
        orig(verb, name)
        if not state["paused"] and ops._done_b * 2 >= ops._total:
            state["paused"] = True
            ops.pause(True)
    ops._tick = tick
    ops.run([src], dest, True)
    end = _t.time() + 10
    while not ops.paused and _t.time() < end:
        app.processEvents()
        _t.sleep(0.01)
    assert ops.paused
    _t.sleep(0.3)
    at = ops._done_b
    _t.sleep(0.4)
    assert ops._done_b == at and not done            # áll
    ops.pause(False)
    end = _t.time() + 20
    while not done and _t.time() < end:
        app.processEvents()
        _t.sleep(0.01)
    assert done and done[0].startswith("✅")
    assert not os.path.exists(src) and os.path.getsize(os.path.join(dest, "nagy.bin")) == 8 * 1024 * 1024
    st = stats[-1]
    assert st["verb"] == "Áthelyezés" and st["move"] is True
    assert st["n"] == 1 and st["count"] == 1 and st["dest"] == dest
    assert st["src"] == src and st["dst"] == os.path.join(dest, "nagy.bin")
    assert st["done"] == st["total"] and st["avg"] > 0


def test_atvitel_panel(app, monkeypatch):
    from kapocs import atvitel
    from kapocs.atvitel import TransferPanel
    from kapocs.uveglap import icon_ink
    p = TransferPanel()
    seen = []
    p.pause_requested.connect(seen.append)
    st = dict(verb="Áthelyezés", move=True, n=2, count=4, dest="/mnt/samsung", src="/a/film.rar",
              dst="/mnt/samsung/film.rar", done=521 * 2 ** 20, total=2560 * 2 ** 20,
              speed=36.7 * 2 ** 20, avg=37.5 * 2 ** 20, eta=57, file_done=10, file_total=20)
    p.update_stats(st)
    assert p.active and p.isHidden()          # rövid műveletnél nem villan fel
    p._appear()
    assert p.isHidden()                       # magától nem nyílik meg
    p.to_front()
    assert not p.isHidden() and "Áthelyezés" in p.windowTitle()
    assert p.graph.color.name() == icon_ink() and p.item.text() == "film.rar"
    assert p.slider.value == pytest.approx(521 * 100 / 2560) and "MB/s" in p.speed.text()
    assert p.left.text() == "57 mp" and p.percent.text() == "20%"
    assert "2 / 4 fájl" in p.amount.text() and "/mnt/samsung" in p.sub.text()
    assert p.source.text() == "Honnan: /a"
    assert "van hátra" in p.eta.text() and "20%" in p.eta.text()
    for _ in range(600):                      # sok pont: összevonja, a teljes idő látszik
        p._sample()
    assert len(p.graph.values) <= atvitel.MAX_POINTS
    p.grab()                                  # kirajzolás hiba nélkül
    p._pause_clicked()
    assert seen == [True] and "Szüneteltetve" in p.eta.text()
    p._pause_clicked()
    assert seen == [True, False]
    p.update_stats(dict(st, move=False, verb="Másolás"))
    assert "Másolás" in p.windowTitle()
    p._hider.setInterval(10)
    p.finish("✅ Másolás kész (4 elem).")
    assert not p.active and p.pause_btn.isHidden() and p.cancel_btn.text() == "Bezárás"
    import time as _t
    end = _t.time() + 2
    while not p.isHidden() and _t.time() < end:
        app.processEvents()
        _t.sleep(0.01)
    assert p.isHidden()


@pytest.mark.skipif(not shutil.which("7z"), reason="7z nélkül kimarad")
@pytest.mark.parametrize("method", ["ZipCrypto", "AES256"])
def test_jelszavas_zip_kibontasa(tmp, method):
    """Jelszavas ZIP (a régi ZipCrypto és az AES is): jelszó nélkül jelszót kér, jelszóval kibontja,
    az ékezetes fájlnév épen marad."""
    import subprocess
    from kapocs.fajlkezelo import extract_archive, PasswordNeeded
    src = os.path.join(tmp, "src")
    os.makedirs(src)
    with open(os.path.join(src, "árvíztűrő tükörfúrógép.txt"), "w") as f:
        f.write("titkos")
    arc = os.path.join(tmp, "t.zip")
    subprocess.run(["7z", "a", "-tzip", f"-mem={method}", "-ptitok", arc, "."], cwd=src,
                   check=True, capture_output=True)
    with pytest.raises(PasswordNeeded):
        extract_archive(arc, os.path.join(tmp, "k1"))
    with pytest.raises(PasswordNeeded):
        extract_archive(arc, os.path.join(tmp, "k2"), "rossz")
    extract_archive(arc, os.path.join(tmp, "k3"), "titok")
    with open(os.path.join(tmp, "k3", "árvíztűrő tükörfúrógép.txt")) as f:
        assert f.read() == "titkos"


@pytest.mark.skipif(not (shutil.which("bsdtar") and shutil.which("zstd") and shutil.which("tar")),
                    reason="bsdtar / zstd nélkül kimarad")
def test_tar_zst_egy_lepesben(tmp):
    import subprocess
    from kapocs.fajlkezelo import extract_archive
    src = os.path.join(tmp, "csomag")
    os.makedirs(os.path.join(src, "al"))
    with open(os.path.join(src, "al", "a.txt"), "w") as f:
        f.write("x")
    arc = os.path.join(tmp, "csomag.tar.zst")
    subprocess.run(["tar", "--zstd", "-cf", arc, "csomag"], cwd=tmp, check=True)
    extract_archive(arc, os.path.join(tmp, "ki"))
    assert os.path.isfile(os.path.join(tmp, "ki", "csomag", "al", "a.txt"))
    assert not any(n.endswith(".tar") for n in os.listdir(os.path.join(tmp, "ki")))


def test_angol_uzenetek_de_utf8_fajlnevek():
    from kapocs.archivum import english_messages_env
    e = english_messages_env({"LC_ALL": "hu_HU.UTF-8", "LANGUAGE": "hu", "PATH": "/bin"})
    assert e["LC_MESSAGES"] == "C" and e["LC_CTYPE"] == "hu_HU.UTF-8"
    assert "LC_ALL" not in e and "LANGUAGE" not in e and e["PATH"] == "/bin"
    assert english_messages_env({"LANG": "C"})["LC_CTYPE"] == "C.UTF-8"     # ékezet miatt UTF-8


def test_fajlmuveletek_sorba_allnak(app, tmp):
    """Egyszerre egy művelet fut (közös számlálók); a többi sorban indul, a sor törölhető."""
    import threading
    import time as _t
    from kapocs.fajlkezelo import FileOps
    ops = FileOps()
    gate, ran, counts, together, most = threading.Event(), [], [], [0], [0]

    def work(paths, dest, move, policy=None):
        together[0] += 1
        most[0] = max(most[0], together[0])
        ran.append(dest)
        gate.wait(10)
        together[0] -= 1
    ops._work = work
    ops.sig_queue.connect(counts.append)

    def wait(done):
        end = _t.time() + 5
        while not done() and _t.time() < end:
            app.processEvents()
            _t.sleep(0.01)
        assert done()
    assert ops.run(["a"], "elso", False) and ops.run(["b"], "masodik", False) and ops.run(["c"], "harmadik", False)
    wait(lambda: ran == ["elso"])
    assert ops.busy and ops.queued == 2 and counts == [1, 2]
    gate.set()
    wait(lambda: not ops.busy and not ops.queued and len(ran) == 3)
    assert ran == ["elso", "masodik", "harmadik"] and most == [1]
    gate.clear()
    ops.run(["d"], "negyedik", False)
    ops.run(["e"], "otodik", False)
    ops.clear_queue()
    gate.set()
    wait(lambda: not ops.busy)
    app.processEvents()
    assert ran[-1] == "negyedik" and counts[-1] == 0


def test_sorban_allo_masolas_nem_ir_felul(app, tmp):
    """Két azonos nevű fájl egymás után ugyanoda, és két azonos nevű archívum: mindegyik megmarad."""
    import time as _t
    from kapocs.fajlkezelo import FileOps
    from kapocs.utkozes import transfer
    dest = os.path.join(tmp, "cel")
    os.makedirs(dest)
    paths = []
    for name in ("egy", "ketto"):
        os.makedirs(os.path.join(tmp, name))
        paths.append(os.path.join(tmp, name, "a.txt"))
        with open(paths[-1], "w") as f:
            f.write(name)
    ops = FileOps()
    for path in paths:
        # ha az első másolás már kész, a Kapocs kérdez: a teszt az átnevezést választja
        assert transfer(ops, None, [path], dest, False, asker=lambda *_: ("rename", False))
    target = os.path.join(tmp, "x.zip")
    assert ops.compress([paths[0]], target, "zip") and ops.compress([paths[1]], target, "zip")
    end = _t.time() + 10
    while (ops.busy or ops.queued) and _t.time() < end:
        app.processEvents()
        _t.sleep(0.01)
    found = sorted(open(os.path.join(dest, n)).read() for n in os.listdir(dest))
    assert found == ["egy", "ketto"]
    assert len([n for n in os.listdir(tmp) if n.endswith(".zip")]) == 2


def test_eger_vissza_gombja_feljebb_lep(shared_ctrl, app, tmp, monkeypatch):
    from types import SimpleNamespace as N
    from kapocs.common import Qt
    w, page = shared_ctrl.window, shared_ctrl.window.files_page
    root = os.path.join(tmp, "meghajto")
    deep = os.path.join(root, "projekt", "v3")
    other = os.path.join(root, "masik")
    os.makedirs(deep)
    os.makedirs(other)
    drive = N(key=root, label="Teszt", path=root, network="", usable=True, online=True)
    old_drive, old_index, left = page.drive, w.stack.currentIndex(), []
    monkeypatch.setattr(w, "_nav_back", lambda: left.append(1))
    press = lambda b: w._handle_mouse_nav(page, b)
    back, fwd = Qt.MouseButton.BackButton, Qt.MouseButton.ForwardButton
    try:
        page.open_drive(drive)
        w.stack.setCurrentWidget(page)
        page.go(other)
        page.go(deep)                                  # az előző mappa a „masik”, mégis a szülő jön
        assert press(back) and page.current() == os.path.join(root, "projekt")
        assert press(back) and page.current() == root and not left
        page.trail.clear()
        assert press(back) and page.current() == root and not left         # feljebb nem megy: a meghajtók listája
        assert page.drive_picker.isVisible()
        assert press(back) and left == [1] and not page.drive_picker.isVisible()       # onnan az előző oldal
        assert press(fwd) and page.current() == os.path.join(root, "projekt")
        assert press(fwd) and page.current() == deep

        panel = w.ftp_page.active                      # az FTP / NAS oldal panelje ugyanígy
        place = panel.root
        panel.set_root(root)
        panel.go(other)
        panel.go(deep)
        assert panel.mouse_back() and panel.current() == os.path.join(root, "projekt")
        assert panel.mouse_back() and not panel.mouse_back() and panel.current() == root
        assert panel.forward() and panel.current() == os.path.join(root, "projekt")
        panel.set_root(place)
    finally:
        page.drive = old_drive
        w.stack.setCurrentIndex(old_index)
