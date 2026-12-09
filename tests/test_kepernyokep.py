"""Képernyőkép a telefonra: a megfelelő eszköz kiválasztása, parancssori kapcsolók."""
import os


def test_parancsok_sorrendje():
    from kapocs.kepernyokep import commands
    have = {"spectacle", "gnome-screenshot", "scrot"}
    which = lambda n: f"/usr/bin/{n}" if n in have else None      # noqa: E731
    kde = commands("/x.png", False, "KDE", which)
    assert kde[0][0] == "spectacle" and "-f" in kde[0] and "-b" in kde[0]
    mint = commands("/x.png", True, "X-Cinnamon", which)
    assert mint[0] == ["gnome-screenshot", "-f", "/x.png", "-a"]
    assert [c[0] for c in mint] == ["gnome-screenshot", "spectacle", "scrot"]
    assert commands("/x.png", False, "KDE", lambda n: None) == []


def test_keszites_hamis_eszkozzel(tmp, monkeypatch):
    """Egy kitalált „képernyőkép-készítő”, ami létrehozza a fájlt – a capture megtalálja."""
    from kapocs import kepernyokep as K
    out = os.path.join(tmp, "kep.png")
    monkeypatch.setattr(K, "commands", lambda o, r: [["sh", "-c", f"printf PNG > '{o}'"]])
    assert K.capture(False, out=out) == (out, "")
    monkeypatch.setattr(K, "commands", lambda o, r: [])
    path, err = K.capture(False, out=os.path.join(tmp, "nincs.png"))
    assert path == "" and "spectacle" in err


def test_parancssor():
    from kapocs.main import command_from_argv
    assert command_from_argv(["--kepernyokep"]) == ("screenshot", [])
    assert command_from_argv(["--hidden", "--kepernyokep-terulet"]) == ("screenshot-region", [])
