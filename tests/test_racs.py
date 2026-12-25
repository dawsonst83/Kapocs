"""Kezdőlap testreszabás: rács-elhelyezés, sorrend, méret, magasság, rácssorok, elrejtés, alaphelyzet."""


def test_elhelyezes_sorokba():
    from kapocs.kezdolap_racs import pack
    items = [("a", 6), ("b", 6), ("c", 3), ("d", 3), ("e", 3), ("f", 3), ("g", 5), ("h", 7), ("i", 8), ("j", 6)]
    got = pack(items, 1600)
    assert [(r[0], r[1], r[2], r[3]) for r in got[:2]] == [("a", 0, 0, 6), ("b", 0, 6, 6)]
    assert [g[1] for g in got[2:6]] == [1, 1, 1, 1]
    assert [(r[0], r[1], r[2], r[3]) for r in got[6:8]] == [("g", 2, 0, 5), ("h", 2, 5, 7)]
    assert got[8][:4] == ("i", 3, 0, 8) and got[9][:4] == ("j", 4, 0, 6)   # a 6-os már nem fér a 8-as mellé
    assert all(g[4] == 1 for g in got)
    mid = pack([("x", 3), ("y", 3), ("z", 8)], 1000)                   # közepes ablak: legalább ⅓
    assert [g[3] for g in mid] == [4, 4, 8]
    assert [g[3] for g in pack([("a", 3), ("b", 6), ("c", 8), ("d", 12)], 800)] == [6, 6, 8, 12]
    assert all(g[3] == 12 for g in pack(items, 300))                   # nagyon keskeny: mind teljes


def test_rowspan_es_magassag_mentes(app):
    from kapocs.common import QSettings
    from kapocs.kezdolap_racs import pack, load_layout, save_layout
    placed = pack([("weather", 6, 1), ("calendar", 6, 2), ("cpu", 3, 1), ("gpu", 3, 1)], 1200)
    assert placed[0][:4] == ("weather", 0, 0, 6)
    assert placed[1] == ("calendar", 0, 6, 6, 2)
    assert placed[2][:4] == ("cpu", 1, 0, 3)
    assert placed[3][:4] == ("gpu", 1, 3, 3)

    st = QSettings("kapocs-teszt-racs-h", "x")
    st.clear()
    save_layout(st, {
        "order": ["weather", "calendar"],
        "span": {"weather": 6, "calendar": 6},
        "height": {"calendar": 215},
        "rowspan": {"calendar": 2},
        "hidden": [],
    })
    lay = load_layout(st, {"weather": 6, "calendar": 6})
    assert lay["height"]["calendar"] == 215
    assert lay["rowspan"]["calendar"] == 2
    st.clear()


def test_meret_kisebb_ablakban_is_hat():
    """Linux Minten, nem teljes képernyős ablakban a Méret menü addig nem hatott (mind fél/teljes lett)."""
    from kapocs.kezdolap_racs import effective_span, min_span, SIZES
    for width in (950, 1000, 1100):
        shown = [effective_span(n, width) for _l, n in SIZES]
        assert len(set(shown)) >= 4, (width, shown)                    # a méretek különböznek
        assert shown == sorted(shown)
    assert [effective_span(n, 1600) for _l, n in SIZES] == [3, 4, 6, 8, 12]
    assert min_span(1600) == 3 and min_span(1000) == 4 and effective_span(5, 1000) == 5


def test_athelyezes():
    from kapocs.kezdolap_racs import move_card
    o = ["a", "b", "c", "d"]
    assert move_card(o, "d", "a", after=False) == ["d", "a", "b", "c"]
    assert move_card(o, "a", "c", after=True) == ["b", "c", "a", "d"]
    assert move_card(o, "b", "b", after=True) == o


def test_mentett_elrendezes_uj_kartyaval(app):
    from kapocs.common import QSettings
    from kapocs.kezdolap_racs import load_layout, save_layout
    st = QSettings("kapocs-teszt-racs", "x")
    st.clear()
    save_layout(st, dict(order=["b", "a", "regi"], span={"a": 12}, hidden=["b"]))
    lay = load_layout(st, {"a": 6, "b": 6, "uj": 3})
    assert lay["order"] == ["b", "a", "uj"]                # a régi (már nem létező) kimarad, az új a végére
    assert lay["span"] == {"a": 12, "b": 6, "uj": 3} and lay["hidden"] == ["b"]
    st.clear()


def test_kezdolap_szerkesztes(ctrl_home):
    h, app = ctrl_home
    h.edit_btn.setChecked(True)
    app.processEvents()
    assert not h.edit_bar.isHidden() and h.dash.overlays
    h.dash.resize_card("cpu", 12)
    assert h.dash.row_of("cpu")[2] in (12,)
    h.dash.hide_card("clean")
    assert h.c_clean.isHidden() and "clean" in h.dash.hidden_ids()
    h.dash.show_card("clean")
    assert not h.c_clean.isHidden()
    h.dash.reset()
    assert h.dash.layout_data["span"]["cpu"] == h.dash_defaults["cpu"]
    h.edit_btn.setChecked(False)
    app.processEvents()
    assert h.edit_bar.isHidden() and not h.dash.overlays


def test_tisztitas_es_meghajtok_a_racsban(ctrl_home):
    h, app = ctrl_home
    h.rebuild_disks(force=True)
    h._reflow()
    assert "clean" in h.dash.cards
    assert "clean" not in h.dash.extra_hidden
    assert h.c_clean.parent() is h.dash
    assert h.c_clean.maximumHeight() > 10000
    assert h.dash.row_of("clean") is not None
    for cid in h.dash.cards:
        if cid.startswith("disk:"):
            assert h.dash.cards[cid][0].parent() is h.dash


def test_elenk_es_egyszeru_grafikonok_valtasa(ctrl_home):
    from kapocs.kezdolap_elemek import Sparkline, Donut, FANCY_CHARTS
    h, app = ctrl_home
    for _ in range(10):
        h.cpu_line.push(30)
        h.net_line.push(1000, 500)
    h.apply_chart_style(False)
    assert not FANCY_CHARTS[0] and h.cpu_line.height() == 52
    assert h.mem_ring_row.isHidden() and not h.mem_bar.isHidden()
    for d in h.findChildren(Donut):
        assert d.width() == d.height()
    h.cpu_line.grab()
    h.apply_chart_style(True)
    assert FANCY_CHARTS[0] and h.cpu_line.height() == 84 and len(h.net_line.values2) >= 10
    assert not h.mem_ring_row.isHidden() and h.mem_bar.isHidden()
    h.mem_ring.set(40, extra=70)                        # a gyorsítótár sem lóghat túl a 100%-on
    assert h.mem_ring.extra == 60 and not h.mem_ring.grab().isNull()
    for d in h.findChildren(Donut):
        d.set(95)
        assert d.width() > d.height() and not d.grab().isNull()      # térbeli gyűrű, figyelmeztető színnel
    assert not h.net_line.grab().isNull()


def test_grafikon_kartyankent_kikapcsolhato(ctrl_home):
    """Szerkesztéskor a Grafikon gomb csak a saját kártyáján rejt el, a számok maradnak, és újraindítás után is így van."""
    from PyQt6.QtCore import Qt
    from kapocs.kezdolap_elemek import FANCY_CHARTS
    from kapocs.kezdolap_racs import load_layout
    h, app = ctrl_home
    dash, saved, fancy = h.dash, h.ctrl.settings.value("home/layout"), FANCY_CHARTS[0]
    before = dict(dash.layout_data)
    try:
        h.apply_chart_style(True)
        h.set_editing(True)
        assert dash.overlays["weather"].chart_btn is None                  # ahol nincs grafikon, gomb sincs
        for cid, chart in (("cpu", h.cpu_line), ("gpu", h.gpu_line), ("mem", h.mem_ring), ("net", h.net_line)):
            assert not chart.isHidden()
            assert dash.overlays[cid].chart_btn.text().endswith("be")
            dash.overlays[cid].chart_btn.click()
            assert dash.overlays[cid].chart_btn.text().endswith("ki")
            assert chart.isHidden() and not dash.chart_on(cid)
        assert h.cpu_cores.isHidden() and h.c_net.period.isHidden()
        assert h.c_cpu.lay.alignment() == h.c_net.content.alignment() == Qt.AlignmentFlag.AlignTop    # nem csúsznak szét a sorok
        assert not h.cpu_big.isHidden() and not h.mem_ring_row.isHidden() and not h.c_net.down.isHidden()
        for style in (False, True):                                        # a stílusváltás sem hozza vissza
            h.apply_chart_style(style)
            assert h.mem_ring.isHidden() and h.mem_bar.isHidden() and h.mem_legend.isHidden()
            assert not h.mem_ring_row.isHidden() and h.cpu_line.isHidden()
        assert set(load_layout(h.ctrl.settings, dash.defaults)["nochart"]) == {"cpu", "gpu", "mem", "net"}
        dash.overlays["cpu"].chart_btn.click()
        assert not h.cpu_line.isHidden() and h.gpu_line.isHidden()
    finally:
        h.set_editing(False)
        dash.layout_data = {**before, "nochart": []}
        if saved is None:
            h.ctrl.settings.remove("home/layout")
        else:
            h.ctrl.settings.setValue("home/layout", saved)
        h.apply_chart_style(fancy)
    assert not h.mem_ring.isHidden() and not h.net_line.isHidden()


def test_meghajto_gyurujenek_kapcsoloja_kihuzas_utan_is_megmarad(ctrl_home, monkeypatch, tmp_path):
    from kapocs import kezdolap
    from kapocs.kezdolap_racs import load_layout
    from kapocs.meghajtok import Drive
    h, app = ctrl_home
    saved, before = h.ctrl.settings.value("home/layout"), dict(h.dash.layout_data)
    drives = [Drive("proba", str(tmp_path), "Próba", True, 100, 50)]
    monkeypatch.setattr(kezdolap, "mounted_drives", lambda: list(drives))
    try:
        h.rebuild_disks(force=True)
        assert h.disk_cards[0].has_chart and not h.disk_cards[0].donut.isHidden()
        h.dash.set_chart("disk:proba", False)
        assert h.disk_cards[0].donut.isHidden() and not h.disk_cards[0].free.isHidden()
        row = drives.pop()
        h.rebuild_disks(force=True)
        assert load_layout(h.ctrl.settings, {})["nochart"] == ["disk:proba"]   # most nincs csatlakoztatva
        drives.append(row)
        h.rebuild_disks(force=True)
        assert h.disk_cards[0].donut.isHidden()
    finally:
        monkeypatch.undo()
        h.dash.layout_data = {**before, "nochart": []}
        if saved is None:
            h.ctrl.settings.remove("home/layout")
        else:
            h.ctrl.settings.setValue("home/layout", saved)
        h.rebuild_disks(force=True)


def test_free_card_drop_and_reopen(app, tmp_path):
    from PyQt6.QtCore import QMimeData, QPointF, QRect, QSettings, Qt
    from PyQt6.QtGui import QDropEvent
    from PyQt6.QtWidgets import QLabel
    from kapocs.kezdolap_racs import MIME
    from kapocs.desktop.szabad_racs import DesktopDashboard, WindowDashboard

    settings = QSettings(str(tmp_path / "layout.ini"), QSettings.Format.IniFormat)
    for cls in (WindowDashboard, DesktopDashboard):
        a, b = QLabel("A"), QLabel("B")
        for card in (a, b):
            card.setFixedSize(200, 150)
        dash = cls(settings, {"cpu": (a, "A"), "web-test": (b, "B")}, {"cpu": 6, "web-test": 6})
        dash.resize(900, 600)
        dash.viewport_height = 600
        dash.load_positions()
        assert not dash.positions
        dash.place(900)
        dash.grid.setGeometry(dash.rect())
        dash.set_editing(True)
        for cid, card in (("web-test", b), ("cpu", a)):
            mime = QMimeData()
            mime.setData(MIME, cid.encode())
            event = QDropEvent(QPointF(137, 51), Qt.DropAction.MoveAction, mime,
                               Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)
            dash.dropEvent(event)
            assert event.isAccepted()
            dash.load_positions()
            dash.place(900)
            dash.grid.setGeometry(dash.rect())
            assert dash.moved[-1] == cid
            assert card.geometry() == QRect(37, 31, 200, 150)
            assert not a.geometry().adjusted(-8, -8, 8, 8).intersects(b.geometry())
        dash.deleteLater()


def test_az_ora_addig_jar_amig_a_fejlec_latszik(ctrl_home, monkeypatch):
    """Asztali módban a fejléc minden oldalon látszik: a Kezdőlapról elváltva az óra nem állhat meg."""
    from datetime import datetime
    from kapocs import kezdolap
    home, app = ctrl_home
    window = home.window()
    other = next(i for i in range(window.stack.count()) if i != home.ctrl.window.home_index)
    assert home.clock_timer.isActive()
    window.select(other)
    app.processEvents()
    assert not home.clock_timer.isActive() and not home.timer.isActive()        # ablakban vele együtt eltűnik
    window.select(window.home_index)
    try:
        home.date.setParent(window)                                             # mint az asztali mód közös fejlécében
        home.date.show()
        window.select(other)
        app.processEvents()
        assert home.date.isVisible() and not home.isVisible()
        assert home.clock_timer.isActive() and not home.timer.isActive()        # a gépadatokat közben nem méri

        class Later(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 12, 25, 4, 3)
        monkeypatch.setattr(kezdolap, "datetime", Later)
        home.clock_timer.timeout.emit()
        assert home.date.text().endswith("04:03")
        home.date.hide()                                                        # pl. zárolt képernyő
        assert not home.clock_timer.isActive()
    finally:
        monkeypatch.undo()
        home.date_layout.insertWidget(0, home.date)
        home.date.show()
        window.select(window.home_index)
        app.processEvents()
    assert home.clock_timer.isActive()
