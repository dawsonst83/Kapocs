"""A másolás és az áthelyezés homokja az FTP / NAS oldalon is megy, mindhárom nézetben."""
import os
import shutil
import subprocess
import time

import pytest
from PyQt6.QtTest import QTest

from kapocs import porszallas
from kapocs.ftp_oldal import FtpPage


def _wait(app, ready, seconds=6.0):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        app.processEvents()
        if ready():
            return True
        time.sleep(.005)
    return bool(ready())


def _fill(folder, names, size=2000):
    os.makedirs(folder, exist_ok=True)
    for name in names:
        with open(os.path.join(folder, name), "wb") as f:
            f.write(b"x" * size)


@pytest.fixture
def nas(app, shared_ctrl, monkeypatch, tmp_path):
    """(oldal, a gép mappája, a szerver mappája): két panel, ahogy a felhasználó látja."""
    monkeypatch.setattr(porszallas, "play_sound", lambda *_: None)
    monkeypatch.setattr(porszallas.CsoKep, "__init__",
                        lambda self, _on: self.__dict__.update(on=False, engine=None, picture=None))
    for name, length in (("SEEN", .4), ("LONG", .7), ("SHORT", .6), ("BORN", .5)):
        monkeypatch.setattr(porszallas, name, length)
    here, there = str(tmp_path / "gep"), str(tmp_path / "nas")
    _fill(here, ["a.txt", "b.txt", "c.pdf"])
    _fill(there, ["k.txt", "z.txt"])
    page = FtpPage(shared_ctrl, servers_file=str(tmp_path / "s.json"), mount_root=str(tmp_path / "m"))
    page.resize(1300, 800)
    page.show()
    page.set_dual(True, save=False)
    yield page, here, there
    for run in list(page.dust.runs):
        run.stop()
    page.dust.finished()
    page.hide()
    page.deleteLater()


def _open(app, page, here, there, mode):
    page.local.go(here)
    page.remote.go(there)
    for panel in (page.local, page.remote):
        panel.set_view(mode)
    assert _wait(app, lambda: page.local.model.index(f"{here}/a.txt").isValid()
                 and page.local.model.rowCount(page.local.view().rootIndex()) == 3
                 and page.remote.model.rowCount(page.remote.view().rootIndex()) == 2)
    _wait(app, lambda: False, .15)


def _clean(page):
    return not page.dust.runs and page.dust.stream is None and all(
        not v.unborn and not v.growing and not v.leaving and getattr(v, "held", None) is None
        for panel in (page.local, page.remote) for v in (panel.tree, panel.grid))


def _photo(page, name):
    if os.environ.get("KAPOCS_KEPEK"):
        page.grab().save(os.path.join(os.environ["KAPOCS_KEPEK"], name + ".png"))


@pytest.mark.parametrize("mode", ["rows", "grid", "details"])
@pytest.mark.parametrize("move", [False, True], ids=["masolas", "athelyezes"])
def test_homok_a_nas_oldalon(app, nas, mode, move):
    page, here, there = nas
    _open(app, page, here, there, mode)
    page.ops.run([f"{here}/a.txt"], there, move)
    assert _wait(app, lambda: page.dust.runs)
    run, = page.dust.runs
    assert run.there.panel is page.remote and run.here.panel is page.local
    assert run.targets == [f"{there}/a.txt"] and f"{there}/a.txt" in page.remote.view().unborn
    assert _wait(app, lambda: run.layer.ready and run.items[0].u > .5)
    item, view = run.items[0], page.remote.view()
    box = view.visualRect(page.remote.model.index(f"{there}/a.txt")).translated(
        view.viewport().mapTo(view.window(), view.viewport().rect().topLeft()))
    assert item.land and box.intersects(item.dst)                                  # a saját sorában, helyén áll össze
    if mode == "rows":
        assert (item.dst.width(), item.dst.height()) == (48, 36)                   # akkora, mint a sor bélyegképe
    _photo(page, f"nas_{mode}_{'mozgat' if move else 'masol'}")
    assert _wait(app, lambda: _clean(page))
    assert os.path.exists(f"{there}/a.txt") and os.path.exists(f"{here}/a.txt") is not move


def test_hosszu_masolas_epiti_a_fajlt(app, nas):
    """Amíg tart a másolás, a homok a sorban építi az új fájlt; a végén és megszakításkor semmi nem marad ott."""
    page, here, there = nas
    _open(app, page, here, there, "rows")
    source, target = f"{here}/c.pdf", f"{there}/c.pdf"
    page.dust.launched([source], there, True)
    _fill(there, ["c.pdf"], 10)
    assert _wait(app, lambda: page.remote.model.index(target).isValid()
                 and not page.remote.view().visualRect(page.remote.model.index(target)).isEmpty())
    _wait(app, lambda: False, porszallas.WAIT + .1)
    stats = dict(item=target, item_start=0, item_total=1000, done=600, src=source, root_folder="", move=True)
    page.dust.progress(stats)
    stream = page.dust.stream
    assert _wait(app, lambda: stream.shown > .55 and stream.isVisible())
    assert target in page.remote.view().growing and source in page.local.view().leaving
    assert (stream.dst.width(), stream.dst.height()) == (48, 36) and stream.src is not None
    laid = stream.born.laid
    _photo(page, "nas_hosszu")
    _wait(app, lambda: False, .2)
    assert stream.born.laid >= laid > 0                                            # nem kezdi elölről minden képnél
    page.dust.finished()
    assert _clean(page)


def test_kikapcsolva_es_egy_panelnel(app, nas, shared_ctrl):
    page, here, there = nas
    _open(app, page, here, there, "rows")
    shared_ctrl.settings.setValue("opt/move_dust", False)
    try:
        page.ops.run([f"{here}/a.txt"], there, False)
        assert _wait(app, lambda: os.path.exists(f"{there}/a.txt") and not page.ops.busy)
        _wait(app, lambda: False, .1)
        assert not page.dust.runs and _clean(page)
    finally:
        shared_ctrl.settings.remove("opt/move_dust")
    page.set_dual(False, save=False)
    app.processEvents()
    assert len(page.panes()) == 1


@pytest.mark.skipif(not (shutil.which("rclone") and shutil.which("fusermount3")
                         and os.access("/dev/fuse", os.R_OK | os.W_OK)), reason="nincs rclone vagy fuse")
def test_valodi_rclone_csatolason(app, nas, tmp_path):
    """Valódi csatolt meghajtón (ahogy a NAS is csatolva van) is megjelenik, összeáll és eltakarodik."""
    page, here, _there = nas
    far, mount = str(tmp_path / "tavoli"), str(tmp_path / "csatolt")
    _fill(far, ["k.txt", "z.txt"])
    os.makedirs(mount)
    process = subprocess.Popen(["rclone", "mount", far, mount, "--config", "/dev/null", "--vfs-cache-mode", "writes",
                                "--cache-dir", str(tmp_path / "tar")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not _wait(app, lambda: os.path.ismount(mount), 10):
            pytest.skip("az rclone itt nem tud csatolni")
        _open(app, page, here, mount, "rows")
        page.ops.run([f"{here}/a.txt", f"{here}/b.txt"], mount, True)
        assert _wait(app, lambda: page.dust.runs)
        run, = page.dust.runs
        assert _wait(app, lambda: run.layer.ready and run.items[0].u > .4)
        assert all(item.land for item in run.items)
        _photo(page, "nas_rclone")
        assert _wait(app, lambda: _clean(page))
        assert sorted(os.listdir(mount)) == ["a.txt", "b.txt", "k.txt", "z.txt"] and os.listdir(here) == ["c.pdf"]
        page.local.go(str(tmp_path))
        page.remote.go(str(tmp_path / "gep"))
        QTest.qWait(50)
    finally:
        subprocess.run(["fusermount3", "-uz", mount], check=False, stderr=subprocess.DEVNULL)
        process.terminate()
        process.wait(10)


@pytest.mark.parametrize("style", ["whirl", "vortex", "bolt", "ember", "strands", "stream", "aurora", "mesh"])
def test_forgoszel_ket_panelen(app, nas, shared_ctrl, monkeypatch, style):
    from PyQt6.QtGui import QImage
    from kapocs import aurora, fenyaram, fenycsovek, hullamracs, orveny, parazs, sodras, villam
    from kapocs.forgoszel import Forgoszel

    class Kartya:                                                                   # a videokártya helyett
        def image(self, zone, _items):
            return QImage(zone.size(), QImage.Format.Format_ARGB32_Premultiplied)

        def close(self):
            pass
    for module, picture in ((orveny, orveny.OrvenyKep), (villam, villam.VillamKep), (parazs, parazs.ParazsKep), (fenycsovek, fenycsovek.CsovesKep)):
        monkeypatch.setattr(module, "_USABLE", [True])
        monkeypatch.setattr(picture, "__init__", lambda self, _on: self.__dict__.update(on=True, engine=None, picture=None))
        monkeypatch.setattr(picture, "make", lambda self, _dpr: Kartya())
    for module in (sodras, aurora, hullamracs):
        monkeypatch.setattr(module.FAJTA, "known", [True])
    monkeypatch.setattr(fenyaram.AramKep, "__init__", lambda self, fajta: self.__dict__.update(on=True, engine=None, picture=None, fajta=fajta))
    monkeypatch.setattr(fenyaram.AramKep, "make", lambda self, _dpr: Kartya())
    page, here, there = nas
    _open(app, page, here, there, "rows")
    source, target = f"{here}/c.pdf", f"{there}/c.pdf"
    settings = shared_ctrl.settings
    previous = settings.value(porszallas.STYLE_KEY)

    monkeypatch.setattr(porszallas, "WAIT", 0)
    try:
        settings.setValue(porszallas.STYLE_KEY, style)
        page.dust.launched([source], there, True)
        _fill(there, ["c.pdf"], 10)
        assert _wait(app, lambda: page.remote.model.index(target).isValid())
        page.dust.progress(dict(item=target, item_start=0, item_total=100, done=60, src=source, move=True))
        stream = page.dust.stream
        kinds = {"whirl": Forgoszel, "vortex": orveny.Orveny, "bolt": villam.Villam, "ember": parazs.Parazs, "strands": fenycsovek.Fenycsovek,
                 "stream": sodras.Sodras, "aurora": aurora.Aurora, "mesh": hullamracs.Racs}
        assert type(stream) is kinds[style]
        assert _wait(app, lambda: stream.isVisible() and stream.shown > .5)
        assert not stream.grab().isNull() and (style != "whirl" or stream.particles)
        stream.part = 1
        page.dust.finished()
        assert stream.ending and stream.highlight is page.remote.view()
        stream.ended = 10
        stream.t = 60
        stream.step()
        assert _clean(page) and stream._closed
    finally:
        if previous is None:
            settings.remove(porszallas.STYLE_KEY)
        else:
            settings.setValue(porszallas.STYLE_KEY, previous)
