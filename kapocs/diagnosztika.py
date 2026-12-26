"""Elkülönített vizsgálatok. Csak előre meghatározott adatokat küldünk az ablaknak."""
import importlib.util
import json
from pathlib import Path
import socket
import sys
import time
import unittest

from kapocs.probak import KapocsTests

ROOT = Path(__file__).resolve().parent
LABELS = {
    "test_beallitasok_visszaallitasa": "Beállítások mentése és visszaállítása",
    "test_fajlkuldes_utvonal": "Fogadott fájlok útvonalai",
    "test_felulet": "Felületi modulok betöltése",
    "test_forditasok": "Angol és német nyelvi fájlok",
    "test_frissites_verzioszam": "Verziók összehasonlítása",
    "test_gomb_es_fenyperem": "Gombemelés és fényperem",
}


def send(*args):
    print("\nKAPOCS " + json.dumps(args), flush=True)


def checks():
    from kapocs import fuggosegek
    from tempfile import TemporaryDirectory
    from kapocs.letoltes import parse_total, name_from_url
    from kapocs.localsend import ls_items_from_paths
    from kapocs.kezdolap_elemek import HCard, home_style
    from PyQt6.QtWidgets import QApplication, QPushButton

    def files():
        for name in ("main.py", "ablak.py", "onellenorzes.py", "extrak.py", "beallitasok.py",
                     "letoltes.py", "kezdolap.py", "localsend.py", "fuggosegek.py"):
            if not (ROOT / name).is_file():
                return "Hiba", f"Hiányzik a(z) {name}. Telepítsd újra a Kapcsot."
        files = list(ROOT.rglob("*.py"))
        for path in files:
            try:
                compile(path.read_bytes(), "<kapocs>", "exec")
            except (SyntaxError, ValueError, OSError):
                return "Hiba", "Olvasási vagy szintaktikai hiba. Telepítsd újra a Kapcsot."
        return "Rendben", f"{len(files)} Python-fájl olvasható és lefordítható."

    def packages():
        if not Path(fuggosegek.PACMAN).exists():
            return "Figyelem", "A csomaglista ellenőrzéséhez pacman szükséges."
        if not Path("/var/lib/pacman/local").is_dir() and not Path("/etc/pacman.conf").is_file():
            return "Figyelem", "A pacman adatbázisa és beállításai nem érhetők el. A csomaglista nem ellenőrizhető."
        missing = fuggosegek.missing()
        if missing:
            return "Figyelem", "Hiányzó összetevők (köztük opcionálisak is) · " + ", ".join(missing)
        return "Rendben", "Az alapcsomagok és a kiegészítők elérhetők."

    def network():
        folder = Path("/sys/class/net")
        if not folder.is_dir():
            return "Figyelem", "A hálózati csatolók állapota ebben a környezetben nem ellenőrizhető."
        interfaces = [p for p in folder.iterdir() if p.name != "lo"]
        if not any((p / "operstate").read_text().strip() == "up" for p in interfaces):
            return "Figyelem", "Nincs aktív hálózati csatoló. Ellenőrizd a kábelt vagy a Wi-Fi-t."
        return "Rendben", "Van aktív csatoló. Az internetelérést nem vizsgáltuk."

    def transfer():
        with TemporaryDirectory() as folder:
            return local_copy(folder)

    def local_copy(folder):
        path = Path(folder) / "proba.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"Kapocs" * 512)
        item = ls_items_from_paths([str(path)])[0]
        client, peer = socket.socketpair()
        with client, peer, item["open"]() as stream:
            client.settimeout(3)
            peer.settimeout(3)
            client.sendall(stream.read())
            client.shutdown(socket.SHUT_WR)
            with peer.makefile("rb") as incoming:
                if incoming.read(item["size"] + 1) != path.read_bytes():
                    return "Hiba", "Eltér a visszaolvasott adat."
        return "Rendben", "A Kapocs fájllistájából kiválasztott próbaadat helyi foglalatpáron át hibátlanul megérkezett."

    def downloads():
        if parse_total(206, 300, "bytes 200-499/500", 200) != 500 or name_from_url(
                "https://example.invalid/proba.txt") != "proba.txt":
            return "Hiba", "Hibás fájlnév vagy folytatási méret."
        return "Rendben", "Fájlnév és megszakított letöltés mérete, külső kapcsolat nélkül."

    def themes():
        app = QApplication.instance() or QApplication([])
        card = HCard("Kapocs")
        card.lay.addWidget(QPushButton("Próba"))
        images = []
        for dark in (True, False):
            card.setStyleSheet(home_style(False, dark))
            card.show()
            app.processEvents()
            images.append(card.grab().toImage())
        card.close()
        if any(im.isNull() for im in images) or images[0] == images[1]:
            return "Hiba", "A két kártyakép nem különböztethető meg."
        return "Rendben", "Mindkét téma kirajzolódott egy próbakártyán."

    return [("Programfájlok", files), ("Telepített csomagok", packages),
            ("Hálózati csatolók", network), ("Helyi fájlküldés", transfer),
            ("Letöltéskezelő", downloads), ("Világos és sötét téma", themes)]


def main(full):
    use_pytest = importlib.util.find_spec("pytest") is not None
    send("start", len(LABELS) + (6 if full else 0), "pytest" if use_pytest else "unittest")

    def record(name, ok, duration):
        send("row", LABELS[name], "Rendben" if ok else "Hiba",
             "A próba sikerült." if ok else "Ellenőrizd a telepítést és a függőségeket.", duration)

    if use_pytest:
        import pytest

        class Results:
            def pytest_runtest_logreport(self, report):
                if report.when == "call" or report.failed:
                    record(report.nodeid.split("::")[-1], report.passed, report.duration)

        code = pytest.main(["-q", "-p", "no:cacheprovider", "--noconftest", "-c", "/dev/null",
                            str(ROOT / "probak.py")], plugins=[Results()])
        if code not in (0, 1):
            return 2
    else:
        for name in LABELS:
            start = time.monotonic()
            result = KapocsTests(name).run()
            record(name, result.wasSuccessful(), time.monotonic() - start)
    if full:
        for label, check in checks():
            start = time.monotonic()
            try:
                status, detail = check()
            except Exception as exc:
                status, detail = "Hiba", f"{type(exc).__name__} · Ellenőrizd az összetevőket és a jogosultságokat."
            send("row", label, status, detail, time.monotonic() - start)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] == "full"))
