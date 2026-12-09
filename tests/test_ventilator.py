"""Ventilátorok: alaplapi csatlakozók a /sys/class/hwmon alól, alapértelmezett párosítás, kiírás."""
import os


def _chip(root, n, name, fans, labels=None):
    d = os.path.join(root, f"hwmon{n}")
    os.makedirs(d)
    open(os.path.join(d, "name"), "w").write(name + "\n")
    for i, rpm in fans.items():
        open(os.path.join(d, f"fan{i}_input"), "w").write(f"{rpm}\n")
    for i, lbl in (labels or {}).items():
        open(os.path.join(d, f"fan{i}_label"), "w").write(lbl + "\n")


def test_alaplapi_ventilatorok(tmp):
    from kapocs.rendszer import board_fans, guess_cpu_fan
    _chip(tmp, 0, "acpi_fan", {1: 0})
    _chip(tmp, 5, "it8696_a0060607", {1: 874, 2: 866, 3: 0, 10: 5, 5: 1979})
    _chip(tmp, 9, "amdgpu", {1: 1500})                       # a videókártyáé nem alaplapi
    fans = board_fans(tmp)
    assert [f["key"] for f in fans] == ["it8696_a0060607/fan1", "it8696_a0060607/fan2", "it8696_a0060607/fan3",
                                         "it8696_a0060607/fan5", "it8696_a0060607/fan10"]
    assert fans[0]["rpm"] == 874 and fans[0]["label"] == "fan1"
    assert guess_cpu_fan(fans) == "it8696_a0060607/fan1"


def test_cpu_felirat_elonyben(tmp):
    from kapocs.rendszer import board_fans, guess_cpu_fan
    _chip(tmp, 1, "nct6799", {1: 700, 2: 1200}, labels={2: "CPU_FAN"})
    assert guess_cpu_fan(board_fans(tmp)) == "nct6799/fan2"


def test_beallitas_es_kiiras(app):
    from kapocs.common import QSettings
    from kapocs.rendszer import fan_choice, rpm_text
    st = QSettings("kapocs-teszt-ventilator", "x")
    st.clear()
    fans = [dict(key="c/fan1", label="fan1", rpm=874), dict(key="c/fan2", label="fan2", rpm=866),
            dict(key="c/fan3", label="fan3", rpm=0), dict(key="c/fan5", label="fan5", rpm=1979)]
    cpu, case = fan_choice(st, fans)
    assert cpu == "c/fan1" and case == ["c/fan2", "c/fan5"]          # ami forog, és nem a CPU-é
    st.setValue("fans/cpu", "-")
    st.setValue("fans/case", '["c/fan5"]')
    assert fan_choice(st, fans) == ("-", ["c/fan5"])
    assert rpm_text([874]) == "RPM: 874"
    assert rpm_text([866, 1979]) == "RPM: 866 / 1 979"
    assert rpm_text([None]) == ""
    st.clear()


def test_nvidia_nelkul_nincs_hiba(monkeypatch):
    import kapocs.rendszer as R

    def nincs(*a, **k):
        raise OSError("libnvidia-ml.so.1: cannot open shared object file")
    monkeypatch.setattr(R._ctypes, "CDLL", nincs)   # NVIDIA-meghajtó nélküli gépet utánoz (bárhol fut)
    f = R._NvmlFan()                    # csendben „nem elérhető”, nincs kivétel
    assert f.ok is False and f.rpm() is None


def test_processzor_orajel(tmp):
    from kapocs.rendszer import cpu_freq, fmt_ghz
    for i, khz in enumerate((4800000, 4200000, 1200000, 1800000)):
        d = os.path.join(tmp, f"cpu{i}", "cpufreq")
        os.makedirs(d)
        open(os.path.join(d, "scaling_cur_freq"), "w").write(f"{khz}\n")
    os.makedirs(os.path.join(tmp, "cpufreq"))                 # nem mag: kimarad
    assert cpu_freq(tmp) == 3.0
    assert fmt_ghz(3.0) == "3,0 GHz"
    assert cpu_freq(os.path.join(tmp, "nincs")) is None


def test_eszkozok_akkuja_busctl(monkeypatch):
    """A Logitech-eszközök akkuja a UPowerből (busctl --json), ahogy a KDE akkujelzője is látja."""
    import kapocs.lemezallapot as L
    from kapocs.rendszer import peripheral_batteries

    def v(t, d):
        return {"type": t, "data": d}
    devs = {
        "/org/freedesktop/UPower/devices/battery_BAT0": {"Type": v("u", 2), "PowerSupply": v("b", True),
                                                          "Model": v("s", "Laptop"), "Percentage": v("d", 80.0)},
        "/org/freedesktop/UPower/devices/keyboard_hidpp_1": {"Type": v("u", 6), "PowerSupply": v("b", False),
                                                             "IsPresent": v("b", True), "Model": v("s", "MX Keys S"),
                                                             "Percentage": v("d", 45.0), "State": v("u", 2)},
        "/org/freedesktop/UPower/devices/mouse_hidpp_2": {"Type": v("u", 5), "PowerSupply": v("b", False),
                                                          "IsPresent": v("b", True), "Model": v("s", "MX Master 3S"),
                                                          "Percentage": v("d", 100.0), "State": v("u", 4)},
    }

    def busctl(*args, timeout=8):
        if "EnumerateDevices" in args:
            return {"type": "ao", "data": [list(devs)]}
        if "GetAll" in args:
            return {"type": "a{sv}", "data": [devs[args[2]]]}
        return None
    monkeypatch.setattr(L, "_busctl", busctl)
    got = {d["name"]: d for d in peripheral_batteries()}
    assert set(got) == {"MX Keys S", "MX Master 3S"}
    assert got["MX Keys S"]["pct"] == 45 and got["MX Keys S"]["kind"] == "keyboard"
    assert got["MX Master 3S"]["full"] and got["MX Master 3S"]["kind"] == "mouse"


SOLAAR = """Bolt Receiver
  Device path  : /dev/hidraw3
  1: MX Keys S
     Kind         : keyboard
         8: UNIFIED BATTERY        {1004} V3
            Battery: 45%, BatteryStatus.DISCHARGING.
         9: REPROG CONTROLS V4     {1B04} V5
         1: Brightness Up             , default: Brightness Up               => Brightness Up
     Battery: 45%, BatteryStatus.DISCHARGING.
  2: MX Master 3S
     Kind         : mouse
         8: UNIFIED BATTERY        {1004} V3
            Battery: 100%, BatteryStatus.RECHARGING.
     Battery: 100%, BatteryStatus.RECHARGING.
  3: Régi egér
     Kind         : mouse
     Battery: N/A
"""


def test_solaar_kimenet():
    from kapocs.rendszer import parse_solaar
    got = parse_solaar(SOLAAR)
    assert [(d["name"], d["kind"], d["pct"], d["charging"]) for d in got] == [
        ("MX Keys S", "keyboard", 45, False), ("MX Master 3S", "mouse", 100, True)]
