"""Gyorsabb indulás: az első megnyitáskor elkészülő oldalak, az előre indított lekérdezések és a gyorsítótárak."""
import os
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGES = ("phone_page", "programs_page", "clean_page", "ftp_page")


def test_oldal_az_elso_megnyitaskor_keszul(app):
    from PyQt6.QtWidgets import QLabel
    from kapocs.ablak import PageStack
    stack, made, changes = PageStack(), [], []
    first = stack.addWidget(QLabel("első"))
    later = stack.add_later(lambda: made.append(1) or QLabel("később"))
    last = stack.addWidget(QLabel("utolsó"))
    stack.setCurrentIndex(last)
    stack.currentChanged.connect(changes.append)
    assert not made
    assert stack.widget(later).text() == "később" and stack.count() == 3
    assert stack.currentIndex() == last and stack.currentWidget().text() == "utolsó" and not changes
    stack.setCurrentIndex(later)
    assert made == [1] and changes == [later] and stack.currentWidget().text() == "később"
    assert stack.widget(first).text() == "első" and stack.widget(last).text() == "utolsó"


def test_hibas_oldal_ujra_megprobalhato(app):
    from PyQt6.QtWidgets import QLabel
    from kapocs.ablak import PageStack
    stack, tries = PageStack(), []

    def make():
        tries.append(1)
        if len(tries) == 1:
            raise OSError("most nem megy")
        return QLabel("kész")
    index = stack.add_later(make)
    with pytest.raises(OSError):
        stack.setCurrentIndex(index)
    stack.setCurrentIndex(index)
    assert stack.currentWidget().text() == "kész" and stack.count() == 1


def test_indulaskor_nem_keszulnek_el_a_ritkan_hasznalt_oldalak(tmp_path):
    """Külön folyamatban, mert a közös ablakban más próbák már megnyithatták őket."""
    code = f"""
import sys
sys.path.insert(0, {str(ROOT / 'tests')!r})
import conftest
from PyQt6.QtWidgets import QApplication
app = QApplication(sys.argv)
from kapocs.common import QSettings, APP_ID
QSettings(APP_ID, APP_ID).setValue("opt/show_nearby", False)
from kapocs.main import Controller
Controller._notify = lambda *a, **k: None
from kapocs import kezdolap
kezdolap.peripheral_batteries = lambda: []                                  # a valódi egeret ne kérdezze
c = Controller(app)
w = c.window
w.show()
app.processEvents()
pages = {PAGES!r}
assert not [p for p in pages if w.built(p)], "induláskor elkészült"
w.apply_glass(); w.update_sidebar(); w._volume_completed("/dev/nincs", "unmount", "")
assert not c._file_ops_busy()
w.home_page._clean_measured([dict(key="x", name="X", default=True, size=5, group="home")])
assert not [p for p in pages if w.built(p)], "egy háttérművelet elkészítette"
numbers = [w.phone_index, w.programs_index, w.clean_index, w.ftp_index, w.home_index, w.router_index, w.settings_index]
for name, index in zip(pages, numbers):
    w.select(index)
    app.processEvents()
    assert w.stack.currentWidget() is w.built(name) and w.stack.currentIndex() == index, name
    assert w.group.checkedId() == index, name
w.select(w.vacuum_index)
assert w.stack.currentWidget() is w.phone_page and w.phone_page.isAncestorOf(w.vacuum_page)
head = w.home_page.header_layout
assert head.indexOf(w.ftp_transfer_tab) == head.indexOf(w.transfer_tab) + 1
assert numbers == [w.phone_index, w.programs_index, w.clean_index, w.ftp_index, w.stack.indexOf(w.home_page),
                   w.stack.indexOf(w.router_page), w.stack.indexOf(w.settings_page)]
app.processEvents()                       # a görgetés időzítője még a meglévő oldalt találja
w.hide()
c.shutdown()
print("RENDBEN", flush=True)
import os
os._exit(0)
"""
    env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_") and k != "KAPOCS_RESZ"}
    env.update(TMPDIR=str(tmp_path), QT_QPA_PLATFORM="offscreen")
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert "RENDBEN" in done.stdout, done.stdout + done.stderr


def test_elore_inditott_lekerdezes():
    from kapocs import elokeszites
    main, seen = threading.get_ident(), []
    elokeszites.start("proba", lambda: seen.append(threading.get_ident()) or "előre")
    assert elokeszites.take("proba", lambda: "most") == "előre" and seen[0] != main
    assert elokeszites.take("proba", lambda: "most") == "most"                  # csak egyszer: utána friss adat kell
    elokeszites.start("proba", lambda: 1 / 0)
    assert elokeszites.take("proba", lambda: "most") == "most"


def test_hatterkep_szinei_megmaradnak(app, tmp_path, monkeypatch):
    from PyQt6.QtGui import QColor, QImage
    from kapocs import csillogas
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    path = tmp_path / "hatter.png"

    def picture(color):
        image = QImage(64, 36, QImage.Format.Format_RGB32)
        image.fill(QColor(color))
        image.save(str(path))
        return csillogas.samples_of(image)
    samples = picture("#204060")
    assert csillogas.load_samples() == []
    csillogas.save_samples(str(path), samples)
    assert csillogas.load_samples() == samples
    backdrop = csillogas.Backdrop(lambda: str(path))
    monkeypatch.setattr(backdrop, "look_up", lambda: None)
    assert backdrop.get() == samples                                            # rögtön, a Plasma válasza nélkül
    changes = []
    backdrop.changed.connect(lambda: changes.append(1))
    backdrop._set(str(path), samples)
    assert not changes                                                          # ugyanaz a kép: nincs újrastílusozás
    picture("#f0e0d0")
    os.utime(path, (1, 1))
    assert csillogas.load_samples() == []                                       # a lecserélt kép színei nem érvényesek
    Path(csillogas._samples_file()).write_text("{hibás", encoding="utf-8")
    assert csillogas.load_samples() == []


def test_asztali_reteg_csak_egyszer_fordul(tmp_path, monkeypatch):
    from kapocs import desktop
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    built = []

    def compile_(args, check):
        built.append(args)
        Path(args[-1]).write_bytes(b"")
    monkeypatch.setattr(desktop, "subprocess", SimpleNamespace(run=compile_, check_output=lambda *a, **k: ""))
    monkeypatch.setattr(desktop.ctypes, "CDLL", lambda path: path)
    first = desktop._layer_library(tmp_path / "elso-inditas")
    assert desktop._layer_library(tmp_path / "gepujrainditas-utan") == first and len(built) == 1
    monkeypatch.setattr(desktop, "_layer_key", lambda source: "frissult-a-qt")
    other = desktop._layer_library(tmp_path / "elso-inditas")
    assert len(built) == 2 and os.path.exists(other) and not os.path.exists(first)


def test_felho_lekerdezese_elore_indul(monkeypatch):
    from kapocs import meghajtok
    monkeypatch.setattr(meghajtok, "_FUSE", {"drives": [], "busy": False, "at": 0.0, "scan": None, "begun": 0.0})
    monkeypatch.setattr(meghajtok, "gdrive_enabled", lambda: True)
    go, scans = threading.Event(), []
    monkeypatch.setattr(meghajtok, "fuse_cloud_drives", lambda: scans.append(1) or go.wait(5) and ["drive"])
    meghajtok.look_up_clouds()                                                  # nem vár
    go.set()
    assert meghajtok._fuse_latest() == ["drive"] and scans == [1]


def test_kde_hatterkovetes(app, tmp_path, monkeypatch):
    import time
    from PyQt6.QtGui import QColor, QImage
    from kapocs import csillogas
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    config = tmp_path / "plasma"
    monkeypatch.setattr(csillogas, "plasma_config", lambda: str(config))
    monkeypatch.setattr(csillogas, "load_samples", lambda: [])
    backdrop = csillogas.Backdrop(config.read_text)
    backdrop.require_path = True
    backdrop.settle.setInterval(50)
    events = []
    backdrop.changed.connect(lambda: events.append(backdrop.path))
    for i in range(3):
        path = str(tmp_path / f"{i}.png")
        image = QImage(64, 36, QImage.Format.Format_RGB32)
        image.fill(QColor("blue"))
        assert image.save(path)
        new = tmp_path / "new"
        new.write_text(path)
        new.replace(config)
        backdrop.get()
        end = time.monotonic() + 3
        while time.monotonic() < end and path not in events:
            app.processEvents()
            time.sleep(0.01)
        assert path in events
