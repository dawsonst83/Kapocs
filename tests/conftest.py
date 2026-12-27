"""Közös beállítások a tesztekhez: képernyő nélküli Qt, ideiglenes beállítás-mappák."""
import json
import os
import sys
import tempfile

import pytest

_TMP = tempfile.mkdtemp(prefix="kapocs-teszt-")
# a próbák képernyője 1920×1080, a leggyakoribb kijelző (az offscreen alapja csak 800×800)
_SCREEN = os.path.join(_TMP, "kepernyo.json")
with open(_SCREEN, "w", encoding="utf-8") as f:
    json.dump({"screens": [dict(name="proba", x=0, y=0, width=1920, height=1080, logicalDpi=96,
                                logicalBaseDpi=96, dpr=1)]}, f)
if os.environ.get("QT_QPA_PLATFORM", "offscreen") == "offscreen":
    os.environ["QT_QPA_PLATFORM"] = f"offscreen:configfile={_SCREEN}"
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
os.environ["XDG_CONFIG_HOME"] = os.path.join(_TMP, "config")
os.environ["XDG_DATA_HOME"] = os.path.join(_TMP, "data")
os.environ["XDG_CACHE_HOME"] = os.path.join(_TMP, "cache")
os.environ["KAPOCS_MOUNTS"] = os.path.join(_TMP, "mounts")   # a valódi meghajtók kukáit a próbák nem láthatják
open(os.environ["KAPOCS_MOUNTS"], "w").close()
os.environ["KAPOCS_NO_FIREFOX_HOST"] = "1"          # a valódi Firefox-bejegyzéshez ne nyúljon
os.environ["KAPOCS_NO_PHISHING_LISTS"] = "1"        # az adathalász-listákat a próbák ne töltsék le
os.environ["KAPOCS_NO_INTRO"] = "1"                 # a megnyitási effekt ne fusson a próbák alatt
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# a Qt WebEngine-t a QApplication előtt kell betölteni (a programban is így van)
import PyQt6.QtWebEngineWidgets  # noqa: E402,F401


@pytest.fixture(scope="session")
def app():
    from PyQt6.QtWidgets import QApplication
    a = QApplication.instance() or QApplication(sys.argv)
    yield a
    a.processEvents()
    from kapocs.fajltarhely import shutdown_session
    from kapocs.kezdolap_web import shutdown_profiles
    shutdown_session()
    shutdown_profiles()
    a.processEvents()


@pytest.fixture
def socket_dir():
    # A pytest a teszt nevét is beleteszi az útvonalba, ami túl hosszú lehet az AF_UNIX számára; a TMPDIR is lehet hosszú.
    with tempfile.TemporaryDirectory(prefix="ipc-", dir="/tmp") as directory:
        yield directory


@pytest.fixture
def tmp(tmp_path):
    return str(tmp_path)


@pytest.fixture(scope="session")
def shared_ctrl(app, request):
    """Az egész futás alatt EGY főablak (vezérlő). Kettő egyszerre nem lehet: a beépített böngésző
    profiljai ugyanazon a néven összeakadnának (a GitHubon ettől összeomlott a próba)."""
    from kapocs.common import QSettings, APP_ID
    st = QSettings(APP_ID, APP_ID)
    st.setValue("opt/show_nearby", False)
    st.setValue("weather/city", "Budapest")
    st.setValue("security/scan_usb", False)             # a próba-meghajtókra ne induljon valódi ClamAV
    st.setValue("opt/shelf_tab", False)                 # a képernyő nélküli Qt a késve kitett fület tenné aktív ablakká
    from kapocs.main import Controller
    # Sem a tálca, sem a notify-send ne érje el a valódi asztalt.
    guard = pytest.MonkeyPatch()
    Controller.real_notify = Controller._notify
    guard.setattr(Controller, "_notify", lambda *args, **kwargs: None)
    # A Kezdőlap percenként futtatná a valódi `solaar show`-t, ami a gép saját egerét és billentyűzetét kérdezi.
    from kapocs import kezdolap
    guard.setattr(kezdolap, "peripheral_batteries", lambda: [])
    guard.setattr(kezdolap, "laptop_battery", lambda: None)             # laptopon futtatva se a valódi akku látsszon
    request.addfinalizer(guard.undo)
    c = Controller(app)
    c.window.resize(1200, 800)
    c.window.show()
    app.processEvents()
    yield c
    c.window.hide()
    c.shutdown()                       # az oldalak a profilok előtt (különben a végén figyelmeztet)


@pytest.fixture
def ctrl_home(shared_ctrl, app):
    """A főablak Kezdőlapja (a közös vezérlőből)."""
    w = shared_ctrl.window
    w.select(w.home_index)
    app.processEvents()
    return w.home_page, app


@pytest.fixture(autouse=True)
def _takaritas():
    """Minden próba után eltakarítja az elhagyott Qt-objektumokat. Különben több próba maradéka gyűlne össze,
    és egy későbbi, véletlen pillanatban, rossz sorrendben törlődne: ettől a Qt néha összeomlott."""
    yield
    import gc
    from PyQt6.QtCore import QCoreApplication, QEvent
    # A processEvents önmagában nem dolgozza fel a deleteLater kéréseket.
    # Ne a következő próba modális ablakában semmisüljenek meg a régi vezérlők.
    if QCoreApplication.instance() is not None:
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()


@pytest.fixture(autouse=True)
def _rejtett_hibak(_takaritas):
    """Az eseménykezelőkben és időzítőkben keletkezett hiba is buktassa meg a próbát. Kezelő nélkül a PyQt ilyenkor
    az egész futást leállíthatja, mint a GitHubon a 3.4.4 első feltöltésekor."""
    errors, old = [], sys.excepthook

    def hook(kind, value, trace):
        import traceback
        errors.append("".join(traceback.format_exception(kind, value, trace)))
    sys.excepthook = hook
    yield
    if sys.excepthook is hook:
        sys.excepthook = old
    assert not errors, "Hiba egy eseménykezelőben:\n" + "\n".join(errors[:3])


# ---------------------------------------------------------------- több gépen egyszerre
def split_files(counts, seconds, parts):
    """A tesztfájlok szétosztása nagyjából egyforma idejű részekre: {fájl: rész (1…parts)}.

    counts: {fájl: hány próba van benne}; seconds: a mért idők (idok.json), az új fájloké becsült."""
    cost = {name: seconds.get(name, 0.6 * count) for name, count in counts.items()}
    load, out = [0.0] * parts, {}
    for name in sorted(cost, key=lambda n: (-cost[n], n)):          # a leghosszabbtól, mindig a legüresebb részbe
        at = load.index(min(load))
        load[at] += cost[name]
        out[name] = at + 1
    return out


def pytest_collection_modifyitems(config, items):
    """KAPOCS_RESZ=2/4: csak a négy rész közül a második (a GitHub négy gépen, egyszerre futtatja őket)."""
    part = os.environ.pop("KAPOCS_RESZ", "")        # a próbákból indított további tesztek már ne osszanak
    if not part:
        return
    number, parts = map(int, part.split("/"))
    if not 1 <= number <= parts:
        raise pytest.UsageError(f"KAPOCS_RESZ hibás: {part}")
    counts = {}
    for item in items:
        counts[item.path.name] = counts.get(item.path.name, 0) + 1
    with open(os.path.join(os.path.dirname(__file__), "idok.json"), encoding="utf-8") as f:
        where = split_files(counts, json.load(f), parts)
    config.hook.pytest_deselected(items=[i for i in items if where[i.path.name] != number])
    items[:] = [i for i in items if where[i.path.name] == number]
