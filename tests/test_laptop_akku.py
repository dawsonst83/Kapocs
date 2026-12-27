"""A laptop saját akkumulátora a Kezdőlap felső sorában: kiolvasás a kernel listájából, kijelzés, töltő be- és kihúzása."""
import os
import shutil
import subprocess
import sys
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOUSE = dict(name="MX Master 3S", kind="mouse", pct=70, charging=False, full=False)


def put(root, name, **files):
    folder = os.path.join(root, name)
    os.makedirs(folder, exist_ok=True)
    for key, value in files.items():
        with open(os.path.join(folder, key), "w", encoding="utf-8") as f:
            f.write(f"{value}\n")


@pytest.fixture
def power(tmp, monkeypatch):
    from kapocs import rendszer
    monkeypatch.setattr(rendszer, "SYSFS_PS", tmp)
    return tmp


def dell(root, pct, status, online):
    """Ahogy egy Dell laptop a Linux alatt látszik: BAT0 (scope nélkül), hálózati táp és USB-C aljzat."""
    put(root, "AC", type="Mains", online=online)
    put(root, "BAT0", type="Battery", present=1, capacity=pct, status=status, charge_full=3500000,
        charge_now=35000 * pct, manufacturer="BYD", model_name="DELL 0ABCD12")
    put(root, "ucsi-source-psy-USBC000:001", type="USB", scope="Unknown", online=0)


def test_dell_akkuja(power):
    from kapocs.rendszer import laptop_battery
    dell(power, 78, "Discharging", 0)
    assert laptop_battery() == dict(name="Laptop", kind="laptop", pct=78, charging=False, full=False, plugged=False)
    dell(power, 79, "Charging", 1)
    assert laptop_battery() == dict(name="Laptop", kind="laptop", pct=79, charging=True, full=False, plugged=True)
    dell(power, 80, "Not charging", 1)                       # a Dell töltési határánál
    assert laptop_battery() == dict(name="Laptop", kind="laptop", pct=80, charging=False, full=False, plugged=True)
    dell(power, 100, "Full", 1)
    assert laptop_battery()["full"] and laptop_battery()["plugged"]


def test_asztali_gepen_nincs(power, monkeypatch):
    from kapocs import rendszer
    assert rendszer.laptop_battery() is None                 # üres lista
    put(power, "AC", type="Mains", online=1)
    put(power, "hidpp_battery_0", type="Battery", scope="Device", capacity=45, status="Discharging")
    put(power, "BAT1", type="Battery", present=0, capacity=0)
    assert rendszer.laptop_battery() is None                 # az egér akkuja és az üres akkuhely nem laptop
    monkeypatch.setattr(rendszer, "SYSFS_PS", os.path.join(power, "nincs"))
    assert rendszer.laptop_battery() is None


def test_ket_akku_es_hianyos_adat(power):
    from kapocs.rendszer import laptop_battery
    put(power, "BAT0", type="Battery", scope="System", capacity=100, energy_full=20000000, status="Not charging")
    put(power, "BAT1", type="Battery", scope="System", capacity=40, energy_full=60000000, status="Discharging")
    assert laptop_battery()["pct"] == 55 and not laptop_battery()["plugged"]      # a nagyobb többet számít
    os.remove(os.path.join(power, "BAT1", "energy_full"))
    assert laptop_battery()["pct"] == 70                     # méret nélkül sima átlag
    shutil.rmtree(os.path.join(power, "BAT1"))
    put(power, "BAT0", capacity="", capacity_level="Low", status="Discharging")
    assert laptop_battery()["pct"] == 20
    put(power, "BAT0", capacity_level="Unknown")
    assert laptop_battery() is None                          # százalék nélkül inkább semmi


def test_kulso_eszkozok_kozott_nincs(power, monkeypatch):
    from kapocs import rendszer
    dell(power, 60, "Discharging", 0)
    put(power, "hidpp_battery_0", type="Battery", scope="Device", model_name="MX Master 3S", capacity=70)
    monkeypatch.setattr(rendszer, "_upower_devices", lambda: None)
    assert [d["name"] for d in rendszer.peripheral_batteries()] == ["MX Master 3S"]


@pytest.fixture
def home(shared_ctrl, app):
    page = shared_ctrl.window.home_page
    page._laptop_done(None)
    page._periph_done([], kdc_devs=[])
    page.power_watch = True                                  # a gép valódi jelzéseire ne iratkozzon fel
    yield page
    page._laptop_done(None)
    page._periph_done([], kdc_devs=[])
    page.power_watch = False


def battery(pct, **changes):
    return dict(dict(name="Laptop", kind="laptop", pct=pct, charging=False, full=False, plugged=False), **changes)


def test_kijelzes(home, shared_ctrl, monkeypatch):
    phone = dict(id="a", name="Pixel 8", type="smartphone", charge=76, charging=False)
    home._periph_done([MOUSE], kdc_devs=[phone])
    home.periph_busy = True
    home._laptop_done(battery(78))
    assert [d["name"] for d in home.periph_last] == ["Laptop", "MX Master 3S", "Pixel 8"]      # elöl a laptop
    assert [c.text.text() for row in home.periph_groups for c in row][0].count("78%") == 1
    assert home.periph_busy                                  # a külső eszközök lekérdezése közben sem indul még egy
    chip = home.periph_chips["Laptop"]
    assert "Laptop" in chip.text.text() and chip.bar.value() == 78 and not chip.icon.pixmap().isNull()
    assert not chip.isHidden() and not home.periph_panel.isHidden() and chip.toolTip() == "Laptop: 78%"
    home._laptop_done(battery(79, charging=True, plugged=True))
    assert "⚡" in chip.text.text() and chip.toolTip() == "Laptop: 79% – tölt"
    home._laptop_done(battery(80, plugged=True))
    assert "⚡" not in chip.text.text() and "hálózatról megy" in chip.toolTip()
    home._periph_done([MOUSE], kdc_devs=[phone])             # a percenkénti lekérdezés nem tünteti el és nem kettőzi
    assert [d["name"] for d in home.periph_last] == ["Laptop", "MX Master 3S", "Pixel 8"]
    home._laptop_done(None)
    assert "Laptop" not in home.periph_chips and list(home.periph_chips) == ["MX Master 3S", "Pixel 8"]


def test_lemeruloben_egyszer_szol(home, shared_ctrl, monkeypatch):
    notes = []
    monkeypatch.setattr(shared_ctrl, "_notify", lambda title, *_: notes.append(title))
    for pct in (16, 15, 14, 13):
        home._laptop_done(battery(pct))
    assert notes == ["Laptop: 15%"]
    home._laptop_done(battery(13, charging=True, plugged=True))
    home._laptop_done(battery(12))
    assert notes == ["Laptop: 15%", "Laptop: 12%"]


def test_a_solaarra_nem_var(home, app, monkeypatch):
    """A Logitech-eszközök lekérdezése akár fél perc: a laptop százaléka addig is kint van."""
    from PyQt6.QtTest import QTest
    from kapocs import kezdolap
    gate = threading.Event()
    monkeypatch.setattr(kezdolap, "laptop_battery", lambda: battery(64))
    monkeypatch.setattr(kezdolap, "peripheral_batteries", lambda: gate.wait(20) and [MOUSE])
    home.periph_busy = False
    home.refresh_periph()
    try:
        for _ in range(400):
            if "Laptop" in home.periph_chips:
                break
            QTest.qWait(10)
        assert list(home.periph_chips) == ["Laptop"]
    finally:
        gate.set()
    for _ in range(400):
        if "MX Master 3S" in home.periph_chips:
            break
        QTest.qWait(10)
    assert list(home.periph_chips) == ["Laptop", "MX Master 3S"]


SIGNAL = """
import os, sys, time
sys.path[:0] = [%r, %r]
import conftest
import test_laptop_akku as T
from PyQt6.QtWidgets import QApplication
from PyQt6.QtDBus import QDBusConnection, QDBusMessage
app = QApplication(["kapocs"])
from kapocs import kezdolap, rendszer
root = rendszer.SYSFS_PS = sys.argv[1]
kezdolap.peripheral_batteries = lambda: []
from kapocs.main import Controller
Controller._notify = lambda *a, **k: None
T.dell(root, 50, "Discharging", 0)
other = QDBusConnection.connectToBus(os.environ["DBUS_SYSTEM_BUS_ADDRESS"], "upower")
assert other.registerService("org.freedesktop.UPower")
home = Controller(app).window.home_page
home.periph_timer.stop()                                    # a percenkénti lekérdezés ne segítsen
def until(ready):
    end = time.monotonic() + 30
    while not ready() and time.monotonic() < end:
        app.processEvents()
        time.sleep(.005)
def text():
    return home.periph_chips["Laptop"].toolTip() if "Laptop" in home.periph_chips else ""
def send(**changed):
    note = QDBusMessage.createSignal("/org/freedesktop/UPower/devices/DisplayDevice",
                                     "org.freedesktop.DBus.Properties", "PropertiesChanged")
    note.setArguments(["org.freedesktop.UPower.Device", changed, []])
    assert other.send(note)
until(text)
print(text(), flush=True)
T.dell(root, 51, "Charging", 1)
send(State=1)
until(lambda: "51" in text())
print(text(), flush=True)
T.dell(root, 52, "Charging", 1)
send(EnergyRate=12.5)                                       # ez gyakran jön, de a kijelzést nem érinti
end = time.monotonic() + .5
until(lambda: time.monotonic() > end)
print(text(), flush=True)
os._exit(0)
""" % (ROOT, os.path.join(ROOT, "tests"))


@pytest.mark.skipif(not shutil.which("dbus-run-session"), reason="nincs dbus-run-session")
def test_tolto_jelzesre_azonnal(tmp_path):
    """Valódi D-Buszon, a saját buszon: a töltő bedugása nem vár a következő percre."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_") and k != "KAPOCS_RESZ"}
    env.update(TMPDIR=str(tmp_path), QT_QPA_PLATFORM="offscreen")
    (tmp_path / "power").mkdir()
    run = subprocess.run(["dbus-run-session", "--", "sh", "-c", 'DBUS_SYSTEM_BUS_ADDRESS=$DBUS_SESSION_BUS_ADDRESS '
                          'exec "$0" -c "$1" "$2"', sys.executable, SIGNAL, str(tmp_path / "power")],
                         cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert run.stdout.splitlines()[-3:] == ["Laptop: 50%", "Laptop: 51% – tölt", "Laptop: 51% – tölt"], run.stderr
