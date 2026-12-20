"""Tulajdonságok ablak: méret (mappánál a tartalommal), jogosultságok módosítása."""
import os
import shutil
import stat

import pytest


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


def test_kulonleges_karakterek_es_tobb_mappa(app, tmp):
    from kapocs.tulajdonsagok import PropertiesDialog
    from PyQt6.QtWidgets import QLabel
    name = "1 < 2 & <b>Képek<i> &amp;.txt"
    p = os.path.join(tmp, name)
    open(p, "w").close()
    dlg = PropertiesDialog([p])
    texts = [w.text() for w in dlg.findChildren(QLabel)]
    assert name in texts and os.path.dirname(p) in texts      # pontosan, HTML-értelmezés nélkül
    dlg.reject()
    os.makedirs(os.path.join(tmp, "masik"))
    q = os.path.join(tmp, "masik", "q.txt")
    open(q, "w").close()
    dlg = PropertiesDialog([p, q])
    assert "Több mappa" in [w.text() for w in dlg.findChildren(QLabel)]
    dlg.reject()


def test_csak_olvashato_meghajton_nem_modosithato(app, tmp, monkeypatch):
    from kapocs import tulajdonsagok
    from kapocs.tulajdonsagok import PropertiesDialog
    from PyQt6.QtWidgets import QLabel
    p = os.path.join(tmp, "a.txt")
    open(p, "w").close()
    monkeypatch.setattr(tulajdonsagok, "read_only_fs", lambda path: True)
    dlg = PropertiesDialog([p])
    assert dlg.perm_boxes and not any(cb.isEnabled() for cb in dlg.perm_boxes.values())
    assert any("Csak olvasható" in w.text() for w in dlg.findChildren(QLabel))
    dlg.reject()
    assert tulajdonsagok.read_only_fs.__name__ == "<lambda>"
    monkeypatch.undo()
    assert tulajdonsagok.read_only_fs(tmp) is False


def test_meret_szoveg_tizedesvesszovel():
    from kapocs.tulajdonsagok import size_text
    assert size_text(2245055000) == "2,1 GB  (2 245 055 000 bájt)"     # nem „2 1 GB”
    assert size_text(10) == "10 B  (10 bájt)"


def test_video_adatok_ffprobe_kimenetbol():
    from kapocs.tulajdonsagok import media_rows, quality_text
    data = {"format": {"duration": "2468.2", "bit_rate": "8650000",
                       "tags": {"creation_time": "2025-10-14T11:34:00.000000Z"}},
            "streams": [
                {"codec_type": "video", "codec_name": "hevc", "profile": "Main 10", "width": 3840,
                 "height": 2160, "avg_frame_rate": "24000/1001", "display_aspect_ratio": "16:9",
                 "pix_fmt": "yuv420p10le", "color_space": "bt2020nc", "color_transfer": "smpte2084"},
                {"codec_type": "video", "codec_name": "mjpeg", "width": 600, "height": 900,
                 "disposition": {"attached_pic": 1}},                      # borítókép: nem számít
                {"codec_type": "audio", "codec_name": "eac3", "channels": 6, "sample_rate": "48000",
                 "tags": {"language": "hun"}},
                {"codec_type": "audio", "codec_name": "aac", "channels": 2, "sample_rate": "48000",
                 "tags": {"language": "eng"}},
                {"codec_type": "subtitle", "codec_name": "subrip", "tags": {"language": "hun"}},
                {"codec_type": "subtitle", "codec_name": "subrip", "tags": {"language": "eng"}},
                {"codec_type": "subtitle", "codec_name": "subrip", "tags": {"language": "hun"}}]}
    title, rows = media_rows(data)
    d = dict((k, v) for k, v in rows if k)
    assert title == "Videó"
    assert d["Minőség"] == "4K UHD (2160p) · HDR10"
    assert d["Méretek"] == "3840 × 2160"
    assert d["Időtartam"] == "0:41:08"
    assert d["Bitsebesség"] == "8,65 Mbit/s"
    assert d["Videokódoló"] == "H.265 (HEVC), Main 10"
    assert d["Képkockaszám"] == "23,976 fps"
    assert d["Méretarány"] == "16:9 (1,78:1)"
    assert d["Képpontformátum"] == "yuv420p10le (10 bit)"
    assert d["Színtér"] == "BT.2020"
    assert d["Hang"] == "Dolby Digital Plus (E-AC-3) · 5.1 · 48 kHz · magyar"
    assert ("", "AAC · sztereó · 48 kHz · angol") in rows            # a második hangsáv
    assert d["Feliratok"] == "magyar, angol"
    assert d["Felvétel dátuma"].startswith("2025. október 14., kedd, ")
    data["streams"][0]["side_data_list"] = [{"side_data_type": "DOVI configuration record"}]
    assert dict(media_rows(data)[1])["Minőség"].endswith("Dolby Vision")
    assert quality_text(1920, 800) == "Full HD (1080p)"                  # mozis képarány
    assert quality_text(1280, 720) == "HD (720p)"
    assert quality_text(720, 576) == "SD (576p)"
    assert quality_text(640, 360) == "SD (360p)"


def test_zene_adatai():
    from kapocs.tulajdonsagok import media_rows
    title, rows = media_rows({"format": {"duration": "215", "bit_rate": "320000",
                                         "tags": {"ARTIST": "Valaki", "title": "Dal", "album": "Lemez"}},
                              "streams": [{"codec_type": "audio", "codec_name": "mp3", "channels": 2,
                                           "sample_rate": "44100"}]})
    d = dict(rows)
    assert title == "Hang" and d["Időtartam"] == "0:03:35" and d["Bitsebesség"] == "320 kbit/s"
    assert d["Hang"] == "MP3 · sztereó · 44,1 kHz" and d["Előadó"] == "Valaki" and d["Album"] == "Lemez"
    assert media_rows(None) is None and media_rows({"streams": [], "format": {}}) is None


def _show_and_wait(app, dlg, cond, secs=15):
    import time
    dlg.show()
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        if cond():
            break
        time.sleep(0.02)
    for _ in range(10):
        app.processEvents()
        time.sleep(0.01)


def _clipped_labels(dlg):
    """A tördelt címkék közül azok, amelyek alacsonyabbak, mint amennyit a szövegük kér."""
    from PyQt6.QtWidgets import QLabel
    return [w.text() for w in dlg.findChildren(QLabel)
            if w.isVisible() and w.wordWrap() and w.text()
            and w.height() < w.heightForWidth(w.width())]


@pytest.mark.skipif(not shutil.which("ffprobe") or not shutil.which("ffmpeg"),
                    reason="ffmpeg nélkül a valódi videó-próba kimarad")
def test_tulajdonsagok_valodi_videoval_es_nem_vagja_le_a_sorokat(app, tmp):
    import subprocess
    from PyQt6.QtGui import QFont
    from kapocs.tulajdonsagok import PropertiesDialog
    d = os.path.join(tmp, "Chicago.P.D.S13.1080p.AMZN.WEB-DL.DDP5.1.H.264-BNR")
    os.makedirs(d)
    v = os.path.join(d, "chicago.pd.s13e02.1080p.h264-bnr.mkv")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=25",
                    "-f", "lavfi", "-i", "sine=sample_rate=48000", "-t", "1", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", v], check=True, timeout=120)
    old = app.font()
    try:
        for pt in (None, 14):                                   # nagy betűméretnél se vágjon le
            if pt:
                f = QFont(old)
                f.setPointSize(pt)
                app.setFont(f)
            dlg = PropertiesDialog([v])
            _show_and_wait(app, dlg, lambda: dlg.media_form.rowCount() > 3)
            rows = {}
            f = dlg.media_form
            for i in range(f.rowCount()):
                lab = f.itemAt(i, f.ItemRole.LabelRole)
                fld = f.itemAt(i, f.ItemRole.FieldRole)
                if lab and fld:
                    rows[lab.widget().text()] = fld.widget().text()
            assert rows["Minőség:"] == "Full HD (1080p)" and rows["Méretek:"] == "1920 × 1080"
            assert rows["Képkockaszám:"] == "25 fps" and rows["Hang:"].startswith("AAC")
            assert not _clipped_labels(dlg)
            dlg.reject()
    finally:
        app.setFont(old)


def test_tarsitott_alkalmazas_megjelenitese(app, tmp, monkeypatch):
    from kapocs import tulajdonsagok
    from kapocs.tulajdonsagok import PropertiesDialog, associated_app
    from PyQt6.QtWidgets import QLabel
    apps = os.path.join(tmp, "apps")
    os.makedirs(apps)
    with open(os.path.join(apps, "bongeszo.desktop"), "w", encoding="utf-8") as f:
        f.write(chr(10).join(["[Desktop Entry]", "Name=Web Browser", "Name[hu]=Minta Böngésző", "Icon=web-browser", ""]))
    monkeypatch.setattr(tulajdonsagok, "_default_desktop_id", lambda m: "bongeszo.desktop" if m == "text/html" else "")
    assert associated_app("text/html", app_dirs=[apps]) == ("Minta Böngésző", "web-browser")
    assert associated_app("application/octet-stream", app_dirs=[apps]) == ("", "")
    monkeypatch.setattr(tulajdonsagok, "associated_app", lambda m, app_dirs=None: ("Minta Böngésző", "") if m == "text/html" else ("", ""))
    html = os.path.join(tmp, "oldal.html")
    open(html, "w").close()
    dlg = PropertiesDialog([html])
    texts = [w.text() for w in dlg.findChildren(QLabel)]
    assert "Társítva:" in texts and "Minta Böngésző" in texts
    dlg.reject()
    binf = os.path.join(tmp, "ismeretlen.bin")
    open(binf, "wb").write(bytes([0, 1, 2]))
    dlg2 = PropertiesDialog([binf])
    texts2 = [w.text() for w in dlg2.findChildren(QLabel)]
    assert "Társítva:" in texts2 and "Nincs társítva" in texts2
    dlg2.reject()


def test_rejtett_kiterjesztes(app, tmp_path):
    from PyQt6.QtCore import QSettings
    from PyQt6.QtTest import QTest
    from kapocs.fajlkezelo import FileTypeFilter
    from kapocs.almappa_kereso import walk
    from kapocs.tulajdonsagok import PropertiesDialog, hidden_types
    st = QSettings(str(tmp_path/'prefs.ini'), QSettings.Format.IniFormat)
    root = tmp_path / 'files'
    root.mkdir()
    folder = root / 'folder.txt'
    folder.mkdir()
    for path in (root/'a.txt', root/'B.TXT', root/'c.mp4', folder/'inside.txt'):
        path.write_text('sample')
    dlg = PropertiesDialog([str(root/'a.txt')])
    dlg.type_settings = st
    dlg.hidden_type.setChecked(True)
    dlg.accept()
    assert hidden_types(st) == {'.txt'}
    model = FileTypeFilter()
    idx = model.setRootPath(str(root))
    for _ in range(50):
        idx = model.index(str(root))
        if model.rowCount(idx) == 4:
            break
        QTest.qWait(20)
    model.set_excluded(hidden_types(st))
    assert sorted(model.fileName(model.index(i, 0, idx)) for i in range(model.rowCount(idx))) == ['c.mp4','folder.txt']
    assert not list(walk(str(root), 'inside', excluded=hidden_types(st)))
    model.set_excluded(frozenset())
    assert model.rowCount(idx) == 4
    assert list(walk(str(root), 'inside', True)) == [str(folder/'inside.txt')]
    assert (root/'B.TXT').read_text() == 'sample'
