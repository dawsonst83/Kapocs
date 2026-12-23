#!/usr/bin/env python3
"""Helyi próba a saját gépen: 1920×1080-ra vált, elindítja a Kapocsot a forrásból, a végén visszaállítja a kijelzőt,
és sorban megkérdezi, mi működött.

    python3 tests/helyi_proba.py             kis képernyővel (két lap)
    python3 tests/helyi_proba.py --marad     a mostani felbontással (széles képernyőn: bal és jobb oldal)

Csak a felbontáshoz nyúl. A válaszok és a Kapocs üzenetei: tests/__pycache__/helyi_proba.txt"""
import json
import platform
import select
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULT = ROOT / "tests" / "__pycache__" / "helyi_proba.txt"
SMALL = (1920, 1080)

PAGED = [
    "A Kapocs az egész képernyőt kitölti, és két pötty van a fejlécben",
    "A Kapocsból indított program teljes méretben, a fejléc alatt nyílik meg",
    "Page Up vagy a bal pötty: a Kapocs látszik, a program eltűnik a tálcára",
    "Page Down: a Kezdőlap végén a program visszajön",
    "A programból Ctrl+Alt+Page Up visszahoz a Kapocsra",
    "A webkártya is a 2. lapon nyílik meg, teljes méretben",
]
WIDE = [
    "A Kapocs a bal oldalon van, a megnyitott program a jobb oldalon, és nincs két pötty a fejlécben",
    "A két oldal közötti hézag egérrel húzható, és a két oldal együtt méreteződik",
    "Húzás és méretezés közben az üvegkeret végig a program ablaka körül marad",
    "A webkártya a jobb oldalon nyílik meg, és a bal sávba is felvehető",
    "Két megnyitott program között a felső fülekkel lehet váltani",
    "Page Down a Kapocsban csak görget, nem lapoz át",
]
FILES = [
    "Fájlkezelő: a jobb felső gomb (F3) kettéosztja az ablakot, a szem melletti gomb egymás alá teszi",
    "Fájl áthúzása a másik panelbe: buborékban megy, ÁTHELYEZI, és a Ctrl+Z visszahozza",
    "Az üvegkuka alul középen van, és működik",
    "A jobb alsó előnézet ki- és bekapcsolható",
    "Beállítások → Üvegeffektek: a hatások kipróbálhatók és egyenként kapcsolhatók",
]


def outputs(data):
    """A bekapcsolt kijelzők: név, a mostani mód azonosítója és az összes mód."""
    return [o for o in data.get("outputs", []) if o.get("enabled") and o.get("connected", True) and o.get("modes")]


def pick(output, size=SMALL):
    """A kért méretű módok közül a leggyorsabb azonosítója, vagy None."""
    modes = [m for m in output["modes"] if (m["size"]["width"], m["size"]["height"]) == size]
    return str(max(modes, key=lambda m: m.get("refreshRate", 0))["id"]) if modes else None


def set_mode(name, mode):
    return subprocess.run(["kscreen-doctor", f"output.{name}.mode.{mode}"], capture_output=True).returncode == 0


def current_size(output):
    mode = next((m for m in output["modes"] if str(m["id"]) == str(output.get("currentModeId"))), None)
    return (mode["size"]["width"], mode["size"]["height"]) if mode else None


def read_outputs():
    if not shutil.which("kscreen-doctor"):
        return []
    done = subprocess.run(["kscreen-doctor", "-j"], capture_output=True, text=True)
    try:
        return outputs(json.loads(done.stdout))
    except ValueError:
        return []


def is_wide():
    """Széles-e a képernyő: ugyanaz a határ, mint a Kapocsban (desktop/lapozo.py)."""
    found = read_outputs()
    size = current_size(found[0]) if len(found) == 1 else None
    return size is None or size[0] >= 2 * size[1]


def shrink():
    """Átvált kis képernyőre. (visszaállító adat vagy None, a képernyő kicsi-e)"""
    found = read_outputs()
    if len(found) != 1:
        print("Nem egy bekapcsolt kijelzőt találtam, ezért a felbontáshoz nem nyúlok." if found
              else "A kijelző adatai nem olvashatók (kscreen-doctor), ezért a felbontáshoz nem nyúlok.")
        return None, False
    screen = found[0]
    if current_size(screen) == SMALL:
        return None, True
    mode = pick(screen)
    if mode is None or not screen.get("currentModeId"):
        print("Ez a kijelző nem kínál 1920×1080-as módot, ezért a mostani felbontás marad.")
        return None, False
    back = (screen["name"], str(screen["currentModeId"]))
    print("A képernyő most 1920×1080-ra vált.")
    try:
        ok = set_mode(back[0], mode)
        print("\nHa jól látod a képet, nyomj Entert. 20 másodperc után magától visszaáll.", flush=True)
        ok = ok and bool(select.select([sys.stdin], [], [], 20)[0])
        if ok:
            sys.stdin.readline()
    except BaseException:
        set_mode(*back)
        raise
    if not ok:
        set_mode(*back)
        print("Visszaállítottam az eredeti felbontást.")
        return None, False
    return back, True


def already_running():
    sys.path.insert(0, str(ROOT))
    from PyQt6.QtCore import QLockFile
    from kapocs import helyi_kapcsolat
    lock = QLockFile(str(helyi_kapcsolat.directory() / "instance.lock"))
    lock.setStaleLockTime(0)
    if lock.tryLock():
        lock.unlock()
        return False
    return True


def ask(steps):
    answers = []
    print("\nMi működött?  i = igen, n = nem, Enter = nem próbáltam. A „nem” után leírhatod, mit láttál.\n")
    for n, step in enumerate(steps, 1):
        reply = input(f"{n}. {step}  [i/n] ").strip().lower()
        mark = "IGEN" if reply.startswith("i") else "NEM" if reply.startswith("n") else "-"
        note = input("   Mit láttál helyette? ").strip() if mark == "NEM" else ""
        answers.append(f"{mark:5}{n}. {step}" + (f"\n     → {note}" if note else ""))
    return answers


def main():
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(__doc__)
        return 0
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    signal.signal(signal.SIGHUP, lambda *_: sys.exit(1))          # a terminál bezárásakor is visszaáll a felbontás
    while already_running():
        input("A Kapocs már fut. Lépj ki belőle a tálcaikon menüjében, aztán nyomj Entert. ")
    from PyQt6.QtCore import QSettings
    from kapocs.common import APP_ID, APP_VERSION
    settings = QSettings(APP_ID, APP_ID)
    if str(settings.value("opt/run_mode", "") or "") == "window":
        print("Figyelem: a Beállításokban az ablakos mód van kiválasztva, a két lap csak háttérként futva látszik.")
    back, small = (None, False) if "--marad" in sys.argv[1:] else shrink()
    process, log, answers, started = None, [], [], datetime.now()
    raw = RESULT.with_name("helyi_proba_naplo.txt")
    RESULT.parent.mkdir(exist_ok=True)
    try:
        wide = not small and is_wide()
        steps = (WIDE if wide else PAGED) + FILES
        print("\nEzeket próbáld ki (a fájlos lépésekhez próbafájlt használj):\n")
        print("\n".join(f"  {n}. {step}" for n, step in enumerate(steps, 1)))
        if not wide and str(settings.value("desktop/quick_width", 0) or 0) != "0":
            print("\nMost saját képernyő-leosztásod van, így nem lesz két lap: állítsd Automatikusra."
                  "\nSzerkesztés → Képernyő leosztása → Automatikus. A próba után visszaállíthatod.")
        elif not wide:
            print("\nHa nincs két lap: Szerkesztés → Képernyő leosztása → Automatikus.")
        input("\nEnter: indul a Kapocs. ")
        with open(raw, "w", encoding="utf-8") as out:
            process = subprocess.Popen([sys.executable, str(ROOT / "inditas.py"), "--desktop=szabad"], cwd=ROOT,
                                       stdout=out, stderr=subprocess.STDOUT)
            time.sleep(4)
            if process.poll() is not None:
                print("A Kapocs nem indult el, az üzenete az eredmények közé kerül.")
            else:
                input("\nHa végeztél, gyere vissza ide (Alt+Tab), és nyomj Entert. ")
                answers = ask(steps)
    except (KeyboardInterrupt, EOFError):
        print("\nMegszakítva.")
    finally:
        if back:
            print("A képernyő visszaállt." if set_mode(*back) else
                  "A felbontást nem sikerült visszaállítani: Rendszerbeállítások → Kijelző.")
        if raw.exists():
            log = raw.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
        code = process.poll() if process else None
        RESULT.write_text("\n".join([
            f"Kapocs {APP_VERSION} helyi próba, {started:%Y-%m-%d %H:%M}, {platform.release()}",
            f"kis képernyő: {'igen' if small else 'nem'}; kilépési kód: {'fut' if code is None else code}", "",
            *answers, "", "--- A Kapocs üzenetei ---", *log]) + "\n", encoding="utf-8")
        print(f"\nAz eredmény: {RESULT}")
        if process and code is None:
            print("A Kapocs tovább fut. Kilépni a tálcaikon menüjében lehet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
