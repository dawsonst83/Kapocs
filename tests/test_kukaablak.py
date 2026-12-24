"""Visszaállítás és végleges törlés a Kuka ablakából (kuka.py, kukaablak.py)."""
import os
import shutil
import subprocess
import time
from urllib.parse import quote

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from kapocs import kuka, kukaablak
from test_fajlpanelek import folders, page, wait  # noqa: F401
from test_kuka import drives  # noqa: F401


def bin_file(trash, name, source, when="2026-12-20T10:05:00", text="adat", folder=False):
    """Egy kukába tett elem a leírójával; visszaadja az útját."""
    os.makedirs(os.path.join(trash, "files"), exist_ok=True)
    os.makedirs(os.path.join(trash, "info"), exist_ok=True)
    item = os.path.join(trash, "files", name)
    if folder:
        os.makedirs(os.path.join(item, "belső"))
        item_text = os.path.join(item, "belső", "a.txt")
    else:
        item_text = item
    with open(item_text, "w") as f:
        f.write(text)
    with open(os.path.join(trash, "info", name + ".trashinfo"), "w") as f:
        f.write(f"[Trash Info]\nPath={quote(source)}\nDeletionDate={when}\n")
    return item


@pytest.fixture
def bins(drives, tmp_path):  # noqa: F811
    """(saját kuka, Samsung kukája, Samsung gyökere, saját mappa); a régi mintaelemek nélkül."""
    home, samsung = (folder for _drive, folder in kuka.trashes())
    for folder in (home, samsung):
        for sub in ("files", "info"):
            for name in os.listdir(os.path.join(folder, sub)):
                os.remove(os.path.join(folder, sub, name))
    own = tmp_path / "otthon"
    own.mkdir()
    return home, samsung, str(drives / "Samsung"), str(own)


def read(path):
    with open(path) as f:
        return f.read()


def test_visszaallitas(bins):
    home, samsung, root, own = bins
    a = bin_file(home, "levél.2.txt", f"{own}/iratok/levél.txt")                # a mappája már nincs meg
    b = bin_file(samsung, "kép 1.jpg", "Képek/kép 1.jpg")                       # a meghajtón a gyökérhez képest
    c = bin_file(samsung, "album", "album", folder=True)
    assert kuka.origin(a) == (f"{own}/iratok/levél.txt", "2026-12-20T10:05:00")
    assert kuka.restore(a) == f"{own}/iratok/levél.txt" and read(f"{own}/iratok/levél.txt") == "adat"
    assert kuka.restore(b) == f"{root}/Képek/kép 1.jpg"
    assert kuka.restore(c) == f"{root}/album" and read(f"{root}/album/belső/a.txt") == "adat"
    for folder in (home, samsung):
        assert os.listdir(f"{folder}/files") == os.listdir(f"{folder}/info") == []


def test_meglevot_nem_ir_felul(bins):
    home, _samsung, _root, own = bins
    with open(f"{own}/lista.txt", "w") as f:
        f.write("új")
    os.mkdir(f"{own}/mappa.v1")
    assert kuka.restore(bin_file(home, "lista.txt", f"{own}/lista.txt", text="régi")) == f"{own}/lista (2).txt"
    assert kuka.restore(bin_file(home, "lista.txt", f"{own}/lista.txt", text="régebbi")) == f"{own}/lista (3).txt"
    assert (read(f"{own}/lista.txt"), read(f"{own}/lista (2).txt")) == ("új", "régi")
    assert kuka.restore(bin_file(home, "m", f"{own}/mappa.v1", folder=True)) == f"{own}/mappa.v1 (2)"
    assert os.listdir(f"{own}/mappa.v1") == []


def test_idegen_meghajto_nem_irhat_mashova(bins):
    """Egy kapott pendrive kukája nem csempészhet fájlt a saját mappába."""
    home, samsung, root, own = bins
    os.symlink(own, f"{root}/link")
    for source in (f"{own}/autostart.desktop", "../../otthon/x.txt", "link/x.txt"):
        item = bin_file(samsung, "x", source)
        assert kuka.origin(item)[0] == ""
        with pytest.raises(OSError):
            kuka.restore(item)
        assert os.path.exists(item)                                             # a kukában marad
    assert os.listdir(own) == []
    assert kuka.origin(bin_file(samsung, "y", f"{root}/jó.txt"))[0] == f"{root}/jó.txt"
    os.remove(f"{samsung}/info/y.trashinfo")
    with pytest.raises(OSError):
        kuka.restore(f"{samsung}/files/y")


def test_vegleges_torles_csak_a_kukabol(bins):
    home, samsung, root, own = bins
    keep = f"{own}/fontos.txt"
    with open(keep, "w") as f:
        f.write("marad")
    link = os.path.join(home, "files", "link")
    os.symlink(own, link)
    kuka.erase(link)
    kuka.erase(bin_file(samsung, "album", "album", folder=True))
    assert read(keep) == "marad" and os.listdir(f"{samsung}/files") == os.listdir(f"{samsung}/info") == []
    inner = bin_file(home, "mappa", f"{own}/mappa", folder=True)
    for bad in (keep, own, f"{inner}/belső/a.txt", f"{home}/files", f"{home}/files/..", f"{home}/files/nincs"):
        with pytest.raises(OSError):
            kuka.erase(bad)
    assert read(keep) == "marad" and os.path.exists(f"{inner}/belső/a.txt")


@pytest.fixture
def window(page, bins, monkeypatch):  # noqa: F811
    tools = page.tools
    recent, tools.recent = tools.recent, set()
    home, samsung, root, own = bins
    bin_file(home, "levél.txt", f"{own}/levél.txt", "2026-12-24T09:00:00")
    bin_file(samsung, "film.mkv", "Filmek/film.mkv", "2026-12-23T21:40:00")
    bin_file(samsung, "régi.zip", "régi.zip", "2026-11-02T08:00:00")
    tools.refresh_bin()
    assert wait(lambda: page.bin.count == 3)
    dialog = tools.bin_dialog(tools.contents())
    dialog.asked = []
    monkeypatch.setattr(kukaablak, "confirm", lambda _p, text, **_k: dialog.asked.append(text) or dialog.answer)
    dialog.answer = True
    dialog.show()
    QTest.qWait(60)
    yield dialog
    page.ctrl.settings.remove(kukaablak.SORT_KEY)
    dialog.close()
    dialog.deleteLater()
    tools.recent, tools.bins = recent, []


def save(dialog, name):
    if os.environ.get("KAPOCS_KEPEK"):
        QTest.qWait(60)
        dialog.grab().save(os.path.join(os.environ["KAPOCS_KEPEK"], name + ".png"))


def test_ablak_visszaallitas(window, page, bins):  # noqa: F811
    _home, _samsung, root, own = bins
    texts = [window.listing.item(n).text() for n in range(3)]
    assert [text.split("\n")[0] for text in texts] == ["levél.txt", "film.mkv", "régi.zip"]      # a legújabb elöl
    assert "Samsung" in texts[1] and f"{root}/Filmek" in texts[1] and "2026.12.23. 21:40" in texts[1]
    assert not window.back.isEnabled() and not window.gone.isEnabled() and window.clear.isEnabled()
    window.listing.item(1).setSelected(True)
    assert window.back.isEnabled() and window.gone.isEnabled()
    save(window, "93_kuka_muveletek")
    window.back.click()
    assert wait(lambda: not window.busy and window.listing.count() == 2)
    assert os.path.exists(f"{root}/Filmek/film.mkv") and window.state.text() == f"Visszaállítva ide: {root}/Filmek/film.mkv"
    assert not window.asked and wait(lambda: page.bin.count == 2)


def test_ablak_torles(window, page, bins):  # noqa: F811
    window.listing.item(0).setSelected(True)
    window.answer = False                                                       # a kérdésre nem: semmi sem történik
    window.gone.click()
    assert len(window.asked) == 1 and "levél.txt" in window.asked[0] and "NEM vonható vissza" in window.asked[0]
    assert window.listing.count() == 3 and not window.busy
    window.clear.click()
    assert "3 elem" in window.asked[1] and "Samsung: 2 elem" in window.asked[1] and "Saját mappa: 1 elem" in window.asked[1]
    assert window.listing.count() == 3
    window.answer = True
    QTest.keyClick(window.listing, Qt.Key.Key_Return)                           # az Enter nem törölhet
    assert len(window.asked) == 2 and window.listing.count() == 3
    if not window.isVisible():
        window.show()
    window.listing.clearSelection()
    window.listing.item(0).setSelected(True)
    window.gone.click()
    assert wait(lambda: not window.busy and window.listing.count() == 2)
    window.clear.click()
    assert wait(lambda: not window.busy and window.listing.count() == 0)
    assert window.empty and window.empty[1].isVisible() and not window.clear.isVisible() and not window.back.isVisible()
    save(window, "94_kuka_kiuritve")
    assert wait(lambda: page.bin.count == 0)


def test_visszavonas_nem_kinalja_a_mar_visszaallitottat(window, page, bins):  # noqa: F811
    from kapocs import fajleszkozok
    home, _samsung, _root, own = bins
    item, tools = f"{home}/files/levél.txt", page.tools
    tools.stack.clear()
    tools.remember([fajleszkozok.record("trash", f"{own}/levél.txt", item)])
    assert len(tools.stack) == 1
    window.listing.item(0).setSelected(True)
    window.back.click()
    assert wait(lambda: not window.busy and os.path.exists(f"{own}/levél.txt"))
    assert not tools.stack


def test_megnezes_a_kukabol(window, page, bins, monkeypatch):  # noqa: F811
    from kapocs import fajleszkozok
    seen = []
    monkeypatch.setattr(fajleszkozok, "quicklook", lambda parent, path, title: seen.append((parent, path, title)))
    assert not window.eye.isEnabled()
    window.listing.item(1).setSelected(True)
    window.eye.click()
    QTest.keyClick(window.listing, Qt.Key.Key_Space)
    window.listing.itemDoubleClicked.emit(window.listing.item(1))
    assert seen == [(page, f"{bins[1]}/files/film.mkv", "film.mkv")] * 3
    window.listing.item(0).setSelected(True)                                    # kettőt egyszerre nem lehet
    assert not window.eye.isEnabled() and window.back.isEnabled()
    assert window.listing.count() == 3 and os.path.exists(f"{bins[1]}/files/film.mkv")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="nincs ffmpeg")
def test_film_lejatszasa(page, tmp_path):  # noqa: F811
    pytest.importorskip("PyQt6.QtMultimedia", exc_type=ImportError)
    from kapocs.fajleszkozok import _clock, quicklook_dialog
    film = str(tmp_path / "film.2.mkv")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=10:duration=20",
                    "-c:v", "mpeg4", film], check=True, timeout=30)
    dialog = quicklook_dialog(page, film, "film.mkv")
    try:
        dialog.show()
        bar, player = dialog.bar, dialog.player
        assert dialog.windowTitle() == "film.mkv"
        assert wait(lambda: player.duration() > 19000 and player.position() > 200)      # tényleg halad
        assert bar.playing() and bar.button.text() == "Szünet" and bar.slider.maximum() == player.duration()
        frame = player.videoOutput().videoSink().videoFrame()
        assert frame.isValid() and (frame.width(), frame.height()) == (320, 180)       # képkocka is érkezik
        image = dialog.grab().toImage()
        for part in (bar.time, bar.button):                                     # a felirat olvasható a háttéren
            spot = part.mapTo(dialog, part.rect().topLeft())
            light = [image.pixelColor(spot.x() + x, spot.y() + y).lightness()
                     for x in range(8, part.width() - 8) for y in range(6, part.height() - 6)]
            assert min(light) < 70 and max(light) > 190
        save(dialog, "95_film")
        bar.button.click()
        assert wait(lambda: not bar.playing()) and bar.button.text() == "Lejátszás"
        bar.slider.setValue(12000)
        assert wait(lambda: abs(player.position() - 12000) < 1500) and bar.time.text().endswith("/ 0:20")
    finally:
        dialog.player.stop()
        dialog.close()
        dialog.deleteLater()
    assert (_clock(65000), _clock(3725000)) == ("1:05", "1:02:05")


def test_hibas_film_kiirja_az_okat(page, tmp_path):  # noqa: F811
    pytest.importorskip("PyQt6.QtMultimedia", exc_type=ImportError)             # a GitHub gépén nincs hangkönyvtár
    from kapocs.fajleszkozok import quicklook_dialog
    bad = tmp_path / "rossz.mp4"
    bad.write_bytes(b"ez nem film" * 50)
    dialog = quicklook_dialog(page, str(bad))
    try:
        dialog.show()
        assert wait(lambda: "Nem játszható le" in dialog.bar.time.text())
    finally:
        dialog.close()
        dialog.deleteLater()


def test_osszes_kijelolese(window):
    assert window.every.text() == "Összes kijelölése"
    window.every.click()
    assert len(window.listing.selectedItems()) == 3 and window.every.text() == "Kijelölés megszüntetése"
    assert window.back.isEnabled() and window.gone.isEnabled() and not window.eye.isEnabled()
    save(window, "96_kuka_osszes")
    window.every.click()
    assert not window.listing.selectedItems() and not window.gone.isEnabled()


def test_a_kerdes_uvegpanel_es_olvashato(window, page):  # noqa: F811
    """A Kuka ablakából nyílt kérdés fehér betűi a rendszer világos hátterére kerültek."""
    from kapocs.uvegkerdes import GlassConfirm
    main = page.ctrl.window
    long = "nagyon_hosszu_fajlnev_szokozok_nelkul_" * 6 + ".mkv"
    text = f"Kiüríted a Kukát? Mind a(z) 134 elem véglegesen törlődik:\n• Samsung: 134 elem\n• {long}\n\nEz NEM vonható vissza."
    try:
        main._sync_palette(True, "#ffffff")
        for parent in (window, page, None):
            box = GlassConfirm(parent, "Kapocs", text)
            box.show()
            QTest.qWait(80)
            assert box.no.isDefault() and not box.yes.isDefault() and box.width() < 620
            image = box.grab().toImage()
            spot = box.text.mapTo(box, box.text.rect().topLeft())
            tones = sorted(image.pixelColor(spot.x() + x, spot.y() + y).lightness()
                           for x in range(0, box.text.width(), 2) for y in range(0, box.text.height(), 2))
            assert tones[len(tones) // 2] < 120 and tones[-1] > 215             # sötét üveg, világos betű
            if parent is window:
                save(box, "97_kerdes")
            QTest.keyClick(box, Qt.Key.Key_Escape)
            assert not box.isVisible() and box.result() == 0
            box.deleteLater()
    finally:
        main._sync_palette(False, "")


def names(dialog):
    return [dialog.listing.item(n).text().split("\n")[0] for n in range(dialog.listing.count())]


def find(dialog, text):
    dialog.search.setText(text)
    dialog.show_rows()


def test_meret_es_rendezes(page, bins, monkeypatch):  # noqa: F811
    home, samsung, _root, own = bins
    tools = page.tools
    recent, tools.recent = tools.recent, set()
    bin_file(home, "kicsi.txt", f"{own}/kicsi.txt", "2026-12-24T09:00:00", text="x" * 100)
    bin_file(samsung, "album", "Képek/album", "2026-12-01T09:00:00", text="x" * 5000, folder=True)
    os.symlink("/usr", os.path.join(samsung, "files", "album", "link"))                 # a link célja nem számít bele
    bin_file(samsung, "Zene.mp3", "Zene.mp3", "2026-12-10T09:00:00", text="x" * 2048)
    tools.refresh_bin()
    assert wait(lambda: page.bin.count == 3)
    dialog = tools.bin_dialog(tools.contents())
    try:
        dialog.show()
        assert wait(lambda: len(dialog.sizes) == 3)
        assert names(dialog) == ["kicsi.txt", "Zene.mp3", "album"]
        texts = [dialog.listing.item(n).text() for n in range(3)]
        assert "100 B" in texts[0] and "2,0 KB" in texts[1] and "4,9 KB" in texts[2]
        assert dialog.total.text().startswith("3 elem  ·  7,0 KB")
        dialog.listing.item(0).setSelected(True)
        dialog.set_order("size")
        assert names(dialog) == ["album", "Zene.mp3", "kicsi.txt"] and dialog.sorter.text() == "Legnagyobb elöl"
        assert [os.path.basename(p) for p in dialog.files(True)] == ["kicsi.txt"]       # a kijelölés megmarad
        assert "kijelölve: 1  ·  100 B" in dialog.state.text()
        save(dialog, "93_kuka_meret")
        dialog.set_order("name")
        assert names(dialog) == ["album", "kicsi.txt", "Zene.mp3"]
        again = tools.bin_dialog(tools.contents())
        assert again.order == "name" and names(again) == names(dialog)                  # megjegyzi
        again.reject()
        again.deleteLater()
        page.ctrl.settings.setValue(kukaablak.SORT_KEY, "rossz")
        assert tools.bin_dialog([]).order == "date"
    finally:
        page.ctrl.settings.remove(kukaablak.SORT_KEY)
        dialog.close()
        dialog.deleteLater()
        tools.recent, tools.bins = recent, []


def test_kereses_csak_a_lathatot_erinti(window, bins):
    assert wait(lambda: len(window.sizes) == 3)
    window.select_every()
    find(window, "REGI")                                                        # ékezet és nagybetű nélkül is
    assert names(window) == ["régi.zip"] and [os.path.basename(p) for p in window.files(True)] == ["régi.zip"]
    find(window, "samsung filmek")                                              # a meghajtó és a mappa is számít
    assert names(window) == ["film.mkv"] and not window.files(True) and window.state.text() == "1 találat"
    window.every.click()
    assert window.every.text() == "Kijelölés megszüntetése"
    save(window, "93_kuka_kereses")
    window.gone.click()
    assert wait(lambda: not window.busy and len(window.rows) == 2)
    assert "film.mkv" in window.asked[-1] and window.state.text() == "Véglegesen törölve: 1 elem"
    assert os.path.exists(f"{bins[0]}/files/levél.txt") and os.path.exists(f"{bins[1]}/files/régi.zip")
    assert not names(window) and window.search.isVisible()                      # a szűrés marad, van hol törölni
    find(window, "nincsilyen")
    assert not window.every.isEnabled() and not window.gone.isEnabled()
    find(window, "régi")
    window.answer = False
    window.clear.click()                                                        # az ürítés mindet viszi: ezt meg is mondja
    assert "2 elem" in window.asked[-1] and "nem látszó 1 elem is törlődik" in window.asked[-1]
    assert len(window.rows) == 2


def test_billentyuk_a_keresoben(window):
    window.activateWindow()
    window.search.setFocus()
    assert wait(lambda: window.search.hasFocus())
    QTest.keyClicks(window.search, "film")
    QTest.keyClick(window.search, Qt.Key.Key_Return)
    assert window.isVisible() and names(window) == ["film.mkv"] and window.listing.hasFocus()  # nem zárja be
    window.every.click()
    window.search.setFocus()
    QTest.keyClick(window.search, Qt.Key.Key_Delete)
    assert not window.asked                                                     # a keresőben a Del nem fájlt töröl
    QTest.keyClick(window.search, Qt.Key.Key_Escape)
    window.show_rows()
    assert window.isVisible() and len(names(window)) == 3
    QTest.keyClick(window.search, Qt.Key.Key_Escape)
    assert not window.isVisible()


def test_bezaras_leallitja_a_merest(window, monkeypatch):
    stops = []

    def slow(_paths, stop=None, progress=None):
        end = time.time() + 5
        while not stop() and time.time() < end:
            time.sleep(.01)
        stops.append(stop())
        return 1, 0, 0
    assert wait(lambda: len(window.sizes) == 3)
    monkeypatch.setattr(kukaablak, "tree_size", slow)
    window.sizes.clear()
    window.fill(window.files())
    assert window.total.text().endswith("…") and "…" in window.listing.item(0).text()
    window.reject()
    assert wait(lambda: stops == [True]) and not window.sizes                   # félbehagyott méret nem kerül ki
