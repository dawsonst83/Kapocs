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


def test_escape_nem_inditja_a_kovetkezot_es_utkozo_nevek(tmp, monkeypatch):
    import subprocess
    from kapocs import kepernyokep as K
    out = os.path.join(tmp, "k.png")
    monkeypatch.setattr(K, "commands", lambda o, r: [["spectacle"], ["gnome-screenshot"]])
    calls = []

    def run(cmd, **k):
        calls.append(cmd[0])
        return subprocess.CompletedProcess(cmd, 1, "", "")          # Escape: 1-es kilépés, nincs kép
    monkeypatch.setattr(K.subprocess, "run", run)
    assert K.capture(True, out=out) == ("", "Megszakítottad a kijelölést.") and calls == ["spectacle"]

    def slow(cmd, **k):
        raise subprocess.TimeoutExpired(cmd, 90)
    monkeypatch.setattr(K.subprocess, "run", slow)
    assert "időkorlát" in K.capture(False, out=out)[1]
    monkeypatch.setattr(K, "screenshot_dir", lambda: tmp)
    monkeypatch.setattr(K.time, "strftime", lambda f: "Kapocs-2026-12-11-120000")
    a = K.new_path()
    open(a, "w").close()
    b = K.new_path()
    assert a.endswith("120000.png") and b.endswith("120000-2.png")


def test_grim_slurp_biztonsagos_es_wayland_sorrend():
    from kapocs.kepernyokep import commands
    which = lambda n: "/usr/bin/" + n                                       # noqa: E731
    c = commands("/tmp/a $(rm) b.png", True, "Hyprland", which, wayland=True)
    assert c[0][0] == "sh" and "&& grim" in c[0][2] and "'/tmp/a $(rm) b.png'" in c[0][2]
    assert commands("/x.png", False, "XFCE", which, wayland=False)[0][0] == "xfce4-screenshooter"
    assert commands("/x.png", False, "KDE", which, wayland=True)[0][0] == "spectacle"
