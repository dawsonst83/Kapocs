from pathlib import Path
from types import SimpleNamespace
import pytest
from kapocs import fuggosegek as deps


def test_only_missing(monkeypatch):
    reply = SimpleNamespace(returncode=127, stdout="clamui\nclamav\n")
    monkeypatch.setattr(deps.subprocess, "run", lambda *a, **k: reply)
    assert deps.missing() == ["clamav", "clamui"]
    reply.stdout = "--unexpected\n"
    with pytest.raises(RuntimeError):
        deps.missing()


def test_database(tmp_path):
    (tmp_path / "main.cvd").write_bytes(b"test")
    assert not deps.database_ready(tmp_path)
    (tmp_path / "daily.cld").write_bytes(b"test")
    assert deps.database_ready(tmp_path)


class Gep:
    """Eljátszott gép: a pacman, a sudo és a systemctl helyett. Valódi parancs nem fut."""

    def __init__(self, monkeypatch, packages, repo, answer="", db=False, timer=False):
        self.packages, self.repo, self.db, self.timer = list(packages), set(repo), db, timer
        self.calls, self.fail, self.questions = [], set(), []
        self.after_update = None                 # ez lesz a csomaglista a pacman -Syu után
        monkeypatch.setattr(deps, "missing", lambda: list(self.packages))
        monkeypatch.setattr(deps, "database_ready", lambda: self.db)
        monkeypatch.setattr(deps, "service_state", lambda action, unit: self.timer)
        monkeypatch.setattr(deps.subprocess, "run", self.run)
        monkeypatch.setattr("builtins.input", lambda q: self.questions.append(q) or answer)

    def run(self, args, **kw):
        if args == [deps.PACMAN, "-Sql"]:
            return SimpleNamespace(returncode=0, stdout="\n".join(sorted(self.repo)))
        assert args[0] == "sudo", args
        self.calls.append(args[1:])
        key = args[2] if args[1] == deps.PACMAN else args[1]
        if key in self.fail:
            return SimpleNamespace(returncode=1, stdout="")
        if key == "-S":
            self.packages = [p for p in self.packages if p not in args[4:]]
        elif key == "-Syu":
            self.repo = set(self.after_update or self.repo)
            self.fail.discard("-S")
        elif key == deps.SYSTEMCTL:
            self.timer = True
        else:
            self.db = True
        return SimpleNamespace(returncode=0, stdout="")


S = [deps.PACMAN, "-S", "--needed"]
SYU = [deps.PACMAN, "-Syu"]
FRESHCLAM = ["/usr/bin/freshclam"]
TIMER = [deps.SYSTEMCTL, "enable", "--now", deps.TIMER]


def test_pdf_es_turbo_csomagja_a_listan():
    # pdftoppm: PDF-előnézet (az Arch PyQt6-jában nincs QtPdf); scxctl: Túrbó gomb
    assert {"poppler", "scx-tools", "scx-scheds"} <= set(deps.TOOLS)
    everything = deps.CORE + deps.TOOLS + deps.DESKTOP
    assert len(everything) == len(set(everything))


def test_repair(monkeypatch):
    gep = Gep(monkeypatch, ["clamav", "clamui"], ["clamav", "clamui"])
    deps.repair()
    deps.repair()
    assert gep.calls == [S + ["clamav", "clamui"], FRESHCLAM, TIMER]
    assert not gep.questions


@pytest.mark.parametrize("packages", [["openssl", "clamui"], ["clamui"]])
def test_ures_csomaglista_engedellyel_frissul(monkeypatch, packages):
    gep = Gep(monkeypatch, packages, [], answer="i", db=True, timer=True)
    gep.after_update = packages
    deps.repair()
    assert gep.calls == [SYU, S + packages]
    assert not gep.packages


def test_regi_csomaglista_404_utan_ujraprobalja(monkeypatch):
    gep = Gep(monkeypatch, ["openssl"], ["openssl"], answer="igen", db=True, timer=True)
    gep.fail.add("-S")
    deps.repair()
    assert gep.calls == [S + ["openssl"], SYU, S + ["openssl"]]


def test_rendszerfrissites_csak_engedellyel(monkeypatch):
    gep = Gep(monkeypatch, ["openssl"], [], answer="", db=True, timer=True)
    with pytest.raises(RuntimeError):            # alapcsomag nélkül nem mehet tovább
        deps.repair()
    assert gep.questions and not gep.calls

    def nincs_valasz(_question):
        raise EOFError
    monkeypatch.setattr("builtins.input", nincs_valasz)
    with pytest.raises(RuntimeError):
        deps.repair()
    assert not gep.calls


def test_kiegeszito_hianya_nem_allitja_le(monkeypatch, capsys):
    gep = Gep(monkeypatch, ["clamui", "openssl"], ["openssl"], db=True, timer=True)
    deps.repair()
    assert gep.calls == [S + ["openssl"]] and not gep.questions
    assert "clamui" in capsys.readouterr().err


def test_virusadatbazis_hibaja_csak_figyelmeztet(monkeypatch, capsys):
    gep = Gep(monkeypatch, [], ["openssl"])
    gep.fail |= {"/usr/bin/freshclam", deps.SYSTEMCTL}
    deps.repair()                                # nem dob hibát, így az install.sh továbbmegy
    out = capsys.readouterr()
    assert gep.calls == [FRESHCLAM, TIMER]
    assert out.err.count("FIGYELEM") == 2 and "rendelkezésre állnak" not in out.out


def test_offer_declined(app, monkeypatch):
    from kapocs.osszetevok import Manager
    calls = []
    monkeypatch.setattr(Manager, "run", lambda self, args, callback: calls.append(args))
    previous = app.activeModalWidget()
    deps.offer(None)
    dialog = app.components_dialog
    try:
        assert app.activeModalWidget() is dialog
        assert len(calls) == 1 and calls[0][-1] == "--status"
    finally:
        dialog.reject()
        app.processEvents()
    assert app.activeModalWidget() is previous
    assert len(calls) == 1


def test_profiles_and_catalog():
    from kapocs.osszetevok import PURPOSE
    assert set(deps.CORE) < set(deps.NORMAL) < set(deps.ALL) == set(PURPOSE)
    assert set(deps.DESKTOP) <= set(deps.NORMAL)
    assert PURPOSE["ffmpeg"] == "Médiaátalakítás"
    assert PURPOSE["libtorrent-rasterbar"] == "Torrent"


def test_minimal_keeps_scope_after_retry(monkeypatch):
    pc = Gep(monkeypatch, ["openssl", "ffmpeg", "openrgb"], [], "igen", db=True, timer=True)
    pc.after_update = list(pc.packages)
    deps.repair("minimal")
    assert pc.calls == [SYU, S + ["openssl"]]
    assert pc.packages == ["ffmpeg", "openrgb"]


def test_selected_only(monkeypatch):
    pc = Gep(monkeypatch, ["ffmpeg", "openrgb"], ["ffmpeg", "openrgb"])
    deps.install_selection(["ffmpeg", "ffmpeg", "yt-dlp"])
    assert pc.calls == [S + ["ffmpeg"]]
    assert pc.packages == ["openrgb"]


@pytest.mark.parametrize("names", [[], ["--overwrite"], ["unknown"], ["ffmpeg", "-Sy"]])
def test_bad_names(monkeypatch, names):
    pc = Gep(monkeypatch, ["ffmpeg"], ["ffmpeg"])
    with pytest.raises(ValueError):
        deps.install_selection(names)
    assert not pc.calls


def test_failed_selection_no_upgrade(monkeypatch):
    pc = Gep(monkeypatch, ["ffmpeg"], ["ffmpeg"], "igen")
    pc.fail.add("-S")
    with pytest.raises(RuntimeError):
        deps.install_selection(["ffmpeg"])
    assert pc.calls == [S + ["ffmpeg"]] and not pc.questions


def test_repair_only_antivirus(monkeypatch):
    pc = Gep(monkeypatch, ["openrgb"], ["openrgb"])
    deps.install_selection(["clamav"], antivirus=True)
    assert pc.calls == [FRESHCLAM, TIMER]


def test_components_panel(app, monkeypatch):
    from kapocs.osszetevok import Manager, CHECK, modellek
    monkeypatch.setattr(modellek, "state", lambda key: "kesz")
    panel = Manager()
    panel.render(dict(missing=["openssl", "ffmpeg", "openrgb", "solaar"],
                      available=["openssl", "ffmpeg", "openrgb"], timer=False, database=False))
    calls = []
    monkeypatch.setattr(panel, "request", lambda names, *flags: calls.append(names))
    for i in range(3):
        panel.profile.setCurrentIndex(i)
        panel.checked()
    assert calls == [["openssl"], ["openssl","ffmpeg"], ["openssl","ffmpeg","openrgb"]]
    assert panel.rows["openrgb"].checkState(0) == CHECK
    assert "solaar" not in panel.rows
    panel.core()
    assert calls[-1] == ["openssl"]
    panel.deleteLater()


def test_async_install_recheck(app, tmp_path, monkeypatch):
    from kapocs import osszetevok as ui
    from PyQt6.QtTest import QTest
    helper = tmp_path / "fake.py"
    helper.write_text("""import json,sys
from pathlib import Path
marker = Path(__file__).with_suffix('.done')
if '--status' in sys.argv:
    print(json.dumps(dict(missing=[] if marker.exists() else ['ffmpeg'], available=['ffmpeg'], database=False, timer=False)))
else:
    marker.touch()
""")
    cmd = ["/usr/bin/python3", "-I", str(helper)]
    monkeypatch.setattr(ui, "HELPER", cmd)
    monkeypatch.setattr(ui, "terminal", lambda names, av, models=(): cmd)
    monkeypatch.setattr(ui.QMessageBox, "question", lambda *args: ui.QMessageBox.StandardButton.Yes)
    panel = ui.Manager(("ffmpeg",))
    def wait():
        for _ in range(200):
            QTest.qWait(20)
            if not panel.busy:
                return
        pytest.fail(panel.status.text())
    panel.show()
    wait()
    assert "ffmpeg" in panel.rows
    panel.checked()
    wait()
    assert not panel.rows and "telepítve" in panel.status.text()
    panel.close()


def test_no_install_on_cancel(app, monkeypatch):
    from kapocs import osszetevok as ui
    panel = ui.Manager()
    monkeypatch.setattr(ui, "terminal", lambda *args: ["never"])
    monkeypatch.setattr(ui.QMessageBox, "question", lambda *a: ui.QMessageBox.StandardButton.No)
    monkeypatch.setattr(panel, "run", lambda *a: pytest.fail("nem indulhat"))
    panel.request(["ffmpeg"])


def test_manager_tab(shared_ctrl, app):
    from kapocs.beallitasok import SettingsDialog
    from PyQt6.QtTest import QTest
    form = SettingsDialog(shared_ctrl, None, "components")
    assert not form.components.loaded
    form.show()
    for _ in range(200):
        QTest.qWait(20)
        if form.components.loaded and not form.components.busy:
            break
    assert form.components.loaded and not form.components.busy
    from kapocs.tolmacs import modellek
    assert form.components.table.topLevelItemCount() == len(deps.ALL) + len(modellek.MODELS) or "Sikertelen" in form.components.status.text()
    form.reject()


def test_component_names_translated():
    """Az Összetevők lap minden funkcióneve megvan angolul és németül is."""
    import json
    from pathlib import Path
    from kapocs import osszetevok
    assert set(osszetevok.PURPOSE) == set(deps.ALL)
    for language in ("en", "de"):
        texts = json.loads(Path(osszetevok.__file__).with_name(f"ui_{language}.json").read_text(encoding="utf-8"))
        assert [name for name in osszetevok.PURPOSE.values() if not texts.get(name)] == [], language


def test_minden_hasznalt_program_csomagja_a_listaban_van():
    """Ha a program egy külső parancsot hív, a csomagját a telepítő is ismerje. Ami itt kivétel, annak van más útja,
    vagy a rendszer része."""
    import re
    packages = {"avahi-browse": "avahi", "ffprobe": "ffmpeg", "wormhole": "magic-wormhole", "udisksctl": "udisks2", "pdftoppm": "poppler",
                "checkupdates": "pacman-contrib", "paccache": "pacman-contrib", "notify-send": "libnotify", "lspci": "pciutils",
                "bwrap": "bubblewrap", "adb": "android-tools", "7z": "7zip", "7za": "7zip", "bsdtar": "libarchive",
                "clamscan": "clamav", "fusermount3": "fuse3", "kwallet-query": "kwallet", "pkexec": "polkit",
                "kdeconnectd": "kdeconnect", "kdeconnect-app": "kdeconnect", "kioclient": "kde-cli-tools", "xdg-mime": "xdg-utils"}
    system = {"gio", "lsblk", "setpriv", "nice", "ionice", "journalctl", "busctl", "nmcli", "pactl", "pacman", "systemsettings", "gtk-launch"}
    spare = {"nvidia-smi", "grim", "slurp", "fdfind", "firefox-esr", "borg2", "fusermount", "kioclient5"}
    source = "".join(p.read_text(encoding="utf-8") for p in Path(deps.__file__).parent.rglob("*.py"))
    used = set(re.findall(r"""\bwhich\(\s*["']([\w.+-]+)["']""", source))
    assert len(used) > 25
    assert not {name for name in used - system - spare if packages.get(name, name) not in deps.ALL}
