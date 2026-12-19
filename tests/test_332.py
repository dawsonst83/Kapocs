"""A 3.3.2 hibajavításainak próbái."""

import json


def test_serult_lista(app, tmp_path):
    from kapocs.letoltes import DownloadManager

    path = tmp_path / "lista.json"
    records = [
        {"kind": k, "state": "paused", "url": "https://example.org/a", "total": "?"} for k in ("video", "http")
    ]
    records.extend([None, {"url": "https://example.org/b", "state": "done", "total": 21}])
    original = json.dumps(records)
    path.write_text(original)
    mgr = DownloadManager(store=str(path), autostart=False)
    assert [i.total for i in mgr.items] == [0, 0, 21]
    mgr.save()
    mgr.shutdown()
    backups = list(tmp_path.glob("lista.json.serult-*"))
    assert len(backups) == 1 and backups[0].read_text() == original
    assert len(json.loads(path.read_text())) == 3


def test_serult_beallitasok(app, tmp_path):
    from kapocs.common import QSettings
    from kapocs.kezdolap_racs import load_layout
    from kapocs.naptar import local_reminders

    st = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    st.setValue("home/layout", '{"order":["a","a"],"height":{"a":"x"},"span":null}')
    layout = load_layout(st, {"a": 6})
    assert layout["order"] == ["a"] and layout["height"] == {} and layout["span"] == {"a": 6}
    st.setValue("cal/local", '[null, {"start":3}, {"start":"2026-01-01"}]')
    assert len(local_reminders(st)) == 1


def test_video_forrasok():
    from kapocs.video import is_video_url, ytdlp_args, ytdlp_error_text

    def template(url):
        args = ytdlp_args(url, "mp4", "/out", "/temp")
        return args[args.index("-o") + 1]

    a, b = "https://example.org/a/demo.mp4", "https://example.org/b/demo.mp4"
    assert template(a) == template(a) != template(b)
    assert not is_video_url("https://dai.ly/file.pdf")
    assert "404" in ytdlp_error_text("Unable to download webpage: HTTP Error 404")
    assert "formátum" in ytdlp_error_text("Requested format is not available")


def test_prizma(app, tmp_path):
    from kapocs.common import QSettings
    from kapocs.prizma import DURATION, EFFECTS, EffectPanel, options

    st = QSettings(str(tmp_path / "look.ini"), QSettings.Format.IniFormat)
    panel = EffectPanel(st)
    panel.resize(810, 470)
    panel.show()
    for dark in (True, False):
        panel.set_dark(dark)
        for i, effect in enumerate(EFFECTS):
            panel.effects.button(i).click()
            assert panel.timer.isActive() and panel.preview.effect == effect
            panel.pause.click()
            assert not panel.timer.isActive()
            panel.slider.setValue(DURATION * 3 // 4)
            assert not panel.preview.grab().isNull()
    panel.speeds.button(1).click()
    panel.reduced.setChecked(True)
    panel.save(st)
    assert options(st) == (EFFECTS[-1], 0.5, True)
    panel.close()


def test_prizma_inditas(shared_ctrl, app):
    from PyQt6 import sip
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kapocs.prizma import play_home

    win = shared_ctrl.window
    win.select(win.home_index)
    win.show()
    app.processEvents()
    layer = play_home(win, shared_ctrl.settings)
    # A GitHub gépén az első rajzolás hosszabb is lehet.
    for _ in range(250):
        if sip.isdeleted(layer) or layer.pix is not None:
            break
        QTest.qWait(20)
    assert not sip.isdeleted(layer)
    assert layer.pix is not None
    QTest.mouseClick(layer, Qt.MouseButton.LeftButton)
    assert sip.isdeleted(layer) or not layer.isVisible()


def test_oldalvaltas_es_gyors_kattintas(shared_ctrl, app):
    from PyQt6.QtCore import QSettings

    from kapocs.prizma import EFFECTS, duration, options
    win = shared_ctrl.window
    st = QSettings("kapocs-teszt", "inditas")
    st.clear()
    assert duration(options(st, desktop=True)[0]) == 10000
    assert options(st, desktop=True)[0] == EFFECTS[5]
    start = win.stack.currentIndex()
    previous = win.settings.value("glass/reduced")
    try:
        win.settings.setValue("glass/reduced", False)
        win.show()
        win.select(win.home_index)
        app.processEvents()
        win.downloads_btn.click()
        slide = win.stack.slide
        slide.frame(.25)
        assert 0 < win.downloads_page.y() < win.stack.height()
        win.clean_btn.click()
        assert win.downloads_page.y() == 0
        win.stack.slide.frame(1.2)
        assert win.stack.slide is None and win.clean_page.y() == 0
        win.settings.setValue("glass/reduced", True)
        win.downloads_btn.click()
        assert win.stack.slide is None
    finally:
        if previous is None:
            win.settings.remove("glass/reduced")
        else:
            win.settings.setValue("glass/reduced", previous)
        win.select(start)
