"""A Kapocs KDE Connect-műveletei az ál-szolgáltatással szemben (külön folyamatban fut)."""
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
d = k.devices()[0]
out = dict(media=d["media"], notes=d["notes"], sftp=d["sftp"], photo=d["photo"])
k.media_action("abc123", "Next")
k.media_action("abc123", "rm -rf")                 # ismeretlen művelet: nem küldi el
k.set_volume("abc123", 35)
out["volume_after"] = k.media("abc123")["volume"]
out["reply_ok"] = k.reply("abc123", "r-42", "Igen, 7-re")
out["before_mount"] = k.sftp_status("abc123")["mounted"]
k.sftp_mount("abc123")
out["after_mount"] = k.sftp_status("abc123")
k.request_photo("abc123", "/tmp/kép 1.jpg")
k.share("abc123", ["/tmp/a.jpg", "/tmp/b.jpg"])
print(json.dumps(out, ensure_ascii=False))
