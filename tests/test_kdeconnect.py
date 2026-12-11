"""KDE Connect: a név, akku, értesítések kiolvasása D-Bus-on (ál-szolgáltatással, saját buszon)."""
import json
import os
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))


@pytest.mark.skipif(not shutil.which("dbus-run-session"), reason="nincs dbus-run-session")
def test_kdeconnect_adatok():
    script = (f'"{sys.executable}" "{HERE}/kdc_fake_service.py" & sleep 2; '
              f'"{sys.executable}" "{HERE}/kdc_probe.py"; kill %1')
    out = subprocess.run(["dbus-run-session", "--", "bash", "-c", script], capture_output=True,
                         text=True, timeout=60).stdout
    line = [ln for ln in out.splitlines() if ln.startswith("{")][-1]
    data = json.loads(line)
    assert data["available"]
    d = data["devices"][0]
    assert d["name"] == "Galaxy Tab S9" and d["type"] == "tablet"
    assert d["charge"] == 64 and d["charging"] is False and d["notifications"] == 2
    assert d["signal"] is None and d["net"] == ""          # nincs térerő-szolgáltatás: üres, nem hibaszöveg


@pytest.mark.skipif(not shutil.which("dbus-run-session"), reason="nincs dbus-run-session")
def test_kdeconnect_media_valasz_sftp_foto(tmp_path):
    script = (f'"{sys.executable}" "{HERE}/kdc_fake_service.py" & sleep 2; '
              f'"{sys.executable}" "{HERE}/kdc_probe_actions.py"; sleep 0.3; kill %1')
    env = dict(os.environ, KDC_FAKE_MOUNT=str(tmp_path / "mnt"))
    out = subprocess.run(["dbus-run-session", "--", "bash", "-c", script], capture_output=True,
                         text=True, timeout=60, env=env).stdout
    data = json.loads([ln for ln in out.splitlines() if ln.startswith("{")][-1])
    assert data["media"] == dict(player="Spotify", title="Ha minden kötél szakad", artist="Halott Pénz",
                                 playing=True, volume=60)
    note = [n for n in data["notes"] if n["id"] == "n2"][0]
    assert note["reply"] == "r-42" and note["app"] == "Viber"
    assert data["sftp"] is True and data["photo"] is True
    assert "ACTION Next" in out and "ACTION rm -rf" not in out
    assert "VOLUME 35" in out and data["volume_after"] == 35
    assert "REPLY r-42 Igen, 7-re" in out and data["reply_ok"] is True
    assert data["before_mount"] is False and "MOUNT" in out
    st = data["after_mount"]
    assert st["mounted"] and st["point"] == str(tmp_path / "mnt")
    assert st["dirs"] == {str(tmp_path / "mnt") + "/storage/emulated/0": "Belső tárhely"}
    assert "PHOTO /tmp/kép 1.jpg" in out
    assert "SHARE file:///tmp/a.jpg" in out and "SHARE file:///tmp/b.jpg" in out   # visszalépés fájlonként


def test_bool_nem_szam_es_bezart_lejatszo():
    from kapocs.kdeconnect import battery_level, network_text, kdc_summary
    assert battery_level(True) == "green"                    # nem „1%”
    assert network_text(dict(signal=True, net="4G")) == ""
    assert kdc_summary(dict(charge=True, signal=True, net="4G", notifications=None)) == ""
