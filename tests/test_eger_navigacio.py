from kapocs.ftp_oldal import FilePanel


def test_ftp_panel_back_forward(app, tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    panel = FilePanel("Helyi", "Küldés")
    try:
        panel.open_place(str(a), str(tmp_path))
        panel.go(str(b))
        assert panel.current() == str(b)
        assert panel.back() is True
        assert panel.current() == str(a)
        assert panel.forward() is True
        assert panel.current() == str(b)
    finally:
        panel.close()
        panel.deleteLater()
        app.processEvents()
