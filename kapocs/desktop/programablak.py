"""Az oldalsávról indított új programablak elhelyezése KDE Plasma alatt."""

import configparser
import html
import json
import os
from pathlib import Path
import re
import shlex
import tempfile
import time
import uuid

from .. import felulet
from PyQt6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt, QTimer, pyqtClassInfo, pyqtSignal, pyqtSlot
from PyQt6.QtDBus import QDBusConnection, QDBusMessage
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (QApplication, QHBoxLayout, QInputDialog, QMenu,
                             QStylePainter, QToolButton, QWidget)

from .. import webikonok
from ..atvitel import HEADER_TAB_QSS, TAB_HEIGHT, TAB_MIN_WIDTH, TAB_WIDTH
from ..common import FRAME, GAP, built_page, icon_style, one_color_icon, paint_glass_tab, tab_ink
from ..kezdolap_web import PANEL_PCT_PRESETS, PANEL_PCT_RANGE, clamp_panel_pct
from ..webpanel import split_line
from .lejatszo import PlayerWatcher

QUICK_WIDTH_KEY = "desktop/quick_width"
# váltás a megnyitott programok között, bármelyik ablakból: (beállítás, alapérték, KWin-név, felirat, irány)
QUICK_SHORTCUTS = (
    ("desktop/quick_next", "Ctrl+Alt+PgDown", "KapocsKovetkezoProgram", "Kapocs: következő megnyitott program", "next"),
    ("desktop/quick_previous", "Ctrl+Alt+PgUp", "KapocsElozoProgram", "Kapocs: előző megnyitott program", "previous"),
)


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


def _plain(text) -> str:
    """Összehasonlítható név: „Double Commander” és „double-commander” ugyanaz."""
    return "".join(ch for ch in str(text).casefold() if ch.isalnum())


def _app_title(desktop_file) -> str:
    """A program neve a menüben; az ablak címe gyakran ezzel kezdődik."""
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read(desktop_file, encoding="utf-8")
        return parser.get("Desktop Entry", "Name", fallback="").strip()
    except (OSError, UnicodeError, configparser.Error):
        return ""


def runs_in_terminal(desktop_file) -> bool:
    """Terminálban futó program (pl. btop, htop): az ablaka a terminálé (Konsole), nem a sajátja."""
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read(desktop_file, encoding="utf-8")
        return parser.get("Desktop Entry", "Terminal", fallback="").strip().casefold() in ("true", "1")
    except (OSError, UnicodeError, configparser.Error):
        return False


def _words(base) -> list:
    return [word for word in (base / "cmdline").read_bytes().decode("utf-8", "replace").split("\0") if word]


def terminal_runs(pid, app_ids, proc="/proc", depth=2) -> bool:
    """A terminál (pid) épp a keresett programot futtatja-e: a parancsában vagy a gyerekfolyamatai közt.
    depth: a gyerekek parancsának ennyi szava számít; a Kapocs saját jelénél (None) mind."""
    wanted = {_plain(name) for name in app_ids if len(_plain(name)) > 1}

    def named(base, limit=None):
        try:
            return {_plain(Path(word).name) for word in _words(base)[:limit]} & wanted
        except OSError:
            return set()
    if pid <= 1 or pid == os.getpid():
        return False
    if named(Path(proc) / str(pid)):                  # konsole -e btop
        return True
    children = {}
    for base in Path(proc).iterdir():
        if base.name.isdigit():
            try:
                status = (base / "status").read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            parent = next((line.split()[1] for line in status.splitlines() if line.startswith("PPid:")), "")
            children.setdefault(parent, []).append(base)
    level = [str(pid)]
    for _ in range(4):
        found = [base for parent in level for base in children.get(parent, [])]
        if any(named(base, depth) for base in found):
            return True
        level = [base.name for base in found]
    return False


def process_belongs(pid, app_ids, proc="/proc") -> bool:
    """A folyamat (vagy valamelyik közeli szülője) a keresett program-e. Arra az esetre, ha az ablak
    neve semmiben nem hasonlít a menübejegyzésre."""
    wanted = {_plain(name) for name in app_ids if len(_plain(name)) > 2}
    for _ in range(4):
        if pid <= 1 or pid == os.getpid():
            return False
        base = Path(proc) / str(pid)
        try:
            words = _words(base)[:2]
            status = (base / "status").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        names = {_plain(Path(word).name.removesuffix(".py")) for word in words if word and not word.startswith("-")}
        try:
            names.add(_plain(Path(os.readlink(base / "exe")).name))
        except OSError:
            pass
        try:
            scope = (base / "cgroup").read_text(encoding="utf-8", errors="replace").strip().rsplit("/", 1)[-1]
            names.update(_plain(part) for part in scope.replace("\\x2d", "-").split("-"))
        except OSError:
            pass
        if names & wanted:
            return True
        parent = next((line.split()[1] for line in status.splitlines() if line.startswith("PPid:")), "0")
        pid = int(parent)
    return False


def placement_script(app_ids, pane, service, path, token, *, discover=False, title="", window_id="", sweep=False):
    """window_id: ha már tudjuk, melyik ablak az, csak azt helyezi el. sweep: a program legfelső ablakát,
    bárhol is van (ha az indításkor nem sikerült elkapni)."""
    names = json.dumps(app_ids, ensure_ascii=True)
    plain = json.dumps(sorted({_plain(name) for name in (*app_ids, title) if len(_plain(name)) > 2}))
    start_of_title = json.dumps(_plain(title) if len(_plain(title)) > 4 else "")
    geometry = json.dumps(dict(x=pane.x(), y=pane.y(), width=pane.width(), height=pane.height()))
    endpoint = ", ".join(json.dumps(value) for value in (service, path, QUICK_WINDOWS_INTERFACE))
    ticket = json.dumps(token)
    start = """
const stacked = workspace.stackingOrder || workspace.windowList();
const existing = Array.from(stacked).reverse().find(window => {
    return matches(window) && inPane(window);
});
if (existing) track(existing);
else {
    // terminálban futó vagy más nevű program: a Kapocs a folyamatok alapján dönt
    for (const window of Array.from(stacked).reverse())
        if (window.normalWindow && inPane(window)) report("candidate", String(window.internalId) + "|" + String(window.pid));
    report("missing", "");
}
""" if discover else """
const stacked = workspace.stackingOrder || workspace.windowList();
const lost = Array.from(stacked).reverse().find(window => !window.minimized && !window.transient && matches(window));
if (lost) settle(lost);
else report("missing", "");
""" if sweep else f"""
const chosen = Array.from(workspace.windowList()).find(window => String(window.internalId) === {json.dumps(window_id)});
if (chosen) {{
    settle(chosen);
    workspace.windowAdded.connect(followed);
}}
else report("missing", "");
""" if window_id else """workspace.windowAdded.connect(added);
workspace.windowActivated.connect(reused);"""
    return f"""
const names = {names};
const plain = {plain};
const title = {start_of_title};
const timers = [];
const pane = {geometry};
function simple(text) {{
    return Array.from(String(text).toLowerCase()).filter(
        ch => ch !== ch.toUpperCase() || (ch >= "0" && ch <= "9")).join("");
}}
function matches(window) {{
    if (!window.normalWindow || window.fullScreen) return false;
    const app = String(window.desktopFileName).toLowerCase().replace(/\\.desktop$/, "").split("/").pop();
    const cls = String(window.resourceClass).toLowerCase();
    return names.includes(app) || names.includes(cls) || plain.includes(simple(app)) || plain.includes(simple(cls));
}}
function inPane(window) {{
    const frame = window.frameGeometry;
    return frame.x >= pane.x - 24 && frame.x < pane.x + pane.width &&
           frame.y >= pane.y - 24 && frame.y < pane.y + pane.height;
}}
function report(event, id) {{
    if ({json.dumps(service)}) callDBus({endpoint}, "windowEvent", {ticket}, event, id);
}}
function after(ms, work) {{
    if (typeof QTimer === "undefined") {{
        work();
        return;
    }}
    const timer = new QTimer();
    timers.push(timer);                      // hivatkozás nélkül idő előtt megszűnhetne
    timer.interval = ms;
    timer.timeout.connect(function () {{
        timer.stop();
        work();
    }});
    timer.start();
}}
let current = "";                            // a követett ablak
let gone = false;                            // az ideiglenes ablak már eltűnt
let firstArea = 0;
let started = 0;
function track(window) {{
    const id = String(window.internalId);
    current = id;
    gone = false;
    function activated(active) {{
        if (current === id && active && String(active.internalId) === id) report("active", id);
    }}
    function removed(closed) {{
        if (String(closed.internalId) !== id) return;
        workspace.windowActivated.disconnect(activated);
        workspace.windowRemoved.disconnect(removed);
        if (current !== id) return;                      // már az igazi ablakot követjük
        gone = true;
        const finish = function () {{ if (current === id && gone) report("closed", id); }};
        // induláskor az ideiglenes ablak után még jöhet az igazi: addig ne vegyük bezártnak
        if (Date.now() - started < 10000) after(2500, finish);
        else finish();
    }}
    let lastShape = "";
    function shape() {{
        if (current !== id) return;
        // A célterület a Kapocsban változhat, az ablakfigyelő végig ugyanaz marad.
        const f = window.frameGeometry;
        const value = window.minimized || window.fullScreen ? "hidden" :
            [f.x, f.y, f.width, f.height].map(Math.round).join(",");
        if (value !== lastShape) {{
            lastShape = value;
            report("geometry", id + "|" + value);
        }}
    }}
    function titled() {{
        if (current === id) report("title", id + "|" + String(window.caption));
    }}
    // Egérrel átméretezték: a másik oldal is igazodjon hozzá. (Az utolsó méret kis késéssel érkezik meg.)
    function dragged() {{
        after(120, function () {{
            if (current !== id || window.move || window.resize) return;
            lastShape = "";
            shape();
            if (!window.minimized) report("dragged", id);
        }});
    }}
    workspace.windowActivated.connect(activated);
    workspace.windowRemoved.connect(removed);
    if (window.interactiveMoveResizeFinished) window.interactiveMoveResizeFinished.connect(dragged);
    if (window.captionChanged) window.captionChanged.connect(titled);
    if (window.frameGeometryChanged) window.frameGeometryChanged.connect(shape);
    if (window.minimizedChanged) window.minimizedChanged.connect(shape);
    if (window.fullScreenChanged) window.fullScreenChanged.connect(shape);
    report("open", id);
    titled();
    activated(workspace.activeWindow);
    shape();
}}
function settle(window) {{
    const size = window.frameGeometry;
    firstArea = size.width * size.height;
    if (!started) started = Date.now();
    if ({json.dumps(service)}) track(window);
    if (!window.moveable) return;
    function put() {{
        window.setMaximize(false, false);
        const previous = window.frameGeometry;
        window.frameGeometry = {{
            x: pane.x,
            y: pane.y,
            width: window.resizeable ? pane.width : previous.width,
            height: window.resizeable ? pane.height : previous.height
        }};
    }}
    // Sok program indulás után visszaugrik a saját elmentett helyére: az első pár másodpercben
    // ilyenkor vissza a kijelölt helyre. Ha a felhasználó húzza, nem szól bele.
    const since = Date.now();
    let tries = 8;
    function hold() {{
        if (current !== String(window.internalId) && {json.dumps(bool(service))}) return;
        if (tries <= 0 || Date.now() - since > 4000 || window.move || window.resize || window.minimized) return;
        const f = window.frameGeometry;
        // A jobb szélén maradó, új szélességű ablak már az új leosztást követi.
        if (Math.abs(f.x + f.width - pane.x - pane.width) < 4 &&
            Math.abs(f.width - pane.width) >= 4 && Math.abs(f.y - pane.y) < 4) {{
            tries = 0;
            return;
        }}
        if (f.y === pane.y && f.width === pane.width && f.height === pane.height &&
            f.x > pane.x && f.x <= pane.x + pane.width) return;
        if (Math.abs(f.x - pane.x) < 4 && Math.abs(f.y - pane.y) < 4 &&
            (!window.resizeable || Math.abs(f.width - pane.width) < 4 && Math.abs(f.height - pane.height) < 4)) return;
        tries--;
        put();
    }}
    put();
    if (window.frameGeometryChanged) window.frameGeometryChanged.connect(hold);
    if (typeof QTimer !== "undefined") {{
        const later = new QTimer();
        timers.push(later);                  // hivatkozás nélkül idő előtt megszűnhetne
        later.interval = 500;
        let rounds = 6;
        later.timeout.connect(function () {{
            hold();
            if (--rounds <= 0) later.stop();
        }});
        later.start();
    }}
}}
function take(window) {{
    workspace.windowAdded.disconnect(added);
    workspace.windowActivated.disconnect(reused);
    workspace.windowAdded.connect(followed);
    settle(window);
}}
// Több program először egy ideiglenes (üres vagy nagyon kicsi) ablakot hoz létre, és csak utána az igazit.
function followed(window) {{
    if (!window || window.transient || String(window.internalId) === current) return;
    if (Date.now() - started > 10000) {{
        workspace.windowAdded.disconnect(followed);
        return;
    }}
    const size = window.frameGeometry;
    if (matches(window) && (gone || firstArea < 0.4 * size.width * size.height)) settle(window);
}}
function added(window) {{
    if (!window) return;
    if (matches(window)) take(window);
    else if (window.normalWindow && !window.fullScreen && !window.transient) {{
        if (title && simple(window.caption).startsWith(title)) take(window);
        else report("candidate", String(window.internalId) + "|" + String(window.pid));
    }}
}}
// Az egypéldányos program új ablak helyett a már futót hozza előre.
function reused(window) {{
    if (window && matches(window)) take(window);
}}
{start}
"""


def _kwin_call(path, interface, method, *args):
    message = QDBusMessage.createMethodCall("org.kde.KWin", path, interface, method)
    message.setArguments(list(args))
    return QDBusConnection.sessionBus().call(message, timeout=600)


def _forget_shortcut(action):
    """A KDE megjegyzi a korábbi billentyűt: törölni kell, hogy az új érvényes legyen."""
    message = QDBusMessage.createMethodCall(
        "org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel", "unregister")
    message.setArguments(["kwin", action])
    QDBusConnection.sessionBus().call(message, timeout=600)


def shortcut_script(keys, service, path):
    """KWin-szkript a közös billentyűkhöz: a lenyomást a Kapocsnak jelzi."""
    endpoint = ", ".join(json.dumps(value) for value in (service, path, QUICK_WINDOWS_INTERFACE))
    return "\n".join(
        f"registerShortcut({json.dumps(action)}, {json.dumps(label)}, {json.dumps(key)}, function () {{\n"
        f'    callDBus({endpoint}, "windowEvent", "shortcut", {json.dumps(event)}, "");\n}});'
        for key, (_setting, _default, action, label, event) in zip(keys, QUICK_SHORTCUTS) if key)


_numbers = {}                        # a betöltött szkriptjeink: név → a KWintől kapott szám


def _unload(name):
    _numbers.pop(name, None)
    _kwin_call("/Scripting", "org.kde.kwin.Scripting", "unloadScript", name)


def _taken():
    """A KWinben most foglalt szkriptszámok. A sajátunkon kívül más programé vagy egy korábban kilépett Kapocsé is lehet."""
    reply = _kwin_call("/Scripting", "org.freedesktop.DBus.Introspectable", "Introspect")
    args = reply.arguments()
    found = re.findall(r'<node name="Script(\d+)"', str(args[0])) if (
        reply.type() == QDBusMessage.MessageType.ReplyMessage and args) else []
    return {*map(int, found), *_numbers.values()}


def _load(name, script, method):
    """A betöltött szkript száma, hibánál None. A KWin a számot a betöltött szkriptek darabszámából képezi, ezért
    egy korábbi szkript törlése után egy még futóét is kioszthatja; azon a számon a régi szkript indulna újra,
    az új soha. Ilyenkor egy el nem indított töltelék foglalja el a számot, és az új a következőt kapja."""
    fillers, taken = [], _taken()
    try:
        for n in range(max(taken, default=0) + 2):
            reply = _kwin_call("/Scripting", "org.kde.kwin.Scripting", method, str(script), name)
            args = reply.arguments()
            if reply.type() != QDBusMessage.MessageType.ReplyMessage or not args or args[0] < 0:
                return None
            if args[0] not in taken:
                _numbers[name] = args[0]
                return args[0]
            _unload(name)
            fillers.append(f"{name}-hely-{n}")
            _kwin_call("/Scripting", "org.kde.kwin.Scripting", method, str(script), fillers[-1])
        return None
    finally:
        for filler in fillers:
            _unload(filler)


def _run_script(name, source, *, qml=False):
    try:
        with tempfile.TemporaryDirectory(prefix="kapocs-kwin-") as directory:
            script = Path(directory) / ("main.qml" if qml else "main.js")
            script.write_text(source, encoding="utf-8")
            number = _load(name, script, "loadDeclarativeScript" if qml else "loadScript")
            if number is None:
                return False
            result = _kwin_call(f"/Scripting/Script{number}", "org.kde.kwin.Script", "run")
            if result.type() == QDBusMessage.MessageType.ReplyMessage:
                return True
            _unload(name)
    except OSError:
        pass
    return False


def center_script(pid, verb, size, box, screen=None):
    """KWin-szkript: a folyamat következő, verb kezdetű című ablakát a főablak box részének közepére teszi.
    size: a főablak mérete (erről ismeri fel); screen: a helye, ha a KWin nem sorolja fel (asztali réteg)."""
    return f"""
const pid = {int(pid)}, verb = {json.dumps(verb)};
const size = {json.dumps(size)}, box = {json.dumps(box)}, screen = {json.dumps(screen)};
let timer = null;
function area(window) {{ return window.clientGeometry || window.frameGeometry; }}
function home(dialog) {{
    if (dialog.transientFor) return area(dialog.transientFor);
    const main = Array.from(workspace.windowList()).find(window => window !== dialog && window.pid === pid &&
        Math.abs(area(window).width - size.width) <= 2 && Math.abs(area(window).height - size.height) <= 2);
    return main ? area(main) : screen;
}}
function place(dialog) {{
    const base = home(dialog), f = dialog.frameGeometry;
    if (!base) return;
    dialog.frameGeometry = {{
        x: Math.round(base.x + box.x + (box.width - f.width) / 2),
        y: Math.round(base.y + box.y + (box.height - f.height) / 2),
        width: f.width, height: f.height
    }};
}}
function added(window) {{
    if (window.pid !== pid || !String(window.caption).startsWith(verb)) return;
    workspace.windowAdded.disconnect(added);
    place(window);
    if (typeof QTimer === "undefined") return;
    timer = new QTimer();                    // a KWin saját elhelyezése után is ott legyen
    timer.interval = 80;
    timer.singleShot = true;
    timer.timeout.connect(() => place(window));
    timer.start();
}}
workspace.windowAdded.connect(added);
"""


def center_dialog(dialog, main, box):
    """A most megnyíló ablak a főablak megadott részének közepére kerüljön (Waylanden a program maga nem teheti oda)."""
    def rect(r):
        return dict(x=r.x(), y=r.y(), width=r.width(), height=r.height())
    screen = main.screen().geometry()
    name = "kapocs-center-" + uuid.uuid4().hex
    verb = dialog.windowTitle().split(" ")[0]
    if not verb or not _run_script(name, center_script(
            os.getpid(), verb, dict(width=main.width(), height=main.height()), rect(box),
            rect(screen) if screen.size() == main.size() else None)):
        return
    timer = QTimer(main, singleShot=True, interval=3000)      # nem a párbeszédablaké: ha azt hamarabb bezárják, a szkript bent maradna
    timer.timeout.connect(lambda: _unload(name))
    timer.timeout.connect(timer.deleteLater)
    timer.start()


def window_activity(caption, label) -> str:
    """Az ablak címéből az, ami a program nevén felül mond valamit: „Hírek — Mozilla Firefox” → „Hírek”."""
    text, name = " ".join(str(caption).split()), label.casefold().strip()
    for dash in (" — ", " – ", " - "):
        head, found, tail = text.rpartition(dash)
        if found and name and (name in tail.casefold() or tail.casefold() in name):
            text = head
            break
    words = text.casefold().split()
    if words and len(words) <= 2 and words[-1] == name:             # csak a program neve: „Mozilla Firefox”
        return ""
    return "" if text.casefold() == name else text


class CloseButton(QToolButton):
    """Egy fül bezáró X-e; olyan színű, mint a felirat."""
    def paintEvent(self, event):
        if self.underMouse():
            super().paintEvent(event)
            return
        painter = QStylePainter(self)
        painter.setPen(QColor(self.parent().ink()))
        painter.setFont(self.font())
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())


class HeaderTab(QToolButton):
    """Egy megnyitott program vagy webkártya füle a fejlécben; bezáró X van a jobb felső sarokban.

    chosen: erre a fülre váltanak. Már az egérgomb lenyomásakor jön: váltáskor az ablakok közt vándorol a
    fókusz, és az elengedésre váró clicked jel ilyenkor elveszhet (kétszer kellett kattintani)."""
    chosen = pyqtSignal()

    def __init__(self, label, icon, parent=None, on_close=None):
        super().__init__(parent)
        self.is_web = False
        self.label, self.on_close, self.close_button = label, on_close, None
        self.setAutoRaise(True)
        self.setCheckable(True)
        self.setIcon(icon)
        self.setIconSize(QSize(20, 20))
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setToolTip(label)
        self.setAccessibleName(label)
        self.clicked.connect(lambda: self.chosen.emit())         # billentyűzetről
        self.setStyleSheet(HEADER_TAB_QSS)
        self.setFixedHeight(TAB_HEIGHT)
        self.activity = ""
        if on_close is not None:
            x = self.close_button = CloseButton(self)
            x.setText("✕")
            x.setFixedSize(16, 16)
            x.setCursor(Qt.CursorShape.PointingHandCursor)
            x.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            x.setToolTip(f"{label} bezárása")
            x.setAccessibleName(x.toolTip())
            x.setStyleSheet("QToolButton { border: none; border-radius: 8px; padding: 0; font-size: 10px;"
                            " background: transparent; }"
                            "QToolButton:hover { background: #D64545; color: white; }")
            x.clicked.connect(lambda: on_close())
        self.set_width(TAB_WIDTH)

    def set_width(self, width):
        self.setFixedWidth(width)
        room = width - self.iconSize().width() - 24 - (16 if self.close_button is not None else 0)
        self.setText(self.fontMetrics().elidedText(self.label, Qt.TextElideMode.ElideRight, room))

    def ink(self):
        return tab_ink(self.isChecked())

    def set_activity(self, text):
        """A név alatti kisebb sor: mi történik épp a programban; üresen csak a név látszik."""
        if text == self.activity:
            return
        self.activity = text
        # sima szöveg: egy weblap címe ne legyen formázásként értelmezve
        self.setToolTip(html.escape(self.label) + (f"<br>{html.escape(text)}" if text else ""))
        self.setAccessibleName(f"{self.label}: {text}" if text else self.label)
        self.update()

    def paintEvent(self, event):
        glass = icon_style() == "glass"                          # egyszínű üveg, mint a bal sáv ikonjai
        icon, ink = self.icon(), self.ink()
        painter = QStylePainter(self)
        size = self.iconSize()
        box = QRect(QPoint(7, (self.height() - size.height()) // 2), size)
        paint_glass_tab(painter, self.rect(), self.isChecked(), self.underMouse())     # webkártya és program egyforma
        if self.isChecked():
            painter.fillRect(8, self.height() - 4, self.width() - 16, 3, QColor("#18e6d3"))
        painter.setRenderHint(painter.RenderHint.SmoothPixmapTransform)
        if glass:
            painter.drawPixmap(box, one_color_icon(icon, size.width() * 2, ink))
        else:
            icon.paint(painter, box)
        painter.setPen(QColor(ink))
        left = size.width() + 14
        font = self.font()
        font.setBold(True)
        small = self.font()
        if small.pixelSize() > 0:
            small.setPixelSize(max(9, round(small.pixelSize() * 0.85)))
        else:
            small.setPointSizeF(max(7.0, small.pointSizeF() * 0.85))
        half = self.height() // 2
        close = 18 if self.close_button is not None else 4
        rows = ((font, self.label, QRect(left, 3, self.width() - left - close, half - 3)),
                (small, self.activity, QRect(left, half, self.width() - left - 5, half - 3)))
        if not self.activity:
            rows = ((self.font(), self.label, QRect(left, 0, self.width() - left - close, self.height())),)
        for use, text, area in rows:
            painter.setFont(use)
            painter.drawText(area, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                             | Qt.TextFlag.TextSingleLine,
                             painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, area.width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.close_button is not None:
            self.close_button.move(self.width() - self.close_button.width() - 2, 2)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            event.accept()
            self.chosen.emit()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        event.accept()                                           # az első lenyomás már váltott

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton and self.on_close is not None:
            self.on_close()
            return
        super().mouseReleaseEvent(event)


class SplitBar(QWidget):
    """Osztóvonal a Kapocs oldala és a mellette megnyitott program között: húzásra mindkettő méretezhető."""
    STEP_MS = 90                                     # húzás közben ennyinként igazodnak az ablakok

    def __init__(self, manager):
        super().__init__(manager.window.central)
        self.manager = manager
        self.start_x = None
        self.pct = self.applied = 0
        self.setCursor(Qt.CursorShape.SplitHCursor)
        self.setAccessibleName("Osztott nézet aránya")
        self.setToolTip("Húzd az osztóvonalat a két oldal méretezéséhez")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.step = QTimer(self, singleShot=True, interval=self.STEP_MS)
        self.step.timeout.connect(self._apply)

    @property
    def dragging(self):
        return self.start_x is not None

    def paintEvent(self, event):
        if not (self.dragging or self.underMouse()):
            return
        painter = QStylePainter(self)
        painter.setRenderHint(painter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(56, 198, 211, 200))
        painter.drawRoundedRect((GAP - 4) // 2, 0, 4, self.height(), 2, 2)

    def mousePressEvent(self, event):
        window = self.manager.window
        if event.button() != Qt.MouseButton.LeftButton or window.ctrl.locked or self.manager.frame_pane is None:
            return
        self.start_x = event.globalPosition().x()
        self.original = self.pct = self.applied = pane_pct(window, self.manager.frame_pane.x() - GAP)
        self.update()
        event.accept()

    def mouseMoveEvent(self, event):
        window = self.manager.window
        if not self.dragging or window.ctrl.locked:
            return
        moved = self.start_x - event.globalPosition().x()
        self.pct = clamp_panel_pct(self.original + round(100 * moved / max(1, window.central.width())))
        if self.pct != self.applied and not self.step.isActive():
            self.step.start()

    def _apply(self):
        if self.dragging and self.pct != self.applied:
            self.applied = self.pct
            window = self.manager.window
            window.ctrl.settings.setValue(QUICK_WIDTH_KEY, self.pct)
            sync_desktop_input(window)
            pane = _quick_pane(window)
            if pane is not None:
                self.manager.resize_windows(pane)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or not self.dragging:
            return
        self.mouseMoveEvent(event)
        self.step.stop()
        self.start_x = None
        self.update()
        if self.pct != self.original:
            set_quick_width(self.manager.window, self.pct)      # a webkártya is ugyanilyen széles lesz

    def hideEvent(self, event):
        self.step.stop()
        self.start_x = None
        super().hideEvent(event)


@pyqtClassInfo("D-Bus Interface", QUICK_WINDOWS_INTERFACE)
class QuickWindows(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        from .elozet import Preview
        self.preview = Preview(self)
        self.closed = False
        self.entries = {}
        self.active = None
        self.bus = QDBusConnection.sessionBus()
        self.path = "/QuickWindows/" + uuid.uuid4().hex
        self.registered = self.bus.registerObject(
            self.path, self, QDBusConnection.RegisterOption.ExportAllSlots)
        self.panel = QWidget()
        # A fülek aktuális, rögzített szélessége nem lehet az ablak alsó korlátja.
        # Különben a Qt már a resize esemény előtt megállítja a zsugorítást.
        self.panel.setMinimumWidth(TAB_MIN_WIDTH)
        self.row = QHBoxLayout(self.panel)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(4)
        head = window.home_page.header_layout
        head.insertWidget(head.count() - 1, self.panel)
        self.panel.hide()
        self.panel.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.panel.customContextMenuRequested.connect(self.width_menu)
        from .lapozo import Pager
        self.pager = None
        self.web_buttons = {}                        # "web:" + kártyaazonosító → gomb, a programok előtt
        self.pager = Pager(self)
        self.frame = None
        self.frame_pane = None
        self.split = None                            # húzható osztóvonal a program bal szélénél
        self.slide_until = 0.0
        self.shape_timer = QTimer(self, singleShot=True, interval=25)
        self.shape_timer.timeout.connect(self.show_frame)
        self.shape_shown = 0.0
        self.shortcut_script = None
        self.shortcut_keys = None
        self.web_signature = None
        self.quiet_until = 0.0
        self.motion_scripts = []
        self.switch_id = None
        self.players = None
        if self.registered:
            self.players = PlayerWatcher(self)
            self.players.changed.connect(self.show_activity)
        home = window.home_page
        if hasattr(home, "dash"):
            home.dash.changed.connect(self.sync_web)
            home.web_title_changed.connect(self.sync_web)
            home.web_page_changed.connect(self.show_web_pages)
            webikonok.bus().changed.connect(self.web_icons)
            self.sync_web()
        # a másolás / áthelyezés füle ugyanakkora legyen, mint a többi
        self.transfer_tabs = [tab for tab in (getattr(window, "transfer_tab", None),
                                              built_page(window, "ftp_transfer_tab")) if tab is not None]
        for tab in self.transfer_tabs:
            tab.appeared.connect(self.fit_tabs)
        self.fit_tabs()
        app = QApplication.instance()
        app.installEventFilter(self)
        app.aboutToQuit.connect(self.close)

    def later(self, ms, work):
        """Késleltetett hívás, amely a főablakkal együtt megszűnik: kilépéskor ne nyúljon a már törölt gombokhoz."""
        timer = QTimer(self, singleShot=True, interval=ms)
        timer.timeout.connect(lambda: None if self.closed else work())
        timer.timeout.connect(timer.deleteLater)
        timer.start()

    def show_activity(self):
        """A fülek második sora: a lejátszott zene vagy videó, különben az ablak címe (pl. a megnyitott lap)."""
        tabs = [entry for entry in self.entries.values() if isinstance(entry["button"], HeaderTab)]
        if self.players is not None:
            self.players.set_active(bool(tabs))
        for entry in tabs:
            item = entry["item"]
            if "app_ids" not in entry:
                entry["app_ids"] = _app_ids(item["target"])
            playing = self.players.text_for(entry["app_ids"]) if self.players is not None else ""
            entry["button"].set_activity("♪ " + playing if playing
                                         else window_activity(entry.get("caption", ""), item["label"]))
        self.show_web_pages()

    def show_web_pages(self):
        """A webkártyák fülének második sora: az éppen megnyitott lap címe, mint a programoknál az ablaké."""
        cards = getattr(self.window.home_page, "web_cards", {})
        for key, button in self.web_buttons.items():
            card = cards.get(key[4:])
            if card is not None:
                button.set_activity(window_activity(card.page_title(), button.label))

    def width_menu(self, pos):
        menu = QMenu(self.panel)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        tab = self.panel.childAt(pos)
        cid = next((key[4:] for key, button in self.web_buttons.items() if button is tab), None)
        if cid is not None and hasattr(self.window, "fill_web_side_menu"):
            self.window.fill_web_side_menu(menu, cid)
            menu.addSeparator()
        fill_width_menu(menu.addMenu("Képernyő leosztása"), self.window)
        menu.popup(self.panel.mapToGlobal(pos))

    def eventFilter(self, receiver, event):
        kind = event.type()
        if receiver is self.preview.button and kind in (QEvent.Type.Leave, QEvent.Type.Hide,
                                                       QEvent.Type.MouseButtonPress):
            self.preview.clear()
        if kind == QEvent.Type.ToolTip and isinstance(receiver, HeaderTab) and receiver.parent() is self.panel:
            if self.preview.show(receiver):
                event.accept()
                return True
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
        if self.window.ctrl.locked:
            return False
        modifiers = event.modifiers()
        if (event.key() in (Qt.Key.Key_PageDown, Qt.Key.Key_PageUp)
                and not modifiers & ~Qt.KeyboardModifier.KeypadModifier):
            direction = 1 if event.key() == Qt.Key.Key_PageDown else -1
            if not self.pager.key(receiver, direction, act=kind == QEvent.Type.KeyPress):
                return False
            event.accept()
            return True
        if self.row.count() < 2:
            return False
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

    def bind_shortcuts(self):
        """A beállított közös billentyűk élesítése; változatlan billentyűknél nem csinál semmit."""
        settings = getattr(self.window.ctrl, "settings", None)
        if settings is None or not self.registered:
            return
        keys = [str(settings.value(setting, default) or "") for setting, default, *_ in QUICK_SHORTCUTS]
        if keys == self.shortcut_keys:
            return
        self.release_shortcuts()
        self.shortcut_keys = keys
        if any(keys):
            name = "kapocs-quick-keys-" + uuid.uuid4().hex
            if _run_script(name, shortcut_script(keys, self.bus.baseService(), self.path)):
                self.shortcut_script = name

    def release_shortcuts(self):
        if self.shortcut_script is not None:
            _unload(self.shortcut_script)
            for _setting, _default, action, *_ in QUICK_SHORTCUTS:
                _forget_shortcut(action)
        self.shortcut_script = self.shortcut_keys = None

    def arm(self, item, pane, *, discover=False, window_id="", sweep=False):
        if discover and not self.registered:
            return
        self.frame_pane = QRect(pane)
        pane = pane.adjusted(FRAME, FRAME, -FRAME, -FRAME)      # köré kerül az üvegkeret
        token = "kapocs-quick-launch-" + uuid.uuid4().hex
        self.entries[token] = {"item": item, "id": None, "button": None}
        service = self.bus.baseService() if self.registered else ""
        source = placement_script(_app_ids(item["target"]), pane, service, self.path, token, discover=discover,
                                  title=item.get("title") or _app_title(item["target"]), window_id=window_id, sweep=sweep)
        if not _run_script(token, source):
            self.entries.pop(token)
            return
        self.later(60000, lambda: self.expire(token))

    def rescue(self, item):
        """Csak az indítás óta még nem azonosított ablakot keressük meg."""
        entries = [entry for entry in self.entries.values() if entry["item"] is item]
        if self.frame_pane is None or not entries:
            return
        # A csúszó vagy minimalizált ablak kereten kívül van, de a füle él.
        if any(entry["id"] is not None or entry.get("framed") for entry in entries):
            return
        self.arm(item, QRect(self.frame_pane), sweep=True)

    def resize_windows(self, pane):
        """A fülek és az aktív ablak megőrzésével igazítja az összes programot."""
        ids = [e["id"] for e in self.entries.values() if e["id"] is not None]
        if not ids or pane.isEmpty():
            return
        changed = self.frame_pane != pane
        self.frame_pane = QRect(pane)
        inner = pane.adjusted(FRAME, FRAME, -FRAME, -FRAME)
        self.resize_ticket = ticket = uuid.uuid4().hex
        box = dict(x=inner.x(), y=inner.y(), width=inner.width(), height=inner.height())

        def apply(attempt=0):
            if self.resize_ticket != ticket or self.window.ctrl.locked:
                return
            pending = [e["id"] for e in self.entries.values() if e["id"] in ids
                       and (not attempt or not e.get("framed"))]
            if not pending:
                return
            name = "kapocs-quick-resize-" + uuid.uuid4().hex
            source = f"""
const ids = {json.dumps(pending)};
const pane = {json.dumps(box)};
for (const window of Array.from(workspace.windowList())) {{
    if (!ids.includes(String(window.internalId)) || !window.moveable || window.move ||
        window.resize || window.fullScreen) continue;
    const previous = window.frameGeometry;
    if (Math.abs(previous.x - pane.x) < 4 && Math.abs(previous.y - pane.y) < 4 &&
        Math.abs(previous.width - pane.width) < 4 && Math.abs(previous.height - pane.height) < 4) continue;
    window.setMaximize(false, false);
    window.frameGeometry = {{
        x: pane.x, y: pane.y,
        width: window.resizeable ? pane.width : previous.width,
        height: window.resizeable ? pane.height : previous.height
    }};
}}
"""
            if _run_script(name, source):
                self.keep_motion(name)
            if attempt < 2:
                self.later((180, 420)[attempt], lambda: apply(attempt + 1))

        for entry in self.entries.values():
            if changed and entry["id"] in ids:
                entry["framed"] = False
        apply()
        self.refresh()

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
            self.row.activate()
            self.window.home_page.header_layout.activate()
        if self.active == token:
            self.active = None
        self.refresh()
        _unload(token)

    def close(self):
        self.preview.clear()
        self.clear_motion()
        self.release_shortcuts()
        self.closed = True
        self.shape_timer.stop()
        if self.players is not None:
            self.players.set_active(False)
        for name in {*self.entries, *_numbers}:                 # ami bent maradna, a következő indulásnál foglalná a számot
            _unload(name)
        self.entries.clear()
        self.bus.unregisterObject(self.path)

    @pyqtSlot(str, str, str)
    def windowEvent(self, token, event, window_id):
        if self.closed:
            return
        if token == "shortcut":
            if event in ("next", "previous"):
                self.cycle(1 if event == "next" else -1, keep_focus=False)
            return
        entry = self.entries.get(token)
        if entry is None:
            return
        if event == "geometry":
            found, _, value = window_id.partition("|")
            if found != entry["id"] or self.frame_pane is None:
                return
            inner = self.frame_pane.adjusted(FRAME, FRAME, -FRAME, -FRAME)
            try:
                rect = tuple(map(int, value.split(","))) if value != "hidden" else ()
            except ValueError:
                return
            framed = len(rect) == 4 and all(abs(a - b) < 4 for a, b in zip(rect, inner.getRect()))
            shape = QRect(*rect) if len(rect) == 4 else None
            away = value == "hidden"                          # a tálcára téve: megint a Kapocs látszik
            if entry.get("away") != away:
                entry["away"] = away
                self.pager.update()
            if entry.get("framed") != framed or entry.get("rect") != shape:
                entry["framed"], entry["rect"] = framed, shape
                self.follow_shape()
            return
        if event == "dragged":
            if entry["id"] == window_id:
                self.later(0, lambda: self.follow_drag(token))
            return
        if event == "switchResult":
            if window_id != self.switch_id:
                return
            self.switch_id = None
            self.active = token
            self.refresh()
            return
        if event == "candidate":
            found, _, pid = window_id.partition("|")
            if entry["id"] is None and pid.isdigit():
                self.later(0, lambda: self.consider(token, found, int(pid)))
            return
        if event == "title":
            found, _, caption = window_id.partition("|")
            if entry["id"] == found:
                entry["caption"] = caption
                self.show_activity()
            return
        if event == "missing" and entry["id"] is None:
            self.later(0, lambda: self.expire(token))
            return
        if event == "open" and entry["id"] is None:
            if any(other["id"] == window_id for other in self.entries.values()):
                self.later(0, lambda: self.expire(token))
                return
            from ..kezdolap_gyors import quick_action_icon

            item = entry["item"]
            button = self.header_button(item["label"], quick_action_icon(item), lambda: self.close_window(token))
            button.chosen.connect(lambda: self.activate(token))
            self.row.addWidget(button)
            entry.update(id=window_id, button=button)
            if self.active is None and not self.pager.active:
                self.active = token
            self.later(0, self.bind_shortcuts)
        elif event == "open":                          # az ideiglenes ablak után megjött az igazi
            if not any(other["id"] == window_id for other in self.entries.values()):
                entry.update(id=window_id, framed=False)
        elif entry["id"] != window_id:
            return
        elif event == "closed":
            def remove_closed():
                if self.entries.get(token, {}).get("id") == window_id:
                    self.remove(token)
            self.later(0, remove_closed)
            return
        elif event == "active":
            if time.monotonic() >= self.quiet_until:      # webkártyára váltáskor a programok félreállnak
                previous = self.active
                self.active = token
                if previous != token and previous in self.entries and entry.get("framed"):
                    self.queue_slide(token, window_id)
        elif event in ("framed", "unframed"):
            entry["framed"] = event == "framed"
        self.refresh()

    def consider(self, token, window_id, pid, waits=(400, 1200)):
        """Új ablak, amelynek a neve nem árulja el, hogy a most indított programé: a folyamata dönt."""
        entry = self.entries.get(token)
        if entry is None or entry["id"] is not None or self.frame_pane is None:
            return
        item = entry["item"]
        ids = _app_ids(item["target"])
        if item.get("terminal"):                      # a Kapocs indította, a saját jelével
            mine = terminal_runs(pid, ids, depth=None)
        else:
            mine = (terminal_runs if runs_in_terminal(item["target"]) else process_belongs)(pid, ids)
        if not mine:
            if waits:                                 # a terminál a programot csak az ablaka után indítja el
                self.later(waits[0], lambda: self.consider(token, window_id, pid, waits[1:]))
            return
        pane = QRect(self.frame_pane)
        self.remove(token)
        self.arm(item, pane, window_id=window_id)

    def refresh(self):
        opened = 0
        for token, entry in self.entries.items():
            button = entry["button"]
            if button is not None:
                button.setChecked(token == self.active)
                opened += 1
        for key, button in self.web_buttons.items():
            button.setChecked(key == self.active)
            opened += 1
        self.fit_tabs()
        self.show_activity()
        self.panel.setVisible(opened > 0)
        self.pager.update()
        self.show_frame()

    def docked(self, rect) -> bool:
        """Az ablak a kijelölt helyén van, legfeljebb a bal széle (a szélessége) más."""
        inner = self.frame_pane.adjusted(FRAME, FRAME, -FRAME, -FRAME)
        return (abs(rect.right() - inner.right()) < 4 and abs(rect.y() - inner.y()) < 4
                and abs(rect.height() - inner.height()) < 4)

    def frame_place(self):
        """(az üvegkeret helye a képernyőn vagy None, a jobb oldali helyén van-e a program).
        A keret az ablakot követi akkor is, ha egérrel átméretezik vagy arrébb viszik."""
        if self.frame_pane is None or self.window.ctrl.locked:
            return None, False
        framed = any(entry.get("framed") for entry in self.entries.values())
        current = self.entries.get(self.active) or {}
        if current.get("framed") or framed and time.monotonic() < self.slide_until:
            return QRect(self.frame_pane), True
        rect = current.get("rect")
        if rect is None and not framed:
            rect = next((entry["rect"] for entry in self.entries.values() if entry.get("rect")), None)
        if rect is not None:
            docked = self.docked(rect)
            place = rect.adjusted(-FRAME, -FRAME, FRAME, FRAME)
            central = self.window.central
            if docked or QRect(central.mapToGlobal(QPoint()), central.size()).intersects(place):
                return place, docked
        return (QRect(self.frame_pane), True) if framed else (None, False)

    def show_split(self, place):
        """Az osztóvonal a program üvegkerete és a bal oldal közötti hézagban."""
        if self.split is not None and self.split.dragging and not self.window.ctrl.locked:
            place = place or self.frame_pane
        if place is None or getattr(self.window.ctrl, "settings", None) is None or self.pager.active:
            if self.split is not None:
                self.split.hide()
            return
        if self.split is None:
            self.split = SplitBar(self)
        at = self.window.central.mapFromGlobal(place.topLeft())
        self.split.setGeometry(at.x() - GAP, at.y(), GAP + FRAME, place.height())
        self.split.show()
        sync_desktop_input(self.window)

    def follow_shape(self):
        """Húzás közben sűrűn jön az új méret: a keret és a kártyák legfeljebb 25 ms-onként igazodnak."""
        if self.closed or self.shape_timer.isActive():
            return
        if time.monotonic() - self.shape_shown < 0.025:
            self.shape_timer.start()
            return
        self.shape_shown = time.monotonic()
        self.show_frame()

    def follow_drag(self, token):
        """A program bal szélét egérrel húzták el: a bal oldal és a többi ablak is ehhez igazodik."""
        rect = self.entries.get(token, {}).get("rect")
        if (rect is None or self.frame_pane is None or self.window.ctrl.locked or self.pager.active
                or not self.docked(rect)):
            return
        inner = self.frame_pane.adjusted(FRAME, FRAME, -FRAME, -FRAME)
        if abs(rect.x() - inner.x()) >= 4:
            set_quick_width(self.window, pane_pct(self.window, rect.x() - FRAME - GAP))

    def show_frame(self):
        """Vékony üvegkeret a program ablaka mögött, ugyanakkora, mint a webkártyáé."""
        place, docked = self.frame_place()
        dash = getattr(self.window.home_page, "dash", None)
        if hasattr(dash, "set_beside"):                   # a Kezdőlap kártyái elférjenek az ablak mellett
            dash.set_beside(dash.mapFromGlobal(QPoint(place.left() - GAP, 0)).x() if docked else 0)
        self.show_split(place if docked else None)
        if place is None:
            if self.frame is not None:
                self.frame.hide()
            return
        from ..kezdolap_elemek import GlassFrame, home_style

        central = self.window.central
        if self.frame is None:
            self.frame = GlassFrame(central)
            self.frame.setObjectName("quickWindowFrame")
            self.frame.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        glass = self.window.ctrl.opt("glass", True)
        self.frame.setStyleSheet(home_style(glass).replace("#hcard", "#quickWindowFrame"))
        self.frame.setGeometry(QRect(central.mapFromGlobal(place.topLeft()), place.size()))
        self.frame.show()
        self.frame.raise_()
        if self.split is not None:
            self.split.raise_()
        self.window.side.raise_()

    def cycle(self, direction, keep_focus=True):
        if not keep_focus and self.pager.active:         # a közös billentyű a Kapocs lapjára is visszavisz
            self.pager.step(direction)
            return
        opened = list(self.web_buttons)
        opened += [token for token, entry in self.entries.items() if entry["button"] is not None]
        if len(opened) > 1:
            index = opened.index(self.active) + direction if self.active in opened else 0
            self.activate(opened[index % len(opened)], keep_focus=keep_focus)
        elif opened and not keep_focus:
            self.activate(opened[0])                 # egyetlen programnál azt hozza előre

    def header_button(self, label, icon, on_close=None):
        return HeaderTab(label, icon, self.panel, on_close)

    def add_transfer_tab(self, tab):
        """Az FTP / NAS oldal füle: az oldallal együtt, az első megnyitáskor készül."""
        self.transfer_tabs.append(tab)
        tab.appeared.connect(self.fit_tabs)
        self.fit_tabs()

    def fit_tabs(self):
        """Sok fülnél vagy keskeny ablaknál keskenyebbek, hogy a fejléc többi része is elférjen."""
        tabs = [entry["button"] for entry in self.entries.values() if isinstance(entry["button"], HeaderTab)]
        tabs += list(self.web_buttons.values())
        moving = getattr(self, "transfer_tabs", [])
        count = len(tabs) + sum(not tab.isHidden() for tab in moving)
        room = self.window.width() * 2 // 5
        for tab in tabs + moving:
            tab.set_width(max(TAB_MIN_WIDTH, min(TAB_WIDTH, room // max(1, count))))

    def close_window(self, token):
        """Bezárást kér a programtól, mint az ablaka X gombja: a mentetlen munkára rákérdezhet.
        A fül akkor tűnik el, amikor az ablak valóban bezárult."""
        entry = self.entries.get(token)
        if self.window.ctrl.locked or entry is None or entry["id"] is None:
            return
        name = "kapocs-quick-close-" + uuid.uuid4().hex
        if _run_script(name, f"""
const window = Array.from(workspace.windowList()).find(
    candidate => String(candidate.internalId) === {json.dumps(entry["id"])});
if (window && window.closeable) window.closeWindow();
"""):
            self.later(1000, lambda: _unload(name))

    # --- webkártyák a fejlécben
    def sync_web(self, *_):
        """A látható webkártyák gombjai, a Kezdőlap sorrendjében, a programok előtt."""
        home = self.window.home_page
        cards = [(cid, home.web_cards[cid].data) for cid in home.dash.visible_ids() if cid in home.web_cards]
        signature = [(cid, data["title"], data["url"]) for cid, data in cards]
        if signature == self.web_signature:
            return
        self.web_signature = signature
        for button in self.web_buttons.values():
            self.row.removeWidget(button)
            button.hide()
            button.deleteLater()
        self.web_buttons = {}
        for index, (cid, title, url) in enumerate(signature):
            button = self.header_button(title, webikonok.icon_for(url, title),
                                        lambda cid=cid: self.close_web(cid))
            button.is_web = True
            button.setAccessibleName(f"Webkártya: {title}")
            button.close_button.setToolTip(f"{title} bezárása · Visszahozás: Szerkesztés → Rejtett kártyák")
            button.chosen.connect(lambda cid=cid: self.show_web(cid))
            self.row.insertWidget(index, button)
            self.web_buttons["web:" + cid] = button
        if str(self.active).startswith("web:") and self.active not in self.web_buttons:
            self.active = None
        self.refresh()
        if signature:
            self.later(0, self.bind_shortcuts)

    def web_icons(self, name):
        for (_cid, title, url), button in zip(self.web_signature or [], self.web_buttons.values()):
            if webikonok.host(url) == name:
                button.setIcon(webikonok.icon_for(url, title))

    def close_web(self, cid):
        home = self.window.home_page
        if not self.window.ctrl.locked and cid in home.web_cards and cid in home.dash.visible_ids():
            home.dash.hide_card(cid)

    def show_web(self, cid):
        """A webkártyát hozza elő: a programablakok a tálcára kerülnek, a gombjukkal visszajönnek."""
        if self.window.ctrl.locked or "web:" + cid not in self.web_buttons:
            self.refresh()
            return
        home = self.window.home_page
        self.put_away()
        self.active = "web:" + cid
        panel = getattr(self.window, "web_panel", None)
        if panel is not None:
            panel.selected = cid
            panel.sync()
        if self.window.stack.currentWidget() is home:
            card = home.web_cards[cid]
            home.home_scroll.ensureWidgetVisible(card, 0, 0)
        self.refresh()

    def put_away(self):
        """A megnyitott programok a tálcára kerülnek; a fülük megmarad."""
        ids = [entry["id"] for entry in self.entries.values() if entry["id"] is not None]
        if ids:
            name = "kapocs-quick-web-" + uuid.uuid4().hex
            if _run_script(name, f"""
const ids = {json.dumps(ids)};
for (const window of Array.from(workspace.windowList()))
    if (ids.includes(String(window.internalId)) && window.minimizable) window.minimized = true;
"""):
                self.later(1000, lambda: _unload(name))
        self.switch_id = None
        self.quiet_until = time.monotonic() + 0.8

    def queue_slide(self, token, target):
        # A fókuszváltás első Wayland-válasza visszaállíthatja a régi helyet.
        def begin():
            if self.active == token and self.entries.get(token, {}).get("id") == target:
                self.slide_from_right(target)
        self.later(60, begin)

    def keep_motion(self, name):
        # A KWin a betöltött szkriptek számából képez azonosítót.
        # Középről törölve a következő egy még foglalt számot kaphat.
        self.motion_scripts.append(name)
        def expire():
            if self.motion_scripts and self.motion_scripts[-1] == name:
                self.clear_motion()
        self.later(1000, expire)

    def clear_motion(self):
        while self.motion_scripts:
            _unload(self.motion_scripts.pop())

    def slide_from_right(self, target):
        # Külön időzítő, hogy egy gyors újabb váltás ne hagyja félúton az ablakot.
        from ..oldalvaltas import TAB_SLIDE_MS, slides_enabled
        if self.window.ctrl.locked or self.frame_pane is None or not slides_enabled(self.window.ctrl.settings):
            return
        pane = self.frame_pane.adjusted(FRAME, FRAME, -FRAME, -FRAME)
        name = "kapocs-quick-slide-" + uuid.uuid4().hex
        source = f"""
const win = Array.from(workspace.windowList()).find(w => String(w.internalId) === {json.dumps(target)});
let slideTimer;
if (win && win.moveable && !win.fullScreen && !win.minimized && typeof QTimer !== "undefined") {{
    // A Qt frameGeometry élő érték lehet. A cél a panel rögzített helye.
    const left = {pane.x()}, y = {pane.y()}, width = {pane.width()}, height = {pane.height()};
    // Végig a fejléc alatt maradunk. Jobb oldali kijelzőre ne nyúljon át az ablak.
    const right = left + width;
    let distance = width;
    for (const output of Array.from(workspace.screens || [])) {{
        const g = output.geometry;
        if (g.x >= right && g.y < y + height && g.y + g.height > y)
            distance = Math.min(distance, g.x - right);
    }}
    let x = left;
    function aligned() {{
        if (!win || win.move || win.resize || win.fullScreen) return false;
        const r = win.frameGeometry;
        return Math.abs(r.x - x) <= 1 && Math.abs(r.y - y) <= 1 &&
               r.width === width && r.height === height;
    }}
    if (aligned() && distance > 0) {{
        const timer = slideTimer = new QTimer();
        const start = Date.now();
        function step() {{
            if (!aligned()) {{
                // Ha az ablakkezelő korlátozza az eltolást, ne maradjon félúton.
                if (win && !win.move && !win.resize && !win.fullScreen) {{
                    const r = win.frameGeometry;
                    if (r.y === y && r.width === width && r.height === height &&
                        r.x > left && r.x <= left + distance)
                        win.frameGeometry = {{x:left, y:y, width:width, height:height}};
                }}
                timer.stop();
                return;
            }}
            const t = Math.max(0, Math.min(1, (Date.now() - start) / {felulet.duration(TAB_SLIDE_MS)}));
            x = left + Math.round(distance * (1 - t * t * (3 - 2 * t)));
            win.frameGeometry = {{x:x, y:y, width:width, height:height}};
            if (t >= 1) timer.stop();
        }}
        timer.interval = 16;
        timer.timeout.connect(step);
        timer.start();
        step();
    }}
}}
"""
        self.slide_until = time.monotonic() + felulet.duration(TAB_SLIDE_MS) / 1000 + 0.4
        if _run_script(name, source):
            self.keep_motion(name)

    def activate(self, token, *, keep_focus=False):
        if str(token).startswith("web:"):
            self.show_web(token[4:])
            return
        self.quiet_until = 0.0
        entry = self.entries.get(token)
        if self.window.ctrl.locked or entry is None or entry["id"] is None:
            return
        target = entry["id"]
        window_id = json.dumps(target)
        name = "kapocs-quick-switch-" + uuid.uuid4().hex
        self.switch_id = name
        # a Kapocsra kattintás maga is ablakváltás a KWinnek: ha az elvitte a fókuszt, újra előhozza
        check = "" if keep_focus else """
    let activated = workspace.activeWindow === window;
    let superseded = false;
    const timers = [];
    function isPanel(active) {
        return !active || active.desktopWindow ||
               /(^|[./])kapocs(\\.desktop)?$/i.test(String(active.desktopFileName || ""));
    }
    function changed(active) {
        if (active && active !== window && !isPanel(active)) superseded = true;
    }
    if (workspace.windowActivated) workspace.windowActivated.connect(changed);
    if (typeof QTimer !== "undefined") for (const ms of [80, 250]) {
        const timer = new QTimer();
        timers.push(timer);
        timer.interval = ms;
        timer.timeout.connect(function () {
            timer.stop();
            if (superseded || !window || window.minimized) return;
            const active = workspace.activeWindow;
            if (active === window) return;
            if (isPanel(active) || (active === previousWindow && !activated)) {
                workspace.raiseWindow(window);
                workspace.activeWindow = window;
                activated = workspace.activeWindow === window;
            } else {
                superseded = true;
            }
        });
        timer.start();
    }"""
        if self.registered and not keep_focus:
            endpoint = ", ".join(json.dumps(value) for value in (self.bus.baseService(), self.path, QUICK_WINDOWS_INTERFACE))
            ids = {e["id"]: key for key, e in self.entries.items() if e["id"] is not None}
            check += f"""
    if (typeof QTimer !== "undefined") {{
        const verify = new QTimer();
        timers.push(verify);
        verify.interval = 330;
        verify.timeout.connect(function () {{
            verify.stop();
            const active = workspace.activeWindow;
            const key = active && ({json.dumps(ids)})[String(active.internalId)];
            if (key) callDBus({endpoint}, "windowEvent", key, "switchResult", {json.dumps(name)});
        }});
        verify.start();
    }}"""
        source = f"""
const window = Array.from(workspace.windowList()).find(candidate => String(candidate.internalId) === {window_id});
if (window) {{
    const previousWindow = workspace.activeWindow;
    window.minimized = false;
    workspace.raiseWindow(window);
    {"" if keep_focus else "workspace.activeWindow = window;"}{check}
}}
"""
        if _run_script(name, source):
            self.keep_motion(name)
            previous = self.active
            self.active = token
            entry["away"] = False
            if token != previous and previous in self.entries:
                self.queue_slide(token, target)
            self.refresh()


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
    left = split_line(window.central.width(), clamp_panel_pct(card.data.get("panel_pct"))) + GAP
    right = row.x() + row.width() - margins.right()
    return window.central.mapToGlobal(QPoint(left, 0)).x(), right - left


def quick_width(window) -> int:
    """A megnyitott programok beállított szélessége a képernyő százalékában; 0 = automatikus."""
    settings = getattr(window.ctrl, "settings", None)
    if settings is None:
        return 0
    try:
        pct = int(settings.value(QUICK_WIDTH_KEY, 0) or 0)
    except (TypeError, ValueError):
        return 0
    return clamp_panel_pct(pct) if pct else 0


def pane_pct(window, split_x) -> int:
    """Az osztásvonal (képernyő-x) a jobb oldal százalékában."""
    full = window.windowHandle().screen().geometry()
    return clamp_panel_pct(round(100 * (full.x() + full.width() - split_x) / max(1, full.width())))


def panel_resized(window, pct):
    """A webkártya osztóvonalát húzták el: a megnyitott programok is ugyanilyen szélesek legyenek."""
    if quick_width(window):
        window.ctrl.settings.setValue(QUICK_WIDTH_KEY, int(pct))
    manager = getattr(window, "_quick_windows", None)
    pane = _quick_pane(window) if manager is not None else None
    if pane is not None:
        manager.resize_windows(pane)


def sync_desktop_input(window):
    """Új leosztásnál a Kapocs oldala és a kattintható terület is rögtön igazodjon."""
    watcher = getattr(window, "desktop_input", None)
    if watcher is not None:
        watcher.later()


def set_quick_width(window, pct):
    window.ctrl.settings.setValue(QUICK_WIDTH_KEY, int(pct))
    sync_desktop_input(window)
    card = window.home_page.current_webcard() if hasattr(window.home_page, "current_webcard") else None
    if pct and card is not None and card.data.get("panel_pct") != pct:
        card._set(panel_pct=int(pct))          # a többi oldal mellett a webkártya is ugyanilyen széles
    manager = getattr(window, "_quick_windows", None)
    pane = _quick_pane(window) if manager is not None else None
    if pane is not None:
        manager.resize_windows(pane)


def split_label(pct: int) -> str:
    """A leosztás felirata: a bal oldal a Kapocsé, a jobb a megnyitott programé."""
    return f"bal {100 - pct}%  ·  jobb {pct}%"


def fill_width_menu(menu, window):
    """A megnyitott programok szélességének választéka (a szerkesztősávban és a fülek jobb gombján)."""
    menu.clear()
    current = quick_width(window)
    choices = [(0, "Automatikus (mint a webkártya, különben a képernyő fele)")]
    choices += [(pct, split_label(pct)) for pct in PANEL_PCT_PRESETS]
    for pct, label in choices:
        action = menu.addAction(label)
        action.setCheckable(True)
        action.setChecked(pct == current)
        action.triggered.connect(lambda _=False, pct=pct: set_quick_width(window, pct))
    menu.addSeparator()
    own = current and current not in PANEL_PCT_PRESETS
    custom = menu.addAction(f"Egyéni ({split_label(current)})…" if own else "Egyéni…")

    def ask():
        pct, ok = QInputDialog.getInt(
            window, "Képernyő leosztása", "Ekkora részt kap jobb oldalt a megnyitott program (%):",
            current or 50, PANEL_PCT_RANGE[0], PANEL_PCT_RANGE[1], 1)
        if ok:
            set_quick_width(window, pct)

    custom.triggered.connect(ask)


def _quick_pane(window):
    handle = window.windowHandle()
    if handle is None or handle.screen() is None:
        return
    screen = handle.screen()
    full = screen.geometry()
    header = window.home_page.header_glass
    header_bottom = header.mapToGlobal(QPoint(0, header.height())).y()
    from .lapozo import full_pane, is_paged
    if is_paged(window):                             # nem széles képernyő: a program egy teljes lapot kap
        from . import SIDE_GLASS_INSET
        pane = full_pane(window, screen.availableGeometry(), header_bottom, SIDE_GLASS_INSET)
        return None if pane.isEmpty() else pane
    pct = quick_width(window)
    if pct:
        available = screen.availableGeometry()
        split = full.x() + split_line(full.width(), pct)
        pane = right_pane(available, header_bottom, split_x=split, gap=GAP)
        return None if pane.isEmpty() else pane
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
    if not item.get("terminal") and not runs_in_terminal(item["target"]):         # a terminál neve nem árulja el, melyik ablak az
        manager.later(3500, lambda: manager.rescue(item))
    return False


def dock_own_window(window, widget, item) -> bool:
    """A Kapocs egyik saját ablakának hely és fül a megnyitott programok között; a megjelenítése előtt hívandó.
    Hamis, ha nincs ilyen hely (ablakos mód) vagy a KWin nem érhető el: ekkor sima ablakként nyílik."""
    pane = _quick_pane(window) if hasattr(window, "desktop_content_row") else None
    if pane is None:
        return False
    manager = _manager(window)
    for token, entry in list(manager.entries.items()):
        if entry["item"]["target"] == item["target"]:
            if widget.isVisible():                   # már nyitva van: előhozza
                manager.activate(token)
                return True
            manager.remove(token)                    # az előző, bezárt ablaké volt
    item = dict(item, title=widget.windowTitle())
    manager.arm(item, pane)
    return any(entry["item"] is item for entry in manager.entries.values())
