"""Kezdőlap testreszabás: rács-elhelyezés, sorrend, méret, elrejtés, alaphelyzet."""


def test_elhelyezes_sorokba():
    from kapocs.kezdolap_racs import pack
    items = [("a", 6), ("b", 6), ("c", 3), ("d", 3), ("e", 3), ("f", 3), ("g", 5), ("h", 7), ("i", 8), ("j", 6)]
    got = pack(items, 1600)
    assert got[:2] == [("a", 0, 0, 6), ("b", 0, 6, 6)]
    assert [g[1] for g in got[2:6]] == [1, 1, 1, 1]
    assert got[6:8] == [("g", 2, 0, 5), ("h", 2, 5, 7)]
    assert got[8] == ("i", 3, 0, 8) and got[9] == ("j", 4, 0, 6)      # a 6-os már nem fér a 8-as mellé
    mid = pack([("x", 3), ("y", 3), ("z", 8)], 1000)                   # közepes ablak: legalább ⅓
    assert [g[3] for g in mid] == [4, 4, 8]
    assert [g[3] for g in pack([("a", 3), ("b", 6), ("c", 8), ("d", 12)], 800)] == [6, 6, 8, 12]
    assert all(g[3] == 12 for g in pack(items, 300))                   # nagyon keskeny: mind teljes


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


def test_tisztitas_a_meghajtok_mellett(ctrl_home):
    from PyQt6.QtWidgets import QWidget
    h, app = ctrl_home
    real = h.disk_cards
    try:
        h.disk_cards = [QWidget() for _ in range(3)]        # 3 meghajtó: a 4. helyen a Tisztítás
        h._reflow()
        assert h.c_clean.parent() is h.disk_box and "clean" in h.dash.extra_hidden
        assert h.disk_grid.indexOf(h.c_clean) == 3 and not h.c_clean.isHidden()
        assert "clean" not in h.dash.hidden_ids()            # nem kerül a „Rejtett kártyák” közé
        hs = {w.minimumHeight() for w in h.disk_items} | {w.maximumHeight() for w in h.disk_items}
        assert len(hs) == 1 and hs.pop() > 0                  # mind egyforma magas
        h.set_editing(True)                                  # szerkesztéskor a saját helyén
        assert h.disk_grid.indexOf(h.c_clean) == -1 and h.dash.row_of("clean")
        h.set_editing(False)
        assert h.disk_grid.indexOf(h.c_clean) == 3
        h.disk_cards = [QWidget() for _ in range(4)]        # 4 meghajtó: a saját helyére megy vissza
        h._reflow()
        assert h.disk_grid.indexOf(h.c_clean) == -1 and h.dash.row_of("clean")
        assert not h.c_clean.isHidden()
        assert h.c_clean.maximumHeight() > 10000             # a saját helyén szabad a magassága
    finally:
        for w in h.disk_cards:
            w.deleteLater()
        h.disk_cards = real
        h._reflow()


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
