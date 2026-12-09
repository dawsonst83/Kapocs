"""Google Drive (KDE kio-gdrive + kio-fuse): felismerés és ki/bekapcsolás."""
import os


def test_dbus_valasz_ertelmezese(app):
    from kapocs.fajlkezelo import _parse_dbus_path
    assert _parse_dbus_path("('/run/user/1000/kio-fuse-AbC/gdrive',)\n") == "/run/user/1000/kio-fuse-AbC/gdrive"
    assert _parse_dbus_path("/run/user/1000/kio-fuse-AbC/gdrive\n") == "/run/user/1000/kio-fuse-AbC/gdrive"
    assert _parse_dbus_path("Error: org.freedesktop.DBus.Error.ServiceUnknown") == ""
    assert _parse_dbus_path("") == ""


def test_fiokok_meghajtokent(app, tmp):
    from kapocs.fajlkezelo import gdrive_drives_from
    for n in ("pezo@gmail.com", "New account"):
        os.makedirs(os.path.join(tmp, n))
    d, = gdrive_drives_from(tmp)
    assert (d.key, d.label, d.letter, d.cloud) == ("gdrive:/pezo@gmail.com", "Google Drive", "G", True)
    assert d.path == os.path.join(tmp, "pezo@gmail.com")
    assert "gdrive:/pezo@gmail.com" in d.describe()
    os.makedirs(os.path.join(tmp, "masik@gmail.com"))
    labels = [x.label for x in gdrive_drives_from(tmp)]
    assert labels == ["Google Drive (masik)", "Google Drive (pezo)"]
    assert gdrive_drives_from("") == []


def test_alapbol_kikapcsolva(app):
    from PyQt6.QtCore import QSettings
    from kapocs.common import APP_ID
    from kapocs.fajlkezelo import cloud_drives
    QSettings(APP_ID, APP_ID).remove("opt/gdrive")
    assert cloud_drives() == []


def test_bekapcsolva_kio_fuse_nelkul(app):
    """Bekapcsolva, de kio-fuse nélkül: üres lista, nem hibázik és nem akad meg."""
    from PyQt6.QtCore import QSettings
    from kapocs.common import APP_ID
    from kapocs.fajlkezelo import cloud_drives
    QSettings(APP_ID, APP_ID).setValue("opt/gdrive", True)
    try:
        assert isinstance(cloud_drives(wait=5), list)
    finally:
        QSettings(APP_ID, APP_ID).remove("opt/gdrive")
