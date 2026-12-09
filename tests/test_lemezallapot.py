"""NVMe-egészség: a UDisks2 (busctl --json) válaszának feldolgozása és az értékelés."""
import pytest


def _v(t, d):
    return {"type": t, "data": d}


OBJECTS = {"type": "a{oa{sa{sv}}}", "data": [{
    "/org/freedesktop/UDisks2/drives/Samsung_SSD_990_PRO_S1": {
        "org.freedesktop.UDisks2.Drive": {"Model": _v("s", "Samsung SSD 990 PRO 1TB"),
                                          "Serial": _v("s", "S1")},
        "org.freedesktop.UDisks2.NVMe.Controller": {"SmartCriticalWarning": _v("as", []),
                                                    "SmartPowerOnHours": _v("t", 4321),
                                                    "SmartUpdated": _v("t", 1796800000)}},
    "/org/freedesktop/UDisks2/drives/Kingston_K2": {
        "org.freedesktop.UDisks2.Drive": {"Model": _v("s", "KINGSTON SNV2S"), "Serial": _v("s", "K2")},
        "org.freedesktop.UDisks2.NVMe.Controller": {"SmartCriticalWarning": _v("as", ["spare"]),
                                                    "SmartPowerOnHours": _v("t", 9000),
                                                    "SmartUpdated": _v("t", 1796800000)}},
    "/org/freedesktop/UDisks2/drives/USB": {
        "org.freedesktop.UDisks2.Drive": {"Model": _v("s", "Pendrive"), "Serial": _v("s", "U1")}},
}]}

ATTRS = {
    "Samsung_SSD_990_PRO_S1": {"percent_used": _v("y", 3), "avail_spare": _v("y", 100),
                               "spare_thresh": _v("y", 10), "media_errors": _v("t", 0),
                               "total_data_written": _v("t", 12_500_000_000_000)},
    "Kingston_K2": {"percent_used": _v("y", 41), "avail_spare": _v("y", 5),
                    "spare_thresh": _v("y", 10), "media_errors": _v("t", 2)},
}


@pytest.fixture
def fake_udisks(monkeypatch):
    import kapocs.lemezallapot as L
    calls = []

    def busctl(*args, timeout=8):
        calls.append(args)
        if args[-1] == "GetManagedObjects":
            return OBJECTS
        if "SmartGetAttributes" in args:
            key = args[2].rsplit("/", 1)[-1]
            return {"type": "a{sv}", "data": [ATTRS[key]]} if key in ATTRS else None
        return None
    monkeypatch.setattr(L, "_busctl", busctl)
    monkeypatch.setattr(L, "sys_controllers", lambda *a: {"S1": "nvme1", "K2": "nvme2"})
    return calls


def test_egeszseg_beolvasasa(fake_udisks):
    from kapocs.lemezallapot import nvme_health, GOOD, BAD, detail_text
    h = nvme_health()
    assert set(h) == {"nvme1", "nvme2"}                 # a pendrive (nem NVMe) kimarad
    s = h["nvme1"]
    assert s["level"] == GOOD and s["short"] == "egészséges, 97% élettartam"
    assert s["power_on_hours"] == 4321 and s["model"] == "Samsung SSD 990 PRO 1TB"
    assert "Eddig írva: 12,5 TB" in detail_text(s)
    assert "Hátralévő élettartam: 97%" in detail_text(s)
    k = h["nvme2"]
    assert k["level"] == BAD and k["short"].startswith("cseréld hamarosan")
    assert "2 adathiba (médiahiba)" in k["notes"]


def test_hatralevo_elettartam():
    from kapocs.lemezallapot import life_left
    assert life_left(4) == 96 and life_left(0) == 100 and life_left(100) == 0 and life_left(130) == 0


def test_ertekeles():
    from kapocs.lemezallapot import assess, GOOD, WARN, BAD, UNKNOWN
    assert assess({"percent_used": 10, "avail_spare": 100, "spare_thresh": 10})[0] == GOOD
    assert assess({"percent_used": 85, "avail_spare": 100, "spare_thresh": 10})[0] == WARN
    assert assess({"percent_used": 100})[0] == BAD
    assert assess({"percent_used": 5, "media_errors": 1})[0] == WARN
    assert assess({"critical": ["temperature"], "percent_used": 5})[0] == WARN
    assert assess({"critical": ["readonly"]})[0] == BAD
    assert assess({"updated": 123})[:2] == (GOOD, "nincs hibajelzés")   # csak a tulajdonságok olvashatók
    assert assess({})[0] == UNKNOWN


def test_jelszot_nem_kerhet(monkeypatch):
    """A busctl soha ne dobjon fel jelszókérő ablakot (félóránként futna)."""
    import kapocs.lemezallapot as L
    seen = {}

    class R:
        returncode, stdout = 0, "{}"

    def run(cmd, **kw):
        seen["cmd"] = cmd
        return R()
    monkeypatch.setattr(L.shutil, "which", lambda n: "/usr/bin/busctl")
    monkeypatch.setattr(L.subprocess, "run", run)
    L._busctl("status")
    assert "--allow-interactive-authorization=no" in seen["cmd"]


def test_ertesites_csak_romlaskor(app):
    """A Kezdőlap egyszer szól, ha romlik egy lemez; ugyanarra nem szól újra."""
    from kapocs.lemezallapot import GOOD, WARN, BAD
    from kapocs.kezdolap import HomePage

    class Ctrl:
        def __init__(self):
            from kapocs.common import QSettings, APP_ID
            self.settings = QSettings(APP_ID, APP_ID)
            self.settings.remove("health/notified")
            self.sent = []

        def opt(self, k, d):
            return d

        def _notify(self, *a):
            self.sent.append(a[0])
        app_icon = None

    page = HomePage.__new__(HomePage)
    page.ctrl = Ctrl()
    page.health = {"nvme0": {"level": GOOD, "serial": "X", "short": "egészséges"}}
    page.alert_health()
    assert page.ctrl.sent == []
    page.health = {"nvme0": {"level": WARN, "serial": "X", "short": "figyelj rá"}}
    page.alert_health()
    page.alert_health()
    assert page.ctrl.sent == ["Figyelj egy lemezre"]
    page.health = {"nvme0": {"level": BAD, "serial": "X", "short": "cseréld"}}
    page.alert_health()
    assert page.ctrl.sent == ["Figyelj egy lemezre", "Egy lemez cserére szorul"]
