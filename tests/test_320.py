"""A 3.2.0 javításai: a kártyák nem csúsznak egymásra, a „Rejtett kártyák” felirata kifér."""
from PyQt6.QtCore import QRect, QSettings
from PyQt6.QtWidgets import QLabel


def _dash(tmp_path, cards, positions):
    from kapocs.desktop.szabad_racs import DesktopDashboard
    settings = QSettings(str(tmp_path / "racs.ini"), QSettings.Format.IniFormat)
    widgets = {}
    for cid, (w, h) in cards.items():
        widgets[cid] = QLabel(cid)
        widgets[cid].setFixedSize(w, h)
    dash = DesktopDashboard(settings, {c: (w, c) for c, w in widgets.items()}, {c: 4 for c in widgets})
    dash.resize(1300, 900)
    dash.viewport_height = 900
    dash.positions = dict(positions)
    return dash, widgets


def _layout(dash):
    dash.place(1300)
    dash.grid.setGeometry(QRect(0, 0, 1300, max(900, dash.minimumHeight())))


def _apart(widgets):
    rects = [w.geometry() for w in widgets.values()]
    return not any(a.intersects(b) for i, a in enumerate(rects) for b in rects[i + 1:])


def test_kesobb_csatolt_meghajtok_nem_kerulnek_mas_kartya_ala(app, tmp_path):
    fixed = {"cpu": (0, 0), "gpu": (633, 0), "net": (0, 330), "history": (633, 330)}
    dash, widgets = _dash(tmp_path, {
        "cpu": (619, 316), "gpu": (619, 316), "disk:/a": (619, 110), "disk:/b": (619, 110),
        "net": (619, 300), "history": (619, 300)}, fixed)
    _layout(dash)
    assert _apart(widgets)
    assert {c: (widgets[c].x(), widgets[c].y()) for c in fixed} == fixed      # a helyükön maradnak
    before = {c: w.geometry() for c, w in widgets.items()}
    _layout(dash)
    assert {c: w.geometry() for c, w in widgets.items()} == before            # nem vándorolnak


def test_egymast_fedo_mentett_helyek_szetvalnak(app, tmp_path):
    dash, widgets = _dash(tmp_path, {"cpu": (600, 300), "mem": (600, 200)}, {"cpu": (0, 0), "mem": (0, 250)})
    _layout(dash)
    assert _apart(widgets)


def test_rejtett_kartyak_gomb_szovege_kifer(ctrl_home):
    home, app = ctrl_home
    home.edit_btn.setChecked(True)
    app.processEvents()
    try:
        b = home.hidden_btn
        assert b.width() >= b.fontMetrics().horizontalAdvance(b.text()) + 16
        assert b.menu() is not None
    finally:
        home.edit_btn.setChecked(False)
        app.processEvents()


def _drop(dash, cid, x, y):
    from PyQt6.QtCore import QMimeData, QPointF, Qt
    from PyQt6.QtGui import QDropEvent
    from kapocs.kezdolap_racs import MIME
    card = dash.cards[cid][0]
    mime = QMimeData()
    mime.setData(MIME, cid.encode())
    dash.dropEvent(QDropEvent(QPointF(x + card.width() // 2, y + 20), Qt.DropAction.MoveAction, mime,
                              Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier))


def test_rogzitett_kartya_a_helyen_marad(app, tmp_path):
    dash, widgets = _dash(tmp_path, {"cpu": (400, 200), "mem": (400, 200), "net": (400, 200)},
                          {"cpu": (0, 0), "mem": (500, 0), "net": (0, 400)})
    dash.show()
    _layout(dash)
    dash.set_pinned("mem")
    dash.set_editing(True)
    assert dash.overlays["mem"].pin_btn.text() == "Rögzítve" and dash.overlays["cpu"].pin_btn.text() == "Rögzítés"
    _drop(dash, "mem", 100, 600)                       # rögzítve nem húzható el
    _layout(dash)
    assert widgets["mem"].pos().x() == 500 and widgets["mem"].pos().y() == 0
    _drop(dash, "cpu", 480, 20)                        # rá sem lehet tenni, a húzott kártya tér ki
    _layout(dash)
    assert (widgets["mem"].x(), widgets["mem"].y()) == (500, 0) and _apart(widgets)
    dash.load_positions()                              # újraindítás után is rögzítve van
    assert dash.pinned == ["mem"]
    dash.set_pinned("mem", False)
    _drop(dash, "mem", 100, 600)
    _layout(dash)
    assert (widgets["mem"].x(), widgets["mem"].y()) == (100, 600)
    dash.set_pinned("cpu")
    dash.reset()
    assert dash.pinned == []
    dash.hide()


def test_rendezes_utan_a_tobbi_kartya_nem_vandorol(app, tmp_path):
    dash, widgets = _dash(tmp_path, {"cpu": (400, 200), "mem": (400, 200), "net": (400, 200)}, {})
    dash.show()
    _layout(dash)
    dash.set_editing(True)
    _drop(dash, "net", 800, 600)
    _layout(dash)
    places = {c: (w.x(), w.y()) for c, w in widgets.items()}
    assert dash.positions == places                    # nem csak a húzott kártya helye van meg
    widgets["cpu"].setFixedSize(400, 180)              # egy kártya mérete változik: a többi marad
    _layout(dash)
    assert {c: (w.x(), w.y()) for c, w in widgets.items()} == places
    dash.hide()


def test_meretezes_a_rogzitett_szomszedig(app, tmp_path):
    dash, widgets = _dash(tmp_path, {"weather": (400, 200), "cpu": (400, 200), "gpu": (400, 200)},
                          {"weather": (0, 0), "cpu": (0, 300), "gpu": (500, 0)})
    dash.show()
    _layout(dash)
    dash.set_pinned("cpu")
    dash.set_pinned("gpu")
    _layout(dash)
    dash.resize_card("weather", height=600)
    assert dash.height_of("weather") == 300 - dash.grid.spacing()
    span, _ = dash.fit_to_pinned("weather", 12, None)
    assert 1 <= span < 12
    _layout(dash)
    assert (widgets["weather"].x(), widgets["weather"].y()) == (0, 0) and _apart(widgets)
    dash.hide()
