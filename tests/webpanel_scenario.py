from PyQt6.QtTest import QTest
from PyQt6.QtCore import Qt


def test_web_panel(ctrl_home, monkeypatch):
    h, app = ctrl_home
    w = h.window()
    p = w.web_panel
    a = h.add_webcard("http://localhost:9/egy", "Első")
    b = h.add_webcard("http://localhost:9/ketto", "Második")
    ai, bi = a.data["id"], b.data["id"]
    try:
        view = a._new_tab()
        loaded = []
        view.loadFinished.connect(loaded.append)
        view.setHtml("<body style='height:5000px'><input value='Kapocs'></body>")
        def wait_for(test):
            for _ in range(150):
                if test():
                    return
                QTest.qWait(20)
            assert test()

        wait_for(lambda: bool(loaded))
        assert loaded[-1]
        view.page().runJavaScript("document.querySelector('input').value='megmaradt'; scrollTo(0,320)")
        original = []
        view.page().runJavaScript("[document.querySelector('input').value,scrollY]", original.append)
        wait_for(lambda: bool(original))
        assert original == [["megmaradt", 320]]
        QTest.mouseClick(a.address, Qt.MouseButton.LeftButton)
        app.processEvents()
        assert p.selected == ai
        assert p.isHidden()
        started = []
        view.loadStarted.connect(lambda: started.append(1))
        monkeypatch.setattr(w.ctrl, "selected_drive_keys", lambda: ["~"])
        w.rebuild_drives(force=True)
        drive = next(i for i, d in w.drive_ids.items() if d.usable)
        for index in (drive, w.downloads_index, w.settings_index, drive):
            w.select(index)
            QTest.qWait(70)
            assert p.isVisible() and p.card is a and a.isVisible()
            assert view is a.view and view.isVisible() and a.tabs.count() == 2
            assert p.x() >= w.stack.geometry().right()
            assert p.width() >= 300
            assert p.contentsMargins().left() == 9
            assert p.contentsMargins().top() == 9
            h._reflow()
            assert a.parentWidget() is p
        initial = w.size()
        w.resize(960, 720)
        QTest.qWait(100)
        assert p.width() >= 270 and p.geometry().right() <= w.central.width()
        w.resize(initial)
        w.set_locked(True)
        assert not p.isVisible()
        w.set_locked(False)
        assert p.isVisible()
        result = []
        view.page().runJavaScript("[document.querySelector('input').value,scrollY]",result.append)
        wait_for(lambda: bool(result))
        assert result == [["megmaradt",320]]
        w.settings.setValue("glass/slide_web", False)      # a rövid becsúszás; a választható effekteket a test_lapeffektek nézi
        p.choose(p.choices.findData(bi))
        assert p.card is b and b.isVisible()
        assert p.slide is not None
        p.slide.setCurrentTime(p.slide.duration() // 2)
        assert b.x() > p.slide.endValue().x()
        assert b.y() == p.slide.endValue().y()
        p.slide.setCurrentTime(p.slide.duration())
        assert b.pos() == p.slide.endValue()
        # Osztott nézet arányának %-os állítása (kártya ⋯ menü és közvetlen _set)
        w.resize(1600, 800)
        QTest.qWait(70)
        b._fill_menu()
        split_menu = next(act for act in b.menu_btn.menu().actions() if act.text() == "Osztott nézet aránya").menu()
        next(act for act in split_menu.actions() if act.text().startswith("30%")).trigger()
        QTest.qWait(70)
        row = w.central.layout()
        assert (row.stretch(row.indexOf(w.stack)), row.stretch(row.indexOf(p))) == (70, 30)
        assert p.width() < w.stack.width()
        b._set(panel_pct=65)
        QTest.qWait(70)
        assert (row.stretch(row.indexOf(w.stack)), row.stretch(row.indexOf(p))) == (35, 65)
        assert p.width() > w.stack.width()
        from PyQt6.QtCore import QPoint
        handle = p.handle
        assert handle.isVisible()
        origin = handle.rect().center()
        QTest.mousePress(handle, Qt.MouseButton.LeftButton, pos=origin)
        QTest.mouseMove(handle, origin + QPoint(140, 0))
        assert b.data["panel_pct"] == 65
        QTest.mouseRelease(handle, Qt.MouseButton.LeftButton,
                           pos=origin)
        assert 20 <= b.data["panel_pct"] < 65
        assert row.stretch(row.indexOf(p)) == b.data["panel_pct"]
        h.remove_webcard(bi)
        assert p.card is a
        w.select(w.home_index)
        QTest.qWait(100)
        assert a.parentWidget() is h.dash and a.isVisible()
        assert a.height() == a.data["height"]
        assert p.isHidden() and a.view is view and not started
        h.dash.hide_card(ai)
        w.select(w.downloads_index)
        assert p.isHidden()
    finally:
        w.set_locked(False)
        w.select(w.home_index)
        monkeypatch.undo()
        w.rebuild_drives(force=True)
        h.remove_webcard(ai)
        h.remove_webcard(bi)
        if w.settings_form is not None:
            w.settings_form.reject()
