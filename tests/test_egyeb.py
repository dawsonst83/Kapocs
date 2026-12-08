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
