"""Külső eszközök akkuja: a kernel listájából (sysfs) olvasva, a gép saját akkuja nélkül."""
import os


def _dev(root, name, **files):
    d = os.path.join(root, name)
    os.makedirs(d)
    for k, v in files.items():
        with open(os.path.join(d, k), "w") as f:
            f.write(str(v))


def test_kulso_eszkozok_sysfs(tmp, monkeypatch):
    from kapocs import rendszer as r
    _dev(tmp, "hidpp_battery_0", scope="Device", model_name="MX Keys S", capacity=45, status="Discharging")
    _dev(tmp, "hidpp_battery_1", scope="Device", model_name="MX Master 3S", capacity_level="Full", status="Full")
    _dev(tmp, "BAT0", scope="System", capacity=80)
    _dev(tmp, "regi", scope="Device", model_name="Régi egér", capacity=50, present=0)
    monkeypatch.setattr(r, "SYSFS_PS", tmp)
    monkeypatch.setattr(r, "_upower_devices", lambda: None)
    devs = {d["name"]: d for d in r.peripheral_batteries()}
    assert set(devs) == {"MX Keys S", "MX Master 3S"}
    assert devs["MX Keys S"]["pct"] == 45 and devs["MX Keys S"]["kind"] == "keyboard"
    assert devs["MX Master 3S"]["pct"] == 100 and devs["MX Master 3S"]["kind"] == "mouse"


def test_ikon_a_nevbol():
    from kapocs.rendszer import guess_kind
    assert guess_kind("WH-1000XM5") == "headphones"
    assert guess_kind("DualSense Wireless Controller") == "gamepad-2"
    assert guess_kind("Valami eszköz") == "bluetooth"
