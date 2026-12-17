"""A másolás üveglapjai: egy kocka 1%, a végén minden a helyén van, és a választott színek elmentődnek."""
import pytest

STATS = dict(verb="Másolás", move=False, n=1, count=1, dest="/b", src="/a/x.mkv", dst="/b/x.mkv",
             done=0, total=1000, speed=1, avg=1, eta=9)


@pytest.fixture
def pane(app):
    from kapocs.uveglap import Uvegatvitel
    w = Uvegatvitel()
    w.resize(680, w.height())
    w.show()
    app.processEvents()
    w._timer.stop()
    yield w
    w.close()
    w.deleteLater()


def _run(w, seconds):
    for _ in range(int(seconds / 0.02)):
        w.step(0.02)


@pytest.mark.parametrize("move", [True, False])
def test_egy_kocka_egy_szazalek(pane, move):
    pane.set_item("x.mkv", False, move)
    pane.set_percent(37.9)
    _run(pane, 4)
    assert len(pane.arrived()) == 37 and not pane.flying and not pane._timer.isActive()
    pane.grab()
    pane.set_percent(20)                                   # visszafelé soha nem megy
    assert pane.target == 37.9
    pane.set_percent(100)
    _run(pane, 4)
    assert sorted(pane.arrived()) == list(range(100)) and pane.shine == 1.0 and not pane._timer.isActive()
    pane.grab()
    pane.reset()
    assert not pane.arrived() and pane.shine is None


def test_rejtve_nem_dolgozik(pane):
    pane.hide()
    pane.set_percent(50)
    assert not pane._timer.isActive() and len(pane.arrived()) == 50


def test_alakzat_teruletei():
    import random
    from kapocs.uveglap import region
    from PyQt6.QtCore import QPointF
    for seed in range(20):
        cells = set(random.Random(seed).sample(range(100), 40))
        path, _edges = region(cells, 300, 130, 0)
        for i in range(100):
            assert path.contains(QPointF((i % 10 + 0.5) * 30, (i // 10 + 0.5) * 13)) == (i in cells)


def test_a_vege_es_a_hiba_latszik(app):
    from kapocs.atvitel import TransferPanel
    p = TransferPanel()
    p.update_stats(dict(STATS, done=500))
    p._open_now()
    assert p.glass.target == 50 and p.eta.isHidden() and p.left_note.text() == "van hátra"
    p._pause_clicked()
    assert p.left.text() == "Szünetel"
    p.finish("⚠ Másolás: 1 elem nem sikerült.")
    assert not p.eta.isHidden() and "nem sikerült" in p.eta.text() and p.glass.target == 50
    p.update_stats(dict(STATS, done=10))                    # a következő művelet tiszta lappal indul
    assert p.glass.target == 1 and p.eta.isHidden()
    p.finish("✅ Másolás kész (1 elem).")
    assert p.glass.target == 100 and p.percent.text() == "100%"
    p._hide_now()
    p.deleteLater()


def test_szinek_a_beallitasokban(shared_ctrl, app):
    from kapocs import uveglap
    st = shared_ctrl.settings
    shared_ctrl.show_settings("glass")
    form = shared_ctrl.window.settings_form
    app.processEvents()
    form._ink_pair(form.ink_pairs.findText("Arany"))
    assert uveglap.icon_ink() == "#ffffff"                  # a Mentésig csak a minta változik
    form.accept()
    panel = shared_ctrl.window.files_page.transfer
    assert (uveglap.text_ink(), uveglap.icon_ink()) == ("#fff3d6", "#ffcf70")
    assert (st.value(uveglap.TEXT_KEY), st.value(uveglap.ICON_KEY)) == ("#fff3d6", "#ffcf70")
    assert panel.graph.color.name() == "#ffcf70"
    st.setValue(uveglap.TEXT_KEY, "nem szín")                # hibás mentésből is fehér lesz
    st.remove(uveglap.ICON_KEY)
    uveglap.load_ink(st)
    assert uveglap.text_ink() == uveglap.icon_ink() == "#ffffff"
    st.remove(uveglap.TEXT_KEY)


def test_uveg_szine(shared_ctrl, app):
    from PyQt6.QtGui import QColor
    from kapocs import uveglap
    smoky = QColor(157, 173, 181, 150)
    try:
        for name in uveglap.TINTS:
            uveglap.set_tint(name, 0)
            assert uveglap.tinted(smoky) == smoky                      # a csúszka bal szélén minden szín füstös
            uveglap.set_tint(name, 50)
            c = uveglap.tinted(smoky)
            assert c.alpha() == 150 and (c == smoky) == (name == "Füstös")
            assert uveglap.tinted(QColor(245, 252, 255)) == QColor(245, 252, 255)
        uveglap.set_tint("Zöld", 50)
        pale = uveglap.tinted(smoky).hslSaturation()
        uveglap.set_tint("Zöld", 100)
        assert uveglap.tinted(smoky).hslSaturation() > 2 * pale
        uveglap.set_tint("nincs ilyen", "x")
        assert uveglap.tint() == ("Fekete", 50)
        shared_ctrl.show_settings("glass")
        form = shared_ctrl.window.settings_form
        app.processEvents()
        form._pick_tint(form.tint_combo.findData("Menta"))
        form.tint_strength.setValue(70)
        assert uveglap.tint() == ("Fekete", 50)                        # a Mentésig csak a minta változik
        form.accept()
        assert uveglap.tint() == ("Menta", 70)
        uveglap.set_tint("Lila")
        uveglap.load_ink(shared_ctrl.settings)
        assert uveglap.tint() == ("Menta", 70)
        uveglap.set_tint("#3366CC")
        shared_ctrl.show_settings("glass")
        app.processEvents()
        form = shared_ctrl.window.settings_form
        assert form.tint_combo.currentIndex() == form.tint_combo.count() - 1 and form.own_tint == "#3366cc"
        form._reset_ink()
        form.accept()
        assert uveglap.tint() == ("Fekete", 50)
    finally:
        for key in (uveglap.TINT_KEY, uveglap.STRENGTH_KEY, uveglap.TEXT_KEY, uveglap.ICON_KEY):
            shared_ctrl.settings.remove(key)
        uveglap.load_ink(shared_ctrl.settings)


def test_oldalak_mintaja(shared_ctrl, app, tmp, monkeypatch):
    import time
    from PyQt6.QtGui import QColor, QPixmap
    from kapocs import ablak
    from kapocs.uvegminta import PageSample
    shared_ctrl.show_settings("glass")
    form = shared_ctrl.window.settings_form
    app.processEvents()
    sample = form.page_sample
    sample.resize(480, 150)
    first = sample.grab().toImage()
    form.own_tint = "Sárga"
    form.tint_strength.setValue(100)
    form.page_pane.setChecked(True)
    form._preview_glass(50, 0)                                  # ezt az időzítő hívja
    yellow = sample.grab().toImage()
    body = yellow.pixelColor(150, 120)                          # a bal kártya üvege
    assert yellow != first and body.red() > body.blue() + 20
    form.glass.setChecked(False)                                # üveg nélkül sima kártya
    assert sample.grab().toImage() != yellow
    form.reject()

    # szabad asztali módban az asztal háttérképe van mögötte; a lekérdezés nem akasztja meg az ablakot
    path = str(tmp) + "/hatter.png"
    pm = QPixmap(300, 200)
    pm.fill(QColor("#ff0000"))
    pm.save(path)
    monkeypatch.setattr(ablak, "kde_wallpaper", lambda: (time.sleep(0.1), path)[1])
    s = PageSample(desktop=True)
    s.resize(480, 150)
    s.set_background("theme", "Naplemente", "")
    end = time.monotonic() + 5
    while s.picture is None and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    assert s.grab().toImage().pixelColor(240, 6).name() == "#ff0000"
    s.set_background("theme", "Naplemente", "")
    assert s.picture is not None                                # a téma választása itt nem cseréli le
    s.deleteLater()
