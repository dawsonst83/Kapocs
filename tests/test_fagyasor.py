"""Fagyásőr: a lefagyott felület helye a naplóba kerül, a program fut tovább, téves bejegyzés nincs."""
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PyQt6.QtTest import QTest

from kapocs import fagyasor
from kapocs.common import APP_VERSION
from kapocs.fagyasor import Fagyasor

ROOT = Path(__file__).resolve().parent.parent
FAST = dict(LIMIT=1, BEAT=.2, QUIET_BEAT=.6, EXTRA=1.5)
# Külön folyamat, mert valóban lefagy; közben háttérszálak dolgoznak, mint egy másolásnál.
PROGRAM = """
import ctypes, json, sys, threading, time
from PyQt6.QtCore import QCoreApplication, QTimer
from kapocs import fagyasor
log, mode, seconds = sys.argv[1], sys.argv[2], float(sys.argv[3])
for name, value in json.loads(sys.argv[4]).items():
    setattr(fagyasor, name, value)
app = QCoreApplication(sys.argv)
guard = fagyasor.start(log)

def dolgozo_szal():
    while True:
        json.loads(json.dumps(list(range(50))))
        time.sleep(.001)

def beragadt_fuggveny():
    print("fagy", flush=True)
    if mode == "elengedve":
        time.sleep(seconds)
    else:                                  # a PyDLL hívás közben fogja a GIL-t
        ctypes.PyDLL(None).usleep(int(seconds * 1e6))
    print("tovabb", flush=True)
    QTimer.singleShot(2000, app.quit)

for _ in range(3):
    threading.Thread(target=dolgozo_szal, name="dolgozo", daemon=True).start()
if mode == "fut":
    QTimer.singleShot(500, lambda: print("fut", flush=True))
    QTimer.singleShot(int(seconds * 1000), app.quit)
else:
    QTimer.singleShot(500, beragadt_fuggveny)
app.exec()
guard.stop()
print("kilepett", flush=True)
"""


def launch(log, mode, seconds, **more):
    import json
    return subprocess.Popen([sys.executable, "-c", PROGRAM, str(log), mode, str(seconds), json.dumps(FAST | more)],
                            cwd=ROOT, stdout=subprocess.PIPE, text=True)


@pytest.fixture
def log(tmp_path):
    return tmp_path / "hibanaplo.txt"


@pytest.fixture
def guard(app, log, monkeypatch):
    for name, value in FAST.items():
        monkeypatch.setattr(fagyasor, name, value)
    log.write_text("régi sor\n", encoding="utf-8")
    made = Fagyasor(str(log))
    QTest.qWait(300)                       # az első jelzés után már a rendes türelmi idő él
    yield made
    made.stop()


def text(log):
    return log.read_text(encoding="utf-8")


# ---------------------------------------------------------------- valódi fagyás
@pytest.mark.parametrize("mode", ["elengedve", "fogva"])
def test_fagyas_helye_a_naploba_kerul_es_a_program_fut_tovabb(log, mode):
    process = launch(log, mode, 4)
    out, _ = process.communicate(timeout=60)
    assert process.returncode == 0 and out.split() == ["fagy", "tovabb", "kilepett"]
    found = text(log)
    assert found.count("FAGYÁS") == 1 and "Timeout" not in found
    assert re.search(rf"^=== \d{{4}}-\d\d-\d\d \d\d:\d\d:\d\d – Kapocs {re.escape(APP_VERSION)} – FAGYÁS", found, re.M)
    assert "in beragadt_fuggveny" in found and "dolgozo_szal" in found
    length = int(re.search(r"vége, kb\. (\d+) másodpercig tartott, a Kapocs fut tovább", found)[1])
    assert 4 <= length <= 6


@pytest.mark.parametrize("mode", ["elengedve", "fogva"])
def test_magahoz_nem_tero_program_naploja(app, log, mode):
    """Kilövik a lefagyott programot: a naplóban már benne van a helye, a következő indulás pedig megnevezi."""
    process = launch(log, mode, 60)
    try:
        assert process.stdout.readline() == "fagy\n"
        end = time.monotonic() + 20
        while "beragadt_fuggveny" not in (text(log) if log.exists() else "") and time.monotonic() < end:
            time.sleep(.1)
        time.sleep(.3)
        assert process.poll() is None                          # a kiírás után is él
    finally:
        process.kill()
        process.communicate()
    assert "in beragadt_fuggveny" in text(log)
    os.utime(log, (1_700_000_000, 1_700_000_000))
    Fagyasor(str(log), "1.2.3").stop()
    found = text(log)
    assert found.count("FAGYÁS") == 1 and "Timeout" not in found and "in beragadt_fuggveny" in found
    named = "Kapocs 1.2.3 – FAGYÁS: a felület nem válaszolt, és a program nem tért magához" in found
    assert named == (mode == "fogva")
    assert "2023-11-1" in found or mode == "elengedve"          # a kiírás ideje, nem a mostani
    Fagyasor(str(log), "1.2.4").stop()
    assert text(log) == found                                  # másodszor már nem nyúl hozzá


# ---------------------------------------------------------------- nincs téves bejegyzés
def test_megallitott_program_nem_fagyas(log):
    """Altatáskor a rendszer minden szálat megállít: ébredéskor lejárt a határidő, de a felület nem hibás."""
    process = launch(log, "fut", 9, EXTRA=60)                  # a faulthandler itt ne szólaljon meg: lásd a modulban
    try:
        assert process.stdout.readline() == "fut\n"
        process.send_signal(signal.SIGSTOP)
        time.sleep(4)
        process.send_signal(signal.SIGCONT)
        out, _ = process.communicate(timeout=60)
    finally:
        process.kill()
    assert process.returncode == 0 and out == "kilepett\n" and text(log) == ""


def test_altatas_utan_ujrakezdi_a_szamolast(guard, log, monkeypatch):
    real = fagyasor.sleep_clock
    monkeypatch.setattr(fagyasor, "sleep_clock", lambda: real() + 3600)
    time.sleep(1.4)                                            # lassú ébredés: hosszabb a határidőnél
    QTest.qWait(400)
    assert text(log) == "régi sor\n"
    time.sleep(2)                                              # ez viszont már fagyás
    QTest.qWait(900)
    assert text(log).count("FAGYÁS") == 1 and "fagyásnak vége" in text(log)


def test_tartalek_kiiras_ebredeskor_torlodik(guard, log, monkeypatch):
    """Ha a faulthandler mégis írt, amíg minden állt, a bejegyzése eltűnik; valódi fagyásnál címet kap."""
    guard.stop()
    raw = "Timeout (0:00:12)!\nThread 0x01 (most recent call first):\n  File \"a.py\", line 1 in valami\n"
    now = time.monotonic()

    def written(ago):
        log.write_text("régi sor\n" + raw, encoding="utf-8")
        os.utime(log, (time.time() - ago, time.time() - ago))
    sign = fagyasor.Sign(now - 30, now - 29, fagyasor.sleep_clock())
    written(.1)                                                # a határidő után 29 mp-cel: a kiíró is állt
    guard._freeze(sign, now)
    assert text(log) == "régi sor\n"
    written(29 - fagyasor.EXTRA)                               # időben készült: a felület akadt el
    guard._freeze(sign, now)
    found = text(log)
    assert "FAGYÁS" in found and "in valami" in found and "Timeout" not in found and "kb. 30 másodpercig" in found


@pytest.mark.skipif(not shutil.which("dbus-daemon"), reason="nincs dbus-daemon")
def test_a_rendszer_altatasi_jelzese(tmp_path):
    """Saját rendszerbuszon, a valódi (logind) jelzés nevével: a határidő kitolódik, ébredéskor visszaáll."""
    program = """
import sys, time
from PyQt6.QtCore import QCoreApplication, QEventLoop, QTimer
from PyQt6.QtDBus import QDBusConnection, QDBusMessage
from kapocs import fagyasor
app = QCoreApplication(sys.argv)
def wait(ms):
    loop = QEventLoop(); QTimer.singleShot(ms, loop.quit); loop.exec()
login = QDBusConnection.connectToBus(sys.argv[2], "login")
assert login.registerService("org.freedesktop.login1")
guard = fagyasor.start(sys.argv[1])
for asleep, limit in ((True, fagyasor.SLEEP), (False, fagyasor.LIMIT)):
    signal = QDBusMessage.createSignal("/org/freedesktop/login1", "org.freedesktop.login1.Manager", "PrepareForSleep")
    signal.setArguments([asleep]); assert login.send(signal)
    wait(500)
    assert guard.asleep is asleep and round(guard.sign.due - guard.sign.last) == limit, guard.sign
guard.stop(); print("jó")
"""
    bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address=1"],
                           stdout=subprocess.PIPE, text=True)
    try:
        address = bus.stdout.readline().strip()
        done = subprocess.run([sys.executable, "-c", program, str(tmp_path / "hibanaplo.txt"), address], cwd=ROOT,
                              env=os.environ | {"DBUS_SYSTEM_BUS_ADDRESS": address},
                              capture_output=True, text=True, timeout=60)
    finally:
        bus.kill()
        bus.communicate()
    assert done.stdout == "jó\n", done.stderr


def test_altatas_elott_turelmesebb(guard, log):
    guard.sleeping(True)
    QTest.qWait(300)
    assert guard.sign.due - guard.sign.last == pytest.approx(fagyasor.SLEEP, abs=1e-6)
    time.sleep(1.8)
    guard.sleeping(False)
    assert guard.sign.due - guard.sign.last == pytest.approx(1)
    QTest.qWait(300)
    assert text(log) == "régi sor\n"


def test_rendes_mukodes_es_kilepes_utan_ures(guard, log):
    QTest.qWait(1500)
    time.sleep(.5)                                             # rövid akadás még nem fagyás
    QTest.qWait(300)
    guard.stop()
    assert not guard.thread.is_alive() and not guard.timer.isActive()
    time.sleep(1.8)                                            # a leállás tovább is tarthat
    assert text(log) == "régi sor\n"


def test_rejtett_ablaknal_ritkabban_jelentkezik(guard, monkeypatch):
    shown = [False]
    monkeypatch.setattr(fagyasor, "on_screen", lambda _window: shown[0])
    guard.window = object()
    guard.beat()
    assert guard.timer.interval() == 600 and guard.sign.due - guard.sign.last == pytest.approx(1.4)
    shown[0] = True
    guard.beat()
    assert guard.timer.interval() == 200 and guard.sign.due - guard.sign.last == pytest.approx(1)


# ---------------------------------------------------------------- a napló mérete
def test_naplo_merete_korlatozott(log, monkeypatch):
    monkeypatch.setattr(fagyasor, "MAX_LOG", 4000)
    monkeypatch.setattr(fagyasor, "KEEP_LOG", 2000)
    entries = [f"\n=== {i}. bejegyzés\nrészlet {i}\n" for i in range(300)]
    log.write_text("".join(entries[:50]), encoding="utf-8")
    fagyasor.trim(str(log))
    assert text(log) == "".join(entries[:50])                  # ami elfér, ahhoz nem nyúl
    with open(log, "a", encoding="utf-8") as kept_open:        # a hibafogó és a faulthandler nyitva tartja
        kept_open.write("".join(entries[50:]))
        kept_open.flush()
        fagyasor.trim(str(log))
        kept_open.write("utolsó\n")
    found = text(log)
    assert len(found.encode()) <= 2010 and found.startswith("\n=== ") and found.endswith("részlet 299\nutolsó\n")


def test_sok_hiba_sem_noveli_a_naplot(app, log, monkeypatch):
    import faulthandler
    from kapocs import main
    monkeypatch.setattr(fagyasor, "MAX_LOG", 4000)
    monkeypatch.setattr(fagyasor, "KEEP_LOG", 2000)
    monkeypatch.setattr(main.QMessageBox, "exec", lambda self: 0)
    old = sys.excepthook
    try:
        hook = main.install_error_handlers(str(log))
        for i in range(100):
            hook(ValueError, ValueError(f"{i}. próba"), None)
        app.processEvents()                 # az üzenet késleltetve jön: még a próba alatt fusson le
    finally:
        sys.excepthook = old
        faulthandler.disable()
    assert log.stat().st_size <= 4000 and "99. próba" in text(log)


def test_nem_irhato_naploval_is_elindul(tmp_path):
    assert fagyasor.start(str(tmp_path / "nincs" / "hibanaplo.txt")) is None
