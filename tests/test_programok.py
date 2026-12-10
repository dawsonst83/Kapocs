"""Programok oldal: rendszer felismerése, telepített csomagok, parancsok, és a kártyák állapota."""
import os


def test_rendszer_felismerese(tmp):
    from kapocs.programok import read_os_release, system_family, family_label
    p = os.path.join(tmp, "os-release")
    with open(p, "w") as f:
        f.write('NAME="CachyOS Linux"\nID=cachyos\nID_LIKE="arch"\n# megjegyzés\n')
    osr = read_os_release(p)
    assert osr["ID"] == "cachyos" and system_family(osr) == "arch" and family_label("arch", osr) == "CachyOS"
    assert family_label("arch", {"ID": "arch", "NAME": "Arch Linux"}) == "Arch"
    assert system_family({"ID": "linuxmint", "ID_LIKE": "ubuntu debian"}) == "ubuntu"
    assert system_family({"ID": "debian"}) == "ubuntu"
    assert system_family({"ID": "fedora"}) == "" and read_os_release(os.path.join(tmp, "nincs")) == {}


def test_telepitett_csomagok_es_parancsok():
    from kapocs.programok import parse_installed, package_command, installed_query
    assert parse_installed("arch", "mpv 1:0.39-1\nvlc 3.0.21-2\n") == {"mpv", "vlc"}
    assert parse_installed("ubuntu", "mpv\tii \nvlc\tun \ngimp:amd64\tii \n") == {"mpv", "gimp"}
    assert installed_query("arch", ["mpv"]) == ["pacman", "-Q", "mpv"]
    assert package_command("arch", "install", "mpv") == ["pkexec", "pacman", "-S", "--noconfirm", "--needed", "mpv"]
    assert package_command("arch", "remove", "mpv") == ["pkexec", "pacman", "-Rs", "--noconfirm", "mpv"]
    assert package_command("ubuntu", "install", "vlc")[-3:] == ["-y", "install", "vlc"]
    assert package_command("arch", "install", "mpv; rm -rf /") == []          # csak csomagnév mehet
    assert package_command("fedora", "install", "mpv") == []


def test_katalogus_csomagnevei_ervenyesek():
    import re
    from kapocs.programok import CATALOG, FAMILIES
    keys = [a.key for _c, _i, apps in CATALOG for a in apps]
    assert len(keys) == len(set(keys))
    for _c, _i, apps in CATALOG:
        for a in apps:
            assert any(a.package(f) for f in FAMILIES)
            for f in FAMILIES:
                assert a.package(f) == "" or re.fullmatch(r"[a-z0-9@._+-]+", a.package(f))


def test_programok_oldal_kartyai(app):
    from kapocs.programok import ProgramsPage
    page = ProgramsPage(None, osr={"ID": "cachyos", "ID_LIKE": "arch", "NAME": "CachyOS Linux"})
    page.resize(1100, 800)
    page.set_view("arch", save=False)
    page._on_checked({"mpv"})
    card = {c.app.key: c for c in page.cards}
    mpv, vlc, discord = card["mpv"], card["vlc"], card["discord"]
    assert mpv.status.text() == "✓ Telepítve" and mpv.btn.text() == "Eltávolítás" and mpv.btn.isEnabled()
    assert vlc.btn.text() == "Telepítés" and vlc.btn.isEnabled()
    assert set(mpv.pills) == {"arch", "ubuntu"} and set(discord.pills) == {"arch"}
    page.only_installed.setChecked(True)
    assert not mpv.isHidden() and vlc.isHidden()
    page.only_installed.setChecked(False)
    page.search.setText("vide")                       # MPV, Kdenlive, HandBrake…
    assert not mpv.isHidden() and card["gimp"].isHidden()
    page.search.clear()
    page.set_view("ubuntu", save=False)               # másik rendszer: csak nézelődni lehet
    assert not mpv.btn.isEnabled() and "Csak a gépen futó" in mpv.btn.toolTip()
    assert discord.btn.isHidden() and "nincs a hivatalos tárolóban" in discord.status.text()
    assert "CachyOS" in page.note.text()
    page.deleteLater()


def test_programok_gomb_a_telefon_es_a_tisztitas_kozott(ctrl_home):
    h, app = ctrl_home
    w = h.window()
    btns = [b for b in w.group.buttons()]
    order = sorted(btns, key=lambda b: b.y())
    i = order.index(w.programs_btn)
    assert order[i - 1] is w.phone_btn and order[i + 1] is w.clean_btn
    w.select(w.programs_index)
    app.processEvents()
    assert w.stack.currentIndex() == w.programs_index
    w.select(w.home_index)
