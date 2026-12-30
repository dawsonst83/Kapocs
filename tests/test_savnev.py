"""A bal sáv hosszú neve rámutatáskor végig olvasható (savnev.py)."""
import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QFontMetrics, QHelpEvent, QIcon, QMouseEvent, QWheelEvent
from PyQt6.QtWidgets import QWidget

from kapocs.ablak import SIDE_NARROW, SIDE_WIDE
from kapocs.elemek import SIDE_ICON_COL, SideButton
from test_fajlpanelek import wait

LONG = "Google Drive  /home/valaki/Nagyon hosszú nevű mappa a felhőben"


@pytest.fixture
def side(app, monkeypatch):
    monkeypatch.setattr(SideButton, "names_alone", False)                # a kicsúszó sáv; a keskenyen maradó lent
    holder = QWidget()
    holder.resize(SIDE_WIDE, 200)
    buttons = [SideButton(QIcon(), "gomb", parent=holder, label=label) for label in (LONG, "Gmail")]
    for n, button in enumerate(buttons):
        button.move(7, 10 + 50 * n)
        button.setFixedWidth(SIDE_WIDE - 14)
        button.over = False
        monkeypatch.setattr(button, "underMouse", lambda button=button: button.over)
    holder.show()
    app.processEvents()
    yield buttons
    holder.hide()
    holder.deleteLater()
    app.processEvents()


def point(app, button):
    from PyQt6.QtGui import QEnterEvent
    button.over = True
    here = QPointF(10, 10)
    app.sendEvent(button, QEnterEvent(here, here, QPointF(button.mapToGlobal(QPoint(10, 10)))))


def leave(app, button):
    button.over = False
    app.sendEvent(button, QEvent(QEvent.Type.Leave))


def test_a_hosszu_nev_jobbra_kibomlik(side, app):
    long, short = side
    point(app, long)
    assert long.whole is None                                            # csak ha az egér megáll rajta
    assert wait(lambda: long.whole is not None and long.whole.reach == long.whole.width())
    tag = long.whole
    assert tag.isVisible() and tag.width() > long.width() and tag.height() == long.height()
    assert tag.pos() == long.mapToGlobal(QPoint(0, 0))                   # pontosan a gombból nő ki
    room = tag.width() - SIDE_ICON_COL - 10
    metrics = QFontMetrics(long._name_font(True))
    assert metrics.elidedText(LONG, Qt.TextElideMode.ElideRight, room) == LONG       # nincs levágva
    assert tag.windowFlags() & Qt.WindowType.WindowTransparentForInput   # a kattintás a gombé marad
    leave(app, long)
    assert long.whole is None and not tag.isVisible()


def test_ami_kifer_az_nem_nyulik_meg(side, app):
    long, short = side
    point(app, short)
    assert not wait(lambda: short.whole is not None, .5)
    leave(app, short)
    long.setFixedWidth(SIDE_ICON_COL)                                    # becsukott sáv: csak az ikon látszik
    point(app, long)
    assert not wait(lambda: long.whole is not None, .5)
    long.setFixedWidth(SIDE_WIDE - 14)                                   # kicsúszott alatta: most már jöhet
    assert wait(lambda: long.whole is not None)


@pytest.mark.parametrize("what", ("katt", "görgő", "elrejtés", "átméretezés"))
def test_eltunik_ha_mas_tortenik(side, app, what):
    long, _short = side
    clicks = []
    long.clicked.connect(lambda: clicks.append(1))
    point(app, long)
    assert wait(lambda: long.whole is not None)
    here, glob = QPointF(20, 20), QPointF(long.mapToGlobal(QPoint(20, 20)))
    if what == "katt":
        for kind, held in ((QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton), (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
            app.sendEvent(long, QMouseEvent(kind, here, glob, Qt.MouseButton.LeftButton, held, Qt.KeyboardModifier.NoModifier))
            assert long.whole is None
        assert clicks == [1]
    elif what == "görgő":
        app.sendEvent(long, QWheelEvent(here, glob, QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                                        Qt.ScrollPhase.NoScrollPhase, False))
    elif what == "elrejtés":
        long.hide()
    else:
        long.setFixedWidth(100)
    assert long.whole is None


# --- keskenyen maradó sáv: csak a rámutatott ikon neve, a két szomszédjáé halványan
@pytest.fixture
def column(app, monkeypatch):
    monkeypatch.setattr(SideButton, "names_alone", True)
    holder = QWidget()
    holder.resize(SIDE_NARROW, 700)
    buttons = [SideButton(QIcon(), "gomb", parent=holder, label=label) for label in ("Gmail", "Letöltések", "Google Drive", "Firefox", "Beállítások")]
    for button, y in zip(buttons, (10, 60, 125, 175, 600)):              # a 2. és a 3. között elválasztó, az utolsó a sáv alján
        button.move(7, y)
        button.over = False
        monkeypatch.setattr(button, "underMouse", lambda button=button: button.over)
    holder.show()
    app.processEvents()
    yield buttons
    SideButton.drop_name()
    holder.hide()
    holder.deleteLater()
    app.processEvents()


def test_csak_a_ramutatott_neve_nyilik_ki(column, app):
    for button in column:
        point(app, button)
        assert not wait(lambda: button.whole is not None, .18)
        assert wait(lambda: button.whole and button.whole.reach == button.whole.width())
        assert [b for b in column if b.whole] == [button]
        assert all(b.width() == SIDE_ICON_COL for b in column)
        room = button.whole.width() - SIDE_ICON_COL - 10
        assert button._name_width(True) <= room
        leave(app, button)
        assert button.whole.closing
        assert wait(lambda: button.whole is None)


def test_mozgas_kozben_nem_nyilik_ki(column, app):
    button = column[0]
    point(app, button)
    for y in (10, 20, 30):
        assert not wait(lambda: button.whole is not None, .14)
        app.sendEvent(button, QMouseEvent(QEvent.Type.MouseMove, QPointF(10, y),
                                         QPointF(button.mapToGlobal(QPoint(10, y))),
                                         Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                                         Qt.KeyboardModifier.NoModifier))
    assert wait(lambda: button.whole is not None)
    button.hide()
    assert button.whole is None


def test_egyszerre_csak_egy_nev_akkor_is_ha_elmarad_az_elhagyas(column, app):
    gmail, _, drive, *_ = column
    point(app, gmail)
    assert wait(lambda: gmail.whole is not None)
    point(app, drive)
    assert wait(lambda: drive.whole is not None)
    assert gmail.whole is None


def test_a_keskeny_sav_ikonja_nem_emelkedik_ki_a_neve_mogul(shared_ctrl, app):
    from PyQt6.QtGui import QEnterEvent
    from kapocs.extrak import ButtonLift, Extras
    w, st = shared_ctrl.window, shared_ctrl.settings
    old, mode = st.value("extra/lift"), SideButton.names_alone
    st.setValue("extra/lift", True)
    extras = Extras(shared_ctrl)
    here = QPointF(10, 10)
    event = lambda: QEnterEvent(here, here, QPointF(w.home_btn.mapToGlobal(QPoint(10, 10))))
    try:
        assert extras.lift
        for alone in (True, False):
            SideButton.names_alone = alone
            w.home_btn.setGraphicsEffect(None)
            extras.eventFilter(w.home_btn, event())
            assert isinstance(w.home_btn.graphicsEffect(), ButtonLift) == (not alone)
    finally:
        SideButton.names_alone = mode
        w.home_btn.setGraphicsEffect(None)
        app.removeEventFilter(extras)
        w.removeEventFilter(extras)
        extras.deleteLater()
        st.remove("extra/lift") if old is None else st.setValue("extra/lift", old)


def test_buboreksugo_nem_takarja_a_kovetkezo_ikont(column, app, monkeypatch):
    from PyQt6.QtWidgets import QToolTip
    here = QPoint(10, 10)
    ask = lambda: app.sendEvent(column[0], QHelpEvent(QEvent.Type.ToolTip, here, column[0].mapToGlobal(here)))
    ask()
    assert not QToolTip.text()
    monkeypatch.setattr(SideButton, "names_alone", False)
    ask()
    assert QToolTip.text() == "gomb"
    QToolTip.hideText()


@pytest.fixture
def options(shared_ctrl):
    st = shared_ctrl.settings
    old = {key: st.value(key) for key in ("opt/side_names", "opt/side_expand")}
    for key in old:
        st.remove(key)
    yield st
    for key, value in old.items():
        st.remove(key) if value is None else st.setValue(key, value)
    shared_ctrl.window.update_sidebar()


@pytest.mark.parametrize("before, mode", ((None, "one"), (True, "one"), (False, "none")))
def test_frissites_utan_a_regi_kapcsolo_szamit(shared_ctrl, options, before, mode):
    if before is not None:
        options.setValue("opt/side_expand", before)
    assert shared_ctrl.window.side_names() == mode                       # aki kikapcsolta a neveket, annál úgy is marad
    options.setValue("opt/side_names", "all")
    assert shared_ctrl.window.side_names() == "all"
    options.setValue("opt/side_names", "valami más")
    assert shared_ctrl.window.side_names() == mode


@pytest.mark.parametrize("mode", ("one", "all", "none"))
def test_csak_a_kicsuszo_sav_nyilik_ki(shared_ctrl, options, app, mode):
    from PyQt6.QtGui import QEnterEvent
    w = shared_ctrl.window
    options.setValue("opt/side_names", mode)
    w.update_sidebar()
    assert SideButton.names_alone == (mode == "one")
    w.side_open_timer.stop()
    here = QPointF(5, 5)
    try:
        app.sendEvent(w.side, QEnterEvent(here, here, QPointF(w.side.mapToGlobal(QPoint(5, 5)))))
        assert w.side_open_timer.isActive() == (mode == "all")
    finally:
        app.sendEvent(w.side, QEvent(QEvent.Type.Leave))
    assert not w.side_open_timer.isActive()


def test_beallitasban_valaszthato(shared_ctrl, options, app):
    from kapocs.beallitasok import SettingsDialog
    st = shared_ctrl.settings
    old = {key: st.value(key) for key in st.allKeys()}
    try:
        dialog = SettingsDialog(shared_ctrl)
        assert dialog.side_names.currentData() == "one"
        dialog.side_names.setCurrentIndex(dialog.side_names.findData("all"))
        dialog.save()
        dialog.deleteLater()
        assert shared_ctrl.window.side_names() == "all" and not SideButton.names_alone
    finally:
        for key in set(st.allKeys()) - set(old):
            st.remove(key)
        for key, value in old.items():
            st.setValue(key, value)


def test_a_meghajtonal_csak_a_nev_van(shared_ctrl, monkeypatch, tmp_path):
    from kapocs.meghajtok import Drive
    w = shared_ctrl.window
    drive = Drive("proba-savnev", str(tmp_path), "Google Drive", total=2 * 1024 ** 4, free=1024 ** 4, cloud=True)
    with monkeypatch.context() as patch:
        patch.setattr(w, "drive_list", lambda everything=False: [drive])
        w.rebuild_drives(force=True)
        index = next(i for i, d in w.drive_ids.items() if d.key == drive.key)
        assert w.group.button(index).text_label() == "Google Drive"       # elérési út és méret nélkül
    w.rebuild_drives(force=True)
