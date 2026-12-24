"""A Kezdőlap csak addig görgethető, ameddig kártya van."""


def test_ures_reszre_nem_gorget(shared_ctrl, app):
    from PyQt6.QtCore import QRect
    from PyQt6.QtTest import QTest
    w = shared_ctrl.window
    home, size = w.home_page, w.size()
    dash, bar = home.dash, home.home_scroll.verticalScrollBar()
    hidden, spots, moved = list(dash.layout_data["hidden"]), dict(dash.positions), list(dash.moved)

    def settle():
        home._reflow()
        for _ in range(20):                                     # lassú gépen több lépésben áll be a végleges elrendezés
            before = dash.height(), bottom(), bar.maximum()
            QTest.qWait(150)
            if before == (dash.height(), bottom(), bar.maximum()):
                break

    def cards():
        return [c for c in dash.visible_ids() if c != dash.panel_id]

    def bottom():
        return max(dash.cards[c][0].geometry().bottom() + 1 for c in cards())

    def separate():
        rects = [QRect(dash.cards[c][0].geometry()) for c in cards()]
        return not any(a.intersects(b) for i, a in enumerate(rects) for b in rects[i + 1:])
    try:
        w.select(w.home_index)
        w.resize(2000, 1300)
        settle()
        assert separate()
        if bottom() > dash.viewport_height:                     # sok kártya: az utolsóig görgethető, tovább nem
            assert dash.height() == bottom() and bar.maximum() > 0
        few = cards()[:4]
        dash.layout_data["hidden"] = hidden + [c for c in cards() if c not in few]
        settle()
        assert bottom() < dash.viewport_height and bar.maximum() == 0      # minden kifér: nincs mit görgetni
        w.resize(1000, 420)
        settle()
        assert dash.height() == bottom() and bar.maximum() > 0 and separate()
        w.resize(2000, 1300)
        settle()
        dash.positions[few[0]] = (0, 5000)                       # messze lent van egy kártya: odáig lehet görgetni
        dash.moved = [few[0]]
        settle()
        assert bottom() >= 5000 and dash.height() == bottom() and bar.maximum() > 0
    finally:
        dash.layout_data["hidden"], dash.positions, dash.moved = hidden, spots, moved
        w.resize(size)
        settle()
