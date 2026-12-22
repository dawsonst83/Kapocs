"""A 3.4.0 kényelmi funkciói, külön beállításokkal és ideiglenes fájlokkal."""
from types import SimpleNamespace
import pytest


def test_switches(app, tmp_path):
    from PyQt6.QtCore import QSettings
    from kapocs.kenyelem import controls, save_options
    st = QSettings(str(tmp_path/"prefs.ini"), QSettings.Format.IniFormat)
    ctrl = SimpleNamespace(settings=st, opt=lambda k,d: st.value("opt/"+k,d,type=bool))
    form = SimpleNamespace(ctrl=ctrl, saved_glass={})
    first = controls(form)
    assert len(form.comfort) == 10 and all(c.isChecked() for c in form.comfort.values())
    for check in form.comfort.values():
        check.setChecked(False)
    save_options(form, st)
    second = controls(form)
    assert not any(c.isChecked() for c in form.comfort.values())
    first.deleteLater()
    second.deleteLater()


def test_restore_no_overwrite(tmp_path):
    from kapocs.fajleszkozok import record, undo
    a, b = tmp_path/"a", tmp_path/"b"
    b.write_text("x")
    entry = record("rename", str(a), str(b))
    a.write_text("keep")
    with pytest.raises(ValueError):
        undo(entry)
    assert a.read_text() == "keep"
    a.unlink()
    undo(entry)
    assert a.read_text() == "x"
    b.mkdir()
    (b/"file").write_text("y")
    entry = record("copy", str(a), str(b))
    (b/"file").write_text("edited")
    with pytest.raises(ValueError):
        undo(entry)
    assert (b/"file").read_text() == "edited"


def test_icons_and_progress(app, tmp_path):
    from kapocs.fajleszkozok import composite, examples, bin_icon
    from kapocs.fajlikonok import folder_icon
    from kapocs.kenyelem import progress_icon
    path = tmp_path/"one.docx"
    path.touch()
    (tmp_path/".secret").touch()
    files = examples(str(tmp_path), True)
    assert files == [("one.docx", None)]
    base = folder_icon()
    assert not composite(base, files).isNull()
    assert not bin_icon([str(path)]).isNull()
    manager = SimpleNamespace(running=lambda: [SimpleNamespace(total=100, done=50)])
    assert progress_icon(base, manager).cacheKey() != base.cacheKey()


def test_clip_privacy(app):
    from PyQt6.QtCore import QMimeData
    from kapocs.kenyelem import Comfort
    ctx = SimpleNamespace(ctrl=SimpleNamespace(locked=False, quitting=False),
                          entries=[], shortcut=SimpleNamespace(isEnabled=lambda: True))
    md = QMimeData()
    md.setText("test")
    md.setData("x-kde-passwordManagerHint", b"secret")
    app.clipboard().setMimeData(md)
    Comfort.capture(ctx)
    assert not ctx.entries
    app.clipboard().setText("example")
    Comfort.capture(ctx)
    assert ctx.entries == [("example", "example")]
    app.clipboard().clear()


def test_folder_tools(shared_ctrl, app, tmp_path):
    from PyQt6.QtTest import QTest
    from kapocs.beallitasok import SettingsDialog
    ctrl = shared_ctrl
    form = SettingsDialog(ctrl)
    assert len(form.comfort) == 10
    form.reject()
    page = ctrl.window.files_page
    path = tmp_path/"Folder"
    path.mkdir()
    (path/"sample.pdf").touch()
    tools = page.tools
    tools.reset()
    tools.icon(str(path))
    for _ in range(50):
        if str(path) in tools.cache:
            break
        QTest.qWait(20)
    assert str(path) in tools.cache
    assert tools.icon(str(path)).availableSizes()[0].width() == 192



def test_theme_roundtrip(shared_ctrl, monkeypatch):
    from PyQt6.QtWidgets import QGroupBox, QInputDialog, QPushButton
    from kapocs.beallitasok import SettingsDialog
    form = SettingsDialog(shared_ctrl)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a: ("Színes", True))
    panel = next(g for g in form.findChildren(QGroupBox) if g.title() == "Saját üvegtémák")
    save, load, remove = panel.findChildren(QPushButton)
    form.glass_shade.setValue(28)
    form.ui_sliders["motion"].setValue(150)
    form.pick_folder_color("#aa55ff")
    save.click()
    form.glass_shade.setValue(76)
    form.ui_sliders["motion"].setValue(100)
    form.pick_folder_color("#bb66ff")
    load.click()
    assert form.glass_shade.value() == 28 and form.folder_color_box.currentData() == "#aa55ff"
    assert form.ui_sliders["motion"].value() == 150
    remove.click()
    assert "Színes" not in form.saved_glass
    form.reject()


def test_session_and_undo(shared_ctrl, tmp_path, app, monkeypatch):
    from PyQt6.QtTest import QTest
    from kapocs import fajleszkozok
    c = shared_ctrl
    w = c.window
    w.open_folder(str(tmp_path))
    c.comfort.remember()
    w.select(w.home_index)
    c.comfort.restore(True)
    assert w.stack.currentIndex() == w.files_index and w.files_page.current() == str(tmp_path)
    src, dest = tmp_path/"test.txt", tmp_path/"dest"
    dest.mkdir()
    src.write_text("test")
    page = w.files_page
    page.ops.run([str(src)], str(dest), False)
    for _ in range(100):
        QTest.qWait(10)
        if not page.ops.busy and page.tools.stack:
            break
    assert (dest/src.name).exists()
    monkeypatch.setattr(fajleszkozok, "confirm", lambda *a: True)
    page.tools.revert()
    assert src.read_text() == "test" and not (dest/src.name).exists()
    w.select(w.home_index)
