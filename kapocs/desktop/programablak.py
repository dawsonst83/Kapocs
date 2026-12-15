"""Az oldalsávról indított új programablak elhelyezése KDE Plasma alatt."""

import configparser
import json
import os
from pathlib import Path
import shlex
import tempfile
import uuid

from PyQt6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt, QTimer, pyqtClassInfo, pyqtSlot
from PyQt6.QtDBus import QDBusConnection, QDBusMessage
from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QToolButton, QWidget

from ..common import FRAME, GAP
from ..kezdolap_web import clamp_panel_pct


QUICK_WINDOWS_INTERFACE = "org.kapocs.QuickWindows"
# Ezek csak elindítanak egy másik programot: a nevükből nem derül ki, melyik ablak a keresett.
WRAPPERS = {"env", "gamemoderun", "prime-run"}
LAUNCHERS = {"flatpak", "snap", "sh", "bash", "python", "python3", "java", "wine", "steam", "gtk-launch",
             "xdg-open", "sudo", "pkexec", "electron", "bwrap"}
GENERIC = {"desktop", "app", "application", "client", "launcher", "browser", "main"}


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
        flatpak = parser.get("Desktop Entry", "X-Flatpak", fallback="").strip().casefold()
        if flatpak:
            ids.add(flatpak)
        for word in shlex.split(parser.get("Desktop Entry", "Exec", fallback="")):
            name = Path(word).name.casefold()
            if not name or name.startswith(("-", "%")) or "=" in name:
                continue
            if name in WRAPPERS:
                continue
            if name not in LAUNCHERS:
                ids.add(name.removesuffix(".appimage"))
            break
    except (OSError, UnicodeError, ValueError, configparser.Error):
        pass
    for name in list(ids):                         # org.kde.dolphin → dolphin
        last = name.rsplit(".", 1)[-1]
        if name.count(".") >= 2 and len(last) > 2 and last not in GENERIC:
            ids.add(last)
    return sorted(ids)


def placement_script(app_ids, pane, service, path, token, *, discover=False):
    names = json.dumps(app_ids, ensure_ascii=True)
    geometry = json.dumps(dict(x=pane.x(), y=pane.y(), width=pane.width(), height=pane.height()))
    endpoint = ", ".join(json.dumps(value) for value in (service, path, QUICK_WINDOWS_INTERFACE))
    ticket = json.dumps(token)
    start = """
const stacked = workspace.stackingOrder || workspace.windowList();
const existing = Array.from(stacked).reverse().find(window => {
    if (!matches(window)) return false;
    const frame = window.frameGeometry;
    return frame.x >= pane.x - 24 && frame.x < pane.x + pane.width &&
           frame.y >= pane.y - 24 && frame.y < pane.y + pane.height;
});
if (existing) track(existing);
else report("missing", "");
""" if discover else """workspace.windowAdded.connect(place);
workspace.windowActivated.connect(reused);"""
    return f"""
const names = {names};
const pane = {geometry};
function matches(window) {{
    if (!window.normalWindow || window.fullScreen) return false;
    const app = String(window.desktopFileName).toLowerCase().replace(/\\.desktop$/, "").split("/").pop();
    const cls = String(window.resourceClass).toLowerCase();
    return names.includes(app) || names.includes(cls);
}}
function report(event, id) {{
    if ({json.dumps(service)}) callDBus({endpoint}, "windowEvent", {ticket}, event, id);
}}
function track(window) {{
    const id = String(window.internalId);
    function activated(active) {{
        if (active && String(active.internalId) === id) report("active", id);
    }}
    function removed(closed) {{
        if (String(closed.internalId) !== id) return;
        workspace.windowActivated.disconnect(activated);
        workspace.windowRemoved.disconnect(removed);
        report("closed", id);
    }}
    let framed = null;
    function shape() {{
        // Az üvegkeret csak addig látszik, amíg az ablak a kijelölt helyén van.
        const f = window.frameGeometry;
        const now = !window.minimized && !window.fullScreen &&
            Math.abs(f.x - pane.x) < 4 && Math.abs(f.y - pane.y) < 4 &&
            Math.abs(f.width - pane.width) < 4 && Math.abs(f.height - pane.height) < 4;
        if (now !== framed) {{
            framed = now;
            report(now ? "framed" : "unframed", id);
        }}
    }}
    workspace.windowActivated.connect(activated);
    workspace.windowRemoved.connect(removed);
    if (window.frameGeometryChanged) window.frameGeometryChanged.connect(shape);
    if (window.minimizedChanged) window.minimizedChanged.connect(shape);
    if (window.fullScreenChanged) window.fullScreenChanged.connect(shape);
    report("open", id);
    activated(workspace.activeWindow);
    shape();
}}
function place(window) {{
    if (!matches(window)) return;
    workspace.windowAdded.disconnect(place);
    workspace.windowActivated.disconnect(reused);
    if ({json.dumps(service)}) track(window);
    if (!window.moveable) return;
    window.setMaximize(false, false);
    const previous = window.frameGeometry;
    window.frameGeometry = {{
        x: pane.x,
        y: pane.y,
        width: window.resizeable ? pane.width : previous.width,
        height: window.resizeable ? pane.height : previous.height
    }};
}}
// Az egypéldányos program új ablak helyett a már futót hozza előre.
function reused(window) {{
    if (window) place(window);
}}
{start}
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


@pyqtClassInfo("D-Bus Interface", QUICK_WINDOWS_INTERFACE)
class QuickWindows(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.entries = {}
        self.active = None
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
        self.frame = None
        self.frame_pane = None
        app = QApplication.instance()
        app.installEventFilter(self)
        app.aboutToQuit.connect(self.close)

    def eventFilter(self, receiver, event):
        kind = event.type()
        if kind not in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
            return False
        if not isinstance(receiver, QWidget) or receiver.window() is not self.window:
            return False
        from ..kezdolap_web import WebCard
        owner = receiver
        while owner is not None and not isinstance(owner, WebCard):
            owner = owner.parentWidget()
        if owner is not None and owner.tabs.count() > 1:
            return False                         # a webkártya saját lapjai között vált
        if self.window.ctrl.locked or self.row.count() < 2:
            return False
        modifiers = event.modifiers()
        control = Qt.KeyboardModifier.ControlModifier
        shift = Qt.KeyboardModifier.ShiftModifier
        key = event.key()
        if modifiers == control and key == Qt.Key.Key_Tab:
            direction = 1
        elif modifiers == (control | shift) and key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            direction = -1
        else:
            return False
        event.accept()
        if kind == QEvent.Type.KeyPress and not event.isAutoRepeat():
            self.cycle(direction)
        return True

    def arm(self, item, pane, *, discover=False):
        if discover and not self.registered:
            return
        self.frame_pane = QRect(pane)
        pane = pane.adjusted(FRAME, FRAME, -FRAME, -FRAME)      # köré kerül az üvegkeret
        token = "kapocs-quick-launch-" + uuid.uuid4().hex
        self.entries[token] = {"item": item, "id": None, "button": None}
        service = self.bus.baseService() if self.registered else ""
        source = placement_script(_app_ids(item["target"]), pane, service, self.path, token, discover=discover)
        if not _run_script(token, source):
            self.entries.pop(token)
            return
        QTimer.singleShot(60000, lambda: self.expire(token))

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
        if event == "missing" and entry["id"] is None:
            QTimer.singleShot(0, lambda: self.expire(token))
            return
        if event == "open" and entry["id"] is None:
            if any(other["id"] == window_id for other in self.entries.values()):
                QTimer.singleShot(0, lambda: self.expire(token))
                return
            from ..kezdolap_gyors import quick_action_icon

            item = entry["item"]
            button = QToolButton(self.panel)
            button.setAutoRaise(True)
            button.setCheckable(True)
            button.setIcon(quick_action_icon(item))
            button.setIconSize(QSize(20, 20))
            label = item["label"]
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setText(button.fontMetrics().elidedText(label, Qt.TextElideMode.ElideRight, 112))
            button.setToolTip(label)
            button.setAccessibleName(label)
            button.setStyleSheet(
                "QToolButton { border: 1px solid transparent; border-radius: 6px; padding: 3px; }"
                "QToolButton:hover { background: rgba(67, 117, 204, 38); }"
                "QToolButton:checked { background: rgba(67, 117, 204, 84); border-color: #4874bd; }")
            button.clicked.connect(lambda: self.activate(token))
            self.row.addWidget(button)
            entry.update(id=window_id, button=button)
            if self.active is None:
                self.active = token
        elif entry["id"] != window_id:
            return
        elif event == "closed":
            QTimer.singleShot(0, lambda: self.remove(token) if token in self.entries else None)
            return
        elif event == "active":
            self.active = token
        elif event in ("framed", "unframed"):
            entry["framed"] = event == "framed"
        self.refresh()

    def refresh(self):
        opened = 0
        for token, entry in self.entries.items():
            button = entry["button"]
            if button is not None:
                button.setChecked(token == self.active)
                opened += 1
        self.panel.setVisible(opened > 0)
        self.show_frame()

    def show_frame(self):
        """Vékony üvegkeret a program ablaka mögött, ugyanakkora, mint a webkártyáé."""
        wanted = (self.frame_pane is not None and not self.window.ctrl.locked
                  and any(entry.get("framed") for entry in self.entries.values()))
        if not wanted:
            if self.frame is not None:
                self.frame.hide()
            return
        from ..kezdolap_elemek import home_style

        central = self.window.central
        if self.frame is None:
            self.frame = QFrame(central)
            self.frame.setObjectName("quickWindowFrame")
            self.frame.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        glass = self.window.ctrl.opt("glass", True)
        self.frame.setStyleSheet(home_style(glass).replace("#hcard", "#quickWindowFrame"))
        self.frame.setGeometry(QRect(central.mapFromGlobal(self.frame_pane.topLeft()), self.frame_pane.size()))
        self.frame.show()
        self.frame.raise_()
        self.window.side.raise_()

    def cycle(self, direction):
        opened = [token for token, entry in self.entries.items() if entry["button"] is not None]
        if len(opened) > 1:
            index = opened.index(self.active) + direction if self.active in opened else 0
            self.activate(opened[index % len(opened)], keep_focus=True)

    def activate(self, token, *, keep_focus=False):
        self.refresh()
        entry = self.entries.get(token)
        if self.window.ctrl.locked or entry is None or entry["id"] is None:
            return
        target = entry["id"]
        window_id = json.dumps(target)
        name = "kapocs-quick-switch-" + uuid.uuid4().hex
        source = f"""
const window = Array.from(workspace.windowList()).find(candidate => String(candidate.internalId) === {window_id});
if (window) {{
    window.minimized = false;
    {"workspace.raiseWindow(window);" if keep_focus else "workspace.activeWindow = window;"}
}}
"""
        if _run_script(name, source):
            self.active = token
            self.refresh()
            QTimer.singleShot(1000, lambda: _unload(name))


def webcard_column(window):
    """A webkártya (bal széle, szélessége) a képernyőn, akkor is, ha épp nincs a jobb panelen."""
    home, panel = window.home_page, window.web_panel
    card = home.current_webcard()
    if card is None:
        return None
    if panel.isVisible() and panel.card is not None:
        return panel.mapToGlobal(QPoint(GAP, 0)).x(), panel.width() - GAP
    if window.stack.currentWidget() is home and card.isVisible():
        return card.mapToGlobal(QPoint()).x(), card.width()
    row = window.desktop_content_row.geometry()
    margins = home.home_body_layout.contentsMargins()
    total = row.width() - margins.left() - margins.right()
    width = round(total * clamp_panel_pct(card.data.get("panel_pct")) / 100)
    left = row.x() + margins.left() + total - width + GAP
    return window.central.mapToGlobal(QPoint(left, 0)).x(), width - GAP


def _quick_pane(window):
    handle = window.windowHandle()
    if handle is None or handle.screen() is None:
        return
    screen = handle.screen()
    full = screen.geometry()
    header = window.home_page.header_glass
    header_bottom = header.mapToGlobal(QPoint(0, header.height())).y()
    column = webcard_column(window)
    if column is not None:
        # pontosan olyan széles, mint a webkártya
        available = screen.availableGeometry()
        top = max(available.y(), header_bottom) + GAP
        pane = QRect(column[0], top, column[1], max(0, available.bottom() + 1 - GAP - top))
        return None if pane.isEmpty() else pane
    if full.width() < 2 * full.height():
        return
    split_x = full.x() + full.width() // 2
    pane = right_pane(screen.availableGeometry(), header_bottom, split_x=split_x, gap=GAP)
    return None if pane.isEmpty() else pane


def _manager(window):
    if not hasattr(window, "_quick_windows"):
        window._quick_windows = QuickWindows(window)
    return window._quick_windows


def discover_quick_windows(window, items):
    pane = _quick_pane(window)
    if pane is None:
        return
    apps = [item for item in items if item.get("kind") == "app"]
    if apps:
        manager = _manager(window)
        for item in apps:
            manager.arm(item, pane, discover=True)


def arm_quick_launch(window, item):
    pane = _quick_pane(window)
    if pane is None:
        return False
    manager = _manager(window)
    for token, entry in manager.entries.items():
        if entry["id"] and entry["item"]["target"] == item["target"]:
            manager.activate(token)
            return True
    manager.arm(item, pane)
    return False
