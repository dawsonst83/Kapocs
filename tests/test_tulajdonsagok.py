"""Tulajdonságok ablak: méret (mappánál a tartalommal), jogosultságok módosítása."""
import os
import stat


def test_meret_mappaval_es_jogosultsag_szoveg(tmp):
    from kapocs.tulajdonsagok import tree_size, mode_text
    d = os.path.join(tmp, "m")
    os.makedirs(os.path.join(d, "al"))
    with open(os.path.join(d, "a.txt"), "wb") as f:
        f.write(b"x" * 1000)
    with open(os.path.join(d, "al", "b.txt"), "wb") as f:
        f.write(b"y" * 500)
    os.symlink(os.path.join(d, "a.txt"), os.path.join(d, "link"))
    size, files, dirs = tree_size([d])
    assert files == 3 and dirs == 1 and size >= 1500          # a link maga is fájl, de nem követi
    assert tree_size([os.path.join(d, "a.txt")]) == (1000, 1, 0)
    assert mode_text(0o755) == "rwxr-xr-x  (755)"


def test_tulajdonsagok_ablak_es_futtathatova_tetel(app, tmp):
    from kapocs.tulajdonsagok import PropertiesDialog
    p = os.path.join(tmp, "szkript.sh")
    with open(p, "w") as f:
        f.write("echo szia\n")
    os.chmod(p, 0o644)
    dlg = PropertiesDialog([p])
    assert "szkript.sh" in dlg.windowTitle() and "(10 bájt)" in dlg.size_lab.text()
    dlg.perm_boxes[stat.S_IXUSR].setChecked(True)
    assert "rwxr--r--" in dlg.mode_lab.text()
    dlg.accept()
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o744


def test_tobb_elem_es_mappa_meret_a_hatterben(app, tmp):
    import time
    from kapocs.tulajdonsagok import PropertiesDialog
    d = os.path.join(tmp, "mappa")
    os.makedirs(d)
    for i in range(3):
        with open(os.path.join(d, f"{i}.bin"), "wb") as f:
            f.write(b"z" * 100)
    other = os.path.join(tmp, "x.txt")
    open(other, "w").close()
    dlg = PropertiesDialog([d, other])
    end = time.time() + 5
    while "…" in (dlg.count_lab.text() + dlg.size_lab.text()) and time.time() < end:
        app.processEvents()
        time.sleep(0.02)
    assert dlg.count_lab.text() == "4 fájl, 0 mappa" and "300 bájt" in dlg.size_lab.text()
    assert "2 elem" in dlg.windowTitle() and not dlg.perm_boxes
    dlg.reject()
