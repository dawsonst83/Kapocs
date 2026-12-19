#!/usr/bin/env python3
"""A Kapocs Firefox-gazdája (natív üzenetküldés).

A Firefox a Kapocs letöltő bővítmény kérésére indítja el: a szabványos bemeneten kap egy
üzenetet (4 bájt hossz + JSON), a letöltést átadja a futó Kapocsnak (helyi socketen, ugyanúgy,
mint a Dolphin „Küldés Kapoccsal” menüje), és válaszol. Ha a Kapocs nem fut, elindítja a tálcán.
Önálló fájl: a kapocs csomagból semmit nem tölt be, csak a PyQt6 hálózati részét.
"""
import json
import os
import struct
import subprocess
import sys
import time

APP_ID = "kapocs"
MAX_MSG = 4 * 1024 * 1024
PKG_DIR = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(PKG_DIR)


def read_message(stream):
    raw = stream.read(4)
    if len(raw) < 4:
        return None
    n = struct.unpack("@I", raw)[0]
    if n > MAX_MSG:
        return None
    data = stream.read(n)
    try:
        return json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None


def write_message(stream, obj):
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    stream.write(struct.pack("@I", len(data)) + data)
    stream.flush()


def clean_download(msg) -> dict:
    """Csak a várt mezők, ésszerű méretben; http(s) link nélkül None."""
    if not isinstance(msg, dict):
        return None
    url = str(msg.get("url") or "")
    if not url.lower().startswith(("http://", "https://")) or len(url) > 16384:
        return None
    folder = str(msg.get("folder") or "")
    if folder and not os.path.isabs(folder):
        folder = ""
    cookies = []
    for c in msg.get("cookies") or []:
        if isinstance(c, dict) and c.get("name") and c.get("domain"):
            cookies.append({k: c.get(k) for k in ("name", "value", "domain", "path", "secure", "hostOnly")})
        if len(cookies) >= 300:
            break
    fname = os.path.basename(str(msg.get("filename") or "").replace("\\", "/"))[:255]   # csak a név
    return {"url": url, "filename": fname, "folder": folder[:4096],
            "referrer": str(msg.get("referrer") or "")[:8192], "ua": str(msg.get("ua") or "")[:400],
            "cookies": cookies, "source": "firefox"}


def send_to_kapocs(payload: bytes, wait_ms=150) -> bool:
    from PyQt6.QtNetwork import QLocalSocket
    sock = QLocalSocket()
    sock.connectToServer(APP_ID)
    if not sock.waitForConnected(wait_ms):
        return False
    sock.write(payload)
    sock.flush()
    while sock.bytesToWrite() > 0:
        if not sock.waitForBytesWritten(3000):
            sock.abort()
            return False
    sock.disconnectFromServer()
    if sock.state() != QLocalSocket.LocalSocketState.UnconnectedState:
        sock.waitForDisconnected(1000)
    return True


def launch_command() -> list:
    """A telepített indító (~/.local/bin/kapocs), fejlesztői mappában az inditas.py.
    Valódi fájlból indul, hogy az önfrissítés utáni újraindítás is megtalálja."""
    dev = os.path.join(APP_DIR, "inditas.py")
    if os.path.isfile(dev):
        return [sys.executable, dev, "--hidden"]
    for cand in (os.path.expanduser("~/.local/bin/kapocs"), "/usr/bin/kapocs", "/usr/local/bin/kapocs"):
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return [cand, "--hidden"]
    code = f"import sys; sys.path.insert(0, {APP_DIR!r}); from kapocs.main import main; sys.exit(main())"
    return [sys.executable, "-c", code, "--hidden"]


def launch_kapocs():
    subprocess.Popen(launch_command(), cwd=os.path.expanduser("~"),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def handle(msg) -> dict:
    if isinstance(msg, dict) and msg.get("action") == "ping":
        return {"ok": True}
    if not isinstance(msg, dict) or msg.get("action") != "download":
        return {"ok": False, "error": "ismeretlen kérés"}
    dl = clean_download(msg)
    if dl is None:
        return {"ok": False, "error": "csak http(s) link tölthető le"}
    from PyQt6.QtCore import QCoreApplication
    _app = QCoreApplication.instance() or QCoreApplication([APP_ID + "-firefox"])  # noqa: F841
    from PyQt6.QtCore import QSettings
    if not QSettings(APP_ID, APP_ID).value("opt/firefox_downloads", True, type=bool):
        return {"ok": False, "error": "A Firefox-letöltések fogadása kikapcsolva"}
    payload = json.dumps({"cmd": "download", "dl": dl}, ensure_ascii=False).encode("utf-8")
    if send_to_kapocs(payload):
        return {"ok": True}
    launch_kapocs()
    deadline = time.monotonic() + 25                   # a Kapocs indulása pár másodperc
    while time.monotonic() < deadline:
        time.sleep(0.15)                                 # amint a Kapocs megnyitotta a socketet
        if send_to_kapocs(payload):
            return {"ok": True, "started": True}
    return {"ok": False, "error": "a Kapocs nem indult el"}


def main():
    msg = read_message(sys.stdin.buffer)
    if msg is None:
        return 1
    try:
        reply = handle(msg)
    except Exception as e:                             # a Firefox a választ várja
        reply = {"ok": False, "error": str(e)[:200]}
    write_message(sys.stdout.buffer, reply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
