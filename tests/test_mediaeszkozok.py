"""A médiaeszköztár menüje és ablaka: mit kínál fel, futás, háttér, megszakítás, sorrend, zárolás."""
import os
import subprocess
import time

import pytest
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QMenu

from kapocs import mediaeszkozok as me
from kapocs import mediamuvelet as mm

need = pytest.mark.skipif(not mm.has_ffmpeg(), reason="nincs ffmpeg")


def wait(app, ready, seconds=20):
    end = time.monotonic() + seconds
    while not ready() and time.monotonic() < end:
        app.processEvents()
        time.sleep(.01)
    assert ready()


def picture(path, color="red", w=400, h=300):
    image = QImage(w, h, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    image.save(path)
    return path


def video(path, seconds=2, size="640x480", crf=8):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={size}:d={seconds}", "-f", "lavfi",
                    "-i", f"sine=440:d={seconds}", "-c:v", "libx264", "-preset", "ultrafast", "-crf", str(crf), "-c:a",
                    "aac", path], check=True)
    return path


@pytest.fixture
def media(shared_ctrl, app):
    tools, notices = shared_ctrl.media, []
    old = shared_ctrl.notify
    shared_ctrl.notify = lambda *args: notices.append(args)
    tools.notices = notices
    yield tools
    for window in list(tools.windows):
        window.stop_all()
        wait(app, lambda w=window: w.job is None)
        if window in tools.windows:
            window.reject()
    shared_ctrl.notify = old
    for key in shared_ctrl.settings.allKeys():
        if key.startswith("media/"):
            shared_ctrl.settings.remove(key)


def test_mit_kinal_fel(tmp, monkeypatch):
    names = ["a.jpg", "b.png", "a.mp4", "b.mkv", "a.mp3", "a.txt"]
    for n in names:
        open(os.path.join(tmp, n), "w").close()
    p = {n: os.path.join(tmp, n) for n in names}
    monkeypatch.setattr(mm, "has_ffmpeg", lambda: True)
    assert me.tools_for([p["a.jpg"], p["b.png"]]) == ["resize", "convert", "pdf", "strip"]
    assert me.tools_for([p["a.mp4"]]) == ["compress", "audio", "gif", "strip"]
    assert me.tools_for([p["a.mp4"], p["b.mkv"]]) == ["compress", "audio", "join", "strip"]
    assert me.tools_for([p["a.mp3"]]) == ["strip"] and me.tools_for([p["a.mp4"], p["a.jpg"]]) == ["strip"]
    assert me.tools_for([p["a.txt"], p["a.jpg"]]) == [] and me.tools_for([]) == [] and me.tools_for([tmp]) == []
    monkeypatch.setattr(mm, "has_ffmpeg", lambda: False)
    assert me.tools_for([p["a.mp4"]]) == ["ffmpeg"] and "pdf" in me.tools_for([p["a.jpg"]])


def test_idotartam():
    assert me.time_text(.2) == "1 mp" and me.time_text(130) == "2 perc" and me.time_text(3700) == "1 óra 1 perc"


def test_minden_ablak_megnyilik_es_becsul(media, app, tmp):
    pictures = [picture(os.path.join(tmp, "a.png")), picture(os.path.join(tmp, "b.png"), "blue")]
    for key in ("resize", "convert", "pdf", "strip"):
        window = media.open(key, pictures)
        wait(app, lambda: "számolás" not in window.guess.text())
        assert "Várható méret" in window.guess.text(), (key, window.guess.text())
        assert not window.grab().toImage().isNull()
        window.reject()
    assert not media.windows


def test_kep_atmeretezese_az_ablakbol(media, app, tmp):
    src = picture(os.path.join(tmp, "a.png"), w=3000, h=1500)
    window = media.open("resize", [src])
    window.go.click()
    assert window.job is not None and media.busy and window.go.isHidden() and not window.stop_btn.isHidden()
    wait(app, lambda: window.job is None)
    assert window.results == [os.path.join(tmp, "a (1920 px).png")] and "Elkészült" in window.state.text()
    assert not window.show_btn.isHidden() and window.go.isHidden() and not media.busy
    shown = []
    media.ctrl.window.show_in_files, old = lambda p: shown.append(p) or True, media.ctrl.window.show_in_files
    try:
        window.show_btn.click()
    finally:
        media.ctrl.window.show_in_files = old
    assert shown == [os.path.join(tmp, "a (1920 px).png")] and not media.windows


def test_pdf_a_rendezett_sorrendben(media, app, tmp, monkeypatch):
    paths = [picture(os.path.join(tmp, n + ".png"), c) for n, c in (("a", "red"), ("b", "green"), ("c", "blue"))]
    window = media.open("pdf", paths)
    window.order.setCurrentRow(2)
    window._shift(-1)
    window._shift(-1)
    window._shift(-1)                                                 # a tetején megáll
    assert [os.path.basename(p) for p in window.ordered()] == ["c.png", "a.png", "b.png"]
    window.name.setText("../Al/bum")
    window.go.click()
    wait(app, lambda: window.job is None)
    assert [os.path.basename(p) for p in window.results] == ["-Al-bum.pdf"] and os.path.dirname(window.results[0]) == tmp


def test_a_valasztas_megmarad(media, app, tmp):
    src = picture(os.path.join(tmp, "a.png"))
    window = media.open("convert", [src])
    box = window.form.itemAt(0, window.form.ItemRole.FieldRole).widget()
    box.setCurrentIndex(1)
    window.reject()
    again = media.open("convert", [src])
    assert again.values()["fmt"] == box.itemData(1) == "png"


@need
def test_hatterben_folytatodik_es_szol(media, app, tmp):
    src = video(os.path.join(tmp, "film.mp4"), 6, "1280x720")
    window = media.open("compress", [src])
    window.go.click()
    window.close()                                                    # a bezáró gomb és az Esc is ide jut
    assert not window.isVisible() and media.busy
    menu = QMenu()
    media.fill(menu, [src])
    entry = menu.actions()[0].menu().actions()[-1]
    assert entry.text().startswith("Folyamatban: Videó tömörítése – ")
    entry.trigger()
    assert window.isVisible()
    window.close()
    wait(app, lambda: not media.windows)
    assert [t for t, _b in media.notices] == ["Videó tömörítése"] and "film (kisebb).mp4" in media.notices[0][1]
    assert sorted(os.listdir(tmp)) == ["film (kisebb).mp4", "film.mp4"]


@need
def test_megszakitas_az_ablakbol(media, app, tmp):
    src = video(os.path.join(tmp, "film.mp4"), 12, "1920x1080")
    window = media.open("compress", [src])
    window.go.click()
    wait(app, lambda: window.percent > 0 or window.job is None)
    window.stop_btn.click()
    wait(app, lambda: window.job is None)
    assert "Megszakítva" in window.state.text() and os.listdir(tmp) == ["film.mp4"]
    assert not window.go.isHidden() and window.go.isEnabled()         # más beállítással újraindítható


@need
def test_videos_ablakok(media, app, tmp):
    a, b = video(os.path.join(tmp, "a.mp4"), 2), video(os.path.join(tmp, "b.mp4"), 1)
    window = media.open("gif", [a])
    wait(app, lambda: "kb." in window.guess.text() and not window.picture.pixmap().isNull())
    window.reject()
    for key, paths in (("compress", [a, b]), ("audio", [a]), ("join", [a, b]), ("strip", [a])):
        window = media.open(key, paths)
        wait(app, lambda: "számolás" not in window.guess.text())
        assert "Várható méret" in window.guess.text(), (key, window.guess.text())
        window.go.click()
        wait(app, lambda: window.job is None)
        assert window.results and "Elkészült" in window.state.text()
        window.reject()
    assert not [n for n in os.listdir(tmp) if n.startswith(".")]


@need
def test_hibas_video_az_ablakban(media, app, tmp):
    bad = os.path.join(tmp, "rossz.mp4")
    open(bad, "wb").write(b"x" * 500)
    window = media.open("compress", [bad])
    wait(app, lambda: "⚠" in window.guess.text())
    window.go.click()
    wait(app, lambda: window.job is None)
    assert "Nem sikerült: nem olvasható: rossz.mp4" in window.state.text() and not window.go.isHidden()


def test_zarolaskor_es_kilepeskor(media, app, tmp, monkeypatch):
    src = picture(os.path.join(tmp, "a.png"))
    window = media.open("resize", [src])
    media.hide_all()
    assert not media.windows and not window.isVisible()
    stopped = []
    monkeypatch.setitem(me.TOOLS, "resize", (*me.TOOLS["resize"][:3], lambda job, *_: job.stopped.wait(10) and job.check() or stopped.append(1),
                                             me.TOOLS["resize"][4]))
    window = media.open("resize", [src])
    window.go.click()
    media.hide_all()
    assert media.busy and media.ctrl._file_ops_busy() and not window.isVisible()
    media.shutdown()                                                  # a kilépés megvárja a félkész fájl törlését
    assert window.job.stopped.is_set() and not window.worker.is_alive() and not stopped
    wait(app, lambda: not media.windows)


def test_a_fajlkezelo_menujeben(media, app, tmp, monkeypatch):
    menu = QMenu()
    src = picture(os.path.join(tmp, "a.png"))
    sub = media.fill(menu, [src])
    assert [a.text() for a in sub.actions()][:3] == ["Kép átméretezése…", "Képformátum váltása…", "PDF készítése a képekből…"]
    assert media.fill(QMenu(), [os.path.join(tmp, "nincs.png")]) is None
