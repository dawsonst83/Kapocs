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
    from PyQt6.QtWidgets import QMessageBox
    from kapocs import rendszer
    monkeypatch.setattr(deps, "plan", lambda: (["clamui"], False, False))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.No)
    monkeypatch.setattr(rendszer, "open_terminal", lambda cmd: pytest.fail(cmd))
    deps.offer(None)
