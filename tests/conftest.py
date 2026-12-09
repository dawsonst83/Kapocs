"""Közös beállítások a tesztekhez: képernyő nélküli Qt, ideiglenes beállítás-mappák."""
import os
import sys
import tempfile

import pytest

_TMP = tempfile.mkdtemp(prefix="kapocs-teszt-")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
os.environ["XDG_CONFIG_HOME"] = os.path.join(_TMP, "config")
os.environ["XDG_DATA_HOME"] = os.path.join(_TMP, "data")
os.environ["XDG_CACHE_HOME"] = os.path.join(_TMP, "cache")
os.environ["KAPOCS_NO_FIREFOX_HOST"] = "1"          # a valódi Firefox-bejegyzéshez ne nyúljon
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# a Qt WebEngine-t a QApplication előtt kell betölteni (a programban is így van)
import PyQt6.QtWebEngineWidgets  # noqa: E402,F401


@pytest.fixture(scope="session")
def app():
    from PyQt6.QtWidgets import QApplication
    a = QApplication.instance() or QApplication(sys.argv)
    yield a


@pytest.fixture
def tmp(tmp_path):
    return str(tmp_path)


@pytest.fixture
def ctrl_home(app):
    """A főablak Kezdőlapja (egy Controllerrel; a próbák között megosztva)."""
    import kapocs.main as M
    if not hasattr(ctrl_home, "c"):
        from kapocs.common import QSettings, APP_ID
        QSettings(APP_ID, APP_ID).setValue("opt/show_nearby", False)
        ctrl_home.c = M.Controller(app)
        ctrl_home.c.window.resize(1600, 1000)
        ctrl_home.c.window.show()
    w = ctrl_home.c.window
    w.select(w.home_index)
    app.processEvents()
    return w.home_page, app
