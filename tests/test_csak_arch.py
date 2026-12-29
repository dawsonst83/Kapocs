"""A Kapocs csak Arch alapú Linuxra való: máshol a telepítő semmihez nem nyúl, a tanácsok pedig pacmant írnak."""
import os
import shutil
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _run(tmp, *options):
    """A telepítő olyan gépen, ahol nincs pacman: a PATH-on csak a legszükségesebb parancsok vannak."""
    tools, home = os.path.join(tmp, "bin"), os.path.join(tmp, "home")
    os.makedirs(tools), os.makedirs(home)
    for name in ("dirname", "rm"):
        os.symlink(shutil.which(name), os.path.join(tools, name))
    result = subprocess.run([shutil.which("bash"), os.path.join(ROOT, "install.sh"), *options], timeout=20,
                            env={"PATH": tools, "HOME": home, "LANG": "C.UTF-8"}, capture_output=True, text=True)
    return result, os.listdir(home)


def test_mas_rendszeren_a_telepito_semmit_nem_valtoztat(tmp):
    result, files = _run(tmp, "--desktop", "--autostart")
    assert result.returncode == 1 and "csak Arch alapú Linuxra" in result.stderr
    assert files == [] and "==>" not in result.stdout


def test_eltavolitani_pacman_nelkul_is_lehet(tmp):
    result, _files = _run(tmp, "--uninstall")
    assert result.returncode == 0 and "Eltávolítva" in result.stdout


def test_a_telepitesi_tanacsok_pacmanra_szolnak():
    from kapocs.ftp import ftp_install_hint
    from kapocs.rendszer import update_command
    from kapocs.tavoli import wormhole_install_hint
    from kapocs.torrent import torrent_install_hint
    from kapocs.video import video_install_hint, video_update_hint
    for hint in (ftp_install_hint, wormhole_install_hint, torrent_install_hint, video_install_hint,
                 video_update_hint, update_command):
        assert hint().startswith("sudo pacman -S"), hint.__name__


def test_rendszercsalad_ellenorzese(tmp_path):
    from pathlib import Path
    script = (Path(ROOT) / "install.sh").read_text()
    function = script[script.index("arch_system() ("):].split("\n)\n", 1)[0] + '\n)\narch_system "$1"'
    release = tmp_path / "os-release"
    function = function.replace("/etc/os-release", '"$1"')
    for data, expected in [('ID=arch', 0), ('ID=cachyos', 0), ('ID=manjaro', 0), ('ID=endeavouros', 0),
                           ('ID=derived\nID_LIKE="other arch"', 0), ('ID=debian', 1),
                           ('ID=test\nID_LIKE=archlinuxfake', 1), ('', 1)]:
        release.write_text(data)
        result = subprocess.run(["bash", "-eu", "-c", function, "test", str(release)], timeout=5)
        assert result.returncode == expected, data


def test_nevjegy_csak_archot_iger():
    import kapocs
    from kapocs.frissites import about_html
    for text in (about_html(), kapocs.__doc__):
        assert "Csak Arch alapú Linuxra telepíthető" in text and "nem garantált" not in text


def test_rejtett_elemek_nem_kerulnek_a_telepitesbe(tmp_path):
    """A forrásmappa rejtett elemei (.git, .w) és a gyorsítótárak a csomagból és a telepített példányból is kimaradnak."""
    from pathlib import Path
    for number, (file, start) in enumerate((("PKGBUILD", 'find "$dest/lib/kapocs/kapocs"'), ("install.sh", 'find "$APPDIR/kapocs"'))):
        line, = [row.strip() for row in (Path(ROOT) / file).read_text().splitlines() if row.strip().startswith(start)]
        base = tmp_path / f".rejtett{number}"               # a szülőmappa neve ne számítson
        root = base / "lib/kapocs/kapocs" if file == "PKGBUILD" else base / "kapocs"
        for folder in (".git", ".aws", "ikonok/__pycache__", "desktop/.rejtett"):
            (root / folder).mkdir(parents=True)
        for name in (".w", "main.py", "ikonok/a.svg", "ikonok/__pycache__/x.pyc", "desktop/.rejtett/y"):
            (root / name).write_text("x")
        subprocess.run(["bash", "-euc", line], check=True, timeout=20, env={"PATH": os.environ["PATH"], "dest": str(base), "APPDIR": str(base)})
        assert sorted(str(p.relative_to(root)) for p in root.rglob("*")) == ["desktop", "ikonok", "ikonok/a.svg", "main.py"], file
