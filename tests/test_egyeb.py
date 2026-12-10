"""Jelszó, időjárás, önfrissítés, beállítások mentése."""
import io
import json
import os
import tarfile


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
    finally:
        sys.excepthook = old
        import faulthandler
        faulthandler.disable()
    with open(log, encoding="utf-8") as f:
        assert "ValueError: próba hiba" in f.read()
    assert shown and "a Kapocs fut tovább" in shown[0]
