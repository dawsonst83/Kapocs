"""Kapocs polc: üveges fájlgyűjtő a képernyő szélén.

Különböző mappákból lehet rá fájlokat és mappákat húzni (a Kapocsból és más programból is), majd egyszerre másolni,
áthelyezni, elküldeni, tömöríteni, vagy egérrel máshová húzni őket. A polc csak az útvonalakat jegyzi meg: helyet nem
foglal, és ha valami lekerül róla, az eredeti fájl a helyén marad.

A képernyő szélén lévő fül és a polc Waylanden a kis mérőkhöz hasonlóan külön rétegre kerül (desktop/plasma-layer.cpp),
így az ablakok fölött van, a teljes képernyős játék vagy film fölött nem. A fájlok meglétét háttérszál nézi, meghajtónként
külön: egy nem válaszoló NAS sem az ablakot, sem a többi fájlt nem tartja fel."""
import json
import os
import threading

from PyQt6 import sip
from PyQt6.QtCore import (QEasingCurve, QMimeData, QMimeDatabase, QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer, QUrl,
                          QVariantAnimation, pyqtSignal)
from PyQt6.QtGui import QActionGroup, QColor, QDrag, QGuiApplication, QIcon, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (QAbstractItemView, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QListWidget,
                             QListWidgetItem, QMenu, QStyle, QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget)

from . import felulet
from .common import human_size, uses_glass_tiles, local_paths_from_mime, lucide_icon, lucide_pixmap, short_path
from .kis_merok import WINDOWS, Lebego
from .nyelv import tr
from .uveglap import Csuszka, _gradient, _ring, faded, icon_ink, ink_bus, paint_sparkle, text_ink

ITEMS, SIDE, PLACE, SCREEN = "shelf/items", "shelf/side", "shelf/place", "shelf/screen"
KEY = "Ctrl+Alt+Shift+P"
MOST = 200                                     # ennyi elem fér a polcra
WIDTH, HEIGHT, ROW = 340, 560, 52
TAB = QSize(20, 104)
GAP = 6
LOOK_MS, SLOW_MS = 5000, 3000                  # nyitva ilyen gyakran nézi meg a fájlokat; ennyi után „nem válaszol”
OK, MISSING, SILENT = "ok", "missing", "silent"
PLACES = (("top", "Fent", .2), ("middle", "Középen", .5), ("bottom", "Lent", .8))
SIDES = (("right", "A képernyő jobb szélén"), ("left", "A képernyő bal szélén"))


# ---------------------------------------------------------------- az elemek
def clean(paths) -> list:
    """Teljes, egyszer szereplő útvonalak, az eredeti sorrendben."""
    good = (os.path.normpath(p) for p in paths if isinstance(p, str) and os.path.isabs(p) and "\0" not in p)
    return list(dict.fromkeys(p for p in good if p != "/"))


def load(settings) -> list:
    try:
        saved = json.loads(str(settings.value(ITEMS, "") or "[]"))
    except ValueError:
        saved = []
    return clean(saved if isinstance(saved, list) else [])[:MOST]


def outermost(paths) -> list:
    """A kijelölt mappákban lévő, külön is felvett elemek nélkül: áthelyezéskor azok a mappájukkal mennek."""
    chosen = set(paths)

    def inside(path):
        while (parent := os.path.dirname(path)) != path:
            if parent in chosen:
                return True
            path = parent
        return False
    return [p for p in paths if not inside(p)]


def mount_points() -> list:
    from .halozati import parse_mounts
    try:
        with open(os.environ.get("KAPOCS_MOUNTS") or "/proc/mounts", encoding="utf-8", errors="replace") as f:
            points = {point for _dev, point, *_ in parse_mounts(f.read())}
    except OSError:
        points = set()
    return sorted(points | {"/"}, key=len, reverse=True)


def mount_of(path, points) -> str:
    """Melyik csatolt meghajtón van; csak a nevekből, a fájlhoz nem nyúl."""
    return next((m for m in points if m == "/" or path == m or path.startswith(m + "/")), "/")


def state_of(path) -> tuple:
    """(megvan-e, mappa-e, méret). Lassú is lehet: háttérszálra való."""
    try:
        info = os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return MISSING, False, 0
    except PermissionError:
        return OK, False, 0
    except OSError:
        return SILENT, False, 0
    import stat
    folder = stat.S_ISDIR(info.st_mode)
    return OK, folder, 0 if folder else info.st_size


class ShelfList(QObject):
    """Mi van a polcon, és megvan-e még."""
    changed = pyqtSignal()                     # más elemek vannak rajta
    checked = pyqtSignal()                     # valamelyikről más derült ki
    _seen = pyqtSignal(str, object)

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.paths, self.states = load(settings), {}
        self.before = []                       # az utoljára levett elemek, a visszatételhez
        self.busy = {}                         # meghajtó → a most nézett útvonalak
        self._seen.connect(self._finished)
        self.late = QTimer(self, singleShot=True, interval=SLOW_MS)
        self.late.timeout.connect(self._too_slow)

    def _store(self):
        if self.paths:
            self.settings.setValue(ITEMS, json.dumps(self.paths, ensure_ascii=False))
        else:
            self.settings.remove(ITEMS)
        self.states = {p: s for p, s in self.states.items() if p in self.paths}
        self.changed.emit()

    def add(self, paths) -> tuple:
        """(hány új került fel, hány nem fért el)."""
        new = [p for p in clean(paths) if p not in self.paths]
        fits = new[:max(0, MOST - len(self.paths))]
        if fits:
            self.paths += fits
            self._store()
            self.check()
        return len(fits), len(new) - len(fits)

    def remove(self, paths):
        gone = set(paths)
        if gone & set(self.paths):
            self.before = list(self.paths)
            self.paths = [p for p in self.paths if p not in gone]
            self._store()

    def restore(self):
        if self.before:
            self.paths, self.before = clean(self.before + self.paths)[:MOST], []
            self._store()
            self.check()

    def moved(self, pairs):
        """A Kapocs áthelyezte vagy átnevezte az elemet (vagy a mappáját): a polc az új helyére mutat."""
        def follow(path):
            for old, new in pairs:
                if old and (path == old or path.startswith(old + os.sep)):
                    return new + path[len(old):]
            return path
        now = clean(map(follow, self.paths))
        if now != self.paths:
            self.paths = now
            self._store()
            self.check()

    def usable(self, path) -> bool:
        return self.states.get(path, (OK,))[0] == OK

    # --- megvan-e még
    def check(self):
        groups, points = {}, mount_points()
        for path in self.paths:
            groups.setdefault(mount_of(path, points), []).append(path)
        for mount, paths in groups.items():
            if mount not in self.busy:         # ahol az előző nézés még tart, ott nem indul újabb
                self.busy[mount] = paths
                threading.Thread(target=self._look, args=(mount, paths), name="kapocs-polc", daemon=True).start()
        if self.busy and not self.late.isActive():
            self.late.start()

    def _look(self, mount, paths):
        from .sajat_fajlok import separate_files
        separate_files()
        found = {path: state_of(path) for path in paths}
        try:
            self._seen.emit(mount, found)
        except RuntimeError:                   # közben kilépett a Kapocs
            pass

    def _finished(self, mount, found):
        self.busy.pop(mount, None)
        if not self.busy:
            self.late.stop()
        self._update({p: s for p, s in found.items() if p in self.paths})
        if any(p not in self.states for p in self.paths) and not self.busy:
            self.check()                       # a nézés közben került fel

    def _too_slow(self):
        self._update({p: (SILENT, *self.states.get(p, (OK, False, 0))[1:])
                      for paths in self.busy.values() for p in paths if p in self.paths})

    def _update(self, states):
        if any(self.states.get(p) != s for p, s in states.items()):
            self.changed_paths = {p for p, state in states.items() if self.states.get(p) != state}
            self.states.update(states)
            self.checked.emit()


# ---------------------------------------------------------------- a lista
def icon_for(path, folder) -> QIcon:
    """Az elem ikonja a neve alapján; a fájlhoz nem nyúl, mert az lassú meghajtón is lehet."""
    if uses_glass_tiles():
        from .fajlikonok import document_icon, folder_icon
        return folder_icon() if folder else document_icon(os.path.splitext(path)[1][1:])
    types = QMimeDatabase().mimeTypesForFileName(os.path.basename(path))
    name = "folder" if folder else types[0].iconName() if types else "text-x-generic"
    return QIcon.fromTheme(name, QIcon.fromTheme("folder" if folder else "text-x-generic"))


def shelf_group(path, states):
    if states.get(path, (None, False, 0))[1]:
        return "Mappák"
    mime = QMimeDatabase().mimeTypeForFile(path, QMimeDatabase.MatchMode.MatchExtension).name()
    kind = mime.split("/")[0]
    if kind in ("image", "video", "audio"):
        return {"image": "Képek", "video": "Videók", "audio": "Hangok"}[kind]
    if kind == "text" or os.path.splitext(path)[1].lower() in (
            ".pdf", ".doc", ".docx", ".odt", ".ods", ".odp", ".xlsx", ".xls", ".ppt", ".pptx", ".rtf", ".epub"):
        return "Dokumentumok"
    if os.path.splitext(path)[1].lower() in (".zip", ".7z", ".rar", ".tar", ".gz", ".xz", ".bz2", ".zst"):
        return "Archívumok"
    return "Egyéb"


class ShelfRow(QStyledItemDelegate):
    """Egy sor: kép, név, alatta a mappája vagy a baja; egér alatt a jobb szélén ✕."""

    def sizeHint(self, _option, _index):
        return QSize(WIDTH - 40, ROW if _index.data(Qt.ItemDataRole.UserRole) else 30)

    @staticmethod
    def cross(rect) -> QRect:
        return QRect(rect.right() - 30, rect.center().y() - 11, 24, 24)

    def paint(self, p, option, index):
        view = option.widget
        path = index.data(Qt.ItemDataRole.UserRole)
        if not path:
            p.save()
            p.setPen(QColor(text_ink()))
            font = p.font()
            font.setBold(True)
            p.setFont(font)
            p.drawText(option.rect.adjusted(6, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter, index.data())
            p.restore()
            return
        kind, folder, size = view.items.states.get(path, (OK, False, 0))
        hot = bool(option.state & QStyle.StateFlag.State_MouseOver)
        rect, ink = QRectF(option.rect).adjusted(2, 2, -2, -2), QColor(text_ink())
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        chosen = bool(option.state & QStyle.StateFlag.State_Selected)
        if chosen or hot:
            p.setPen(QPen(QColor(255, 255, 255, 120 if chosen else 50), 1))
            p.setBrush(QColor(95, 205, 225, 95) if chosen else QColor(255, 255, 255, 26))
            p.drawRoundedRect(rect, 10, 10)
        if kind != OK:
            p.setOpacity(.55)
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if isinstance(icon, QIcon):
            icon.paint(p, QRect(option.rect.left() + 8, option.rect.top() + 8, 48, ROW - 16))
        left, right = option.rect.left() + 64, option.rect.right() - (36 if hot else 10)
        font = option.font
        font.setPixelSize(13)
        p.setFont(font)
        p.setPen(ink)
        line = QRect(left, option.rect.top() + 7, right - left, 20)
        p.drawText(line, Qt.AlignmentFlag.AlignVCenter, p.fontMetrics().elidedText(
            os.path.basename(path), Qt.TextElideMode.ElideMiddle, line.width()))
        p.setOpacity(1)
        font.setPixelSize(11)
        p.setFont(font)
        note = short_path(os.path.dirname(path)) + (f"  ·  {human_size(size)}" if size else "")
        if kind != OK:
            note = tr("Nem található") if kind == MISSING else tr("Nem válaszol a meghajtó")
        p.setPen(QColor("#FFC861") if kind != OK else faded(ink, 175))
        line.translate(0, 19)
        p.drawText(line, Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(note, Qt.TextElideMode.ElideMiddle, line.width()))
        if hot:
            box = self.cross(option.rect)
            if box.contains(view.mouse):
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, 60))
                p.drawEllipse(box)
            mark = lucide_pixmap("x", 28, ink.name(), 2.2, raw=True)
            if mark is not None:
                p.drawPixmap(box.adjusted(5, 5, -5, -5), mark)
        p.restore()


class ShelfView(QListWidget):
    """A polc elemei. Innen a fájlkezelőbe és más programba is lehet húzni."""
    is_shelf = True                            # erről ismeri fel a fájlkezelő (utkozes.FolderDrop)
    dragged = pyqtSignal()

    def __init__(self, items, parent=None):
        super().__init__(parent)
        self.collapsed = set()
        self.items, self.mouse = items, QPoint(-1, -1)
        self.setItemDelegate(ShelfRow(self))
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.setAcceptDrops(False)             # a húzott fájlokat a polc egésze fogadja
        self.viewport().setAcceptDrops(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setMouseTracking(True)
        self.setAccessibleName(tr("A polc elemei"))

    def path_at(self, pos) -> str:
        item = self.itemAt(pos)
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else ""

    def selected(self) -> list:
        chosen = {item.data(Qt.ItemDataRole.UserRole) for item in self.selectedItems()}
        return [p for p in self.items.paths if p in chosen]

    def on_cross(self, pos) -> bool:
        item = self.itemAt(pos)
        return bool(self.path_at(pos)) and ShelfRow.cross(self.visualItemRect(item)).contains(pos)

    def mousePressEvent(self, event):
        pos = event.position().toPoint()
        item = self.itemAt(pos)
        if item and not self.path_at(pos) and event.button() == Qt.MouseButton.LeftButton:
            group = item.data(Qt.ItemDataRole.UserRole + 1)
            self.collapsed.symmetric_difference_update({group})
            closed = group in self.collapsed
            item.setText(("▶" if closed else "▼") + item.text()[1:])
            for row in range(self.row(item)+1, self.count()):
                child = self.item(row)
                if not child.data(Qt.ItemDataRole.UserRole):
                    break
                child.setHidden(closed)
            return
        if event.button() == Qt.MouseButton.LeftButton and self.on_cross(pos):
            self.items.remove([self.path_at(pos)])
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        self.mouse = event.position().toPoint()
        self.viewport().update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.mouse = QPoint(-1, -1)
        super().leaveEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Delete:
            self.items.remove(self.selected())
        else:
            super().keyPressEvent(event)

    def mime(self) -> QMimeData:
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(p) for p in self.selected() if self.items.usable(p)])
        return md

    def startDrag(self, _actions):
        md = self.mime()
        if not md.urls():
            return
        from .fajleffektek import bubble_pixmap
        icons = [i.icon() for i in self.selectedItems() if self.items.usable(i.data(Qt.ItemDataRole.UserRole))]
        picture = bubble_pixmap(icons, len(md.urls()), self.devicePixelRatioF())
        drag = QDrag(self)
        drag.setMimeData(md)
        drag.setPixmap(picture)
        side = picture.deviceIndependentSize()
        drag.setHotSpot(QPoint(round(side.width() / 2), round(side.height() / 2)))
        drag.exec(Qt.DropAction.CopyAction | Qt.DropAction.MoveAction, Qt.DropAction.CopyAction)
        self.dragged.emit()

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.count():
            p = QPainter(self.viewport())
            area = self.viewport().rect().adjusted(24, 0, -24, 0)
            mark = lucide_pixmap("package", 96, icon_ink(), 1.4, raw=True)
            middle = area.center()
            if mark is not None:
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                p.setOpacity(.6)
                p.drawPixmap(QRect(middle.x() - 24, middle.y() - 70, 48, 48), mark)
                p.setOpacity(1)
            p.setPen(faded(text_ink(), 200))
            p.drawText(area.adjusted(0, area.height() // 2 - 8, 0, 0), Qt.AlignmentFlag.AlignHCenter
                       | Qt.TextFlag.TextWordWrap, tr("Húzz ide fájlokat vagy mappákat. Az eredetijük a helyén marad."))
            p.end()


class _Drop:
    """Fájlok fogadása. Mindig másolásként, hogy a küldő program ne törölje az eredetit."""

    def _files(self, event) -> list:
        return [] if getattr(event.source(), "is_shelf", False) else local_paths_from_mime(event.mimeData())

    def _take(self, event) -> bool:
        actions = event.possibleActions()
        action = next((a for a in (Qt.DropAction.CopyAction, Qt.DropAction.LinkAction) if actions & a), None)
        if action is None or not self._files(event):
            event.ignore()
            return False
        event.setDropAction(action)
        event.accept()
        return True

    def dragEnterEvent(self, event):
        self.set_hot(self._take(event))

    def dragMoveEvent(self, event):
        self._take(event)

    def dragLeaveEvent(self, _event):
        self.set_hot(False)

    def dropEvent(self, event):
        self.set_hot(False)
        paths = self._files(event)
        if self._take(event):
            self.owner.add(paths)


# ---------------------------------------------------------------- az ablakok
def pane_style() -> str:
    ink = QColor(text_ink())
    rgb = f"{ink.red()},{ink.green()},{ink.blue()}"
    return f"""
        QLabel {{color:rgb({rgb}); background:transparent;}}
        QLabel#shelfTitle {{font-size:15px; font-weight:600;}}
        QLabel#shelfNote {{font-size:11px; color:rgba({rgb},200);}}
        QListWidget {{background:transparent; border:0; outline:0;}}
        QToolButton {{color:rgb({rgb}); background:rgba(255,255,255,34); border:1px solid rgba(255,255,255,95);
            border-radius:10px; padding:6px 6px; font-size:12px;}}
        QToolButton:hover {{background:rgba(255,255,255,72);}}
        QToolButton:pressed {{background:rgba(255,255,255,24);}}
        QToolButton:disabled {{color:rgba({rgb},90); background:rgba(255,255,255,12); border-color:rgba(255,255,255,40);}}
        QToolButton#shelfAction {{
            color:white; border:1px solid rgba(255,255,255,145);
            border-top-color:rgba(255,255,255,240); border-bottom-color:rgba(255,255,255,175);
            background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 rgba(255,255,255,82),
                stop:0.18 rgba(255,255,255,24),stop:0.76 rgba(12,18,28,37),stop:1 rgba(255,255,255,28));
        }}
        QToolButton#shelfAction:hover {{background:rgba(255,255,255,62);border-color:white;}}
        QToolButton#shelfAction:focus {{border-color:#85f3fa;}}
        QToolButton#shelfAction:pressed {{background:rgba(10,30,35,85);}}
        QToolButton#shelfAction:disabled {{color:#ffffff;border-color:rgba(255,255,255,108);
            border-top-color:rgba(255,255,255,194);}}
        QToolButton::menu-indicator {{image:none; width:0;}}
        QToolButton#shelfPlain {{background:transparent; border:0; padding:3px;}}
        QToolButton#shelfPlain:hover {{background:rgba(255,255,255,56); border-radius:8px;}}
        QScrollBar:vertical {{background:transparent; border:0; width:9px; margin:2px;}}
        QScrollBar::handle {{background:rgba(255,255,255,110); border-radius:3px; min-height:28px;}}
        QScrollBar::add-line, QScrollBar::sub-line {{height:0;}}
        QScrollBar::add-page, QScrollBar::sub-page {{background:transparent;}}"""


def paint_pane(p, rect, radius, hot):
    """A felső sávból lenyitott bevásárlólista zöld üvege."""
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    shape = QPainterPath()
    shape.addRoundedRect(rect, radius, radius)
    fill = QLinearGradient(rect.topLeft(), rect.bottomRight())
    fill.setColorAt(0, QColor(56, 122, 90, 225))
    fill.setColorAt(1, QColor(11, 44, 28, 245))
    p.fillPath(shape, fill)
    _ring(p, rect.adjusted(3, 3, -3, -3), radius - 3, QColor(255, 255, 255, 20), 5)
    edge = QColor(120, 235, 255, 255) if hot else _gradient(
        0, rect.top(), 0, rect.bottom(), ((0, (255, 255, 255, 205)), (.4, (255, 255, 255, 105)), (1, (255, 255, 255, 190))))
    _ring(p, rect, radius, edge, 2.4 if hot else 1.4)
    paint_sparkle(p, rect, radius)


class ShelfTab(_Drop, Lebego):
    """A képernyő szélén álló kis fül: kattintásra nyitja a polcot, a rá húzott fájlokat fölteszi."""

    def __init__(self, owner, screen, floater):
        super().__init__(screen, TAB.width(), WINDOWS, floater)
        self.setFixedSize(TAB)
        self.owner, self.hot = owner, False
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setWindowTitle(tr("Kapocs polc"))
        self.setAccessibleName(tr("Kapocs polc"))
        self.linger = QTimer(self, singleShot=True, interval=300)          # húzás közben fölötte megállva kinyílik
        self.linger.timeout.connect(owner.open)

    def set_hot(self, on):
        self.hot = on
        self.linger.start() if on else self.linger.stop()
        self.update()

    def enterEvent(self, _event):
        self.update()

    def leaveEvent(self, _event):
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.owner.toggle()

    def contextMenuEvent(self, event):
        self.owner.place_menu(self, event.globalPos())

    def paintEvent(self, _event):
        p = QPainter(self)
        left = self.owner.side() == "left"
        rect = QRectF(self.rect()).adjusted(-12 if left else 1.5, 1.5, -1.5 if left else 12, -1.5)
        p.setOpacity(1 if self.hot or self.underMouse() or self.owner.is_open() else .8)
        paint_pane(p, rect, 10, self.hot)
        middle = self.width() / 2
        mark = lucide_pixmap("package", 28, icon_ink(), 2.0, raw=True)
        if mark is not None:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawPixmap(QRectF(middle - 7, 14, 14, 14), mark, QRectF(mark.rect()))
        count = len(self.owner.list.paths)
        font = self.font()
        font.setBold(True)
        font.setPixelSize(12 if count < 100 else 9)
        p.setFont(font)
        p.setPen(QColor(text_ink()))
        if count:
            p.drawText(QRectF(0, 36, self.width(), 20), Qt.AlignmentFlag.AlignCenter, str(count))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(faded(text_ink(), 130))
        for n in range(3):
            p.drawEllipse(QRectF(middle - 1.5, 68 + n * 7, 3, 3))
        p.end()


class ShelfPane(_Drop, QWidget):
    """A polc látható lapja; az ablakán belül csúszik be a képernyő széle felől."""

    def __init__(self, owner, parent):
        super().__init__(parent)
        self.owner, self.items, self.hot = owner, owner.list, False
        self.setAcceptDrops(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(8)
        head = QHBoxLayout()
        self.mark = QLabel()
        self.title = QLabel("Kapocs polc")
        self.title.setObjectName("shelfTitle")
        self.count = QLabel()
        self.count.setObjectName("shelfNote")
        self.empty = self._button("Ürítés", "trash-2", "Minden elem levétele a polcról. A fájlok a helyükön maradnak.")
        self.empty.clicked.connect(lambda: owner.clear())
        shut = self._button("", "x", "A polc bezárása")
        shut.setAccessibleName("A polc bezárása")
        shut.clicked.connect(lambda: owner.close())
        for button in (self.empty, shut):
            button.setObjectName("shelfPlain")
        for widget in (self.mark, self.title, self.count):
            head.addWidget(widget)
        head.addStretch(1)
        head.addWidget(self.empty)
        head.addWidget(shut)
        lay.addLayout(head)
        self.view = ShelfView(self.items)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._item_menu)
        self.view.itemDoubleClicked.connect(lambda item: item.data(Qt.ItemDataRole.UserRole) and owner.launch(item.data(Qt.ItemDataRole.UserRole)))
        self.view.itemSelectionChanged.connect(self.refresh)
        self.view.dragged.connect(lambda: QTimer.singleShot(800, self.items.check))
        lay.addWidget(self.view, 1)
        self.note = QLabel()
        self.note.setObjectName("shelfNote")
        self.note.setWordWrap(True)
        self.note.linkActivated.connect(lambda _link: owner.restore())
        lay.addWidget(self.note)
        self.progress = Csuszka()
        lay.addWidget(self.progress)
        self.note.hide()
        self.progress.hide()
        grid = QGridLayout()
        grid.setSpacing(7)
        self.actions = []
        for n, (text, icon, tip, menu) in enumerate((
                ("Másolás ide", "copy", "Az eredeti fájlok is megmaradnak", lambda: owner.target_menu(False)),
                ("Áthelyezés ide", "folder-open", "A fájlok átkerülnek az új helyre, a polc oda fog mutatni",
                 lambda: owner.target_menu(True)),
                ("Küldés", "send", "Telefonra, közeli eszközre vagy kóddal bárhová", owner.send_menu),
                ("Tömörítés", "package", "Egyetlen ZIP vagy TAR.GZ fájlba", owner.pack_menu))):
            button = self._button(text, icon, tip)
            button.setProperty("keepColor", True)
            button.setObjectName("shelfAction")
            button.clicked.connect(lambda _on=False, b=button, m=menu: self._popup(b, m()))
            grid.addWidget(button, n // 2, n % 2)
            self.actions.append(button)
        lay.addLayout(grid)
        self.icons = []
        self.restyle()
        self.fill()

    def _button(self, text, icon, tip):
        button = QToolButton(self)
        button.setText(text)
        button.setToolTip(tip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setIconSize(QSize(15, 15))
        button.setSizePolicy(button.sizePolicy().horizontalPolicy().Expanding if text and icon != "trash-2"
                             else button.sizePolicy().horizontalPolicy(), button.sizePolicy().verticalPolicy())
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon if text
                                  else Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.__dict__.setdefault("marked", []).append((button, icon))
        return button

    def restyle(self):
        self.setStyleSheet(pane_style())
        for button, icon in self.marked:
            mark = lucide_pixmap(icon, 48, icon_ink(), 2.0, raw=True)      # ekkorában a vonalrajz a jól látható
            button.setIcon(QIcon(mark) if mark is not None else QIcon())
        mark = lucide_pixmap("package", 40, icon_ink(), 2.0, raw=True)
        if mark is not None:
            mark.setDevicePixelRatio(2)
            self.mark.setPixmap(mark)
        self.update()

    def set_hot(self, on):
        self.hot = on
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        paint_pane(p, QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), 18, self.hot)
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.owner.floating:       # réteg nélkül sima ablak: húzható
            self.window().windowHandle().startSystemMove()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.owner.close()
        else:
            super().keyPressEvent(event)

    def _popup(self, button, menu):
        if menu is not None:
            menu.aboutToHide.connect(menu.deleteLater)
            menu.popup(button.mapToGlobal(QPoint(0, button.height() + 2)))

    # --- tartalom
    def fill(self):
        chosen, at = set(self.view.selected()), self.view.verticalScrollBar().value()
        self.view.blockSignals(True)
        self.view.clear()
        self.grouped = self.owner.ctrl.opt("shelf_groups", True)
        groups = {}
        for path in self.items.paths:
            name = shelf_group(path, self.items.states) if self.grouped else ""
            groups.setdefault(name, []).append(path)
        self.groups = groups
        self.rows = {}
        self.group_for = {}
        for name, paths in groups.items():
            closed = name in self.view.collapsed
            if name:
                header = QListWidgetItem(("▶  " if closed else "▼  ") + tr(name) + f"   ({len(paths)})")
                header.setData(Qt.ItemDataRole.UserRole + 1, name)
                header.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self.view.addItem(header)
            for path in paths:
                item = QListWidgetItem(self.owner.icon(path), "")
                item.setData(Qt.ItemDataRole.UserRole, path)
                item.setData(Qt.ItemDataRole.AccessibleTextRole, os.path.basename(path))
                item.setToolTip(path)
                self.view.addItem(item)
                self.rows[path] = item
                self.group_for[path] = name
                item.setSelected(path in chosen)
                item.setHidden(closed)
        self.view.blockSignals(False)
        self.view.verticalScrollBar().setValue(at)
        self.refresh()

    def new_icons(self, path=None):
        paths = self.rows if path is None else (path,) if isinstance(path, str) else path
        for key in paths:
            if key in self.rows:
                self.rows[key].setIcon(self.owner.icon(key))
        self.refresh()

    def refresh(self):
        count, chosen = len(self.items.paths), len(self.view.selected())
        self.count.setText(f"{chosen} / {count} {tr('kijelölve')}" if chosen else f"{count} {tr('elem')}" if count else "")
        for button in self.actions:
            button.setEnabled(bool(self.owner.chosen()))
        self.empty.setVisible(bool(count))
        self.view.viewport().update()

    def say(self, text, link=""):
        self.note.setTextFormat(Qt.TextFormat.RichText if link else Qt.TextFormat.PlainText)
        self.note.setText(f'{text} <a href="#" style="color:{text_ink()}">{link}</a>' if link else text)
        self.note.setVisible(bool(text))

    def _item_menu(self, pos):
        path = self.view.path_at(pos)
        if not path:
            return
        menu, usable = QMenu(self), self.items.usable(path)
        a = menu.addAction("Megnyitás", lambda: self.owner.launch(path))
        a.setEnabled(usable)
        a = menu.addAction("Megjelenítés a fájlkezelőben", lambda: self.owner.reveal(path))
        a.setEnabled(usable)
        self.owner.ctrl.media.fill(menu, self.owner.chosen())             # különböző mappák videói is összefűzhetők
        menu.addSeparator()
        menu.addAction("Levétel a polcról", lambda: self.items.remove(self.view.selected() or [path]))
        lost = [p for p in self.items.paths if self.items.states.get(p, (OK,))[0] == MISSING]
        if lost:
            menu.addAction("A nem található elemek levétele", lambda: self.items.remove(lost))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.view.viewport().mapToGlobal(pos))


class ShelfWindow(Lebego):
    def __init__(self, owner, screen, height, floater):
        super().__init__(screen, WIDTH, WINDOWS, floater)
        self.setFixedSize(WIDTH, height)
        self.setWindowTitle(tr("Kapocs polc"))
        self.pane = ShelfPane(owner, self)
        self.pane.resize(self.size())
        self.away = WIDTH if owner.side() == "right" else -WIDTH
        self.slide = QVariantAnimation(self, startValue=0.0, endValue=1.0)
        self.slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.slide.valueChanged.connect(lambda k: self.pane.move(round(self.away * (1 - k)), 0))
        self.slide.finished.connect(self._settled)

    def _settled(self):
        if self.slide.direction() == QVariantAnimation.Direction.Backward:
            self.hide()

    def run(self, opening):
        ways = QVariantAnimation.Direction
        self.slide.stop()
        self.slide.setDirection(ways.Forward if opening else ways.Backward)
        if felulet.quiet_motion():
            self.pane.move(0, 0)
            self.setVisible(opening)
            return
        if opening and not self.isVisible():
            self.pane.move(self.away, 0)
            self.show()
        self.slide.setDuration(felulet.duration(190))
        self.slide.start()


# ---------------------------------------------------------------- a kezelője
class _Targets:
    """A „Másolás ide” menü a fájlkezelőből: meghajtók, azokban mappák."""

    def __init__(self, shelf):
        self.shelf = shelf
        page = shelf.page
        self.b_hidden = page.b_hidden

    def window(self):
        return self.shelf.ctrl.window

    def _transfer_to(self, paths, dest, move):
        self.shelf.start(paths, dest, move)

    def fill(self, menu, paths, move):
        from .fajlkezelo import FilesPage
        for name in ("_transfer_roots", "_bind_transfer_folder_menu"):
            setattr(self, name, getattr(FilesPage, name).__get__(self))
        FilesPage._bind_transfer_root_menu(self, menu, paths, move)


class Polc(QObject):
    """A polc, a képernyő szélén lévő füle és a műveletei."""
    _ready = pyqtSignal()

    def __init__(self, ctrl):
        super().__init__(ctrl.window)
        self.ctrl, self.settings, self.page = ctrl, ctrl.settings, ctrl.window.files_page
        self.list = ShelfList(ctrl.settings, self)
        self.window = self.tab = self.loader = self.floater = None
        self.floating = False                  # Waylanden réteg nélkül: a helyét a rendszer adja, a fül nem használható
        self.ready = self.asked = self.wanted = self.done = False
        self.pictures = {}
        self.list.changed.connect(self._changed)
        self.list.checked.connect(self._checked)
        self._ready.connect(self._prepared)
        self.timer = QTimer(self, interval=LOOK_MS)                    # csak nyitott polcnál jár
        self.timer.timeout.connect(self.list.check)
        self.again = QTimer(self, singleShot=True, interval=400)       # képernyő ki- és bedugásakor, együtt
        self.again.timeout.connect(self.rebuild)
        app = QGuiApplication.instance()
        app.screenAdded.connect(self.again.start)
        app.screenRemoved.connect(self.again.start)
        ink_bus().changed.connect(self._restyle)
        ops = self.ops = self.page.ops
        ops.sig_progress.connect(self.say)
        ops.sig_percent.connect(self._percent)
        ops.sig_done.connect(self._finished)
        ops.sig_placed.connect(lambda pairs, move: self.list.moved(pairs) if move else None)
        self.page.traces.followers.append(self.list.moved)
        ctrl.window.disk_events.changed.connect(lambda: self.list.check() if self.is_open() else None)
        QTimer.singleShot(1500, self.apply)

    # --- láthatóság
    def enabled(self) -> bool:
        return self.ctrl.opt("shelf", True)

    def side(self) -> str:
        return "left" if self.settings.value(SIDE, "right") == "left" else "right"

    def is_open(self) -> bool:
        window = self.window
        return window is not None and window.isVisible() and (
            window.slide.direction() == QVariantAnimation.Direction.Forward)

    def _prepare(self):
        """A réteget kezelő könyvtár első betöltése fordítással is járhat, ezért háttérszálon készül."""
        if self.asked:
            return
        self.asked = True
        if not QGuiApplication.platformName().startswith("wayland"):
            self.ready = True
            return

        def work():
            from .desktop import _layer_library, runtime_directory
            try:
                _layer_library(runtime_directory())
            except Exception:                  # noqa: BLE001 – nincs fordító vagy layer-shell: sima ablak
                pass
            try:
                self._ready.emit()
            except RuntimeError:
                pass
        threading.Thread(target=work, name="kapocs-polc-reteg", daemon=True).start()

    def _prepared(self):
        from .desktop import float_window, runtime_directory
        try:
            self.floater = float_window(runtime_directory())
        except Exception:                      # noqa: BLE001
            self.floater = None
        self.ready, self.floating = True, self.floater is None
        self.apply()
        if self.wanted:
            self.wanted = False
            self.open()

    def apply(self):
        """Indításkor, a beállítások mentésekor, zároláskor és feloldáskor."""
        if self.done:
            return
        on = self.enabled() and not self.ctrl.locked
        if on:
            self._prepare()
        else:
            self.drop_window()
        if self.window is not None and self.window.pane.grouped != self.ctrl.opt("shelf_groups", True):
            self.window.pane.fill()
        wants = on and self.ready and not self.floating and self.ctrl.opt("shelf_tab", True)
        if self.tab is not None and not wants:
            self.tab.hide()
            self.tab.deleteLater()
            self.tab = None
        if self.tab is None and wants:
            self.tab = ShelfTab(self, self.screen(), self.floater)
            self.tab.put(self.spots(self.tab.screen())[0])
            self.tab.show()

    def rebuild(self):
        """Más oldalra vagy képernyőre kerül: az új helyhez új ablak kell."""
        opened = self.is_open()
        self.drop_window()
        if self.tab is not None:
            self.tab.hide()
            self.tab.deleteLater()
            self.tab = None
        self.apply()
        if opened:
            self.open()

    def drop_window(self):
        self.timer.stop()
        if self.window is not None:
            self.window.slide.stop()
            self.window.hide()
            self.window.deleteLater()
            self.window = None
        if self.loader is not None:
            self.loader.shutdown()
            self.loader.deleteLater()
            self.loader = None
        self.pictures.clear()

    def shutdown(self):
        self.done = True
        self.again.stop()
        self.list.late.stop()
        self.drop_window()
        if self.tab is not None:
            self.tab.hide()
            self.tab.deleteLater()
            self.tab = None

    def screen(self):
        name = str(self.settings.value(SCREEN, "") or "")
        return next((s for s in QGuiApplication.screens() if s.name() == name), None) or (
            self.ctrl.window.screen() or QGuiApplication.primaryScreen())

    def height(self, screen) -> int:
        return max(360, min(HEIGHT, screen.availableGeometry().height() - 40))

    def spots(self, screen) -> tuple:
        """(a fül helye, a polc helye) a képernyőn belül; a rendszer szélre tett paneljét nem takarják."""
        whole, free = screen.geometry(), screen.availableGeometry()
        area = QRect(free.topLeft() - whole.topLeft(), free.size())
        part = next((k for key, _name, k in PLACES if key == self.settings.value(PLACE, "middle")), .5)
        middle, high = area.top() + round(area.height() * part), self.height(screen)
        top = max(area.top() + 8, min(middle - high // 2, area.bottom() - high - 8))
        left = self.side() == "left"
        tab = QPoint(area.left() if left else area.right() + 1 - TAB.width(), middle - TAB.height() // 2)
        return tab, QPoint(tab.x() + TAB.width() + GAP if left else tab.x() - GAP - WIDTH, top)

    def toggle(self):
        self.close() if self.is_open() else self.open()

    def open(self):
        if self.done or self.ctrl.locked or not self.enabled():
            return
        if not self.ready:
            self._prepare()
            if not self.ready:
                self.wanted = True
                return
        if self.window is None:
            if self.ctrl.opt("files_thumbs", True):
                from .elokep import ThumbLoader
                self.loader = ThumbLoader(workers=1, limit=MOST, parent=self, kept_bytes=4 * 1024 * 1024)
                self.loader.ready.connect(self._picture)
            screen = self.screen()
            self.window = ShelfWindow(self, screen, self.height(screen), self.floater)
            self.window.put(self.spots(screen)[1])
        self.list.check()
        self.timer.start()
        self.window.run(True)
        self._tab_changed()

    def close(self):
        self.timer.stop()
        if self.window is not None and self.window.isVisible():
            self.window.run(False)
        self._tab_changed()

    def place_menu(self, tab, position):
        menu = QMenu(tab)
        for rows, key, current in ((SIDES, SIDE, self.side()),
                                   (tuple(row[:2] for row in PLACES), PLACE, self.settings.value(PLACE, "middle"))):
            group = QActionGroup(menu)
            for value, text in rows:
                action = menu.addAction(text)
                action.setCheckable(True)
                action.setChecked(value == current)
                group.addAction(action)
                action.triggered.connect(lambda _on=False, k=key, v=value: self.set_place(k, v))
            menu.addSeparator()
        others = [s for s in QGuiApplication.screens() if s is not tab.screen()]
        for screen in others:
            menu.addAction(f"{tr('Áthelyezés ide:')} {screen.name()}", lambda s=screen: self.set_place(SCREEN, s.name()))
        if others:
            menu.addSeparator()
        menu.addAction("A fül elrejtése", self.hide_tab)
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(position)

    def set_place(self, key, value):
        self.settings.setValue(key, value)
        QTimer.singleShot(0, self.rebuild)     # a fül menüjéből jön: előbb az záródjon be

    def hide_tab(self):
        self.settings.setValue("opt/shelf_tab", False)
        QTimer.singleShot(0, self.apply)
        self.ctrl.notify(tr("Kapocs polc"), tr("A fül elrejtve. A polc a bal sávból vagy a Ctrl+Alt+Shift+P billentyűkkel "
                                               "nyílik meg; a fül a Beállítások → Meghajtók lapon hozható vissza."))

    # --- tartalom
    def add(self, paths, show=False):
        if self.ctrl.locked or not self.enabled():
            return
        added, over = self.list.add(paths)
        if show:
            self.open()
        if over:
            self.say(f"{tr('A polc megtelt, ennyi elem nem fért fel:')} {over}")
        elif added:
            self.say(f"{added} {tr('elem került a polcra.')}")
        elif paths:
            self.say(tr("Ez már a polcon van."))

    def command(self, paths):
        """kapocs --polc [fájlok]: a megadott fájlok a polcra, fájl nélkül nyitás vagy zárás."""
        self.add(paths, show=True) if paths else self.toggle()

    def clear(self):
        self.list.remove(self.list.paths)
        self.say(tr("A polc kiürült, a fájlok a helyükön maradtak."), tr("Visszatétel"))

    def restore(self):
        self.list.restore()
        self.say("")

    def icon(self, path) -> QIcon:
        kind, folder, _size = self.list.states.get(path, (None, False, 0))
        if path in self.pictures:
            return self.pictures[path]
        from .elokep import kind_of
        if self.loader is not None and kind == OK and not folder and kind_of(path):
            ready = self.loader.get(path)
            if ready is not None:
                self._picture(path, draw=False)
                return self.pictures.get(path, ready)
        return icon_for(path, folder)

    def _picture(self, path, draw=True):
        """A kész előkép kicsinyítve marad meg, a nagy kikerül a memóriából."""
        if self.loader is None or self.loader.icons.get(path) is None:
            return
        self.pictures[path] = QIcon(self.loader.icons[path].pixmap(QSize(144, 108)))
        self.loader.forget(path)
        if draw and self.window is not None:
            self.window.pane.new_icons(path)

    def chosen(self) -> list:
        """A kijelölt elemek, kijelölés nélkül mind; ami most nem érhető el, az kimarad."""
        picked = self.window.pane.view.selected() if self.window is not None else []
        return [p for p in picked or self.list.paths if self.list.usable(p)]

    def _changed(self):
        self.pictures = {p: icon for p, icon in self.pictures.items() if p in self.list.paths}
        if self.window is not None:
            self.window.pane.fill()
        self._tab_changed()

    def _checked(self):
        if self.window is not None:
            pane = self.window.pane
            changed = self.list.changed_paths
            if pane.grouped and any(shelf_group(p, self.list.states) != pane.group_for.get(p)
                                    for p in changed):
                pane.fill()
            else:
                pane.new_icons(changed)

    def _tab_changed(self):
        if self.tab is not None:
            count = len(self.list.paths)
            self.tab.setToolTip(f"{tr('Kapocs polc')} · {count} {tr('elem')}" if count else tr("Kapocs polc"))
            self.tab.update()

    def _restyle(self):
        if self.window is not None and not sip.isdeleted(self.window):
            self.window.pane.restyle()
        self._tab_changed()

    def say(self, text, link=""):
        if self.window is not None:
            self.window.pane.say(text, link)

    def _percent(self, value):
        if self.window is not None:
            self.window.pane.progress.setVisible(value >= 0)
            self.window.pane.progress.set_percent(value)

    def _finished(self, text):
        self._percent(-1)
        self.say(text)
        if self.is_open():
            self.list.check()

    # --- műveletek
    def _parent(self):
        return self.ctrl._dialog_parent()

    def here(self) -> str:
        """A fájlkezelőben megnyitott mappa, ha van."""
        page = self.page.pane()
        return page.current() if page.drive is not None and not page._drives_open() else ""

    def start(self, paths, dest, move):
        from .utkozes import transfer
        transfer(self.ops, self._parent(), outermost(paths) if move else paths, dest, move)

    def target_menu(self, move):
        paths = self.chosen()
        if not paths:
            return None
        from .gorgetheto_menu import ScrollMenu
        menu, here = ScrollMenu("", self.window.pane), self.here()
        menu.targets = _Targets(self)
        menu.targets.fill(menu, paths, move)

        def first():
            """A fájlkezelőben épp nyitott mappa legyen legfelül."""
            before = menu.actions()[0] if menu.actions() else None
            action = menu.addAction(lucide_icon("folder-open", "#5D6166"), f"{tr('Ide:')} {short_path(here)}")
            action.triggered.connect(lambda: self.start(paths, here, move))
            if before is not None:
                menu.insertAction(before, action)
                menu.insertSeparator(before)
        if here:
            menu.aboutToShow.connect(first)
        return menu

    def send_menu(self):
        paths = self.chosen()
        if not paths:
            return None
        ctrl, menu = self.ctrl, QMenu(self.window.pane)
        files = [p for p in paths if not self.list.states.get(p, (OK, False, 0))[1]]
        for device in ctrl.kdc.devices():
            action = menu.addAction(ctrl.phone_icon, device["name"],
                                    lambda d=device: (ctrl.kdc.share(d["id"], files), self.say(tr("Elküldve a telefonra."))))
            action.setEnabled(bool(files))     # a KDE Connect mappát nem tud küldeni
        if ctrl.ls_core is not None:
            menu.addAction(ctrl.nearby_icon, "Közeli eszközre, Wi-Fi-n…",
                           lambda: ctrl.handle_command("send-nearby", paths))
        if ctrl.opt("show_remote", True):
            menu.addAction(ctrl.remote_icon, "Bárhová, kóddal…" if len(paths) == 1 else
                           "Bárhová, kóddal (elemenként külön kód)…", lambda: ctrl.handle_command("send-remote", paths))
        if not menu.actions():
            menu.addAction("A fájlküldés ki van kapcsolva").setEnabled(False)
        return menu

    def pack_menu(self):
        paths = self.chosen()
        if not paths:
            return None
        menu = QMenu(self.window.pane)
        for fmt, name in (("zip", "ZIP…"), ("tar.gz", "TAR.GZ…")):
            menu.addAction(lucide_icon("package", "#5D6166"), name, lambda f=fmt: self.pack(paths, f))
        return menu

    def pack(self, paths, fmt):
        ext = "." + fmt
        name = os.path.splitext(os.path.basename(paths[0]))[0] if len(paths) == 1 else "Polc"
        start = os.path.join(self.here() or os.path.dirname(paths[0]), name + ext)
        target, _kind = QFileDialog.getSaveFileName(self._parent(), tr("Hová kerüljön az archívum?"), start,
                                                    f"{ext[1:].upper()} (*{ext})")
        if target:
            self.ops.compress(paths, target if target.lower().endswith(ext) else target + ext, fmt)

    def launch(self, path):
        if not self.list.usable(path):
            self.say(tr("Ez az elem most nem érhető el."))
        elif self.list.states.get(path, (OK, False, 0))[1]:
            self.reveal(path)
        else:
            self.page.pane()._open_path(path)

    def reveal(self, path):
        if not self.ctrl.window.show_in_files(path):
            self.say(tr("Ez az elem a Kapocs fájlkezelőjében nem nyitható meg."))
