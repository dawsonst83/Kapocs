"""Az oldalsávról indított új programablak elhelyezése KDE Plasma alatt."""

import configparser
import json
import os
from pathlib import Path
import tempfile
import uuid

from PyQt6.QtCore import QPoint, QRect, QTimer
from PyQt6.QtDBus import QDBusConnection, QDBusMessage
from PyQt6.QtWidgets import QApplication


def right_pane(available, header_bottom, *, split_x=None, gap=10):
    if split_x is None:
        split_x = available.x() + available.width() // 2
    left = max(available.x(), split_x) + gap
    top = max(available.y(), header_bottom) + gap
    return QRect(left, top, max(0, available.right() + 1 - gap - left),
                 max(0, available.bottom() + 1 - gap - top))


def _app_ids(desktop_file):
    ids = {Path(desktop_file).stem.casefold()}
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read(desktop_file, encoding="utf-8")
        wm_class = parser.get("Desktop Entry", "StartupWMClass", fallback="").strip().casefold()
        if wm_class:
            ids.add(wm_class)
    except (OSError, UnicodeError, configparser.Error):
        pass
    return sorted(ids)


def placement_script(app_ids, pane):
    names = json.dumps(app_ids, ensure_ascii=True)
    geometry = json.dumps(dict(x=pane.x(), y=pane.y(), width=pane.width(), height=pane.height()))
    return f"""
const names = {names};
const pane = {geometry};
function place(window) {{
    if (!window.normalWindow || !window.moveable || window.fullScreen) return;
    const id = String(window.desktopFileName).toLowerCase().replace(/\\.desktop$/, "").split("/").pop();
    const cls = String(window.resourceClass).toLowerCase();
    if (!names.includes(id) && !names.includes(cls)) return;
    workspace.windowAdded.disconnect(place);
    window.setMaximize(false, false);
    const previous = window.frameGeometry;
    const frame = {{
        x: pane.x,
        y: pane.y,
        width: window.resizeable ? pane.width : previous.width,
        height: window.resizeable ? pane.height : previous.height
    }};
    window.frameGeometry = frame;
}}
workspace.windowAdded.connect(place);
"""


def _kwin_call(path, interface, method, *args):
    message = QDBusMessage.createMethodCall("org.kde.KWin", path, interface, method)
    message.setArguments(list(args))
    return QDBusConnection.sessionBus().call(message, timeout=600)


def arm_quick_launch(window, desktop_file):
    handle = window.windowHandle()
    if handle is None or handle.screen() is None:
        return
    screen = handle.screen()
    full = screen.geometry()
    if full.width() < 2 * full.height():
        return
    header = window.home_page.header_glass
    header_bottom = header.mapToGlobal(QPoint(0, header.height())).y()
    split_x = full.x() + full.width() // 2
    pane = right_pane(screen.availableGeometry(), header_bottom, split_x=split_x)
    if pane.isEmpty():
        return

    name = "kapocs-quick-launch-" + uuid.uuid4().hex
    interface = "org.kde.kwin.Scripting"

    def unload():
        _kwin_call("/Scripting", interface, "unloadScript", name)

    try:
        with tempfile.TemporaryDirectory(prefix="kapocs-kwin-") as directory:
            script = os.path.join(directory, "placement.js")
            Path(script).write_text(placement_script(_app_ids(desktop_file), pane), encoding="utf-8")
            reply = _kwin_call("/Scripting", interface, "loadScript", script, name)
            args = reply.arguments()
            if reply.type() != QDBusMessage.MessageType.ReplyMessage or not args or args[0] < 0:
                return
            result = _kwin_call(f"/Scripting/Script{args[0]}", "org.kde.kwin.Script", "run")
            if result.type() != QDBusMessage.MessageType.ReplyMessage:
                unload()
                return
    except OSError:
        return

    app = QApplication.instance()
    app.aboutToQuit.connect(unload)

    def expire():
        app.aboutToQuit.disconnect(unload)
        unload()

    QTimer.singleShot(15000, expire)
