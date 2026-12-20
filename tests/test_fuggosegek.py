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


def test_repair(monkeypatch):
    calls = []
    state = {"packages": ["clamav", "clamui"], "db": False, "timer": False}

    def run(args, **kw):
        if args[0] == "sudo":
            calls.append(args)
            if args[1] == deps.PACMAN:
                state["packages"] = []
            elif args[1] == deps.SYSTEMCTL:
                state["timer"] = True
            else:
                state["db"] = True
        return SimpleNamespace(stdout="clamui\nclamav\n")

    monkeypatch.setattr(deps, "missing", lambda: state["packages"])
    monkeypatch.setattr(deps, "database_ready", lambda: state["db"])
    monkeypatch.setattr(deps, "service_state", lambda action, unit: state["timer"])
    monkeypatch.setattr(deps.subprocess, "run", run)
    deps.repair()
    deps.repair()
    assert calls == [["sudo", deps.PACMAN, "-S", "--needed", "clamav", "clamui"],
                     ["sudo", "/usr/bin/freshclam"], ["sudo", deps.SYSTEMCTL, "enable", "--now", deps.TIMER]]


def test_offer_declined(app, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox
    from kapocs import rendszer
    monkeypatch.setattr(deps, "plan", lambda: (["clamui"], False, False))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.No)
    monkeypatch.setattr(rendszer, "open_terminal", lambda cmd: pytest.fail(cmd))
    deps.offer(None)
