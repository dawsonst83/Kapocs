"""A Kapocs KDE Connect-olvasója az ál-szolgáltatással szemben (külön folyamatban fut)."""
import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import PyQt6.QtWebEngineWidgets  # noqa: E402,F401
from PyQt6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])
from kapocs.kdeconnect import KDEConnect  # noqa: E402

k = KDEConnect()
print(json.dumps(dict(available=k.available(), devices=k.devices())))
