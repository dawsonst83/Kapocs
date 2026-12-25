"""A home gomb meghajtóválasztója és a Kuka saját keretű üvegablaka."""
import os

import pytest
from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtGui import QColor, QImage, QRegion
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QListWidget, QPushButton, QWidget

from kapocs import meghajtovalaszto
from kapocs.meghajtok import Drive
from test_fajlpanelek import folders, page, shot, wait  # noqa: F401

GB = 1 << 30


@pytest.fixture
def places(folders, shared_ctrl, monkeypatch):  # noqa: F811
    """Saját mappa, két belső lemez, egy csatolt és egy még nem csatolt pendrive."""
    stick = Drive("/run/media/pendrive", folders.right, "PENDRIVE", True, 32 * GB, 2 * GB)
    stick.external = True
    fresh = Drive("usb:/dev/sdz1", "/dev/sdz1", "KINGSTON 64", mounted=False)
    fresh.device, fresh.external = "/dev/sdz1", True
    rows = [Drive("~", os.path.expanduser("~"), "Saját mappa", True, 900 * GB, 850 * GB),
            Drive("bal", folders.left, "Samsung", True, 915 * GB, 813 * GB),
            Drive("/mnt/Kingston", folders.right, "Kingston", True, 468 * GB, 60 * GB), stick, fresh]
    monkeypatch.setattr(shared_ctrl.window, "drive_list", lambda everything=False: list(rows))
    monkeypatch.setattr(shared_ctrl.window, "drive_ids", {})
    shared_ctrl.window.drive_timer.stop()                                       # közben ne vegye fel ezeket a bal sávba
    yield rows
    shared_ctrl.window.drive_timer.start()


def test_minden_meghajto_latszik(page, places, monkeypatch):  # noqa: F811
    picker, opened = page.drive_picker, []
    monkeypatch.setattr(page.ctrl.window, "open_any_drive", opened.append)
    assert page.b_home.isEnabled() and not picker.isVisible()                   # a gyökérben állva is használható
    page.b_home.click()
    assert picker.isVisible() and [card.drive.label for card in picker.cards] == [d.label for d in places]
    assert [card.here for card in picker.cards] == [False, True, False, False, False]
    QTest.qWait(60)
    shot(page, "99_meghajtok")
    area = QRect(page.frame.mapTo(page, QPoint(0, 0)), page.frame.size())
    assert area.contains(picker.geometry()) and picker.columns >= 3
    assert "szabad" in picker.cards[1].note() and picker.cards[4].note() == "Kattints a csatoláshoz"
    old = list(picker.cards)
    picker.refresh()
    assert picker.cards == old                                                  # változás nélkül nem épül újra
    places.pop(3)                                                               # kihúzták a pendrive-ot
    picker.refresh()
    assert [card.drive.label for card in picker.cards] == ["Saját mappa", "Samsung", "Kingston", "KINGSTON 64"]
    picker.cards[2].click()
    assert [d.label for d in opened] == ["Kingston"] and not picker.isVisible() and not picker.timer.isActive()


def test_teljesen_attetszo(page, places, monkeypatch):  # noqa: F811
    """A lap üres részén pontosan az látszik, ami mögötte van: se festék, se átsejlő fájl."""
    def render():
        image = QImage(page.size(), QImage.Format.Format_RGB32)
        image.fill(QColor("#205a6e"))
        page.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        return image
    inks, chosen = meghajtovalaszto.inks, os.path.join(page.current(), "jegyzet.txt")
    page.view.setCurrentIndex(page.model.index(chosen))
    page.view.setFocus()

    def settled():
        """Lassú gépen a rendezés, az előkép és a kijelölés rajza is később készül el."""
        before = render()
        QTest.qWait(120)
        return before == render()
    assert wait(settled)
    files = render()
    page.b_home.click()
    QTest.qWait(60)
    picker, glass = page.drive_picker, render()
    assert page.views.isVisible() and page.model.filePath(page.view.currentIndex()) == chosen
    low = picker.mapTo(page, picker.scroll.geometry().topLeft()).y() + picker.body.layout().cellRect(1, 0).bottom() + 30
    row = [glass.pixelColor(x, y).name() for y in range(low, page.bin.y() - 10, 7)
           for x in range(picker.x() + 12, picker.geometry().right() - 12, 5)]
    assert len(row) > 500 and len(set(row)) == 1
    picker.close_picker()
    assert wait(lambda: page.views.mask().isEmpty() and page.ftree.mask().isEmpty() and render() == files)  # minden visszajön
    for text, light in (("#ffffff", True), ("#102030", False)):
        monkeypatch.setattr(meghajtovalaszto, "page_text", lambda _d, text=text: text)
        assert all((ink.lightness() > 128) == light for ink in inks()[:2])      # sötét és világos háttéren is olvasható


def test_bezaras(page, places):  # noqa: F811
    picker = page.drive_picker
    page.b_home.click()
    QTest.keyClick(picker, Qt.Key.Key_Escape)
    assert not picker.isVisible()
    page.b_home.click()
    page.b_home.click()
    assert not picker.isVisible()
    page.b_home.click()
    QTest.mouseClick(picker, Qt.MouseButton.LeftButton, pos=QPoint(picker.width() // 2, 6))
    assert not picker.isVisible()
    page.b_home.click()
    page.go(os.path.join(page.current(), "Projekt"))                            # máshová lépve is eltűnik
    assert not picker.isVisible()


def test_az_aktiv_panel_folott(page, places):  # noqa: F811
    page.b_split.click()
    QTest.qWait(80)
    picker, second = page.drive_picker, page.second
    page.b_home.click()
    QTest.qWait(40)
    shot(page, "99_meghajtok_ket_panel")
    assert picker.x() >= second.mapTo(page, QPoint(0, 0)).x()
    order = page.children()
    assert order.index(page.bin) > order.index(picker)                           # a Kuka egészben látszik
    page.activate()
    assert not picker.isVisible()
    page.b_home.click()
    assert picker.geometry().right() <= page.frame.geometry().right() + page.split.geometry().left()
    picker.close_picker()


def test_megnyitas_a_foablakban(shared_ctrl, folders, places, monkeypatch):  # noqa: F811
    window, files, done = shared_ctrl.window, shared_ctrl.window.files_page, []
    kingston = next(d for d in places if d.key == "/mnt/Kingston")
    try:
        window.open_any_drive(kingston)                                         # nincs a bal sávban, mégis megnyílik
        assert window.stack.currentIndex() == window.files_index
        assert files.pane().current() == folders.right and files.pane().drive.key == kingston.key
        monkeypatch.setattr(window.external_volumes, "operate", done.append)
        window.open_any_drive(places[-1])
        assert done == [places[-1]]                                             # a nem csatolt pendrive-ot csatolja
        monkeypatch.setattr(window, "drive_ids", {1234: kingston})
        monkeypatch.setattr(window, "select", done.append)
        window.open_any_drive(kingston)
        assert done[-1] == 1234                                                 # a sávban lévőt a sáv gombja nyitja
    finally:
        monkeypatch.undo()
        window.select(window.home_index)


def test_a_teljes_lista_a_nem_valasztott_belsoket_is_adja(shared_ctrl, monkeypatch):
    from kapocs import ablak
    window = shared_ctrl.window
    inner, chosen = Drive("/mnt/A", "/mnt/A", "A"), Drive("/mnt/B", "/mnt/B", "B")
    monkeypatch.setattr(ablak, "mounted_drives", lambda: [inner, chosen])
    monkeypatch.setattr(ablak, "cloud_drives", lambda: [])
    monkeypatch.setattr(ablak, "ftp_drives", lambda: [])
    monkeypatch.setattr(shared_ctrl, "selected_drive_keys", lambda: ["/mnt/B"])
    monkeypatch.setattr(window.external_volumes, "volumes", {"/dev/sdz1": ("PENDRIVE", (), None)})
    assert [d.label for d in window.drive_list()] == ["B", "PENDRIVE"]
    assert [d.label for d in window.drive_list(everything=True)] == ["A", "B", "PENDRIVE"]


def test_a_kuka_ablaka_egy_keretes_es_olvashato(shared_ctrl):
    window = shared_ctrl.window
    dialog = window.files_page.tools.bin_dialog([f"/x/kép {n:03}.jpg" for n in range(60)])
    assert dialog.windowFlags() & Qt.WindowType.FramelessWindowHint             # a rendszer nem tesz köré címsort
    try:
        window._sync_palette(True, "#ffffff")                                   # fehér oldalbetű világos rendszertémán
        dialog.show()
        QTest.qWait(120)
        listing = dialog.findChild(QListWidget)
        assert listing.palette().text().color().lightness() > 200               # a főablak nem színezi sötétre
        image = dialog.grab().toImage()
        if os.environ.get("KAPOCS_KEPEK"):
            image.save(os.path.join(os.environ["KAPOCS_KEPEK"], "92_kuka_ablak.png"))
        bar = listing.verticalScrollBar()
        spot = bar.mapTo(dialog, QPoint(bar.width() // 2, bar.height() - 12))
        beside = listing.viewport().mapTo(dialog, QPoint(listing.viewport().width() - 6, bar.height() - 12))
        ground, near = image.pixelColor(spot), image.pixelColor(beside)
        assert abs(ground.lightness() - near.lightness()) < 25                  # a görgetősáv mögött is az üveg látszik
        assert image.pixelColor(2, 2).alpha() < 60                              # a kereten kívül átlátszó
    finally:
        dialog.close()
        dialog.deleteLater()
        window._sync_palette(False, "")


def test_eger_vissza_a_meghajtok_kozott(page, places, monkeypatch):  # noqa: F811
    """A Kingston gyökeréből a Samsung előző mappájába visz, nem a Kezdőlapra."""
    window, left = page.ctrl.window, []
    monkeypatch.setattr(window, "_nav_back", lambda: left.append("vissza"))
    monkeypatch.setattr(window, "_nav_forward", lambda: left.append("előre"))
    samsung, kingston = places[1], places[2]
    page.open_drive(samsung)
    page.trail.clear()
    deep = os.path.join(samsung.path, "Projekt")
    page.go(deep)
    page.open_drive(kingston)
    assert page.mouse_back() and (page.drive.key, page.current()) == (samsung.key, deep)
    assert page.mouse_forward() and (page.drive.key, page.current()) == (kingston.key, kingston.path)
    assert page.mouse_back() and page.mouse_back() and page.current() == samsung.path
    assert page.mouse_forward() and page.current() == deep                      # előbb a mappában előre
    assert page.mouse_forward() and page.drive.key == kingston.key              # aztán a másik meghajtóra
    places.remove(samsung)                                                      # közben kihúzták
    monkeypatch.setattr(samsung, "mounted", False)
    assert page.mouse_back() and page.drive.key == kingston.key and page.drive_picker.isVisible()
    assert page.mouse_forward() and not page.drive_picker.isVisible()
    assert not page.mouse_forward()
    page.mouse_back()
    assert page.mouse_back() is False and not page.drive_picker.isVisible() and not left


def test_a_perjel_listaja(page, places, monkeypatch):  # noqa: F811
    """Az útvonalsáv „/” gombja helyben listázza a meghajtókat, a külsőket is."""
    opened, crumb, here = [], page.crumb, page.current()
    monkeypatch.setattr(page.ctrl.window, "open_any_drive", opened.append)

    def press():
        crumb._inner.findChildren(QPushButton)[0].click()
        assert crumb.menu is not None and crumb.menu.isVisible() and page.current() == here
        return crumb.menu, [a for a in crumb.menu.actions() if not a.isSeparator()]
    menu, rows = press()
    QTest.qWait(60)
    shot(menu, "99_perjel_menu")
    names, notes = zip(*(a.text().split("\t") for a in rows[:-1]))
    assert list(names) == [d.label for d in places]
    assert "szabad" in notes[3] and notes[4] == "Kattints a csatoláshoz"
    assert [a.font().bold() for a in rows] == [False, True, False, False, False, False]
    rows[3].trigger()
    assert [d.label for d in opened] == ["PENDRIVE"]
    menu.close()
    assert crumb.menu is None
    _menu, rows = press()
    rows[-1].trigger()                                                          # a gyökérmappa is elérhető maradt
    assert page.current() == "/"
    crumb.menu.close()


def test_a_perjel_listaja_alatt_nyitva_marad_a_mappafa(page, places, monkeypatch):  # noqa: F811
    page.b_split.click()
    QTest.qWait(80)
    drawer = page.drawer
    monkeypatch.setattr(drawer, "underMouse", lambda: False)
    drawer.open_now()
    assert wait(lambda: drawer._h == drawer.full())
    page.second.activate()
    page.crumb._inner.findChildren(QPushButton)[0].click()
    assert page.pane() is page                                                  # ebben a panelben nyílik majd meg
    drawer._slide(False)
    QTest.qWait(300)
    assert drawer._h == drawer.full() and page.crumb.menu.isVisible()
    page.crumb.menu.close()
    assert wait(lambda: not drawer.is_open())
