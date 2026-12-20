from types import SimpleNamespace

from kapocs import biztonsag as sec


def test_large_video(app, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QWidget
    from kapocs import virusvizsgalat as av
    path = tmp_path / "video.mp4"
    with path.open("wb") as stream:
        stream.truncate(10 * 1024**3)
    monkeypatch.setattr(sec, "scanner", lambda: "/fake")
    assert sec.scan_file(path, True) == "limit"
    assert sec.blocked(SimpleNamespace(scan_state="limit"))
    ctrl = SimpleNamespace(window=QWidget(), app_icon=None, _notify=lambda *args: None)
    dialog = av.start(ctrl, [str(path)])
    assert not dialog.running and dialog.limits == 1
    assert not dialog.found and not dialog.errors
    assert "hiányos" in dialog.head.text()
    dialog.close()


def test_limit_and_detection(tmp_path, monkeypatch):
    path = tmp_path / "test"
    path.write_text("test")
    monkeypatch.setattr(sec, "scanner", lambda: "/fake")
    result = SimpleNamespace(returncode=2, stdout=b"file: Heuristics.Limits.Exceeded.MaxFileSize FOUND\n")
    monkeypatch.setattr(sec.subprocess, "run", lambda *args, **kwargs: result)
    assert sec.scan_file(path, True) == "limit"
    result.stdout += b"other: Test FOUND\n"
    assert sec.scan_file(path, False) == "infected"
    result.stdout = b"file: Access denied ERROR\n"
    assert sec.scan_file(path, False) == "error"


def test_clamui_menu(app, monkeypatch, tmp_path):
    from PyQt6.QtWidgets import QMenu
    from kapocs import virusvizsgalat as av
    ctrl = SimpleNamespace(locked=False)
    calls = []
    paths = [str(tmp_path / "árvíz 1.mp4"), str(tmp_path / "2;test.mkv")]
    monkeypatch.setattr(av.shutil, "which", lambda name: None)
    menu = QMenu()
    av.add_action(menu, ctrl, paths)
    assert len(menu.actions()) == 1
    monkeypatch.setattr(av.shutil, "which", lambda name: "/usr/bin/clamui")
    monkeypatch.setattr(av.QProcess, "startDetached", lambda *args: (calls.append(args) is None, 1))
    menu = QMenu()
    av.add_action(menu, ctrl, paths)
    assert menu.actions()[1].text() == "Ellenőrzés ClamUI-val"
    menu.actions()[1].trigger()
    ctrl.locked = True
    menu.actions()[1].trigger()
    assert calls == [("/usr/bin/clamui", ["--open", *paths])]


def test_folder_limit_duplicate(app):
    from PyQt6.QtWidgets import QWidget
    from kapocs import virusvizsgalat as av
    ctrl = SimpleNamespace(window=QWidget(), app_icon=None, _notify=lambda *args: None)
    dialog = av.ScanDialog(ctrl, ["/tmp"])
    dialog.parse("/tmp/file: Heuristics.Limits.Exceeded.MaxFileSize FOUND")
    dialog.parse("/tmp/file: Virus(es) detected ERROR")
    dialog.parse("Total errors: 1")
    assert dialog.limits == 1 and dialog.errors == 0
    dialog.parse("/tmp/other: Access denied ERROR")
    assert dialog.errors == 1
    dialog.close()
