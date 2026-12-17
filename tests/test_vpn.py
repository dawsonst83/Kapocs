import base64
import os

import pytest


def config():
    key = base64.b64encode(os.urandom(32)).decode()
    return f"""[Interface]
Address = 10.1.2.3/32, fd00::1/128
PrivateKey = {key}
DNS = 10.0.0.1, 10.0.0.2
PostUp = ignored
[Peer]
PublicKey = {key}
AllowedIPs = 0.0.0.0/0, ::/0
Endpoint = vpn.example.org:443
"""


def test_profile():
    from kapocs.vpn_worker import profile
    host, port, lines = profile(config())
    assert (host, port) == ("vpn.example.org", 443)
    assert "DNS = 10.0.0.1" in lines and "Address = 10.1.2.3/32" in lines
    assert "ignored" not in str(lines)
    for bad in ("", config().replace("PrivateKey = ", "PrivateKey = !"),
                config().replace("0.0.0.0/0", "10.0.0.0/8"), config()+"[Socks5]\n"):
        with pytest.raises(Exception):
            profile(bad)


def test_settings(shared_ctrl, tmp_path):
    from PyQt6.QtCore import QPoint
    from PyQt6.QtTest import QTest
    from kapocs.vpn import PROFILE_KEY
    from kapocs.beallitasok import SettingsDialog, export_settings
    ctrl = shared_ctrl
    path = tmp_path / "vpn.conf"
    path.write_text(config())
    form = SettingsDialog(ctrl, None, "vpn")
    form.resize(900, 500)
    form.show()
    assert form.tabs.currentIndex() == form.TABS.index("send")               # már nem külön lap
    assert "VPN" not in [form.tabs.tabText(i) for i in range(form.tabs.count())]
    assert form.tabs.count() == len(form.TABS)
    QTest.qWait(150)
    view = form.tabs.currentWidget().viewport()
    assert 0 <= form.vpn_box.mapTo(view, QPoint(0, 0)).y() < view.height() / 2       # oda is görgetett
    form.vpn_path.setText(str(path))
    form.accept()
    assert ctrl.settings.value(PROFILE_KEY) == str(path)
    out = tmp_path / "export.json"
    export_settings(ctrl.settings, str(out))
    assert "vpn.conf" not in out.read_text()
    ctrl.settings.remove(PROFILE_KEY)


def test_download_warning(app, monkeypatch):
    from kapocs.vpn import VpnWindow, QMessageBox
    w = VpnWindow()
    w.show()
    w.downloads.add(1)
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.No)
    assert not w.close()
    w.downloads.clear()
    assert w.close()


def test_bookmarks_menu(app, tmp_path):
    from kapocs.kezdolap_web import WebCard, new_webcard
    from PyQt6.QtCore import QSettings, Qt
    settings = QSettings(str(tmp_path / "card.ini"), QSettings.Format.IniFormat)
    card = WebCard(new_webcard("https://example.org"), settings=settings)
    assert card.tabs.cornerWidget(Qt.Corner.TopRightCorner) is None
    card._set_bookmark("https://example.org", "Próba")
    for _ in range(3):
        card._fill_menu()
        actions = card.menu_btn.menu().actions()
        labels = [a.text() for a in actions]
        i = labels.index("Könyvjelzők")
        assert labels[i+1] == "Megnyitás a böngészőben"
        assert actions[i].menu().actions()[-1].text() == "Próba"
    card.shutdown()
    card.deleteLater()


def test_folder_edit(app, tmp_path):
    from kapocs.kezdolap_web import WebCard, new_webcard
    from PyQt6.QtCore import QSettings
    from PyQt6.QtWidgets import QMenu
    settings = QSettings(str(tmp_path / "folder.ini"), QSettings.Format.IniFormat)
    card = WebCard(new_webcard("https://example.org"), settings=settings)
    url = "https://example.org/"
    card._set_bookmark(url, "Régi")
    card.bookmarks.save(url, url, "Új", "Hírek/Itthon")
    menu = QMenu(card)
    card.bookmarks.menu(menu)
    assert menu.actions()[-1].text() == "Hírek"
    sub = menu.actions()[-1].menu().actions()[0].menu()
    assert sub.actions()[0].text() == "Új"
    card._set_bookmark(url, None)
    assert not card._bookmarks() and not card.bookmarks.folders()
    card.shutdown()
    card.deleteLater()
