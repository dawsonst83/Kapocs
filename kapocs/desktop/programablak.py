"""Az oldalsávról indított új programablak elhelyezése KDE Plasma alatt."""

import configparser
import json
import os
from pathlib import Path
import shutil
import tempfile
import uuid

from PyQt6.QtCore import QObject, QPoint, QRect, QSize, QStandardPaths, Qt, QTimer, pyqtClassInfo, pyqtSlot
from PyQt6.QtDBus import QDBusConnection, QDBusMessage
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QToolButton, QWidget


SLIDE_EFFECT = "kapocs-quick-slide"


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


def placement_script(app_ids, pane, service, path, token):
    names = json.dumps(app_ids, ensure_ascii=True)
    geometry = json.dumps(dict(x=pane.x(), y=pane.y(), width=pane.width(), height=pane.height()))
    endpoint = ", ".join(json.dumps(value) for value in (service, path, "org.kapocs.QuickWindows"))
    ticket = json.dumps(token)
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
    if (!{json.dumps(service)}) return;
    const windowId = String(window.internalId);
    function report(event) {{
        callDBus({endpoint}, "windowEvent", {ticket}, event, windowId);
    }}
    function activated(active) {{
        if (active && String(active.internalId) === windowId) report("active");
    }}
    function removed(closed) {{
        if (String(closed.internalId) !== windowId) return;
        workspace.windowActivated.disconnect(activated);
        workspace.windowRemoved.disconnect(removed);
        report("closed");
    }}
    workspace.windowActivated.connect(activated);
    workspace.windowRemoved.connect(removed);
    report("open");
}}
workspace.windowAdded.connect(place);
"""


def _kwin_call(path, interface, method, *args):
    message = QDBusMessage.createMethodCall("org.kde.KWin", path, interface, method)
    message.setArguments(list(args))
    return QDBusConnection.sessionBus().call(message, timeout=600)


def _unload(name):
    _kwin_call("/Scripting", "org.kde.kwin.Scripting", "unloadScript", name)


def _run_script(name, source):
    try:
        with tempfile.TemporaryDirectory(prefix="kapocs-kwin-") as directory:
            script = Path(directory) / "main.js"
            script.write_text(source, encoding="utf-8")
            reply = _kwin_call("/Scripting", "org.kde.kwin.Scripting", "loadScript", str(script), name)
            args = reply.arguments()
            if reply.type() != QDBusMessage.MessageType.ReplyMessage or not args or args[0] < 0:
                return False
            result = _kwin_call(f"/Scripting/Script{args[0]}", "org.kde.kwin.Script", "run")
            if result.type() == QDBusMessage.MessageType.ReplyMessage:
                return True
            _unload(name)
    except OSError:
        pass
    return False


def _load_slide_effect():
    path, interface = "/Effects", "org.kde.kwin.Effects"
    reply = _kwin_call(path, interface, "isEffectLoaded", SLIDE_EFFECT)
    if reply.type() != QDBusMessage.MessageType.ReplyMessage:
        return False
    if reply.arguments() == [True]:
        return True
    source = Path(__file__).with_name(SLIDE_EFFECT)
    data = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    if not data:
        return False
    try:
        shutil.copytree(source, Path(data) / "kwin" / "effects" / SLIDE_EFFECT, dirs_exist_ok=True)
    except OSError:
        return False
    _kwin_call(path, interface, "loadEffect", SLIDE_EFFECT)
    reply = _kwin_call(path, interface, "isEffectLoaded", SLIDE_EFFECT)
    return reply.type() == QDBusMessage.MessageType.ReplyMessage and reply.arguments() == [True]


class QuickWindows(QObject):
    pyqtClassInfo("D-Bus Interface", "org.kapocs.QuickWindows")

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.entries = {}
        self.active = None
        self.slide_marker = None
        self.bus = QDBusConnection.sessionBus()
        self.path = "/QuickWindows/" + uuid.uuid4().hex
        self.registered = self.bus.registerObject(
            self.path, self, QDBusConnection.RegisterOption.ExportAllSlots)
        self.panel = QWidget()
        self.row = QHBoxLayout(self.panel)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(4)
        head = window.home_page.header_layout
        head.insertWidget(head.count() - 1, self.panel)
        self.panel.hide()
        self.shortcuts = []
        for keys, step in (("Ctrl+Tab", 1), ("Ctrl+Shift+Tab", -1)):
            shortcut = QShortcut(QKeySequence(keys), window)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.setEnabled(False)
            shortcut.activated.connect(lambda direction=step: self.cycle(direction))
            self.shortcuts.append(shortcut)
        QApplication.instance().aboutToQuit.connect(self.close)

    def arm(self, item, pane):
        token = "kapocs-quick-launch-" + uuid.uuid4().hex
        self.entries[token] = {"item": item, "id": None, "button": None}
        service = self.bus.baseService() if self.registered else ""
        source = placement_script(_app_ids(item["target"]), pane, service, self.path, token)
        if not _run_script(token, source):
            self.entries.pop(token)
            return
        QTimer.singleShot(15000, lambda: self.expire(token))

    def expire(self, token):
        if token in self.entries and self.entries[token]["id"] is None:
            self.remove(token)

    def remove(self, token):
        entry = self.entries.pop(token)
        button = entry["button"]
        if button is not None:
            self.row.removeWidget(button)
            button.hide()
            button.deleteLater()
        if self.active == token:
            self.active = None
        self.refresh()
        _unload(token)

    def close(self):
        for token in list(self.entries):
            _unload(token)
        self.bus.unregisterObject(self.path)

    @pyqtSlot(str, str, str)
    def windowEvent(self, token, event, window_id):
        entry = self.entries.get(token)
        if entry is None:
            return
        if event == "open" and entry["id"] is None:
            from ..kezdolap_gyors import quick_action_icon

            item = entry["item"]
            button = QToolButton(self.panel)
            button.setAutoRaise(True)
            button.setCheckable(True)
            button.setIcon(quick_action_icon(item))
            button.setIconSize(QSize(20, 20))
            button.setToolTip(item["label"])
            button.setAccessibleName(item["label"])
            button.setStyleSheet(
                "QToolButton { border: 1px solid transparent; border-radius: 6px; padding: 3px; }"
                "QToolButton:hover { background: rgba(67, 117, 204, 38); }"
                "QToolButton:checked { background: rgba(67, 117, 204, 84); border-color: #4874bd; }")
            button.clicked.connect(lambda: self.activate(token))
            self.row.addWidget(button)
            entry.update(id=window_id, button=button)
            self.active = token
        elif entry["id"] != window_id:
            return
        elif event == "closed":
            QTimer.singleShot(0, lambda: self.remove(token) if token in self.entries else None)
            return
        elif event == "active":
            self.active = token
        self.refresh()

    def refresh(self):
        opened = 0
        for token, entry in self.entries.items():
            button = entry["button"]
            if button is not None:
                button.setChecked(token == self.active)
                opened += 1
        self.panel.setVisible(opened > 0)
        for shortcut in self.shortcuts:
            shortcut.setEnabled(opened > 1)

    def cycle(self, direction):
        opened = [token for token, entry in self.entries.items() if entry["button"] is not None]
        if len(opened) > 1:
            index = opened.index(self.active) + direction if self.active in opened else 0
            self.activate(opened[index % len(opened)])

    def activate(self, token):
        self.refresh()
        if self.window.ctrl.locked:
            return
        previous = self.entries.get(self.active)
        target = self.entries[token]["id"]
        if previous is not None and self.active != token and _load_slide_effect():
            self._show_slide_marker(previous["id"], target)
            QTimer.singleShot(100, lambda: self._activate_window(target))
        else:
            self._activate_window(target)

    def _show_slide_marker(self, previous, target):
        if self.slide_marker is not None:
            self.slide_marker.close()
        marker = QWidget(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus
                         | Qt.WindowType.WindowTransparentForInput)
        marker.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        marker.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        marker.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        marker.setFixedSize(1, 1)
        marker.setWindowTitle(f"{SLIDE_EFFECT}:{previous}:{target}")
        self.slide_marker = marker
        marker.destroyed.connect(lambda: self._clear_slide_marker(marker))
        marker.show()
        QTimer.singleShot(400, lambda: self._close_slide_marker(marker))

    def _clear_slide_marker(self, marker):
        if self.slide_marker is marker:
            self.slide_marker = None

    def _close_slide_marker(self, marker):
        if self.slide_marker is marker:
            marker.close()
            self.slide_marker = None

    def _activate_window(self, target):
        if self.window.ctrl.locked or not any(entry["id"] == target for entry in self.entries.values()):
            return
        window_id = json.dumps(target)
        name = "kapocs-quick-switch-" + uuid.uuid4().hex
        source = f"""
const window = workspace.windowList().find(candidate => String(candidate.internalId) === {window_id});
if (window) {{
    window.minimized = false;
    workspace.activeWindow = window;
}}
"""
        if _run_script(name, source):
            QTimer.singleShot(1000, lambda: _unload(name))


def arm_quick_launch(window, item):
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

    if not hasattr(window, "_quick_windows"):
        window._quick_windows = QuickWindows(window)
    window._quick_windows.arm(item, pane)
