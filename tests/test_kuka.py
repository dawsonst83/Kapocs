"""A Kuka minden csatlakoztatott meghajtón (kuka.py), a fájlkezelőben és a Tisztításban."""
import os

import pytest
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QListWidget

from kapocs import kuka
from test_fajlpanelek import folders, page, shot, wait  # noqa: F401


def fill(folder, *names, size=5000):
    os.makedirs(os.path.join(folder, "files"), exist_ok=True)
    os.makedirs(os.path.join(folder, "info"), exist_ok=True)
    for name in names:
        with open(os.path.join(folder, "files", name), "wb") as f:
            f.write(b"x" * size)
        with open(os.path.join(folder, "info", name + ".trashinfo"), "w") as f:
            f.write("[Trash Info]\n")


class Drives:
    def __init__(self, root, own, table):
        self.root, self.own, self.table = root, own, table

    def __truediv__(self, name):
        return self.root / name


@pytest.fixture
def drives(tmp_path, monkeypatch):
    """Saját kuka és két meghajtó: a Samsungon van kuka, a Kingstonon nincs; mellettük egy hálózati is."""
    root = tmp_path / "lemezek"
    for name in ("Samsung", "Kingston", "NAS"):
        (root / name).mkdir(parents=True)
    table = tmp_path / "mounts"
    table.write_text(f"/dev/sda1 {root}/Samsung ext4 rw 0 0\n/dev/sdb1 {root}/Kingston ext4 rw 0 0\n"
                     f"szerver:/adat {root}/NAS nfs4 rw 0 0\n")
    monkeypatch.setattr(kuka, "MOUNTS", str(table))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    own = f".Trash-{os.getuid()}"
    fill(str(tmp_path / "data" / "Trash"), "otthoni.txt")
    fill(str(root / "Samsung" / own), "régi.zip", "kép.png")
    fill(str(root / "NAS" / own), "távoli.txt")
    return Drives(root, own, table)


def test_a_probak_nem_latjak_a_valodi_kukakat():
    assert kuka.MOUNTS != "/proc/mounts" and kuka.mounts() == []
    assert [drive for drive, _folder in kuka.trashes()] == [kuka.HOME]


def test_minden_helyi_kuka(drives):
    assert [drive for drive, _folder in kuka.trashes()] == [kuka.HOME, "Samsung"]          # a hálózati kimarad
    assert sorted(os.path.basename(p) for p in kuka.contents(kuka.trashes()[1][1])) == ["kép.png", "régi.zip"]
    assert len(kuka.contents(kuka.trashes()[1][1], 1)) == 1
    os.symlink(drives / "NAS", drives / "Kingston" / drives.own)                           # linken át sosem megy máshová
    shared = drives / "Kingston" / ".Trash"
    fill(str(shared / str(os.getuid())), "közös.txt")
    assert len(kuka.trashes()) == 2                                                        # a szabvány szerint érvénytelen
    shared.chmod(0o1777)
    assert [drive for drive, _folder in kuka.trashes()] == [kuka.HOME, "Samsung", "Kingston"]
    with open(drives.table, "a") as f:
        f.write(f"/dev/sda1 {drives.root}/Samsung ext4 rw 0 0\n")                               # kétszer csatolva egyszer számít
    assert len(kuka.trashes()) == 3
    assert kuka.device(drives / "Samsung" / "x") == "/dev/sda1"


def test_a_tisztitas_minden_kukat_urit(drives, monkeypatch):
    from kapocs import tisztitas as t
    monkeypatch.setattr(t.shutil, "which", lambda *a, **k: None)                           # a rendszerrész most nem kell
    keep = drives / "Samsung" / "fontos.txt"
    keep.write_text("marad")
    item = next(i for i in t.measure() if i["key"] == "trash")
    assert item["size"] >= 15000 and "Saját mappa (" in item["desc"] and "Samsung (" in item["desc"]
    assert item["detail"] == [folder for _drive, folder in kuka.trashes()]
    asked = []
    monkeypatch.setattr(t, "confirm", lambda _parent, text, **_k: asked.append(text) and False)
    t.confirm_clean(None, [item], {"trash"})
    assert "⚠" in asked[0] and "Samsung (" in asked[0]                                     # a kérdés megnevezi a meghajtókat
    late = drives / "Kingston" / drives.own                                                # a mérés után jelent meg
    fill(str(late), "új.txt")
    t.clean_home({"cache"}, {"trash": item["detail"]})
    assert len(os.listdir(drives / "Samsung" / drives.own / "files")) == 2                 # nem kérték: marad
    t.clean_home({"trash"}, {"trash": item["detail"] + [str(drives / "NAS" / drives.own)]})
    for _drive, folder in kuka.trashes()[:2]:
        assert os.listdir(os.path.join(folder, "files")) == [] and os.listdir(os.path.join(folder, "info")) == []
    assert keep.exists() and os.listdir(late / "files") == ["új.txt"]                      # amit nem mért, azt nem törli
    assert os.listdir(drives / "NAS" / drives.own / "files") == ["távoli.txt"]


def test_a_kuka_szamlaloja_es_ablaka(page, drives):  # noqa: F811
    tools, bin_ = page.tools, page.bin
    recent, tools.recent = tools.recent, set()
    try:
        tools.refresh_bin()
        assert wait(lambda: bin_.count == 3)
        QTest.qWait(50)
        shot(page, "90_kuka")
        dialog = tools.bin_dialog(tools.contents())
        listing = dialog.findChild(QListWidget)
        rows = sorted((text.split("\n")[0], text.split("  ·  ")[1])                 # előttük a méret
                      for text in (listing.item(i).text() for i in range(listing.count())))
        assert rows == [("kép.png", "Samsung"), ("otthoni.txt", "Saját mappa"), ("régi.zip", "Samsung")]
        if os.environ.get("KAPOCS_KEPEK"):
            dialog.grab().save(os.path.join(os.environ["KAPOCS_KEPEK"], "91_kuka_ablak.png"))
        dialog.deleteLater()
        fill(str(drives / "Samsung" / drives.own), "harmadik.txt")                         # más program is tehet bele
        assert wait(lambda: bin_.count == 4)
        folder = drives / "Samsung" / drives.own
        os.rename(folder, drives / "elvitt")                                               # leválasztott meghajtó
        tools.refresh_bin()
        assert wait(lambda: bin_.count == 1 and not tools.reading)
        bin_.set_count(135)
        assert bin_.text() == "Kuka: 135 elem"
        bin_.set_count(kuka.MOST)
        assert bin_.text() == "Kuka: 1000+ elem"
    finally:
        tools.recent = recent
        tools.bins = []
