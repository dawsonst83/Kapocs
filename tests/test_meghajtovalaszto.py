"""A home gomb meghajtóválasztója és a Kuka saját keretű üvegablaka."""
import json
import os

import pytest
from PyQt6.QtCore import QMimeData, QPoint, QPointF, QRect, Qt, QUrl
from PyQt6.QtGui import QColor, QDragEnterEvent, QDropEvent, QImage, QRegion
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
    monkeypatch.setattr(shared_ctrl.window, "drive_list", lambda everything=False: [])
    shared_ctrl.window.rebuild_drives(force=True)                               # a valódi meghajtók gombjai se maradjanak
    monkeypatch.setattr(shared_ctrl.window, "drive_list", lambda everything=False: list(rows))
    shared_ctrl.window.drive_timer.stop()                                       # közben ne vegye fel ezeket a bal sávba
    yield rows
    monkeypatch.undo()
    shared_ctrl.window.rebuild_drives(force=True)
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
    assert area.contains(picker.geometry())
    rows = [card.geometry() for card in picker.cards]                           # egymás alatt, egyforma szélesen
    assert all(a.bottom() < b.top() and a.left() == b.left() and a.width() == b.width() for a, b in zip(rows, rows[1:]))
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
    monkeypatch.setattr(type(page), "effect_style", lambda _self: "")           # a váltás effektje nélkül, rögtön a végállapot
    def render():
        image = QImage(page.size(), QImage.Format.Format_RGB32)
        image.fill(QColor("#205a6e"))
        page.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        return image
    room = os.statvfs(page.current())                                           # közben más is írhat a lemezre
    monkeypatch.setattr("os.statvfs", lambda _path: room)
    inks, chosen = meghajtovalaszto.inks, os.path.join(page.current(), "jegyzet.txt")
    page.view.setCurrentIndex(page.model.index(chosen))
    page.view.setFocus()

    def settled():
        """Lassú gépen a rendezés, az előkép és a kijelölés rajza is később készül el."""
        before = render()
        QTest.qWait(120)
        return (not page.thumb_loader.pending and not page.tools.pending
                and page.view.hasFocus() and before == render())
    assert wait(settled)
    files = render()
    page.b_home.click()
    QTest.qWait(60)
    picker, glass = page.drive_picker, render()
    assert page.views.isVisible() and page.model.filePath(page.view.currentIndex()) == chosen
    low = picker.mapTo(page, picker.scroll.geometry().topLeft()).y() + picker.body.layout().cellRect(len(places) - 1, 0).bottom() + 30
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
    here, port = page.current(), picker.scroll.viewport()
    below = QPoint(port.width() // 2, port.height() - 20)                       # a kártyák alatti üres rész
    assert not any(card.geometry().contains(picker.body.mapFrom(port, below)) for card in picker.cards)
    under = port.childAt(below) or port
    QTest.mouseClick(under, Qt.MouseButton.LeftButton, pos=under.mapFrom(port, below))
    QTest.mouseClick(picker, Qt.MouseButton.LeftButton, pos=QPoint(picker.width() // 2, 6))
    assert picker.isVisible() and page.current() == here                        # üres helyre kattintva nyitva marad
    picker.shut.click()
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
        monkeypatch.setattr(window, "select", lambda index, folder="": done.append(index))
        window.open_any_drive(kingston)
        assert done[-1] == 1234                                                 # a sávban lévőt a sáv gombja nyitja
    finally:
        monkeypatch.undo()
        window.select(window.home_index)


def test_kattintasra_a_fooldal_jobb_gombra_az_utolso_mappa(shared_ctrl, folders, places, monkeypatch):  # noqa: F811
    """A kártya és a bal sáv ikonja a meghajtó főoldalát nyitja, a jobb gombos menü az utoljára nézett mappát."""
    window, files, st = shared_ctrl.window, shared_ctrl.window.files_page, shared_ctrl.settings
    samsung, kingston = places[1], places[2]
    deep = os.path.join(samsung.path, "Projekt")

    def state():
        return files.pane().drive.key, files.pane().current()

    def card():
        files.drive_picker.open()
        return next(c for c in files.drive_picker.cards if c.drive.key == samsung.key)

    def side():
        return next(i for i, d in window.drive_ids.items() if d.key == samsung.key)

    def menu_pick(source):
        """A valódi menü megnyitása és az utolsó mappa kiválasztása."""
        texts = []

        def choose(menu, *_):
            row = next(a for a in menu.actions() if a.text().startswith("Utolsó mappa"))
            texts.append((row.text(), row.isEnabled()))
            return row if row.isEnabled() else None
        with monkeypatch.context() as patch:
            patch.setattr("kapocs.ablak.QMenu.exec", choose)
            window._volume_menu(source, samsung, QPoint(5, 5))
        return texts[0]
    try:
        for key in ("files/last/", "files/last_sub/"):
            st.remove(key + samsung.key)
        window.rebuild_drives(force=True)
        window.open_any_drive(kingston)
        assert menu_pick(card()) == ("Utolsó mappa megnyitása", False)          # még nincs hová visszamenni
        window.open_any_drive(samsung)
        files.pane().go(deep)
        for click in (lambda: card().click(), lambda: window.select(side())):
            window.open_any_drive(kingston)
            click()
            assert state() == (samsung.key, samsung.path)
            window.open_any_drive(kingston)                                     # a főoldal nem írta felül az utolsó mappát
            for source in (card(), window.group.button(side())):
                assert menu_pick(source) == ("Utolsó mappa megnyitása\tProjekt", True)
                assert state() == (samsung.key, deep) and not files.drive_picker.is_open()
                click()                                                         # ugyanazon a meghajtón állva is a főoldal
                assert state() == (samsung.key, samsung.path)
        files.pane().go(deep)
        assert window._restored_folder(samsung) == deep                         # indításkor ott folytatja, ahol volt
        st.setValue("files/last_sub/" + samsung.key, os.path.join(samsung.path, "törölt"))
        st.setValue("files/last/" + samsung.key, samsung.path)
        assert window.last_folder(samsung) == ""                                # a már nem létező mappát nem ajánlja
    finally:
        for drive in (samsung, kingston):
            for key in ("files/last/", "files/last_sub/"):
                st.remove(key + drive.key)
        files.drive_picker.dismiss()
        monkeypatch.undo()
        window.rebuild_drives(force=True)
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


def test_a_meghajtok_lap_fejlece(page, places, monkeypatch):  # noqa: F811
    """A lapon a cím Meghajtók, az útvonal nem látszik, jobbra az összes hely; bezárva minden visszaáll."""
    from kapocs import rendszer
    monkeypatch.setattr(rendszer, "drive_device", lambda path: None)            # a próbamappák egy lemezen is lehetnek
    page.open_drive(places[1])
    QTest.qWait(60)
    assert wait(lambda: " / " in page.crumb.space.text())
    title, free, status = page.title.text(), page.crumb.space.text(), page.status.text()
    assert "Samsung" in title and page.b_up.isEnabled()
    page.b_home.click()
    picker, total = page.drive_picker, sum(d.total for d in places)
    assert page.title.text() == "<b>Meghajtók</b>" and page.status.text() == "5 meghajtó"
    assert picker.space == (sum(d.free for d in places), total)
    assert page.free.text() == f"{meghajtovalaszto.human_size(picker.space[0])} szabad / {meghajtovalaszto.human_size(total)}"
    assert not page.crumb.mask().isEmpty() and picker.y() <= page.crumb.mapTo(page, QPoint(0, 0)).y() + 5
    assert not page.b_up.isEnabled()
    places[2].free -= 10 * GB                                                   # közben fogy a hely: a kártyák maradnak
    old = list(picker.cards)
    picker.refresh()
    assert picker.cards == old and meghajtovalaszto.human_size(picker.space[0]) in page.free.text()
    picker.close_picker()
    assert (page.title.text(), page.status.text()) == (title, status)
    assert not page.free.text()
    assert wait(lambda: page.crumb.space.text().endswith(" / " + free.split(" / ")[1]))
    assert page.crumb.mask().isEmpty() and page.b_up.isEnabled()
    page.b_home.click()
    page._focus_path()                                                          # Ctrl+L: a szerkesztő látsszon
    assert not picker.isVisible() and page.path.isVisible()
    page.crumb.end_edit()
    page.b_home.click()
    page.search.setText("jegy")                                                 # keresni a mappában lehet
    assert not picker.isVisible()
    page.search.clear()


def test_egy_kotet_csak_egyszer_szamit(monkeypatch):
    from kapocs import rendszer
    monkeypatch.setattr(rendszer, "drive_device", lambda path: "/dev/nvme0n1p2")
    home, root = Drive("~", "/home/x", "Saját mappa", True, 900, 800), Drive("/", "/", "Rendszer", True, 900, 800)
    root.device = "/dev/nvme0n1p2"
    cloud, off = Drive("gd", "/x/GD", "Google Drive", True, 2000, 1900, cloud=True), Drive("n", "/n", "NAS", False, 50, 50)
    assert meghajtovalaszto.total_space([home, root, cloud, off]) == (2700, 2900)


def test_meghajtok_gomb_a_bal_savban(shared_ctrl, folders, places, monkeypatch):  # noqa: F811
    window, st = shared_ctrl.window, shared_ctrl.settings
    files, button = window.files_page, window.drives_btn
    try:
        st.remove("opt/drive_icons")
        window.rebuild_drives(force=True)
        icons = [window.group.button(i) for i in window.drive_ids]
        assert len(icons) == 5 and all(b.isHidden() for b in icons) and not button.isHidden()     # alapból csak a Meghajtók
        window.select(window.home_index)
        button.click()
        assert window.stack.currentIndex() == window.files_index and files.drive_picker.is_open()
        assert button.isChecked() and files.title.text() == "<b>Meghajtók</b>"
        files.drive_picker.choose(places[1])
        assert files.pane().current() == folders.left and not files.drive_picker.is_open() and button.isChecked()
        st.setValue("opt/drive_icons", True)
        window.rebuild_drives(force=True)
        shown = {d.key: window.group.button(i) for i, d in window.drive_ids.items()}
        assert not any(b.isHidden() for b in shown.values()) and shown["bal"].isChecked() and not button.isChecked()
        button.click()                                                          # a listán állva a Meghajtók világít
        assert button.isChecked() and not shown["bal"].isChecked()
        files.drive_picker.close_picker()
        assert shown["bal"].isChecked()
    finally:
        files.drive_picker.dismiss()
        st.remove("opt/drive_icons")
        monkeypatch.undo()
        window.rebuild_drives(force=True)
        window.select(window.home_index)


def test_a_meghajtok_gomb_elrejtheto(shared_ctrl, folders, places, monkeypatch):  # noqa: F811
    """Csak a külön ikonok mellett rejthető el, és ha egyetlen ikon sincs, visszajön."""
    window, st = shared_ctrl.window, shared_ctrl.settings
    button = window.drives_btn

    def hidden(icons, hide):
        st.setValue("opt/drive_icons", icons)
        st.setValue("opt/hide_drives_btn", hide)
        window.rebuild_drives(force=True)
        return button.isHidden()
    try:
        st.remove("opt/hide_drives_btn")
        st.setValue("opt/drive_icons", True)
        window.rebuild_drives(force=True)
        assert not button.isHidden()                                            # alapból marad
        assert not hidden(False, True) and not hidden(True, False) and hidden(True, True)
        assert not any(window.group.button(i).isHidden() for i in window.drive_ids)
        window.select(window.home_index)
        window.show_drives()                                                    # a lista gomb nélkül is megnyílik
        assert window.files_page.drive_picker.is_open() and button.isHidden()
        window.files_page.drive_picker.choose(places[1])
        assert next(window.group.button(i) for i, d in window.drive_ids.items() if d.key == "bal").isChecked()
        kept = list(places)
        places.clear()                                                          # minden ikon eltűnt
        window.rebuild_drives()
        assert not button.isHidden()
        places.extend(kept)
        window.rebuild_drives()
        assert button.isHidden()
    finally:
        window.files_page.drive_picker.dismiss()
        st.remove("opt/drive_icons")
        st.remove("opt/hide_drives_btn")
        monkeypatch.undo()
        window.rebuild_drives(force=True)
        window.select(window.home_index)
    assert not button.isHidden()


def test_levalasztas_es_rahuzas_a_kartyan(page, places, folders, monkeypatch):  # noqa: F811
    window, picker, done, dropped = page.ctrl.window, page.drive_picker, [], []
    stick = places[3]
    stick.device = "/dev/sdy1"
    monkeypatch.setattr("kapocs.ablak.drive_device", lambda path: "/dev/sdy1")
    monkeypatch.setattr("kapocs.virusvizsgalat.stop_on", lambda ctrl, path: done.append(path))
    monkeypatch.setattr(window.external_volumes, "operate", lambda d: done.append(d.label))
    monkeypatch.setattr(window, "_drop_on_drive", lambda drive, paths: dropped.append((drive.label, paths)))
    page.b_home.click()
    assert [card.eject is not None for card in picker.cards] == [False, False, False, True, False]
    picker.cards[3].eject.click()
    assert done == [stick.path, "PENDRIVE"] and picker.isVisible()              # a kártya közben nem nyílik meg
    picker.cards[4].click()
    assert done[-1] == "KINGSTON 64" and picker.isVisible()                     # csatolás alatt a lista marad
    mime, path = QMimeData(), os.path.join(folders.left, "jegyzet.txt")
    mime.setUrls([QUrl.fromLocalFile(path)])
    act, keys = Qt.DropAction.CopyAction, Qt.KeyboardModifier.NoModifier
    card = picker.cards[2]
    card.dragEnterEvent(QDragEnterEvent(QPoint(5, 5), act, mime, Qt.MouseButton.LeftButton, keys))
    assert card._drag
    card.dropEvent(QDropEvent(QPointF(5, 5), act, mime, Qt.MouseButton.LeftButton, keys))
    assert dropped == [("Kingston", [path])] and not card._drag and not picker.cards[4].acceptDrops()
    picker.close_picker()
    opened = []
    button = meghajtovalaszto.DrivesButton(window.drives_btn.icon(), "Meghajtók", lambda: opened.append(1))
    button.dragEnterEvent(QDragEnterEvent(QPoint(5, 5), act, mime, Qt.MouseButton.LeftButton, keys))
    assert not opened and wait(lambda: opened)                                  # a gomb fölött tartva kinyílik a lista
    button.deleteLater()


def test_a_listarol_levalasztott_meghajto_utan_a_lista_marad(shared_ctrl, places, monkeypatch):  # noqa: F811
    window, files = shared_ctrl.window, shared_ctrl.window.files_page
    try:
        window.open_any_drive(places[3])
        window.rebuild_drives(force=True)
        assert files.drive.key == places[3].key
        window.show_drives()
        places.pop(3)
        window.rebuild_drives(force=True)
        assert window.stack.currentIndex() == window.files_index and files.drive_picker.is_open()
        assert files.drive.key == "~"
        window.open_any_drive(places[2])                                        # nem pipált belső lemez: nem dob ki belőle
        monkeypatch.setattr(window, "drive_list", lambda everything=False: list(places) if everything else [])
        window.rebuild_drives(force=True)
        assert window.stack.currentIndex() == window.files_index and files.drive.key == places[2].key
    finally:
        files.drive_picker.dismiss()
        monkeypatch.undo()
        window.rebuild_drives(force=True)
        window.select(window.home_index)


def test_kulon_ikonok_kapcsoloja(shared_ctrl):
    from kapocs.beallitasok import SettingsDialog
    dialog = SettingsDialog(shared_ctrl)
    try:
        assert not dialog.drive_icons.isChecked()
        item = dialog.drive_list.item(0)
        item.setCheckState(Qt.CheckState.Unchecked)
        assert not dialog.drive_icons.isChecked()
        item.setCheckState(Qt.CheckState.Checked)                               # akit kipipálnak, annak az ikonja látsszon
        assert dialog.drive_icons.isChecked()
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_a_gomb_elrejtesenek_pipaja(shared_ctrl, monkeypatch):
    """A pipa csak a külön ikonokkal együtt él, a mentés megjegyzi, és angolul, németül is megvan a szövege."""
    from kapocs import beallitasok, nyelv
    st = shared_ctrl.settings
    dialog = beallitasok.SettingsDialog(shared_ctrl)
    try:
        box = dialog.hide_drives_btn
        assert not box.isChecked() and not box.isEnabled()
        dialog.drive_icons.setChecked(True)
        assert box.isEnabled()
        box.setChecked(True)
        folder = os.path.dirname(nyelv.__file__)
        for code in ("en", "de"):
            with open(os.path.join(folder, f"ui_{code}.json"), encoding="utf-8") as f:
                texts = json.load(f)
            assert texts[box.text()] != box.text() and texts[box.toolTip()] != box.toolTip()
        dialog.accept()
        assert shared_ctrl.opt("hide_drives_btn", False) and shared_ctrl.opt("drive_icons", False)
    finally:
        dialog.reject()
        dialog.deleteLater()
        st.remove("opt/drive_icons")
        st.remove("opt/hide_drives_btn")
        shared_ctrl.window.rebuild_drives(force=True)
