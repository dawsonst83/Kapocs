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
