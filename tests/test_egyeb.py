"""Jelszó, időjárás, önfrissítés, beállítások mentése."""
import io
import json
import os
import tarfile
import types


def test_jelszo_lenyomat():
    from kapocs.zar import hash_password, check_password
    h = hash_password("titok123")
    assert "titok" not in h and check_password("titok123", h) and not check_password("rossz", h)


def test_idojaras_feldolgozas():
    from kapocs.idojaras import parse_forecast, fmt_temp
    d = parse_forecast({"current": {"temperature_2m": 4.3, "weather_code": 2, "wind_speed_10m": 8.9, "is_day": 0},
                        "daily": {"time": ["2026-12-08", "2026-12-09"], "weather_code": [61, 95],
                                  "temperature_2m_max": [5, -0.6], "temperature_2m_min": [1, -3],
                                  "precipitation_probability_max": [80, 30]}}, "Budapest")
    assert d["kind"] == "partly" and d["night"] and [x["kind"] for x in d["days"]] == ["rain", "storm"]
    assert fmt_temp(-0.6) == "−1 °C"


def _tarball(pkg_dir, version, broken=False):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for root, _d, files in os.walk(pkg_dir):
            for fn in files:
                if fn.endswith(".pyc"):
                    continue
                full = os.path.join(root, fn)
                data = open(full, "rb").read()
                rel = os.path.relpath(full, os.path.dirname(pkg_dir))
                if fn == "common.py":
                    data = data.replace(b'APP_VERSION = "', b'APP_VERSION = "9.9" #"', 1) if version else data
                if broken and fn == "ablak.py":
                    data += b"\ndef hibas(:\n"
                ti = tarfile.TarInfo("Kapocs-main/" + rel)
                ti.size = len(data)
                t.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


def test_onfrissites_hibas_es_jo_csomag_es_visszaallitas(app, tmp, monkeypatch):
    import shutil
    import kapocs
    from kapocs import frissites as f
    app_dir = os.path.join(tmp, "kapocs-app")
    pkg = os.path.join(app_dir, "kapocs")
    shutil.copytree(os.path.dirname(kapocs.__file__), pkg, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setattr(f, "PKG_DIR", pkg)
    monkeypatch.setattr(f, "APP_DIR", app_dir)
    monkeypatch.setattr(f, "BACKUP_DIR", os.path.join(app_dir, "kapocs.elozo"))
    src = os.path.dirname(kapocs.__file__)
    ver = lambda: open(os.path.join(pkg, "common.py")).read().split('APP_VERSION = "')[1].split('"')[0]
    old = ver()
    try:
        f._install_from_tarball(_tarball(src, True, broken=True))
        raise AssertionError("hibás csomag települt")
    except Exception as e:                       # noqa: BLE001 – a fordítási hibát várjuk
        assert "hibas" in str(e) or "invalid syntax" in str(e) or "SyntaxError" in type(e).__name__ \
            or "PyCompileError" in type(e).__name__
    assert ver() == old
    assert f._install_from_tarball(_tarball(src, True)) == "9.9" and ver() == "9.9"
    assert f.rollback() == "" and ver() == old


def test_ci_allapot_ertelmezese():
    from kapocs.frissites import ci_verdict
    assert ci_verdict({"total_count": 0, "check_runs": []}) == "nincs"
    runs = lambda *cs: {"total_count": len(cs), "check_runs": [dict(status=s, conclusion=c) for s, c in cs]}
    assert ci_verdict(runs(("completed", "success"))) == "zold"
    assert ci_verdict(runs(("completed", "success"), ("in_progress", None))) == "fut"
    assert ci_verdict(runs(("completed", "failure"))) == "piros"


def test_beallitasok_mentese_es_visszatoltese(app, tmp):
    from kapocs.common import QSettings, APP_ID
    from kapocs.beallitasok import export_settings, import_settings
    st = QSettings(APP_ID, APP_ID)
    st.setValue("weather/city", "Budapest")
    st.setValue("files/drives", json.dumps(["~"]))
    st.setValue("lock/hash", "scrypt$aa$bb")
    path = os.path.join(tmp, "mentes.json")
    export_settings(st, path)
    data = json.load(open(path, encoding="utf-8"))
    assert data["values"]["weather/city"] == "Budapest" and "lock/hash" not in data["values"]
    st.setValue("weather/city", "Szeged")
    import_settings(st, path)
    assert st.value("weather/city") == "Budapest" and st.value("lock/hash") == "scrypt$aa$bb"
    st.remove("lock/hash")                                # különben a közös főablak tétlenség után zárolna


def test_atviteli_elozmenyek_eltavolitas_es_torles(app):
    from kapocs.common import record_transfer, load_history, remove_history, clear_history
    clear_history()
    record_transfer("kozeli", "in", "a.txt", "Telefon")
    record_transfer("tavoli", "out", "b.txt", "Tesó")
    h = load_history()
    assert [x["name"] for x in h] == ["b.txt", "a.txt"]
    remove_history(h[0]["t"])
    assert [x["name"] for x in load_history()] == ["a.txt"]
    clear_history()
    assert load_history() == []


def test_folyamatban_levo_letoltes_a_kezdolapon(ctrl_home, monkeypatch):
    h, app = ctrl_home

    class D:                                     # egy futó letöltés helyettese
        id, name, state, done, total, speed = "x1", "film.mkv", "running", 50, 200, 1024 * 1024

        def eta(self):
            return 90
    monkeypatch.setattr(h.ctrl.downloads, "items", [D()])
    h.refresh_history()
    first = h.hist_list.item(0)
    assert h.c_hist.title.text() == "<b>Átvitelek és letöltések</b>"
    assert first.text().startswith("film.mkv") and "25%" in first.text()
    assert "/s" in first.text()
    assert first.data(0x0100)[0] == "active"
    assert "00:01:30" in first.text() and "film.mkv   ↓ 25%" in first.text()
    D.done = 100
    h.refresh_history()                          # csak a szám változik: ugyanaz a sor, új szöveg
    assert h.hist_list.item(0) is first or "50%" in h.hist_list.item(0).text()
    assert "50%" in h.hist_list.item(0).text()
    monkeypatch.setattr(h.ctrl.downloads, "items", [])
    h.refresh_history()


def test_ora_perc_masodperc():
    from kapocs.common import clock_time
    assert clock_time(200) == "00:03:20" and clock_time(3 * 3600 + 5) == "03:00:05" and clock_time(-4) == "00:00:00"


def test_megnyitas_kerdes_nelkul_az_alapertelmezett_programmal(monkeypatch):
    """A Qt megnyitója KDE-n minden fájlnál programválasztót mutatott; az xdg-open nem kérdez."""
    import kapocs.common as c
    calls = []
    monkeypatch.setattr(c.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(c.QProcess, "startDetached", lambda prog, args: calls.append((prog, args)) or (True, 1))
    monkeypatch.setattr(c.QDesktopServices, "openUrl", lambda url: calls.append(("qt", url)) or True)
    assert c.open_file("/tmp/untitled.txt")
    assert calls == [("xdg-open", ["/tmp/untitled.txt"])]


def test_hibafogo_naplozza_es_nem_allitja_le_a_programot(app, tmp, monkeypatch):
    import sys
    from kapocs import main as km
    shown = []
    monkeypatch.setattr(km.QMessageBox, "exec", lambda self: shown.append(self.text()) or 0)
    old = sys.excepthook
    log = os.path.join(tmp, "hibanaplo.txt")
    try:
        hook = km.install_error_handlers(log)
        try:
            raise ValueError("próba hiba")
        except ValueError:
            hook(*sys.exc_info())
            hook(ValueError, ValueError("második"), None)
            assert not shown                # rajzolás közben nem nyílhat ablak, attól a Qt összeomlik
        app.processEvents()
        assert len(shown) == 1              # egyszerre csak egy üzenet
        hook(ValueError, ValueError("harmadik"), None)
        app.processEvents()
    finally:
        sys.excepthook = old
        import faulthandler
        faulthandler.disable()
    with open(log, encoding="utf-8") as f:
        assert "ValueError: próba hiba" in f.read()
    assert len(shown) == 2 and "a Kapocs fut tovább" in shown[0] and "ValueError: próba hiba" in shown[0]


def test_rajzolas_kozbeni_hibatol_nem_all_le(app, tmp, monkeypatch):
    """2026-12-28: a lapváltó effekt rajzolási hibája a rajzolás közben nyíló üzenettől bezárta a Kapcsot."""
    import faulthandler
    import sys
    from PyQt6.QtWidgets import QWidget
    from kapocs import main as km
    painting, shown = [], []

    class Hibas(QWidget):
        def paintEvent(self, event):
            painting.append(1)
            try:
                raise AttributeError("yoffset")
            finally:
                painting.append(0)

    def exec_(self):
        shown.append(painting[-1])
        return 0
    monkeypatch.setattr(km.QMessageBox, "exec", exec_)
    old = sys.excepthook
    widget = Hibas()
    try:
        km.install_error_handlers(os.path.join(tmp, "hibanaplo.txt"))
        widget.resize(60, 40)
        widget.grab()
        assert painting and not shown
        app.processEvents()
        assert shown == [0]
    finally:
        sys.excepthook = old
        widget.deleteLater()
        faulthandler.disable()


def test_leallt_rclone_csatolas_nem_jelenik_meg(app, monkeypatch):
    """Leállt rclone („Transport endpoint is not connected”): kimarad, a többi felhő-mappa megmarad."""
    from kapocs import meghajtok as m
    monkeypatch.setattr(m, "parse_mounts", lambda text: [
        ("gd", "/home/x/GoogleDrive", "fuse.rclone", ""), ("halott", "/mnt/halott", "fuse.rclone", ""),
        ("rossz", "/mnt/rossz", "fuse.rclone", ""), ("sda1", "/mnt/adat", "ext4", "")])

    def statvfs(root):
        if root != "/home/x/GoogleDrive":
            raise OSError("Transport endpoint is not connected")
        return types.SimpleNamespace(f_blocks=100, f_frsize=1, f_bavail=40)
    monkeypatch.setattr(m.os, "statvfs", statvfs)
    drives = m.fuse_cloud_drives()
    assert [(d.path, d.label, d.cloud) for d in drives] == [("/home/x/GoogleDrive", "Google Drive", True)]


def test_mentesi_mappa_ha_eltunt(tmp, monkeypatch):
    from kapocs.common import QSettings, APP_ID, save_dir, downloads_dir
    st = QSettings(APP_ID, APP_ID)
    old = st.value("save/dir", "")
    try:
        st.setValue("save/dir", tmp)
        assert save_dir() == tmp
        st.setValue("save/dir", os.path.join(tmp, "lehuzott-pendrive", "Kapott"))
        assert save_dir() == downloads_dir()             # nem egy nem létező helyre
    finally:
        st.setValue("save/dir", old)


def test_csempe_ikon_gyorsitotar_es_kitoltott_lucide(app):
    from kapocs.common import mac_tile_icon, lucide_pixmap, _svg_cache
    from PyQt6.QtGui import QColor
    a = mac_tile_icon("wifi", "#123456")
    assert mac_tile_icon("wifi", "#123456") is a            # ugyanaz, nem rajzolja újra
    assert mac_tile_icon("wifi", "#654321") is not a
    # fill="currentColor" is a megadott színt kapja (pl. egy pötty)
    import kapocs.common as c
    d = os.path.join(os.path.dirname(c.__file__), "ikonok")
    path = os.path.join(d, "_teszt_potty.svg")
    with open(path, "w") as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor">'
                '<circle cx="12" cy="12" r="10" fill="currentColor"/></svg>')
    try:
        pm = lucide_pixmap("_teszt_potty", 24, "#FF0000")
        col = pm.toImage().pixelColor(12, 12)
        assert col.red() > 200 and col.green() < 60 and col.blue() < 60
    finally:
        os.remove(path)
        _svg_cache.pop(("_teszt_potty", 24, "#FF0000", 2.0), None)


def test_oldalsav_gomb_pixeles_betuvel_es_ejtoterulet(app):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont, QIcon
    from PyQt6.QtCore import QtMsgType, qInstallMessageHandler
    from kapocs.elemek import SideButton, DropArea
    msgs = []
    old = qInstallMessageHandler(lambda t, ctx, m: msgs.append(m))
    try:
        b = SideButton(QIcon(), "Teszt gomb")
        f = QFont(b.font())
        f.setPixelSize(13)                                # pontméret nélkül (-1)
        b.setFont(f)
        b.resize(220, 44)
        b.grab()                                          # a név kirajzolása
    finally:
        qInstallMessageHandler(old)
    assert not any("Point size <= 0" in m for m in msgs)
    assert DropArea("x", lambda p: None).cursor().shape() != Qt.CursorShape.PointingHandCursor
    assert DropArea("x", lambda p: None, on_click=lambda: None).cursor().shape() == Qt.CursorShape.PointingHandCursor


def test_ujrainditas_parancsa():
    import sys
    from kapocs import frissites as f
    launcher = "/home/x/.local/bin/kapocs"
    assert f.restart_command(True, [launcher, "--hidden"]) == [sys.executable, launcher]
    assert f.restart_command(False, [launcher]) == [sys.executable, launcher, "--hidden"]
    inside = os.path.join(f.PKG_DIR, "__main__.py")             # python -m kapocs
    cmd = f.restart_command(True, [inside])
    assert cmd[:2] == [sys.executable, "-c"] and "from kapocs.main import main" in cmd[2]


def test_frissites_proba_nelkul_nem_telepit(monkeypatch):
    """A feltöltés utáni pillanatban (még nincs próba) nem telepít, vár."""
    from kapocs import frissites as f
    got = []
    u = f.Updater()
    monkeypatch.setattr(f, "latest_commit", lambda: "abc")
    monkeypatch.setattr(f, "remote_version", lambda sha: "99.0.0")
    monkeypatch.setattr(f, "ci_status", lambda sha: "nincs")
    monkeypatch.setattr(f, "is_installed_copy", lambda: True)
    monkeypatch.setattr(f, "_install_from_tarball", lambda data: got.append("TELEPÍTVE") or "99.0.0")
    monkeypatch.setattr(u, "_emit", lambda *a: got.append(a[0]))
    u._work(True)
    assert got == ["waiting"]


def test_frissites_korlat_uzenet(monkeypatch):
    import urllib.error
    from kapocs import frissites as f
    got = []
    u = f.Updater()
    monkeypatch.setattr(f, "latest_commit", lambda: (_ for _ in ()).throw(
        urllib.error.HTTPError("u", 403, "rate limit", {}, None)))
    monkeypatch.setattr(u, "_emit", lambda *a: got.append(a))
    u._work(False)
    assert got[0][0] == "error" and "korlát" in got[0][2]


def test_regi_mentes_irasvedett_fajllal(tmp):
    from kapocs.frissites import _force_remove
    d = os.path.join(tmp, "kapocs.elozo", "al")
    os.makedirs(d)
    p = os.path.join(d, "f.py")
    open(p, "w").close()
    os.chmod(p, 0o400)
    os.chmod(d, 0o500)
    _force_remove(os.path.join(tmp, "kapocs.elozo"))
    assert not os.path.exists(os.path.join(tmp, "kapocs.elozo"))
    f = os.path.join(tmp, "fajl-a-helyen")
    open(f, "w").close()
    _force_remove(f)
    assert not os.path.exists(f)


def test_folyamatok_exec_szokozzel_es_drm(tmp, monkeypatch):
    from kapocs import folyamatok as fo
    apps = os.path.join(tmp, "applications")
    os.makedirs(apps)
    with open(os.path.join(apps, "prog.desktop"), "w") as fh:
        fh.write('[Desktop Entry]\nName=Prog\nExec=env A=1 "/home/x/My Apps/prog" --flag %U\nIcon=p\n')
    monkeypatch.setattr(fo, "_desktop_dirs", lambda: [apps])
    monkeypatch.setitem(fo._DESKTOP, "index", None)
    idx = fo.desktop_index()
    assert idx.get("prog", ("",))[0] == "Prog" and "\"/home/x/my" not in idx    # nem vágta ketté
    monkeypatch.setitem(fo._DESKTOP, "index", None)
    # DRM: csak a /dev/dri/ leírókat olvassa
    proc = os.path.join(tmp, "proc")
    os.makedirs(os.path.join(proc, "7", "fdinfo"))
    os.makedirs(os.path.join(proc, "7", "fd"))
    for fd, target, info in (("3", "/dev/dri/renderD128",
                               "drm-client-id: 5\\ndrm-engine-gfx: 1000 ns\\ndrm-memory-vram: 4 MiB\\n"),
                              ("4", "socket:[123]", "drm-client-id: 6\\ndrm-engine-gfx: 999999 ns\\n")):
        os.symlink(target, os.path.join(proc, "7", "fd", fd))
        with open(os.path.join(proc, "7", "fdinfo", fd), "w") as fh:
            fh.write(info)
    assert fo.drm_fdinfo("7", proc=proc) == (1000, 4 * 1048576)


def test_idojaras_hianyos_adat_vesszos_varos_es_szalbiztos_mentes(app, monkeypatch):
    import threading
    import time
    from kapocs import idojaras as I
    # hiányos napi listák: nem dob IndexError-t
    d = I.parse_forecast({"current": {}, "daily": {"time": ["2026-12-11", "2026-12-12"],
                                                   "temperature_2m_max": [], "weather_code": [3]}}, "X")
    assert len(d["days"]) == 2 and d["days"][1]["hi"] is None
    # „Sopron, HU”: másodjára a vessző előtti névvel
    asked = []

    def fake_json(url):
        asked.append(url)
        return {"results": [{"latitude": 47.7, "longitude": 16.6, "name": "Sopron"}]} if "name=Sopron&" in url else {}
    monkeypatch.setattr(I, "_get_json", fake_json)
    assert I.geocode("Sopron, HU") == (47.7, 16.6, "Sopron") and len(asked) == 2
    # a QSettings-t csak a fő szál írja / olvassa
    main = threading.get_ident()

    class S:
        def __init__(self):
            self.d, self.threads = {}, set()

        def value(self, k, default=None):
            self.threads.add(threading.get_ident())
            return self.d.get(k, default)

        def setValue(self, k, v):
            self.threads.add(threading.get_ident())
            self.d[k] = v
    st = S()
    monkeypatch.setattr(I, "forecast", lambda lat, lon: {"current": {"temperature_2m": 3}, "daily": {}})
    f = I.WeatherFetcher(st)
    got = []
    f.done.connect(lambda data, err: got.append((data, err)))
    f.fetch("Sopron, HU")
    end = time.time() + 5
    while not got and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert got and got[0][1] == "" and "weather/last" in st.d and "weather/geo/sopron, hu" in st.d
    assert st.threads == {main}
    pm = I.weather_pixmap("storm", False, 20, dpr=2.0)
    assert pm.width() == 40 and pm.devicePixelRatio() == 2.0


def test_kezdolap_elemek_sotet_ikon_hosszu_nev_keskeny_oszlop(app):
    from PyQt6.QtGui import QFont, QFontMetrics
    from kapocs import common
    from kapocs.kezdolap_elemek import HCard, PeriphChip, DayWidget
    common.set_dark(False)
    c = HCard("Processzor", "cpu")
    light = c._icon_lbl.pixmap().toImage()
    common.set_dark(True)
    c._update_icon()
    assert c._icon_lbl.pixmap().toImage() != light                 # sötét módban más (világosabb)
    common.set_dark(False)
    chip = PeriphChip()
    chip.set(dict(name="Logitech MX Master 3S Wireless", kind="mouse", pct=80))
    assert "…" in chip.text.text() and "Logitech MX Master 3S Wireless" in chip.toolTip()
    day = DayWidget()
    day.set(dict(name="Sze", kind="rain", desc="Eső", hi=5, lo=1, rain=100), False)
    day.resize(46, 120)
    day.grab()                                                      # keskeny oszlop: kirajzolja, nem dob


def test_szabad_hely_figyelo_nem_nezi_a_nast(shared_ctrl, monkeypatch):
    from kapocs import kezdolap
    from kapocs.meghajtok import Drive
    home = shared_ctrl.window.home_page
    nas = Drive("/mnt/nas", "/mnt/nas", "NAS", True, network="192.168.1.10")
    asked = []
    monkeypatch.setattr(kezdolap, "usable_drives", lambda: [nas])
    monkeypatch.setattr(kezdolap.os, "statvfs", lambda p: asked.append(p) or os.statvfs("/"))
    monkeypatch.setattr(kezdolap, "nvme_temps", lambda: {})
    monkeypatch.setattr(home, "alert_load", lambda: None)
    home.check_alerts()
    assert asked == []


def test_letoltes_neve_rovidul_a_kartya_szelessegehez(app):
    from PyQt6.QtCore import QRect, QSize
    from PyQt6.QtWidgets import QListWidget, QListWidgetItem, QStyleOptionViewItem
    from kapocs.common import lucide_icon
    from kapocs.kezdolap import HomePage, TransferHistoryDelegate

    rows = QListWidget()
    delegate = TransferHistoryDelegate(rows)
    item = QListWidgetItem(lucide_icon("download", "#D68910"), "")
    rows.addItem(item)
    name = "Hosszú fájlnév " * 7 + "videó.mp4"
    details = "↓ 61% · 52,1 KB/s · 07:25:12"
    HomePage._set_history_text(item, (name, details))
    for width in (320, 580):
        option = QStyleOptionViewItem()
        option.initFrom(rows)
        option.rect = QRect(0, 0, width, 28)
        option.widget = rows
        option.decorationSize = QSize(20, 20)
        delegate.initStyleOption(option, rows.indexFromItem(item))
        assert option.text.endswith(details)
        assert "…" in option.text and name not in option.text
    assert item.text().startswith(name)


def test_atvitel_sor_nev_balra_adatok_jobbra(app):
    """A név a sor elején, a százalék / sebesség / hátralévő idő a jobb szélén áll."""
    from PyQt6.QtCore import QSize
    from PyQt6.QtGui import QColor, QPalette
    from PyQt6.QtWidgets import QFrame, QListWidget, QListWidgetItem
    from kapocs.common import lucide_icon
    from kapocs.kezdolap import HomePage, TransferHistoryDelegate
    rows = QListWidget()
    rows.setFrameShape(QFrame.Shape.NoFrame)
    rows.setIconSize(QSize(20, 20))
    rows.setItemDelegate(TransferHistoryDelegate(rows))
    colors = rows.palette()
    colors.setColor(QPalette.ColorRole.Base, QColor("white"))
    colors.setColor(QPalette.ColorRole.Text, QColor("black"))
    rows.setPalette(colors)
    for name, details in (("film.mkv", "↓ 25% · 1,0 MB/s · 00:01:30"), ("a.zip", "↓ 7%")):
        item = QListWidgetItem(lucide_icon("download", "#FFFFFF"), "")
        HomePage._set_history_text(item, (name, details))
        rows.addItem(item)
    rows.resize(600, 120)
    rows.show()
    app.processEvents()
    shot = rows.viewport().grab().toImage()
    for i in range(rows.count()):
        line = rows.visualItemRect(rows.item(i))
        dark = [x for x in range(shot.width())
                if any(shot.pixelColor(x, y).lightness() < 140 for y in range(line.top(), line.bottom()))]
        gap = max(b - a for a, b in zip(dark, dark[1:]))
        assert dark[0] < 50 and dark[-1] > line.right() - 12 and gap > 200
    rows.close()
