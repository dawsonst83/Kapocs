"""A Meghajtók lap soraiban látható lemezadatok, és az alvó Logitech-eszközök töltöttsége."""
import json
import os
import time

import pytest
from PyQt6.QtCore import QPoint
from PyQt6.QtGui import QColor, QImage, QRegion
from PyQt6.QtWidgets import QWidget

from kapocs import lemezallapot, meghajtoadatok as m, meghajtovalaszto, rendszer
from kapocs.lemezallapot import BAD, GOOD, UNKNOWN
from kapocs.meghajtok import HOME_KEY, Drive

GB = 1024 ** 3
TREE = [
    {"name": "nvme0n1", "path": "/dev/nvme0n1", "type": "disk", "model": "Seagate ZP1000", "serial": "S0", "tran": "nvme",
     "rota": False, "mountpoints": [None], "children": [
         {"name": "nvme0n1p2", "path": "/dev/nvme0n1p2", "fstype": "btrfs", "mountpoints": ["/home", "/"]}]},
    {"name": "sda", "path": "/dev/sda", "type": "disk", "model": "WDC Black 6TB", "serial": "W1", "tran": "sata",
     "rota": True, "mountpoints": [], "children": [
         {"name": "sda1", "path": "/dev/sda1", "fstype": "ntfs", "mountpoints": ["/mnt/Black"]}]},
    {"name": "sdb", "path": "/dev/sdb", "type": "disk", "model": "DataTraveler", "tran": "usb", "rota": True,
     "children": [{"name": "sdb1", "path": "/dev/sdb1", "fstype": "vfat", "mountpoints": [None]}]}]
NVME = {"nvme3": dict(model="Seagate ZP1000", serial="S0", level=GOOD, percent_used=4, power_on_hours=30836,
                      total_data_written=19302480896000, notes=[])}
SATA = {"sda": dict(model="WDC", serial="W1", level=BAD, power_on_hours=20, temperature=31, notes=["hiba"])}


@pytest.fixture
def facts(monkeypatch, tmp_path):
    folder = tmp_path / "nvme3" / "hwmon7"
    folder.mkdir(parents=True)
    (folder / "temp1_input").write_text("41850\n")
    monkeypatch.setattr(m, "NVME_ROOT", str(tmp_path))
    monkeypatch.setattr(m, "BLOCK_ROOT", str(tmp_path / "nincs"))
    mounts, paths = m.block_devices(TREE)
    return lambda drive, types=None: m.facts_for(drive, mounts, paths, NVME, SATA, types)


def test_lemezek_adatai(facts):
    system = facts(Drive("/", "/", "Rendszer", True, 900 * GB, 800 * GB))
    assert system.details == ["Seagate ZP1000", "NVMe SSD", "btrfs", "/dev/nvme0n1p2", "/"]
    assert system.cells == [("Hőmérséklet", "42 °C"), ("Üzemidő", "1 284 nap"), ("Eddig írt adat", "17,6 TB")]
    assert system.level == GOOD and system.badge == "Egészséges · 96% élettartam" and "Üzemidő" in system.tip
    home = facts(Drive(HOME_KEY, "/home/valaki", "Saját mappa", True, 900 * GB, 800 * GB))
    assert home.details == ["Saját fájljaid", "a Rendszer lemezén", "/home/valaki"] and not home.cells and not home.badge
    disk = facts(Drive("/mnt/Black", "/mnt/Black", "Black", True, 900 * GB, 800 * GB))
    assert disk.details[:3] == ["WDC Black 6TB", "Merevlemez", "NTFS"]
    assert disk.cells == [("Hőmérséklet", "31 °C"), ("Üzemidő", "20 óra")] and disk.badge == "Cseréld hamarosan"


def test_pendrive_halozat_es_felho(facts):
    stick = Drive("usb:/dev/sdb1", "/dev/sdb1", "KINGSTON", mounted=False)
    stick.device, stick.external = "/dev/sdb1", True
    got = facts(stick)
    assert got.details == ["DataTraveler", "USB-meghajtó", "FAT32", "/dev/sdb1"]           # az út nem kétszer
    assert not got.cells and got.level == UNKNOWN and not got.badge
    nas = facts(Drive("/mnt/nas", "/mnt/nas", "NAS", True, network="192.168.1.5"), {"/mnt/nas": "cifs"})
    assert nas.details == ["Hálózati meghajtó", "192.168.1.5", "SMB", "/mnt/nas"]
    cloud = facts(Drive("/h/GoogleDrive", "/h/GoogleDrive", "Google Drive", True, cloud=True), {"/h/GoogleDrive": "fuse.rclone"})
    assert cloud.details == ["Felhő", "rclone", "/h/GoogleDrive"] and not cloud.cells


def test_adatok_nelkul_is_mukodik(monkeypatch):
    """Nincs lsblk, nincs UDisks2: a sorban az út áll, hiba nincs."""
    def nothing(*_args, **_kwargs):
        raise OSError
    monkeypatch.setattr(m.subprocess, "run", nothing)
    monkeypatch.setattr(m, "_health", {"at": None, "nvme": {}, "sata": {}})
    monkeypatch.setattr(m, "nvme_health", dict)
    monkeypatch.setattr(m, "sata_health", dict)
    assert m.collect([Drive("/mnt/x", "/mnt/x", "X", True, GB, GB)])["/mnt/x"].details == ["/mnt/x"]


def test_sata_allapot(monkeypatch):
    def v(data):
        return {"type": "x", "data": data}
    ata = {lemezallapot.ATA_IF: {"SmartUpdated": v(5), "SmartFailing": v(False), "SmartTemperature": v(304.15),
                                 "SmartPowerOnSeconds": v(7200)}, lemezallapot.DRIVE_IF: {"Model": v("WDC"), "Serial": v("W1")}}
    asleep = {lemezallapot.ATA_IF: {"SmartUpdated": v(0)}, lemezallapot.DRIVE_IF: {}}
    objects = {"/d/wdc": ata, "/d/regi": asleep,
               "/b/sda": {lemezallapot.BLOCK_IF: {"Drive": v("/d/wdc")}},
               "/b/sda1": {lemezallapot.BLOCK_IF: {"Drive": v("/d/wdc")}, lemezallapot.PARTITION_IF: {}},
               "/b/sdb": {lemezallapot.BLOCK_IF: {"Drive": v("/d/regi")}}}
    monkeypatch.setattr(lemezallapot, "_busctl", lambda *_a, **_k: {"data": [objects]})
    got = lemezallapot.sata_health()
    assert set(got) == {"sda"} and got["sda"]["temperature"] == 31 and got["sda"]["power_on_hours"] == 2
    ata[lemezallapot.ATA_IF]["SmartFailing"] = v(True)
    assert lemezallapot.sata_health()["sda"]["level"] == BAD


@pytest.mark.parametrize("points", [10, 17], ids=["szokasos", "nagy_betu"])
def test_sor_kinezete(app, points):
    """Széles sorban a lemez adatai is látszanak, keskenyben nem; nagy betűvel sem érnek egymásba a sorok."""
    card = meghajtovalaszto.DriveCard(Drive("/mnt/x", "/mnt/x", "Samsung", True, 900 * GB, 300 * GB), False, None)
    font = card.font()
    font.setPointSize(points)
    card.setFont(font)
    assert card.name_at[0] + card.name_at[1] <= card.info_at[0] and sum(card.info_at) <= card.bar_at
    assert card.bar_at + 9 <= card.space_at[0] and sum(card.space_at) < card.height()

    def paint(width):
        card.resize(width, card.height())
        image = QImage(card.size(), QImage.Format.Format_RGB32)
        image.fill(QColor("#205a6e"))
        card.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        return image
    bare = {width: paint(width) for width in (1200, 700, 240)}
    card.set_facts(m.Facts(["Modell"], [("Hőmérséklet", "41 °C")], GOOD, "", "súgó"))
    assert "súgó" in card.toolTip() and "Hőmérséklet: 41 °C" in card.accessibleDescription()

    def right(image):
        return image.copy(image.width() - 130, 20, 120, image.height() - 40)
    assert right(paint(1200)) != right(bare[1200]) and right(paint(700)) == right(bare[700])
    paint(240)
    card.deleteLater()


SLEEPING = """Bolt Receiver
  1: MX Keys S
     Kind         : keyboard
     Battery: 75%, BatteryStatus.DISCHARGING.
  2: MX Master 3S
     Device is offline.
"""


def test_alvo_eger_kint_marad():
    parse, remember = rendszer.parse_solaar, rendszer.remember_solaar
    awake = SLEEPING.replace("     Device is offline.", "     Kind         : mouse\n     Battery: 55%, BatteryStatus.DISCHARGING.")
    first, known = remember(parse(awake, every=True), {}, 1000)
    assert [(d["name"], d["pct"], "asleep" in d) for d in first] == [("MX Keys S", 75, False), ("MX Master 3S", 55, False)]
    second, known = remember(parse(SLEEPING, every=True), known, 2000)
    assert [(d["name"], d["pct"], d.get("asleep", False)) for d in second] == [
        ("MX Keys S", 75, False), ("MX Master 3S", 55, True)] and second[1]["kind"] == "mouse"
    failed, known = remember(None, known, 3000)                                 # nem fejeződött be a lekérdezés
    assert [(d["name"], d["pct"]) for d in failed] == [("MX Keys S", 75), ("MX Master 3S", 55)]
    assert remember([], known, 3000)[0] == []                                   # kihúzták a vevőt
    late, _known = remember(parse(SLEEPING, every=True), known, 1000 + 8 * 86400)
    assert [d["name"] for d in late] == ["MX Keys S"]                           # egy hét után már nem mutatja
    wrong = parse(SLEEPING.replace("75%, BatteryStatus.DISCHARGING", "1%, None"), every=True)
    assert remember(wrong, known, 3000)[0][0]["pct"] == 75                      # állapot nélküli, téves érték


def test_solaar_olvashatatlan_nev():
    """A Solaar néha nem tudja kiolvasni egy eszköz nevét, vagy kihagyja a listából: név nélküli jelző sem jelenhet meg,
    és a valódi eszköz sem tűnhet el."""
    parse, remember = rendszer.parse_solaar, rendszer.remember_solaar
    head = "Bolt Receiver\n  Has 2 paired device(s) out of a maximum of 6.\n"
    keys = "  1: %s\n     Kind         : keyboard\n     Battery: 75%%, BatteryStatus.DISCHARGING.\n"
    mouse = "  2: %s\n     Kind         : mouse\n     Battery: 55%%, BatteryStatus.DISCHARGING.\n"
    good = head + keys % "MX Keys S" + mouse % "MX Master 3S"
    both = [("MX Keys S", 75), ("MX Master 3S", 55)]
    shown, known = remember(parse(good, every=True), {}, 1000)
    assert [(d["name"], d["pct"]) for d in shown] == both
    for bad in ("\0\0\0", "MX\0\0", "", "None", "Device not found", "MX\ufffd", "MX KEYS S"):
        assert [d["name"] for d in parse(head + keys % bad + mouse % "MX Master 3S")] == (
            ["MX KEYS S"] if bad == "MX KEYS S" else []) + ["MX Master 3S"]
        shown, after = remember(parse(head + keys % bad + mouse % "MX Master 3S", every=True), known, 2000)
        assert [(d["name"], d["pct"]) for d in shown] == both, repr(bad)
        assert set(after) == {"MX Keys S", "MX Master 3S"}
        assert remember(parse(head + keys % bad, every=True), {}, 2000)[0] == [] or bad == "MX KEYS S"
    shown, _known = remember(parse(head + keys % "\0" + mouse % "\0", every=True), known, 2000)
    assert [(d["name"], d["kind"]) for d in shown] == [("MX Keys S", "keyboard"), ("MX Master 3S", "mouse")]
    shown, _known = remember(parse(head + mouse % "MX Master 3S", every=True), known, 2000)     # kimaradt a listából
    assert sorted((d["name"], d["pct"]) for d in shown) == both
    empty = parse(good.replace("55%", "0%"), every=True)                                        # üres válasz a töltöttségre
    shown, after = remember(empty, known, 2000)
    assert [(d["name"], d["pct"], d.get("asleep", False)) for d in shown] == [
        ("MX Keys S", 75, False), ("MX Master 3S", 55, True)] and after["MX Master 3S"]["pct"] == 55
    alone = head.replace("2 paired", "1 paired") + keys % "MX Keys S"                           # az egeret leválasztották
    assert [d["name"] for d in remember(parse(alone, every=True), known, 2000)[0]] == ["MX Keys S"]


def test_solaar_lekerdezes(app, monkeypatch, tmp_path):
    """Valódi folyamattal: egy ál-solaar válaszol, aztán hibázik, a töltöttség végig kint marad."""
    from kapocs.common import APP_ID, QSettings
    script = tmp_path / "solaar"
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")

    def answer(text, code=0):
        script.write_text(f"#!/bin/sh\ncat <<'V'\n{text}V\nexit {code}\n")
        script.chmod(0o755)
        return [(d["name"], d["pct"]) for d in rendszer._solaar_devices()]
    try:
        both = [("MX Keys S", 75), ("MX Master 3S", 55)]
        QSettings(APP_ID, APP_ID).setValue(rendszer.SOLAAR_KEY, '{"MX Master 3S": {"kind": "mouse", "pct": 55, "at": %d}}'
                                           % time.time())
        assert answer(SLEEPING) == both                                         # az újraindítás előtti érték is megvan
        assert answer("hiba\n", 1) == both
        assert answer("Bolt Receiver\n  Has 0 paired device(s) out of a maximum of 6.\n") == both     # sikertelen olvasás
        st = QSettings(APP_ID, APP_ID)
        known = json.loads(st.value(rendszer.SOLAAR_KEY))
        st.setValue(rendszer.SOLAAR_KEY, json.dumps({**known, "\0\0\0": dict(known["MX Keys S"]),
                                                       "Üres": dict(known["MX Keys S"], pct=0)}))      # régi, hibás bejegyzések
        assert answer("hiba\n", 1) == both
        assert answer(SLEEPING) == both and "\0" not in "".join(json.loads(st.value(rendszer.SOLAAR_KEY)))
    finally:
        QSettings(APP_ID, APP_ID).remove(rendszer.SOLAAR_KEY)


def test_solaar_hibas_valasz(app, monkeypatch, tmp_path):
    """Olvashatatlan betűk, kihúzott vevő, hiányzó program: egyik sem okozhat hibát."""
    from kapocs.common import APP_ID, QSettings
    script = tmp_path / "solaar"
    monkeypatch.setenv("PATH", str(tmp_path))
    settings = QSettings(APP_ID, APP_ID)

    def answer(body):
        script.write_bytes(b"#!/bin/sh\n" + body)
        script.chmod(0o755)
        return [(d["name"], d["pct"], d.get("asleep", False)) for d in rendszer._solaar_devices()]
    try:
        settings.setValue(rendszer.SOLAAR_KEY, '{"MX Keys S": {"kind": "keyboard", "pct": 75, "at": %d}}' % time.time())
        settings.sync()
        broken = b"printf '  1: MX Keys S\\n     Kind : keyboard\\n     Serial: \\377\\376\\n     Battery: 60%%, BatteryStatus.DISCHARGING.\\n'\n"
        assert answer(broken) == [("MX Keys S", 60, False)]
        assert answer(b"exit 3\n") == [("MX Keys S", 60, True)]
        assert answer(b"echo 'No supported device found.' >&2\nexit 1\n") == []
        script.unlink()
        assert rendszer._solaar_devices() == []
    finally:
        settings.remove(rendszer.SOLAAR_KEY)
