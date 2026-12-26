"""A csatolt Google Drive az FTP / NAS oldal helyei és gyors elérése között."""
import os

import pytest

from kapocs import ftp_oldal
from kapocs.ftp import mount_point
from kapocs.meghajtok import Drive


def _cloud(path, label="Google Drive"):
    return Drive(str(path), str(path), label, True, cloud=True)


@pytest.fixture
def make(app, shared_ctrl, monkeypatch, tmp_path):
    pages, found = [], []
    monkeypatch.setattr(ftp_oldal, "cloud_drives", lambda: list(found))

    def build(*drives):
        found[:] = drives
        page = ftp_oldal.FtpPage(shared_ctrl, servers_file=str(tmp_path / "s.json"), mount_root=str(tmp_path / "m"))
        page.resize(1300, 800)
        page.show()
        page.set_dual(True, save=False)
        page.set_quick(True)
        app.processEvents()
        pages.append(page)
        return page, found
    yield build
    for page in pages:
        page.hide()
        page.deleteLater()


def test_drive_a_helyek_kozott(make, app, tmp_path):
    drive = tmp_path / "GoogleDrive"
    (drive / "Képek").mkdir(parents=True)
    page, _found = make(_cloud(drive))
    for panel in (page.local, page.remote):
        assert ("☁ Google Drive", str(drive), str(drive)) in panel._place_list
    button = page.quick.buttons["gdrive"]
    assert button.isVisible() and button.text().strip() == "Google Drive"
    button.click()
    assert page.remote.current() == str(drive) and page.remote.places.currentText() == "☁ Google Drive"
    assert button.isChecked() and "Google Drive" in page.remote.title.text()
    page.remote.go(str(drive / "Képek"))
    app.processEvents()
    assert button.isChecked()
    page.remote.go(str(tmp_path))                                    # a Drive gyökerénél feljebb nem lép
    assert page.remote.current() == str(drive)


def test_drive_nelkul_nincs_sor_es_kesobb_megjelenik(make, app, tmp_path):
    page, found = make()
    assert page.quick.buttons["gdrive"].isHidden()
    page._clouds_again()
    assert page.quick.buttons["gdrive"].isHidden()
    (tmp_path / "GoogleDrive").mkdir()
    found.append(_cloud(tmp_path / "GoogleDrive"))                   # a háttérszál közben megtalálta
    page._clouds_again()
    assert page.quick.buttons["gdrive"].isVisible()
    found.clear()
    page._clouds_again()
    assert page.quick.buttons["gdrive"].isHidden()


def test_a_kapocs_sajat_szervere_nem_felho(make, tmp_path):
    server = dict(id="sz1", name="NAS", proto="sftp", host="h", port=22, user="u", path="")
    own = mount_point(server, str(tmp_path / "m"))
    os.makedirs(own)
    os.makedirs(tmp_path / "OneDrive")
    page, _found = make(_cloud(own, "NAS"), _cloud(tmp_path / "OneDrive", "OneDrive"))
    names = [name for name, _path, _root in page.local._place_list if name.startswith("☁")]
    assert names == ["☁ OneDrive"] and page.quick.buttons["gdrive"].isHidden()


def test_ket_fiok_menubol(make, monkeypatch, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    page, _found = make(_cloud(a, "Google Drive (egy)"), _cloud(b, "Google Drive (ketto)"))
    entries = []
    monkeypatch.setattr(page, "_popup", lambda key, rows: entries.extend(rows))
    page.quick.buttons["gdrive"].click()
    assert [name for name, _go in entries] == ["Google Drive (egy)", "Google Drive (ketto)"]
    entries[1][1]()
    assert page.remote.current() == str(b) and page.quick.buttons["gdrive"].isChecked()
