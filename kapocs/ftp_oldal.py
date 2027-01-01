"""FTP / NAS oldal: kétpaneles, FileZilla-szerű nézet – bal oldalt a gép, jobb oldalt a szerver.

A szervert az ftp.py csatolja helyi mappaként (rclone), így a másolás a fájlkezelő megszokott
másolójával (FileOps) megy: százalékkal, sebességgel, megszakíthatóan. Feltöltés és letöltés:
áthúzással a két panel között, a középső gombokkal, vagy jobb klikkre. Egyszerű nézetben csak egy
panel látszik. A megjelenés elemei (útvonalsáv, bélyegképes lista, gyors elérés, előnézet) az
ftp_nezet.py-ban, a telefonos fotók mentésének logikája az ftp_fotok.py-ban van.
"""
import html
from .halozati import SPACE, discover
from .ftp_proba import TransferWatch, probe
from itertools import combinations

from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .szelfujas import freed_text, list_break
from .fajleffektek import SandGrid, SandRows
from .porszallas import Porhid
from .fajlkezelo import FileOps, HuFileModel, filter_names, IconNameDelegate, ask_name, move_to_trash  # noqa: F401
from .utkozes import FolderDrop, ask_transfer, transfer
from .atvitel import TransferPanel
from .meghajtok import Drive, cloud_drives, usable_drives, HOME_KEY
from .ftp import *  # noqa: F401,F403
from .halozati import reachable  # noqa: E402
from .ebresztes import learn as learn_mac, mac_for, wake as wake_host  # noqa: E402
from .ftp_nezet import (Crumbs, PhotoLoader, Preview, QuickAccess, RowDelegate, Themed, crumb_nodes,  # noqa: E402
                        folder_totals, line, page_qss, wildcard)
from .ftp_feltoltes import Feltoltesek  # noqa: E402
from .ftp_fotok import photo_roots, plan_backup, scan_photos, server_url  # noqa: E402
from .nyelv import tr

from PyQt6.QtWidgets import QSplitter, QComboBox, QStackedWidget, QBoxLayout, QGridLayout, QSizePolicy  # noqa: E402
from PyQt6.QtCore import QDir, QEvent, QItemSelectionModel, QPointF, QRectF, QSizeF  # noqa: E402
from PyQt6.QtGui import QKeyEvent  # noqa: E402

FTP_COLOR = "#475569"
LOG_LIMIT = 200
IDLE_TEXT = "Nincs folyamatban másolás."


def ftp_drives() -> list:
    """A csatolt FTP / SFTP szerverek meghajtóként (a bal sávba és a fájlkezelőbe)."""
    out = []
    for s in load_servers():
        if is_mounted(s, check_stale=False):
            mp = mount_point(s)
            total, free, dead = SPACE.read(mp)
            if dead:
                continue
            d = Drive("ftp:" + s["id"], mp, s["name"], True, total, free, network=s["host"])
            d.ftp = s["id"]
            d.ftp_protocol = s["proto"].upper()
            out.append(d)
    return out


# ---------------------------------------------------------------- egy panel
class _Drops:
    """Fájllista, amire a másik panelből (vagy bárhonnan) fájlokat lehet húzni."""

    def _setup_drops(self):
        self.setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)

    @staticmethod
    def _paths(md):
        return local_paths_from_mime(md)

    def dragEnterEvent(self, e):
        if self._paths(e.mimeData()) and e.source() is not self:
            e.setDropAction(Qt.DropAction.CopyAction)
            e.accept()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        self.dragEnterEvent(e)

    def dropEvent(self, e):
        paths = self._paths(e.mimeData())
        if paths:
            e.setDropAction(Qt.DropAction.CopyAction)
            e.accept()
            self.dropped.emit(paths)


class DropTree(_Drops, SandRows, QTreeView):
    dropped = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_drops()
        self._pictures = {}

    # --- a homokhatásnak (porszallas.py): a bélyegképes sorban mi és hol látszik; None: a szokásos kis ikon
    def sand_box(self, rect):
        if not isinstance(self.itemDelegate(), RowDelegate):
            return None
        return RowDelegate.picture_box(QRectF(rect)).toRect()

    def sand_icon(self, index):
        if not isinstance(self.itemDelegate(), RowDelegate):
            return None
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        key = (self.model().filePath(index), icon.cacheKey() if isinstance(icon, QIcon) else 0, on_dark())
        if key not in self._pictures:                        # ugyanaz a kép maradjon, amíg nem változik
            if len(self._pictures) > 60:
                self._pictures.clear()
            box = self.sand_box(QRect(0, 0, 200, 52))
            pix = QPixmap(box.size() * 3)
            pix.setDevicePixelRatio(3)
            pix.fill(Qt.GlobalColor.transparent)
            p = QPainter(pix)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            RowDelegate.picture(p, QRectF(QPointF(0, 0), QSizeF(box.size())), index)
            p.end()
            self._pictures[key] = QIcon(pix)
        return self._pictures[key]


class DropGrid(_Drops, SandGrid, QListView):
    dropped = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_drops()


class SandPane:
    """Egy oldal úgy, ahogy a homokhatás (porszallas.Porhid) a fájlkezelő paneljeit ismeri."""

    def __init__(self, panel):
        self.panel, self.model, self.tree = panel, panel.model, panel.tree

    @property
    def view(self):
        return self.panel.view()

    def current(self) -> str:
        return self.panel.current() if self.panel.showing() else ""


def place_text(name: str) -> str:
    """Egy hely neve jelkép és protokoll nélkül: „🗄 NAS (SMB)” → „NAS”."""
    return re.sub(r"^\W+|\s+\((SFTP|FTP|FTPS|SMB)\)$", "", name)


PHONE_MARK = "kdc:"                       # a helylistában: még nem csatolt telefon
PHONE_WAIT_S = 20
USB_MARK = "usb:"                         # a helylistában: bedugott, de még nem csatolt meghajtó
SERVER_MARK = "srv:"                      # a helylistában: mentett, de most nem csatlakoztatott szerver
UNKNOWN_SIZE = 1 << 50                    # az rclone ennyit ír, ha a szerver nem árulja el a méretét
MOVE_KEYS = {Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown, Qt.Key.Key_Home, Qt.Key.Key_End}


def disk_space(path: str):
    """(szabad, teljes) bájtban; None, ha nem tudható."""
    try:
        s = os.statvfs(path)
    except OSError:
        return None
    total = s.f_blocks * s.f_frsize
    return (s.f_bavail * s.f_frsize, total) if 0 < total < UNKNOWN_SIZE else None


VIEWS = (("details", "list", "Részletes lista"), ("rows", "layout-list", "Lista bélyegképekkel"),
         ("grid", "layout-grid", "Nagy képek"))
SORTS = ((0, "Név"), (3, "Módosítva"), (1, "Méret"))


class FilePanel(QFrame):
    """Egy oldal: fejléc, útvonal, rendezés / nézet / keresés, és a fájllista."""
    dropped = pyqtSignal(list)            # ide húzott fájlok
    into_folder = pyqtSignal(list, str, bool)   # a panel saját elemei egy mappájára húzva (áthelyezés-e)
    activated = pyqtSignal(object)        # a panel lett az aktív (kattintás / fókusz)
    send = pyqtSignal(list)               # a kijelöltek másolása a másik oldalra
    phone_wanted = pyqtSignal(str)        # egy még nem csatolt telefont választottak (KDE Connect)
    drive_wanted = pyqtSignal(str)        # egy még nem csatolt külső meghajtót választottak (eszközfájl)
    server_wanted = pyqtSignal(str)       # egy nem csatlakoztatott szervert választottak (azonosító)
    changed = pyqtSignal()                # más mappa, más kijelölés vagy más tartalom
    view_chosen = pyqtSignal(str)
    checked = pyqtSignal(object, object)
    failed = pyqtSignal(str)
    space_ready = pyqtSignal(int, object)  # háttérszálból: (kérés sorszáma, disk_space eredménye)

    def __init__(self, title: str, send_label: str, parent=None, themed=None, icon="folder"):
        super().__init__(parent)
        self.server_of = lambda path: None
        self._pending = None
        self.checked.connect(self._checked)
        card_frame(self)
        self.themed = themed or Themed()
        self.root, self.root_name = "", ""   # ennél feljebb nem lehet lépni (a szerver gyökere)
        self.send_label, self.can_send = send_label, True
        self.mode = "rows"
        self.freed = None                    # a legutóbbi törléssel felszabadult bájtok (None: nem tudni)
        self.page = None                     # az egész oldal: a kérdések ennek a közepén nyílnak
        self.marking = False                 # szóközzel jelölget: a nyilak ilyenkor nem bontják a kijelölést
        lay = QVBoxLayout(self)
        lay.setContentsMargins(1, 8, 1, 1)
        lay.setSpacing(7)
        head = QHBoxLayout()
        head.setContentsMargins(11, 0, 11, 0)
        self.side_icon = self.themed.icon(QLabel(), icon, 19)
        head.addWidget(self.side_icon)
        self.title = QLabel(f"<b>{title}</b>")
        head.addWidget(self.title, 1)
        self.space = QLabel()
        self.space.setProperty("muted", True)
        self.space.hide()
        head.addWidget(self.space)
        self._space, self._space_no, self._space_place = None, 0, None
        self.space_ready.connect(self._space_arrived)
        self.places = QComboBox()
        self.places.setToolTip("Melyik meghajtó, mappa vagy szerver legyen ezen az oldalon")
        self.places.setMinimumWidth(90)
        self.places.setMaximumWidth(200)
        self.places.activated.connect(self._place_chosen)
        head.addWidget(self.places, 1)
        lay.addLayout(head)
        self._place_list = []

        def tb(icon, tip, fn, where):
            b = self.themed.icon(QToolButton(), icon, 17)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            where.addWidget(b)
            return b
        way = QHBoxLayout()
        way.setContentsMargins(11, 0, 11, 0)
        way.setSpacing(5)
        self.crumbs = Crumbs()
        self.crumbs.chosen.connect(self.go)
        self.crumbs.edit.connect(self.edit_path)
        way.addWidget(self.crumbs, 1)
        self.path = QLineEdit()
        self.path.returnPressed.connect(self._path_entered)
        self.path.setFixedHeight(28)
        self.path.hide()
        way.addWidget(self.path, 1)
        self.up_btn = tb("arrow-up", "Fel egy szintet", self.up, way)
        tb("refresh-cw", "Frissítés", self.refresh, way)
        lay.addLayout(way)

        bar = QHBoxLayout()
        bar.setContentsMargins(11, 0, 11, 0)
        bar.setSpacing(4)
        self.sort_btn = QToolButton()
        self.sort_btn.setObjectName("sortButton")
        self.themed.icon(self.sort_btn, "arrow-up-down", 16)
        self.sort_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.sort_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.sort_btn.setToolTip("Rendezés; ugyanazt még egyszer választva megfordul a sorrend")
        menu = QMenu(self.sort_btn)
        for col, name in SORTS:
            menu.addAction(name, lambda c=col: self.sort_by(c))
        self.sort_btn.setMenu(menu)
        bar.addWidget(self.sort_btn)
        tb("folder-plus", "Új mappa", self.new_folder, bar)
        bar.addSpacing(6)
        self.view_btns = {}
        for key, icon, tip in VIEWS:
            b = tb(icon, tip, lambda _=False, k=key: self.view_chosen.emit(k), bar)
            b.setCheckable(True)
            self.view_btns[key] = b
        bar.addSpacing(6)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Keresés itt…")
        self.search.setToolTip("Szűrés a mostani mappában, név szerint")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(50)
        self.search.setFixedHeight(28)
        self.search_act = QAction(self.search)
        self.search.addAction(self.search_act, QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self._filter)
        bar.addWidget(self.search, 1)
        self.tools = bar
        lay.addLayout(bar)

        self.model = HuFileModel(self)
        self.model.setReadOnly(True)
        self.model.setFilter(QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot)
        self.model.setNameFilterDisables(False)
        self.tree = DropTree()
        self.tree.setModel(self.model)
        self.tree.setSortingEnabled(True)
        self.tree.setRootIsDecorated(False)
        self.tree.setItemsExpandable(False)
        self.tree.setIndentation(0)
        self.tree.setMouseTracking(True)
        self.row_delegate, self.plain_delegate = RowDelegate(self.tree), self.tree.itemDelegate()
        self.grid = DropGrid()
        self.grid.setModel(self.model)
        self.grid.setSelectionModel(self.tree.selectionModel())     # a két nézet kijelölése közös
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setMovement(QListView.Movement.Static)
        self.grid.setItemDelegate(IconNameDelegate(self.grid))
        self.grid.setUniformItemSizes(True)
        self.grid.setIconSize(QSize(104, 84))
        self.grid.setGridSize(QSize(124, 150))
        self.folder_drops = []
        for v in (self.tree, self.grid):
            v.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
            v.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            v.customContextMenuRequested.connect(self._menu)
            v.doubleClicked.connect(self._activated)
            v.installEventFilter(self)
            v.viewport().installEventFilter(self)
            v.dropped.connect(self.dropped)
            v.setFrameShape(QFrame.Shape.NoFrame)
            v.setMinimumWidth(80)
            self.folder_drops.append(FolderDrop(v, self.model, lambda *args: self.into_folder.emit(*args)))
        hdr = self.tree.header()
        hdr.setStretchLastSection(False)
        hdr.setMinimumSectionSize(40)
        hdr.setSectionResizeMode(0, hdr.ResizeMode.Stretch)
        hdr.resizeSection(1, 80)
        self.tree.hideColumn(2)
        hdr.resizeSection(3, 135)
        hdr.sortIndicatorChanged.connect(lambda *_: self._sync_sort())
        self.tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.tree)
        self.stack.addWidget(self.grid)
        self.empty = QLabel()
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        self.empty.setMargin(20)
        self.empty.setProperty("muted", True)
        self.empty.setStyleSheet("color: palette(placeholder-text);")
        self.stack.addWidget(self.empty)
        self.content = QHBoxLayout()
        self.content.setSpacing(0)
        self.content.addWidget(self.stack, 1)
        lay.addLayout(self.content, 1)
        self.history = []
        self.future = []
        # a tartalom vagy a kijelölés sok apró jelzéssel változik: egyszerre elég egy összesítés
        self._notify = QTimer(self, singleShot=True, interval=60)
        self._notify.timeout.connect(self.changed)
        for sig in (self.tree.selectionModel().selectionChanged, self.model.directoryLoaded,
                    self.model.rowsInserted, self.model.rowsRemoved):
            sig.connect(lambda *_: self._notify.start())
        self.set_view(self.mode)
        self.refresh_look()
        self.show_message("")                          # amíg nincs kiválasztott mappa

    # --- nézet, rendezés, keresés
    def view(self):
        return self.grid if self.mode == "grid" else self.tree

    def set_view(self, mode: str):
        if mode not in self.view_btns:
            mode = "rows"
        showing = self.stack.currentWidget() is not self.empty
        self.mode = mode
        for key, b in self.view_btns.items():
            b.setChecked(key == mode)
        rows = mode == "rows"
        self.tree.setProperty("rows", rows)
        self.tree.setItemDelegate(self.row_delegate if rows else self.plain_delegate)
        self.tree.setAlternatingRowColors(not rows)
        self.tree.setUniformRowHeights(True)
        self.tree.setIconSize(QSize(20, 20))
        for col in (1, 3):
            self.tree.setColumnHidden(col, rows or (col == 3 and 80 < self.tree.width() < 350))
        self.tree.style().unpolish(self.tree)
        self.tree.style().polish(self.tree)
        self.tree.scheduleDelayedItemsLayout()
        if showing:
            self.stack.setCurrentWidget(self.view())

    def sort_by(self, col: int):
        hdr = self.tree.header()
        up = Qt.SortOrder.AscendingOrder
        if hdr.sortIndicatorSection() == col:
            order = Qt.SortOrder.DescendingOrder if hdr.sortIndicatorOrder() == up else up
        else:                                          # a dátumnál és a méretnél a legfrissebb / legnagyobb elöl
            order = up if col == 0 else Qt.SortOrder.DescendingOrder
        self.tree.sortByColumn(col, order)

    def _sync_sort(self):
        hdr = self.tree.header()
        self.sort_btn.setText(dict(SORTS).get(hdr.sortIndicatorSection(), "Rendezés"))

    def _filter(self, text):
        filter_names(self.model, (self.tree, self.grid), wildcard(text))
        self._notify.start()

    def refresh_look(self):
        self.themed.refresh()
        self.search_act.setIcon(lucide_icon("search", "#9DB3B6" if on_dark() else "#55707A"))
        self.crumbs.refresh_look()

    def update_space(self):
        """A meghajtó szabad és teljes mérete. Háttérszálon: egy alvó NAS ne akassza meg az oldalt."""
        self._space_no += 1
        place = self.places.currentData() if self.showing() else None
        if place != self._space_place:                 # másik meghajtó: a régi adat ne látszódjon
            self._space_place, self._space = place, None
            self.fit_space()
        if not self.showing():
            return

        def work(number=self._space_no, path=self.current()):
            result = disk_space(path)
            try:
                self.space_ready.emit(number, result)
            except RuntimeError:                       # közben bezárták
                pass
        threading.Thread(target=work, daemon=True).start()

    def _space_arrived(self, number, result):
        if number == self._space_no:
            self._space = result
            self.fit_space()

    def fit_space(self):
        """A méret a név és a lenyíló közé kerül; ha szűk a hely, csak a szabad, végül csak a név súgójában."""
        if self._space is None:
            self.space.hide()
            self.title.setToolTip("")
            return
        free, total = (human_size(n) for n in self._space)
        tip = f"Szabad: {free}\nTeljes: {total}"
        self.title.setToolTip(tip)
        self.space.setToolTip(tip)
        room = self.width() - self.title.sizeHint().width() - 19 - 22 - 24 - 110      # ikon, szélek, közök, lenyíló
        fm = self.space.fontMetrics()
        text = next((t for t in (f"{free} szabad / {total}", f"{free} szabad")
                     if fm.horizontalAdvance(t) + 4 <= room), "")
        self.space.setText(text)
        self.space.setVisible(bool(text))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.fit_space()

    # --- kijelölés szóközzel
    def _mark_key(self, view, e) -> bool:
        """Szóköz: a mostani elem ki- vagy visszajelölése, és tovább a következőre (mint a Total Commanderben)."""
        mods = e.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if mods != Qt.KeyboardModifier.NoModifier or not self.showing():
            return False
        key = e.key()
        if key == Qt.Key.Key_Space:
            self._toggle_mark(view)
            return True
        if not self.marking:
            return False
        if key == Qt.Key.Key_Escape:
            self.marking = False
            self.tree.selectionModel().clearSelection()
            return True
        if key in MOVE_KEYS or (view is self.grid and key in (Qt.Key.Key_Left, Qt.Key.Key_Right)):
            # Ctrl-lal a Qt csak a kurzort viszi arrébb, a kijelöltek megmaradnak
            QApplication.sendEvent(view, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.ControlModifier))
            return True
        return False

    def _toggle_mark(self, view):
        sm, root = self.tree.selectionModel(), self.tree.rootIndex()
        cur = sm.currentIndex().siblingAtColumn(0)
        if not cur.isValid() or cur.parent() != root:
            cur = self.model.index(0, 0, root)
            if not cur.isValid():
                return
        flag = QItemSelectionModel.SelectionFlag
        # a nyíllal elért elem már ki van jelölve: az első szóköz ezt megtartja, nem veszi le
        keep = not self.marking and self.selected() == [self.model.filePath(cur)]
        sm.select(cur, (flag.Deselect if sm.isSelected(cur) and not keep else flag.Select) | flag.Rows)
        self.marking = True
        below = cur.siblingAtRow(cur.row() + 1)
        target = below if below.isValid() else cur
        sm.setCurrentIndex(target, flag.NoUpdate)
        view.scrollTo(target)

    def edit_path(self):
        """Az útvonal kézi beírása (Enter: odalép, Esc vagy máshova kattintás: mégsem)."""
        if not self.showing():
            return
        self.path.setText(self.current())
        self.crumbs.hide()
        self.path.show()
        self.path.setFocus()
        self.path.selectAll()
        self.path.installEventFilter(self)

    def _end_edit(self):
        self.path.hide()
        self.crumbs.show()

    def _path_entered(self):
        target = os.path.expanduser(self.path.text().strip())
        self._end_edit()
        self.go(target)

    def eventFilter(self, obj, e):
        if obj is self.path:
            if e.type() == QEvent.Type.FocusOut or (e.type() == QEvent.Type.KeyPress
                                                    and e.key() == Qt.Key.Key_Escape):
                self._end_edit()
                return e.type() == QEvent.Type.KeyPress
            return False
        if obj is self.tree and e.type() == QEvent.Type.Resize and self.mode == "details":
            self.tree.setColumnHidden(3, e.size().width() < 350)      # keskeny panelben a név a fontosabb
        if e.type() == QEvent.Type.KeyPress and obj in (self.tree, self.grid) and self._mark_key(obj, e):
            return True
        if e.type() == QEvent.Type.MouseButtonPress and not e.modifiers():
            self.marking = False
        if e.type() in (QEvent.Type.FocusIn, QEvent.Type.MouseButtonPress):
            self.activated.emit(self)
        return False

    def set_active(self, on: bool):
        self.setProperty("activePanel", on)
        self.style().unpolish(self)
        self.style().polish(self)
        self.title.setStyleSheet(f"color: {'#4FE0DB' if on_dark() else '#0B7A79'};" if on else "")

    # --- helyek: saját mappa, meghajtók, csatlakoztatott szerverek
    def set_places(self, places: list):
        """[(név, útvonal, gyökér)] – a gyökérnél feljebb nem lehet lépni ("" = bárhová)."""
        self._place_list = list(places)
        self.places.blockSignals(True)
        self.places.clear()
        for name, path, _root in self._place_list:
            self.places.addItem(name, path)
        self.places.blockSignals(False)
        self._sync_place()
        self._sync_crumbs()

    def _sync_place(self):
        """A lenyíló a mostani mappát tartalmazó (leghosszabb útvonalú) helyet mutassa."""
        cur = self.current()
        best, bi = -1, -1
        for i, (_n, path, _r) in enumerate(self._place_list):
            p = os.path.normpath(path)
            if cur and (cur == p or cur.startswith(p.rstrip("/") + os.sep)) and len(p) > best:
                best, bi = len(p), i
        self.places.blockSignals(True)
        self.places.setCurrentIndex(bi)
        self.places.blockSignals(False)

    def open_place(self, path: str, root: str = ""):
        return self.go(path, root=root)

    def _place_chosen(self, i):
        if 0 <= i < len(self._place_list):
            _n, path, root = self._place_list[i]
            if path.startswith(PHONE_MARK):             # a telefont előbb csatolni kell
                self._sync_place()
                self.phone_wanted.emit(path[len(PHONE_MARK):])
                return
            if path.startswith(USB_MARK):               # a meghajtót is
                self._sync_place()
                self.drive_wanted.emit(path[len(USB_MARK):])
                return
            if path.startswith(SERVER_MARK):            # a szerverhez is előbb csatlakozni kell
                self._sync_place()
                self.server_wanted.emit(path[len(SERVER_MARK):])
                return
            self.open_place(path, root)

    # --- navigáció
    def current(self) -> str:
        return self.model.rootPath()

    def set_root(self, root: str):
        self.root = os.path.normpath(root) if root else ""

    def showing(self) -> bool:
        """Látszik-e egy mappa (nem üzenet)."""
        return self.stack.currentWidget() is not self.empty and bool(self.current())

    def show_message(self, text: str):
        self._pending = None
        self.empty.setText(text)
        self.stack.setCurrentWidget(self.empty)
        self.path.setEnabled(False)
        self.crumbs.set_nodes([])
        self.update_space()
        self._notify.start()

    def _check(self, path, action, callback, browse=True):
        if self._pending and self._pending[2:] == (path, action):
            return
        token = object()
        self._pending = (token, callback, path, action)

        def work():
            result = probe(path, action, browse)
            try:
                self.checked.emit(token, result)
            except RuntimeError:
                pass  # a panelt közben bezárták

        threading.Thread(target=work, daemon=True).start()

    def _checked(self, token, result):
        if self._pending and self._pending[0] is token:
            _, callback, path, _ = self._pending
            self._pending = None
            if result is None:
                self.failed.emit(path)
            else:
                callback(result)

    def verify_current(self):
        if not self.showing() or self._pending:
            return
        path = self.current()
        if self.server_of(path):
            self._check(path, "oldal frissítése", lambda ok: None if ok else self.failed.emit(path), False)
        elif not os.path.isdir(path):
            self.open_place(os.path.expanduser("~"))

    def go(self, path: str, remember: bool = True, root=None, activate=False, refresh=False):
        root = self.root if root is None else os.path.normpath(root) if root else ""
        path = os.path.normpath(path or "")
        if root and not (path == root or path.startswith(root + os.sep)):
            path = root
        if self._pending and self._pending[2:] == (path, "megnyitás"):
            return True
        self._pending = None

        def finish(directory):
            if not directory:
                if activate:
                    open_file(path)
                else:
                    self.failed.emit(path)
                return False
            previous_root = self.root
            self.set_root(root)
            if refresh:
                self.model.setRootPath("")
            self._enter(path, remember, refresh, previous_root)
            if self.server_of(path):
                self.changed.emit()
            return True

        if self.server_of(path):
            self._check(path, "mappafrissítés" if refresh else "megnyitás", finish)
            return True
        return finish(os.path.isdir(path))

    def _enter(self, path, remember, refresh, previous_root):
        prev = self.current() if self.showing() else ""
        if remember and prev and path != prev:
            self.history.append((prev, previous_root))
            self.future.clear()
        if not refresh and path != prev:                               # a keresés csak a mostani mappára szólt
            self.search.clear()
            self.tree.selectionModel().clear()
            if getattr(self.model, "thumbs", None) is not None:
                self.model.thumbs.clear_pending()
        self.marking = False
        self.stack.setCurrentWidget(self.view())
        self.path.setEnabled(True)
        idx = self.model.setRootPath(path)
        self.tree.setRootIndex(idx)
        self.grid.setRootIndex(idx)
        self.path.setText(path)
        self._sync_crumbs()
        self._notify.start()
        self.up_btn.setEnabled(path != (self.root or "/"))
        self._sync_place()
        self.update_space()
        return True

    def _sync_crumbs(self):
        if self.showing():
            name = next((n for n, _p, r in self._place_list if r and os.path.normpath(r) == self.root), "")
            self.crumbs.set_nodes(crumb_nodes(self.current(), self.root, place_text(name)))

    def back(self):
        if not self.history:
            return False
        if self.showing():
            self.future.append((self.current(), self.root))
        path, root = self.history.pop()
        return self.go(path, remember=False, root=root)

    def forward(self):
        if not self.future:
            return False
        if self.showing():
            self.history.append((self.current(), self.root))
        path, root = self.future.pop()
        return self.go(path, remember=False, root=root)

    def up(self):
        cur = self.current()
        if cur and cur != (self.root or "/"):
            self.go(os.path.dirname(cur))

    def mouse_back(self) -> bool:
        """Az egér vissza gombja: egy mappával feljebb, legfeljebb a hely gyökeréig. Az előre gomb visszavisz."""
        cur = self.current() if self.showing() else ""
        if not cur or cur == (self.root or "/"):
            return False
        future = self.future + [(cur, self.root)]
        self.go(os.path.dirname(cur), remember=False)
        self.future = future
        self._notify.start()
        return True

    def refresh(self):
        cur = self.current()
        if cur and self.showing():
            if not self._pending or self._pending[3] == "oldal frissítése":
                self.go(cur, refresh=True)

    def _activated(self, idx):
        p = self.model.filePath(idx)
        self.go(p, activate=True)

    def selected(self) -> list:
        if not self.showing():
            return []
        # a nagy képek nézetében csak az első oszlop jelölődik ki, a listákban az egész sor
        return [self.model.filePath(i) for i in self.tree.selectionModel().selectedIndexes() if i.column() == 0]

    # --- műveletek
    def new_folder(self):
        """Új mappa; visszaadja az útját (vagy None-t)."""
        cur = self.current()
        if not cur or not self.showing():
            return None
        name, ok = ask_name(self.window(), "Új mappa", "A mappa neve:", "Új mappa", center=self.page or self)
        name = name.strip().replace("/", "-") if ok else ""
        if not name:
            return None
        target = unique_path(cur, name)
        try:
            os.mkdir(target)
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"Nem sikerült létrehozni: {e}")
            return None
        return target

    def rename(self, path):
        old = os.path.basename(path)
        name, ok = ask_name(self.window(), "Átnevezés", "Az új név:", old, stem_only=os.path.isfile(path),
                            center=self.page or self)
        name = name.strip().replace("/", "-") if ok else ""
        if not name or name == old:
            return
        target = os.path.join(os.path.dirname(path), name)
        if os.path.exists(target):
            QMessageBox.information(self, APP_NAME, "Már van ilyen nevű elem.")
            return
        try:
            os.rename(path, target)
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"Nem sikerült átnevezni: {e}")

    def delete(self, paths):
        names = "\n".join("• " + os.path.basename(p) for p in paths[:10])
        more = f"\n… és még {len(paths) - 10}" if len(paths) > 10 else ""
        if not confirm(self.window(), f"Véglegesen törlöd?\n{names}{more}\n\nEz nem vonható vissza.",
                       center=self.page or self):
            return
        bad = 0
        ctrl = getattr(self.page, "ctrl", None)
        glass = list_break(ctrl, self.view(), paths)      # a törlés előtt, amíg a sorok a helyükön vannak
        for p in paths:
            try:
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p)
                else:
                    os.remove(p)
            except OSError:
                bad += 1
        self.freed = glass.freed()
        glass.play(hasattr(ctrl, "opt") and ctrl.opt("glass_break_sound", True))
        self.update_space()
        if bad:
            QMessageBox.warning(self, APP_NAME, f"{bad} elemet nem sikerült törölni.")

    def _menu(self, pos):
        view = self.view()
        idx = view.indexAt(pos)
        if idx.isValid() and not view.selectionModel().isSelected(idx):
            view.setCurrentIndex(idx)
        sel = self.selected() if idx.isValid() else []
        m = QMenu(self)
        if sel:
            if self.can_send:
                m.addAction(lucide_icon("arrow-right" if "→" in self.send_label else "arrow-left",
                                        "#CFE0E1" if on_dark() else "#3B4350"),
                            self.send_label, lambda: self.send.emit(sel))
                m.addSeparator()
            if len(sel) == 1:
                m.addAction("Megnyitás", lambda: self._activated(self.model.index(sel[0])))
                m.addAction("Átnevezés…\tF2", lambda: self.rename(sel[0]))
            elif self.page is not None:
                m.addAction("Tömeges átnevezés…\tF2", self.page.bulk_rename)
            m.addAction("Törlés…", lambda: self.delete(sel))
            m.addSeparator()
        m.addAction("Új mappa…", self.new_folder)
        m.addAction("Frissítés", self.refresh)
        m.exec(view.viewport().mapToGlobal(pos))


# ---------------------------------------------------------------- szerver megadása
class ServerDialog(QDialog):
    def __init__(self, parent=None, server: dict = None):
        super().__init__(parent)
        self.setWindowTitle("FTP / SFTP szerver" if server is None else f"{server['name']} – beállítások")
        s = server or {}
        form = QFormLayout(self)
        info = QLabel("A legtöbb NAS (Synology, QNAP, WD, TrueNAS) <b>SFTP</b>-t is tud: ez titkosított, "
                      "ezt ajánlom. A <b>router USB-s meghajtójához</b> válaszd az <b>SMB</b>-t (vagy az FTP-t, "
                      "ha azt kapcsoltad be a routeren), és nyomd meg a „Router” gombot.")
        info.setWordWrap(True)
        form.addRow(info)
        self.name = QLineEdit(s.get("name", ""))
        self.name.setPlaceholderText("pl. NAS (üresen: a cím)")
        self.proto = QComboBox()
        for key, label in FTP_PROTOCOLS:
            self.proto.addItem(label, key)
        self.proto.setCurrentIndex(max(0, self.proto.findData(s.get("proto", "sftp"))))
        self.host = QLineEdit(s.get("host", ""))
        self.host.setPlaceholderText("pl. 192.168.1.10 vagy nas.local")
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(int(s.get("port") or FTP_PORTS[self.proto.currentData()]))
        self.user = QLineEdit(s.get("user", ""))
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw.setPlaceholderText("(változatlan)" if s.get("secret") else "")
        self.remember = QCheckBox("Jelszó megjegyzése ezen a gépen")
        self.remember.setChecked(bool(s.get("secret")) or server is None)
        self.path = QLineEdit(s.get("path", "/") if s.get("path", "/") != "/" else "")
        self.path.setPlaceholderText("/ (a szerver gyökere; SMB-nél a megosztások listája), vagy pl. /volume1/video")
        self.insecure = QCheckBox("Önaláírt tanúsítvány elfogadása (sok NAS ilyet használ)")
        self.insecure.setChecked(bool(s.get("insecure")))
        form.addRow("Név:", self.name)
        form.addRow("Protokoll:", self.proto)
        hrow = QHBoxLayout()
        hrow.addWidget(self.host, 1)
        rb = QPushButton("Router")
        rb.setToolTip("A router címe (pl. a routerbe dugott USB-s meghajtóhoz)")
        rb.clicked.connect(self._fill_router)
        hrow.addWidget(rb)
        self.search_btn = QPushButton("Keresés…")
        self.search_btn.setToolTip("A helyi hálózaton meghirdetett SMB, FTP és SFTP szolgáltatások")
        self.search_btn.clicked.connect(self._discover)
        hrow.addWidget(self.search_btn)
        form.addRow("Cím:", hrow)
        form.addRow("Port:", self.port)
        form.addRow("Felhasználó:", self.user)
        form.addRow("Jelszó:", self.pw)
        form.addRow("", self.remember)
        form.addRow("Kezdő mappa:", self.path)
        form.addRow("", self.insecure)
        self.err = QLabel()
        self.err.setStyleSheet("color: #dc2626;")
        self.err.setWordWrap(True)
        self.err.hide()
        form.addRow(self.err)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        form.addRow(bb)
        self._last_proto = self.proto.currentData()
        self.proto.currentIndexChanged.connect(self._proto_changed)
        self._proto_changed()
        self.server = s
        self.result_server, self.password = None, ""
        self.resize(520, self.sizeHint().height())

    def _discover(self):
        self.search_btn.setEnabled(False)
        self.search_btn.setText("Keresés…")
        job = _MountJob(self)
        found = []

        def search():
            found.extend(discover())
            return ""

        def ready(error):
            job.deleteLater()
            self.search_btn.setEnabled(True)
            if not self.isVisible():
                return
            if error or not found:
                QMessageBox.information(self, "Helyi tárhelyek", error or
                                        "Nincs meghirdetett megosztás. Próbáld a Router gombot vagy add meg a címet.")
                return
            labels = [f"{proto.upper()} · {host} · {port}" for host, proto, port in found]
            choice, ok = QInputDialog.getItem(self, "Helyi tárhelyek", "Szolgáltatás", labels, 0, False)
            if ok:
                host, proto, port = found[labels.index(choice)]
                self.host.setText(host)
                self.proto.setCurrentIndex(self.proto.findData(proto))
                self.port.setValue(port)
                self.pw.clear()

        job.done.connect(ready)
        job.start(search)

    def _fill_router(self):
        from .router import default_gateway
        gw = default_gateway()
        if not gw:
            self.err.setText("Nem találom a routert (nincs hálózat?). Írd be a címét, pl. 192.168.1.1")
            self.err.show()
            return
        self.host.setText(gw)
        if not self.name.text().strip():
            self.name.setText("Router USB")
        if self.proto.currentData() == "sftp":                 # a routerek nem SFTP-t adnak
            self.proto.setCurrentIndex(self.proto.findData("smb"))

    def _proto_changed(self):
        p = self.proto.currentData()
        if self.port.value() == FTP_PORTS.get(self._last_proto):        # alapport: kövesse
            self.port.setValue(FTP_PORTS[p])
        self._last_proto = p
        self.insecure.setVisible(p == "ftps")

    def _ok(self):
        host = self.host.text().strip()
        if host.startswith(("ftp://", "sftp://", "ftps://")):
            host = host.split("://", 1)[1]
        host = host.strip("/")
        d = dict(self.server, name=self.name.text().strip() or host, proto=self.proto.currentData(),
                 host=host, port=self.port.value(), user=self.user.text().strip(),
                 path=self.path.text().strip() or "/", insecure=self.insecure.isChecked())
        c = clean_server(d)
        if c is None:
            self.err.setText("Add meg a szerver címét (pl. 192.168.1.10).")
            self.err.show()
            return
        from .ftp import wallet_id
        if not self.remember.isChecked() or wallet_id(c) != wallet_id(self.server):
            c["secret"] = ""
        self.result_server, self.password = c, self.pw.text()
        self.accept()


# ---------------------------------------------------------------- a háttérben futó csatolás
class _MountJob(QObject):
    done = pyqtSignal(str)

    def start(self, fn):
        def work():
            try:
                err = fn()
            except Exception as e:                         # noqa: BLE001
                err = str(e)
            try:
                self.done.emit(err)
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True).start()


class _PhotoScan(QObject):
    """A telefon képeinek összeszámolása és összevetése a már mentettekkel, háttérszálon."""
    done = pyqtSignal(object, str)         # (jobs, bájt, megvan) vagy None; hiba

    def start(self, roots, dest, stop):
        def work():
            try:
                result, err = plan_backup(scan_photos(roots, stop.is_set), dest), ""
            except OSError as e:
                result, err = None, str(e)
            try:
                self.done.emit(result, err)
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True).start()


# ---------------------------------------------------------------- az oldal
class FtpPage(QWidget):
    changed = pyqtSignal()                 # kapcsolódás / bontás: a bal sáv meghajtói frissüljenek

    def __init__(self, ctrl, parent=None, servers_file: str = None, mount_root: str = None):
        super().__init__(parent)
        self.ctrl = ctrl
        self.settings = QSettings(APP_ID, APP_ID)
        self.servers_file, self.mount_root = servers_file, mount_root
        self.servers = load_servers(servers_file)
        self.busy = False
        self.phones = []                   # az elérhető telefonok: [(azonosító, név)]
        self._goal = (None, None)          # a futó kapcsolódás: (melyik panelen nyíljon, mi jöjjön utána)
        self._mounting = {}                # innen csatolt külső meghajtók: {eszközfájl: melyik panelen nyíljon}
        self.dual = True
        self.themed = Themed()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSizeConstraint(QVBoxLayout.SizeConstraint.SetNoConstraint)     # lásd: minimumSizeHint
        self.body = QWidget()
        self.body.setObjectName("ftpBody")
        self.body.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        outer.addWidget(self.body)
        lay = QVBoxLayout(self.body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self._build_head(lay)
        self._build_tools(lay)
        self._auto = set()
        self._lost = set()
        self._checking = False
        self._health = QTimer(self)
        self._health.timeout.connect(self._check_nas)
        self._health.start(15000)
        row = QHBoxLayout()
        row.setContentsMargins(14, 3, 14, 3)
        self.nas_label = QLabel("Nincs kapcsolat")
        self.nas_label.setTextFormat(Qt.TextFormat.PlainText)
        self.nas_label.setWordWrap(True)
        row.addWidget(self.nas_label, 1)
        self.auto_btn = QCheckBox("Automatikus újracsatlakozás")
        self.auto_btn.setToolTip("A kiválasztott kapcsolat helyreállítása ezen az oldalon, a munkamenet végéig. Kézi bontás kikapcsolja.")
        self.auto_btn.clicked.connect(self._toggle_auto)
        row.addWidget(self.auto_btn)
        resume = QPushButton("Folytatható másolás…")
        resume.setToolTip("Egy fájl másolása vagy folytatása a másik panelre, ellenőrzött részfájllal.")
        resume.clicked.connect(self._resume_copy)
        row.addWidget(resume)
        lay.addLayout(row)
        middle = QHBoxLayout()
        middle.setSpacing(0)
        self.quick = QuickAccess(self.themed)
        self.quick.chosen.connect(self.open_quick)
        middle.addWidget(self.quick)
        main = QVBoxLayout()
        main.setContentsMargins(12, 12, 12, 10)
        main.setSpacing(9)
        self._build_panels(main)
        self._build_transfer(main)
        middle.addLayout(main, 1)
        lay.addLayout(middle, 1)
        self._build_foot(lay)

        self.ops = FileOps(self)
        self.ops.sig_progress.connect(self._progress)
        self.ops.sig_percent.connect(self._percent)
        self.ops.sig_done.connect(self._done)
        self._can_cancel = False
        self.ops.sig_cancellable.connect(self._set_cancellable)
        self.ops.sig_stats.connect(self._transfer_stats)
        # ugyanaz a kis ablak, mint a fájlkezelőben; visszahozni a lenti sáv Részletek gombja is tudja
        self.transfer_panel = TransferPanel(self, may_show=lambda: not getattr(ctrl, "locked", False),
                                            use_strip=False)
        self.transfer_panel.bind(self.ops)
        self.detail_btn.clicked.connect(self.transfer_panel.to_front)
        self.ops.sig_queue.connect(self._queue_changed)
        if hasattr(ctrl, "notify"):
            self.transfer_panel.finished_hidden.connect(lambda text: ctrl.notify("FTP / NAS", text))
        self.transfer_panel.open_dest.connect(self._open_dest)
        self._transfer_watch = None
        self._goes_up = False              # a futó másolás egy csatolt szerverre megy-e, amelyiknek követhető a feltöltése
        self.ops.sig_launch.connect(self._launched)
        self.uploads = Feltoltesek(self, servers_file, mount_root)       # ami a másolás után még a szerver felé úton van
        self.uploads.changed.connect(self._show_uploads)
        self.uploads.warning.connect(self._upload_warning)
        self.uploads.finished.connect(self._uploaded)
        self._scan_stop = threading.Event()
        self.stop_btn.clicked.connect(self._stop)
        for side in (self.local, self.remote):
            side.into_folder.connect(
                lambda paths, dest, move: transfer(self.ops, self.window(), paths, dest, move))

        self._sand_panes = [SandPane(self.local), SandPane(self.remote)]
        self.dust = Porhid(self)           # másoláskor, áthelyezéskor ugyanaz a homok, mint a fájlkezelőben

        self.local.go(os.path.expanduser("~"))
        self.apply_style()
        self._fill_combo()
        self.set_dual(self.settings.value("ftp/dual", True, type=bool), save=False)

    # --- felépítés
    def _build_head(self, lay):
        head = QFrame()
        head.setObjectName("ftpHead")
        row = QHBoxLayout(head)
        row.setContentsMargins(18, 11, 18, 11)
        row.setSpacing(13)
        row.addWidget(self.themed.icon(QLabel(), "server", 32))
        text = QVBoxLayout()
        text.setSpacing(0)
        text.addWidget(QLabel("<span style='font-size:15pt; font-weight:700'>FTP / NAS</span>"))
        sub = QLabel("Otthoni hálózati fájlkezelő és biztonsági mentés")
        sub.setProperty("muted", True)
        text.addWidget(sub)
        row.addLayout(text, 1)
        self.quick_wanted = self.settings.value("ftp/quick", True, type=bool)
        self.quick_btn = self.themed.icon(QPushButton(" Gyors elérés"), "layout-list", 16)
        self.quick_btn.setCheckable(True)
        self.quick_btn.clicked.connect(lambda on: self.set_quick(on))
        row.addWidget(self.quick_btn)
        lay.addWidget(head)

    def _build_tools(self, lay):
        tools = QFrame()
        tools.setObjectName("ftpTools")
        top = QHBoxLayout(tools)
        top.setContentsMargins(16, 10, 16, 10)
        top.setSpacing(8)
        self.server_label = QLabel("Szerver:")
        top.addWidget(self.server_label)
        self.combo = QComboBox()
        self.combo.setMinimumWidth(110)
        self.combo.setMaximumWidth(270)
        self.combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.combo.currentIndexChanged.connect(self._server_changed)
        top.addWidget(self.combo, 1)

        def button(text, fn, icon="", white=False):
            b = QPushButton(text)
            if icon:
                self.themed.icon(b, icon, 16, white)
            b.clicked.connect(fn)
            top.addWidget(b)
            return b
        self.connect_btn = button("Csatlakozás", self.connect_server)
        self.connect_btn.setProperty("primary", True)
        self.disconnect_btn = button("Bontás", self.disconnect_server)
        self.beside_btn = button(" Egymás mellett", self.show_beside, "columns-2")
        self.beside_btn.setToolTip("Két szerver egyszerre: az egyik a bal, a másik a jobb oldalon (pl. NAS és router).\n"
                                   "Amelyikkel nincs kapcsolat, ahhoz csatlakozik.")
        top.addWidget(line(vertical=True))
        self.new_btn = button("Új szerver…", self.add_server, "plus")
        self.edit_btn = button("Szerkesztés…", self.edit_server)
        self.del_btn = button("Törlés", self.remove_server)
        self.del_btn.setToolTip("A szerver törlése a listából (a rajta lévő fájlokhoz nem nyúl)")
        top.addStretch(0)
        self.one_btn = button("Egyszerű nézet", lambda: self.set_dual(False))
        self.two_btn = button("Kétpaneles nézet", lambda: self.set_dual(True))
        for b in (self.one_btn, self.two_btn):
            b.setProperty("segment", True)
            b.setCheckable(True)
        self.photo_btn = button("Telefonos fotók mentése", self.backup_photos, "smartphone", True)
        self.photo_btn.setProperty("primary", True)
        self.photo_btn.setToolTip("A KDE Connecttel párosított telefon új képeinek és videóinak mentése a NAS-ra.\n"
                                  "Csak másol: a telefonról semmit nem töröl, a már mentetteket kihagyja.")
        lay.addWidget(tools)

    def _build_panels(self, lay):
        split = QSplitter(Qt.Orientation.Horizontal)
        self.local = FilePanel("Bal oldal", "Másolás a jobb oldalra →", themed=self.themed, icon="laptop")
        self.middle = mid = QWidget()
        mid.setObjectName("clear")
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(9, 0, 9, 0)
        ml.setSpacing(10)
        ml.addStretch(1)
        self.up_btn = self.themed.icon(QPushButton("Másolás"), "arrow-right", 16, True)
        self.up_btn.setToolTip("A bal oldalon kijelöltek másolása a jobb oldalra (pl. feltöltés a szerverre)")
        self.up_btn.clicked.connect(lambda: self.upload(self.local.selected()))
        self.down_btn = self.themed.icon(QPushButton("Másolás"), "arrow-left", 16, True)
        self.down_btn.setToolTip("A jobb oldalon kijelöltek másolása a bal oldalra (pl. letöltés a gépre)")
        self.down_btn.clicked.connect(lambda: self.download(self.remote.selected()))
        for b in (self.up_btn, self.down_btn):
            b.setProperty("primary", True)
            ml.addWidget(b)
        ml.addStretch(1)
        self.remote = FilePanel("Jobb oldal", "← Másolás a bal oldalra", themed=self.themed, icon="server")
        for panel in (self.local, self.remote):
            panel.server_of = self._server_of
            panel.failed.connect(lambda path: self.status.setText(f"Ez a mappa nem érhető el: {path}"))
        for w in (self.local, mid, self.remote):
            split.addWidget(w)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        split.setStretchFactor(2, 1)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(1)
        self.split = split
        lay.addWidget(split, 1)

        self.preview = Preview(self.themed)
        self.remote.content.addWidget(self.preview)
        self.preview.closed.connect(lambda: self.set_preview(False))
        self.preview.open_wanted.connect(open_file)
        self.preview.share_wanted.connect(self.share)
        self.preview.delete_wanted.connect(lambda path: self._delete(self.active, [path]))
        self.preview_wanted = self.settings.value("ftp/preview", True, type=bool)
        self.preview_btn = self.themed.icon(QToolButton(), "eye", 17)
        self.preview_btn.setCheckable(True)
        self.preview_btn.setToolTip("Gyors előnézet")
        self.preview_btn.clicked.connect(lambda on: self.set_preview(on))
        self.remote.tools.addWidget(self.preview_btn)

        self.active = self.local
        thumbs = self.ctrl.opt("files_thumbs", True) if hasattr(self.ctrl, "opt") else True
        for key, panel in (("left", self.local), ("right", self.remote)):
            panel.page = self
            if thumbs:
                loader = PhotoLoader(workers=2, limit=1500, parent=panel, kept_bytes=32 * 1024 * 1024)
                loader.views = [panel.tree, panel.grid]
                panel.model.set_thumbs(loader)
            panel.set_view(str(self.settings.value(f"ftp/view_{key}", "rows") or "rows"))
            panel.view_chosen.connect(lambda mode, p=panel, k=key: self._set_view(p, k, mode))
            panel.phone_wanted.connect(lambda did, p=panel: self.mount_phone(p, did))
            panel.drive_wanted.connect(lambda dev, p=panel: self.mount_drive(p, dev))
            panel.server_wanted.connect(lambda sid, p=panel: self.open_server(self._server_by_id(sid), p))
            panel.activated.connect(self.set_active)
            panel.changed.connect(lambda p=panel: self._panel_changed(p))
            for view in (panel.tree, panel.grid):      # Tab: a másik panelre (mint a Total Commanderben)
                view.installEventFilter(self)
        self.local.send.connect(self.upload)
        self.remote.send.connect(self.download)
        self.remote.dropped.connect(self.upload)
        self.local.dropped.connect(self.download)

    def _build_transfer(self, lay):
        """Állapot, folyamatjelző és a kinyitható napló (mint a FileZilla átviteli sora)."""
        card = QFrame()
        card.setObjectName("card")
        box = QVBoxLayout(card)
        box.setContentsMargins(12, 7, 10, 8)
        box.setSpacing(5)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.themed.icon(QLabel(), "refresh-cw", 16))
        self.status = QLabel(IDLE_TEXT)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(self.status, 1)
        self.detail_btn = QPushButton("Részletek")
        self.detail_btn.setToolTip("A másolás ablaka: sebesség, szünet, sorban állók")
        self.detail_btn.hide()
        self.stop_btn = QPushButton("Megszakítás")
        self.stop_btn.hide()
        self.log_btn = QPushButton("Napló")
        self.log_btn.setCheckable(True)
        self.log_btn.setProperty("segment", True)
        self.log_btn.setToolTip("A másolások, áthelyezések, törlések és kapcsolatok naplója")
        for b in (self.detail_btn, self.stop_btn, self.log_btn):
            row.addWidget(b)
        box.addLayout(row)
        from .atviteli_uveg import TransferBar
        self.bar = TransferBar(self.ctrl)
        self.bar.setFixedHeight(14)
        self.bar.setTextVisible(False)
        self.bar.hide()
        box.addWidget(self.bar)
        self.log = QListWidget()
        self.log.setFixedHeight(110)
        self.log.hide()
        self.log_btn.toggled.connect(self.log.setVisible)
        box.addWidget(self.log)
        lay.addWidget(card)

    def _build_foot(self, lay):
        """Kijelölés és összesítés, mellette a Total Commander-szerű gyorsgombok (F2–F10); ezek az aktív
        panelre vonatkoznak, a cél a másik panel."""
        foot = QFrame()
        foot.setObjectName("ftpFoot")
        self.foot = QBoxLayout(QBoxLayout.Direction.LeftToRight, foot)
        self.foot.setContentsMargins(16, 8, 16, 8)
        self.foot.setSpacing(8)
        self.totals = QLabel()
        self.totals.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.foot.addWidget(self.totals, 1)
        self.key_grid = QGridLayout()
        self.key_grid.setSpacing(6)
        self.key_columns = 0
        self.fkeys = {}
        for key, label, fn in (("F2", "Átnevezés", self.rename_selected), ("F3", "Nézet", self.view_file),
                               ("F4", "Szerkesztés", self.edit_file),
                               ("F5", "Másolás", lambda: self.transfer(False)),
                               ("F6", "Áthelyezés", lambda: self.transfer(True)),
                               ("F7", "Új mappa", self.make_dir), ("F8", "Törlés", self.delete_selected),
                               ("F9", "Terminál", self.open_terminal), ("F10", "Főoldal", self.go_home)):
            b = QPushButton(f"{key} {tr(label)}")
            b.setProperty("full", b.text())
            b.setToolTip(label)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)                  # a fókusz a panelen marad
            b.clicked.connect(fn)
            self.fkeys[key] = b
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)
        self.foot.addLayout(self.key_grid)
        sc = QShortcut(QKeySequence("Shift+F6"), self)  # tömeges átnevezés az aktív panelen
        sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        sc.activated.connect(self.bulk_rename)
        lay.addWidget(foot)

    # --- megjelenés
    def apply_style(self, *_):
        """Világos / sötét váltáskor és az üveg beállításainak változásakor (a főablak hívja)."""
        self.body.setStyleSheet(page_qss())
        self.themed.refresh()
        for panel in (self.local, self.remote):
            panel.refresh_look()
            panel.set_active(panel is self.active)
        self.preview.refresh_look(self.active.selected(), self.active.model)
        if self.isVisible():
            self._arrange()                            # más stílussal más széles lehet a gombok felirata

    def minimumSizeHint(self):
        """Keskeny ablakban az oldalsáv, az előnézet és a feliratok egy része elbújik, ezért kevés is elég."""
        size = super().minimumSizeHint()
        return QSize(min(size.width(), 620), min(size.height(), 420))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._arrange()

    def _arrange(self):
        w = self.width()
        quick = self.quick_wanted and w >= 1000
        self.quick.setVisible(quick)
        self.quick_btn.setChecked(quick)
        self.quick_btn.setEnabled(w >= 1000)
        self.quick_btn.setToolTip("A bal oldali gyors elérés megjelenítése vagy elrejtése" if w >= 1000 else
                                  "Ehhez szélesebb ablak kell")
        room = w - (204 if quick else 0)
        self.preview.setVisible(self.preview_wanted and room >= (960 if self.dual else 620))
        self.preview_btn.setChecked(not self.preview.isHidden())
        self.preview_btn.setEnabled(room >= (960 if self.dual else 620))
        self.server_label.setVisible(w >= 1120)
        self.photo_btn.setText(" Telefonos fotók mentése" if w >= 1270 else " Fotók mentése" if w >= 900 else "")
        self.one_btn.setText("Egyszerű nézet" if w >= 1180 else "1 panel")
        self.two_btn.setText("Kétpaneles nézet" if w >= 1180 else "2 panel")
        for b in (self.one_btn, self.two_btn):
            b.setToolTip("Egyszerű nézet: egy panel" if b is self.one_btn else "Kétpaneles nézet")
        self.new_btn.setText(" Új szerver…" if w >= 820 else "")
        self.beside_btn.setText(" Egymás mellett" if w >= 1400 else "")
        self.edit_btn.setVisible(w >= 760)
        self.del_btn.setVisible(w >= 760)
        for b in (self.up_btn, self.down_btn):
            b.setText(" Másolás" if w >= 900 else "")
        wide = self._even_keys(w - 40)
        self.foot.setDirection(QBoxLayout.Direction.LeftToRight if w >= max(1180, wide + 300)
                               else QBoxLayout.Direction.TopToBottom)
        if self.dual:                                  # az előnézet a jobb panel helyéből ne vegyen el túl sokat
            side = 224 if not self.preview.isHidden() else 0
            key = (w, side, quick)
            if getattr(self, "_split_for", None) != key:
                self._split_for = key
                free = max(200, self.split.width() - self.middle.sizeHint().width() - side)
                self.split.setSizes([free // 2, self.middle.sizeHint().width(), free // 2 + side])

    def _even_keys(self, available: int) -> int:
        """Az F2–F10 gombok a legszélesebb teljes felirathoz igazodnak, szükség esetén több sorban."""
        keys = list(self.fkeys.values())
        for button in keys:
            button.ensurePolished()
        width = max(button.sizeHint().width() for button in keys)
        for button in keys:
            button.setFixedWidth(width)
        gap = self.key_grid.horizontalSpacing()
        capacity = max(1, (available + gap) // (width + gap))
        rows = (len(keys) + capacity - 1) // capacity
        columns = (len(keys) + rows - 1) // rows
        if columns != self.key_columns:
            for index, button in enumerate(keys):
                self.key_grid.removeWidget(button)
                self.key_grid.addWidget(button, *divmod(index, columns))
            self.key_columns = columns
        return len(keys) * (width + gap) - gap

    def set_dual(self, on: bool, save=True):
        """Kétpaneles vagy egyszerű (egy panel, másik oldal nélkül) nézet."""
        self.dual = bool(on)
        if save:
            self.settings.setValue("ftp/dual", self.dual)
        self.one_btn.setChecked(not self.dual)
        self.two_btn.setChecked(self.dual)
        self.local.setVisible(self.dual)
        self.middle.setVisible(self.dual)
        self.local.can_send = self.remote.can_send = self.dual
        for key in ("F5", "F6"):
            self.fkeys[key].setEnabled(self.dual)
            self.fkeys[key].setToolTip(self.fkeys[key].property("full") if self.dual else "Kétpaneles nézetben használható")
        self.set_active(self.active if self.dual else self.remote)
        self._split_for = None
        self._arrange()

    def set_quick(self, on: bool):
        """A bal oldali gyors elérés megjelenítése vagy elrejtése (megjegyzi)."""
        self.quick_wanted = bool(on)
        self.settings.setValue("ftp/quick", self.quick_wanted)
        self._arrange()

    def set_preview(self, on: bool):
        self.preview_wanted = bool(on)
        self.settings.setValue("ftp/preview", self.preview_wanted)
        self._arrange()

    def _set_view(self, panel, key, mode):
        panel.set_view(mode)
        self.settings.setValue(f"ftp/view_{key}", mode)

    def _panel_changed(self, panel):
        """Más mappa vagy kijelölés: az összesítés, az előnézet és az oldalsáv kövesse."""
        for p, word in ((self.local, "Bal oldal"), (self.remote, "Jobb oldal")):
            name = place_text(p.places.currentText()) if p.showing() else ""
            name = "Saját gép" if name in ("Saját mappa", tr("Saját mappa")) else name
            p.title.setText(f"<b>{html.escape(name)} ({word})</b>" if name and self.dual else
                            f"<b>{html.escape(name or word)}</b>")
            p.fit_space()
        both = self.local.showing() and self.remote.showing()
        self.up_btn.setEnabled(both)
        self.down_btn.setEnabled(both)
        if panel is not self.active:
            return
        paths = panel.selected()
        if panel.showing():
            count, size = folder_totals(panel.model, panel.model.index(panel.current()))
            text = f"Összesen: {count} elem ({human_size(size)})"
            if paths:
                chosen = [panel.model.index(p) for p in paths]
                picked = sum(panel.model.size(i) for i in chosen if not panel.model.isDir(i))
                text = tr(f"Kijelölve: {len(paths)} elem ({human_size(picked)})   |   ") + text
            self.totals.setText(text)
            self.totals.setToolTip("A méret a fájlok összege, az almappák tartalma nélkül")
        else:
            self.totals.setText("")
        self.preview.show_paths(paths, panel.model)
        self._sync_side()

    # --- gyors elérés
    def _quick_paths(self) -> dict:
        """{kulcs: mappa}. A szervert itt nem kérdezi le: kijelöléskor is fut, egy alvó NAS megakasztaná."""
        where = QStandardPaths.StandardLocation
        out = {"home": os.path.expanduser("~")}
        for key, loc in (("pictures", where.PicturesLocation), ("documents", where.DocumentsLocation),
                         ("movies", where.MoviesLocation), ("downloads", where.DownloadLocation)):
            path = QStandardPaths.writableLocation(loc)
            if path and os.path.normpath(path) != out["home"]:
                out[key] = path
        for key, s in self._server_keys():
            out[key] = mount_point(s, self.mount_root)
        if self.photo_dest():
            out["backup"] = self.photo_dest()
        for _name, path, root in self.local._place_list:
            if root and _name.startswith("📱"):
                out["phone"] = root
        cur = self.active.current()
        for _name, path in self._google():                  # több fióknál az, amelyikben épp jár
            if "gdrive" not in out or cur == path or cur.startswith(path + os.sep):
                out["gdrive"] = path
        return out

    def _sync_side(self):
        cur = self.active.current() if self.active.showing() else ""
        best = ""
        paths = self._quick_paths()
        for key, path in paths.items():
            p = os.path.normpath(path)
            if cur and (cur == p or cur.startswith(p.rstrip("/") + os.sep)) and len(p) > len(paths.get(best, "")):
                best = key
        self.quick.set_current(best)

    def _show(self, side, path, root=""):
        """Megnyitás a megfelelő oldalon (egyszerű nézetben abban az egy panelben)."""
        panel = side if self.dual else self.remote
        if not panel.open_place(path, root):
            return
        self.set_active(panel)
        panel.view().setFocus()

    def _popup(self, key, entries):
        """[(felirat, függvény)] menü az oldalsáv gombja mellett; None: elválasztó."""
        menu = QMenu(self)
        for e in entries:
            menu.addSeparator() if e is None else menu.addAction(e[0].replace("&", "&&"), e[1])
        b = self.quick.buttons[key]
        menu.exec(b.mapToGlobal(QPoint(b.width(), 0)))
        menu.deleteLater()

    def open_quick(self, key: str):
        """A gépen lévő mappák a bal, a szerver, a telefon és a pendrive a jobb oldalon nyílnak meg."""
        if key == "nas" or key.startswith(SERVER_MARK):
            s = dict(self._server_keys()).get(key)
            self.open_server(s, self.remote) if s else self.add_server()
        elif key == "phone":
            self.refresh_places()
            found = [(n, p, r) for n, p, r in self.remote._place_list if n.startswith("📱")]
            if not found:
                self.status.setText("Nincs elérhető telefon. Párosítsd a KDE Connecttel, és legyen ugyanazon a hálózaton.")
                return

            def go(place):
                if place[1].startswith(PHONE_MARK):
                    self.mount_phone(self.remote, place[1][len(PHONE_MARK):])
                else:
                    self._show(self.remote, place[1], place[2])
            if len(found) == 1:
                go(found[0])
            else:
                self._popup(key, [(n, lambda p=(n, q, r): go(p)) for n, q, r in found])
        elif key == "gdrive":
            found = self._google()
            if len(found) > 1:
                self._popup(key, [(name, lambda p=path: self._show(self.remote, p, p)) for name, path in found])
            elif found:
                self._show(self.remote, found[0][1], found[0][1])
        elif key == "usb":
            drives = self._usb_drives()
            if not drives:
                self.status.setText("Nincs bedugott USB-meghajtó.")
            elif len(drives) == 1:
                self._open_usb(drives[0][1])
            else:
                self._popup(key, [(n, lambda p=p: self._open_usb(p)) for n, p in drives])
        elif key == "fav":
            self._favorites_menu()
        elif key == "backup":
            dest = self.photo_dest()
            if dest and self._dest_ready(dest):
                s = self._server_of(dest)
                self._show(self.remote, dest, mount_point(s, self.mount_root) if s else "")
            else:
                self.backup_photos()
        else:
            path = self._quick_paths().get(key)
            if path:
                self._show(self.local, path)
            else:
                self.status.setText("Ez a mappa nincs beállítva a rendszerben.")

    def _usb_drives(self) -> list:
        """[(név, mappa)] – a bedugott külső meghajtók; a még nem csatoltaknál a mappa helyén USB_MARK + eszközfájl."""
        return [(label, roots[0]) if roots else (f"{label} – csatolás…", USB_MARK + dev)
                for dev, (label, roots, *_) in self._volumes().items() if not roots or os.path.isdir(roots[0])]

    def _volumes(self) -> dict:
        ext = getattr(getattr(self.ctrl, "window", None), "external_volumes", None)
        return getattr(ext, "volumes", None) or {}

    def _open_usb(self, path):
        if path.startswith(USB_MARK):
            self.mount_drive(self.remote, path[len(USB_MARK):])
        else:
            self._show(self.remote, path)

    def mount_drive(self, panel, dev):
        """Egy bedugott meghajtó csatolása; ha kész, ezen a panelen nyílik meg (lásd drive_mounted)."""
        volume = self._volumes().get(dev)
        if volume is None:
            self.refresh_places()
            return
        drive = Drive(USB_MARK + dev, dev, volume[0], mounted=False)
        drive.device = dev
        self._mounting[dev] = panel
        self.status.setText(f"Csatolás: {volume[0]}…")
        self.ctrl.window.external_volumes.operate(drive)

    def drive_mounted(self, dev, ok=True) -> bool:
        """A főablak hívja, amikor egy meghajtó csatolása véget ért. True: innen kérték, itt is nyílt meg."""
        panel = self._mounting.pop(dev, None)
        if panel is None:
            return False
        self.status.setText(IDLE_TEXT)
        self.refresh_places()
        path = next((d.path for d in usable_drives() if d.device == dev), "") if ok else ""
        if path:
            panel.open_place(path)
            self.set_active(panel)
        return bool(path)

    def drives_changed(self):
        """Bedugtak, csatoltak vagy leválasztottak egy külső meghajtót: a lenyílók és a panelek kövessék."""
        if not self.isVisible():
            return                                             # megnyitáskor úgyis frissül
        for panel in (self.local, self.remote):
            cur = panel.current()                              # a szerver mappáját nem kérdezi: alvó NAS-nál megakadna
            if panel.showing() and self._server_of(cur) is None and not os.path.isdir(cur):
                panel.open_place(os.path.expanduser("~"))
        self.refresh_places()

    def favorites(self) -> list:
        try:
            data = json.loads(str(self.settings.value("ftp/favorites", "[]") or "[]"))
        except ValueError:
            return []
        return [p for p in data if isinstance(p, str)] if isinstance(data, list) else []

    def toggle_favorite(self, path: str):
        fav = self.favorites()
        fav.remove(path) if path in fav else fav.append(path)
        self.settings.setValue("ftp/favorites", json.dumps(fav, ensure_ascii=False))

    def _favorites_menu(self):
        def go(path):
            s = self._server_of(path)
            root = mount_point(s, self.mount_root) if s else ""
            self._show(self.remote if s else self.active, path, root)
        fav = self.favorites()
        entries = [(short_path(p), lambda p=p: go(p)) for p in fav]
        if self.active.showing():
            cur = self.active.current()
            if entries:
                entries.append(None)
            name = os.path.basename(cur) or cur
            entries.append((f"„{name}” levétele a kedvencekből" if cur in fav else f"„{name}” felvétele a kedvencekbe",
                            lambda: self.toggle_favorite(cur)))
        self._popup("fav", entries)

    # --- megosztás
    def _server_of(self, path: str):
        """Az a mentett szerver, amelyiknek a csatolási mappájában van az út (csatolva vagy sem)."""
        path = os.path.normpath(path)
        for s in self.servers:
            mp = os.path.normpath(mount_point(s, self.mount_root))
            if path == mp or path.startswith(mp + os.sep):
                return s
        return None

    def share_link(self, path: str) -> str:
        """A szerveren lévő fájl hálózati címe; helyi fájlnál üres."""
        s = self._server_of(path)
        return server_url(s, os.path.relpath(path, mount_point(s, self.mount_root))) if s else ""

    def share(self, path: str):
        """Hálózati cím a vágólapra (szerveren lévő fájlnál), vagy küldés neten, egyszer használható kóddal."""
        link = self.share_link(path)
        menu = QMenu(self)
        if link:
            menu.addAction("Hálózati cím másolása (otthoni hálózaton belül)", lambda: self._copy_link(link))
        if hasattr(self.ctrl, "send_path"):
            menu.addAction("Küldés neten, egyszer használható kóddal…", lambda: self.ctrl.send_path(path))
        if menu.isEmpty():
            return
        b = self.preview.buttons[1]
        menu.exec(b.mapToGlobal(QPoint(0, b.height())))
        menu.deleteLater()

    def _copy_link(self, link):
        QApplication.clipboard().setText(link)
        self.status.setText("A cím a vágólapon. Aki megnyitja, annak a szerverhez is kell hozzáférés.")

    # --- telefonos fotók mentése
    def photo_dest(self) -> str:
        return str(self.settings.value("ftp/photo_dest", "") or "")

    def _dest_ready(self, dest: str) -> bool:
        """Írható-e a cél. Egy nem csatlakoztatott szerver üres csatolási mappájába nem szabad menteni:
        a képek a gépen maradnának, és a szerver csatolását is megakasztanák."""
        s = self._server_of(dest)
        if s is not None and not self._mounted(s):
            return False
        return os.path.isdir(dest) and os.access(dest, os.W_OK)

    def backup_photos(self, *_):
        """Telefon kiválasztása, csatolása, a célmappa, majd az új képek megszámolása és a kérdés."""
        if self.busy:
            return
        self.refresh_places()
        if not self.phones:
            QMessageBox.information(self.window(), APP_NAME,
                                    "Nem látok elérhető telefont.\n\nPárosítsd a telefont a KDE Connecttel, legyen a "
                                    "géppel egy hálózaton, és a telefonon a KDE Connect appban engedélyezd a "
                                    "„Fájlrendszer megosztása” bővítményt.")
            return
        did, name = self.phones[0]
        if len(self.phones) > 1:
            names = [n for _d, n in self.phones]
            name, ok = QInputDialog.getItem(self.window(), APP_NAME, "Melyik telefon képeit mentsem?", names, 0, False)
            if not ok:
                return
            did = self.phones[names.index(name)][0]
        st = self.ctrl.kdc.sftp_status(did)
        if st["mounted"] and st["point"] and os.path.isdir(st["point"]):
            self._photos_from(did, name)
        else:
            self.mount_phone(self.remote, did, then=lambda: self._photos_from(did, name))

    def _choose_photo_dest(self, phone_point: str) -> str:
        """A megjegyzett célmappa; ha nincs, vagy most nem érhető el, megkérdezi."""
        dest = self.photo_dest()
        if dest and self._dest_ready(dest):
            return dest
        s = self._server_of(dest) if dest else None
        if s is not None and not self._mounted(s):
            QMessageBox.information(self.window(), APP_NAME, f"A mentés helye a(z) „{s['name']}” szerveren van, de most "
                                    "nincs kapcsolat vele. Csatlakozz hozzá, és indítsd újra a mentést.")
            return ""
        start = self.remote.current() if self.remote.showing() else os.path.expanduser("~")
        dest = QFileDialog.getExistingDirectory(self.window(), tr("Hova mentsem a telefon fotóit? (pl. egy mappa a NAS-on)"),
                                                start)
        if not dest:
            return ""
        dest = os.path.normpath(dest)
        if dest == phone_point or dest.startswith(phone_point.rstrip("/") + os.sep):
            QMessageBox.information(self.window(), APP_NAME, "Ez a mappa magán a telefonon van. Válassz egyet a "
                                    "NAS-on vagy a gépen.")
            return ""
        if not self._dest_ready(dest):
            QMessageBox.warning(self.window(), APP_NAME, f"Ebbe a mappába nem tudok írni:\n{dest}")
            return ""
        self.settings.setValue("ftp/photo_dest", dest)
        return dest

    def _photos_from(self, did, name):
        st = self.ctrl.kdc.sftp_status(did)
        point = os.path.normpath(st["point"]) if st["point"] else ""
        dirs = [p for p in st["dirs"] if os.path.isdir(p)] or ([point] if point else [])
        roots = photo_roots(dirs)
        if not roots:
            QMessageBox.information(self.window(), APP_NAME, "Nem találom a telefonon a fényképek mappáját (DCIM). "
                                    "A KDE Connect appban a „Fájlrendszer megosztása” beállításainál add hozzá a "
                                    "belső tárhelyet.")
            return
        dest = self._choose_photo_dest(point)
        if not dest:
            return
        folder = os.path.join(dest, safe_label(name))
        self._set_busy(True, f"Új képek keresése: {name}…")
        self._scan_stop = threading.Event()
        self.stop_btn.show()
        job = _PhotoScan(self)
        job.done.connect(lambda plan, err, j=job: self._photos_found(name, dest, folder, plan, err, j))
        job.start(roots, folder, self._scan_stop)

    def _photos_found(self, name, dest, folder, plan, err, job):
        job.deleteLater()
        self._set_busy(False)
        self.stop_btn.setVisible(self._can_cancel)
        if self._scan_stop.is_set():                   # a lista hiányos: nem indul belőle mentés
            self.status.setText("A fotók keresése megszakítva.")
            return
        if plan is None:
            QMessageBox.warning(self.window(), APP_NAME, "A telefon képeit nem sikerült végignézni, ezért nem indítottam "
                                f"el a mentést.\n\n{err}")
            return
        jobs, size, have = plan
        if not jobs:
            self._log(f"📱 {name}: nincs új kép ({have} már megvan)")
            self.status.setText(f"Nincs új kép a telefonon: mind a {have} megvan itt: {short_path(folder)}" if have
                                else "Nem találtam képet a telefonon.")
            return
        if not self._dest_ready(dest):                   # keresés közben megszakadt a kapcsolat
            QMessageBox.warning(self.window(), APP_NAME, "A mentés helye közben elérhetetlenné vált. Próbáld újra.")
            return
        box = QMessageBox(QMessageBox.Icon.Question, APP_NAME,
                          f"{len(jobs)} új kép és videó ({human_size(size)}) a telefonról: {name}\n\n"
                          f"Ide: {folder}\n(hónapok szerinti mappákba)\n\nMár megvan: {have}. A telefonról semmit nem "
                          "töröl.", parent=self.window())
        go = box.addButton("Mentés", QMessageBox.ButtonRole.AcceptRole)
        other = box.addButton("Másik mappa…", QMessageBox.ButtonRole.ActionRole)
        box.setEscapeButton(box.addButton("Mégse", QMessageBox.ButtonRole.RejectRole))
        box.setDefaultButton(go)
        box.exec()
        clicked = box.clickedButton()
        box.deleteLater()
        if clicked is other:
            self.settings.remove("ftp/photo_dest")
            self.backup_photos()
        elif clicked is go:
            self.start_photo_copy(jobs, folder, name)

    def _stop(self):
        """Mégse: a fotók keresését vagy a futó másolást állítja le."""
        if self.ops.busy:
            self.ops.cancel()
            self.status.setText("Megszakítás folyamatban…")
        else:
            self._scan_stop.set()

    def start_photo_copy(self, jobs, folder, name):
        self._log(f"📱 Fotók mentése ({len(jobs)} elem): {name} → {folder}")
        self.ops.copy_pairs(jobs, folder)

    # --- szerverek
    def _fill_combo(self, select_id: str = None):
        cur = select_id or (self.server() or {}).get("id")
        self.combo.blockSignals(True)
        self.combo.clear()
        for s in self.servers:
            self.combo.addItem(QIcon(), f"{s['name']}  ({s['proto'].upper()} · {s['host']})", s["id"])
        i = self.combo.findData(cur) if cur else 0
        self.combo.setCurrentIndex(max(0, i))
        self.combo.blockSignals(False)
        self._server_changed()

    def server(self):
        sid = self.combo.currentData()
        return next((s for s in self.servers if s["id"] == sid), None)

    def _server_by_id(self, sid):
        return next((s for s in self.servers if s["id"] == sid), None)

    def _server_keys(self) -> list:
        """[(a gyors elérés sorának kulcsa, szerver)]"""
        return [(SERVER_MARK + s["id"] if n else "nas", s) for n, s in enumerate(self.servers)]

    def _mounted(self, s) -> bool:
        return bool(s) and s["id"] not in self._lost and is_mounted(s, root=self.mount_root, check_stale=False)

    def open_server(self, s, panel, then=None):
        """Egy szerver megnyitása a megadott panelen; ha nincs kapcsolat, előbb csatlakozik. A másik panelhez
        nem nyúl, így két szerver (pl. a NAS és a router) egyszerre látszhat. then: utána ezt hívja."""
        if s is None or self.busy:
            return
        if not self._mounted(s):
            self.connect_server(server=s, panel=panel, then=then)
            return
        mp = mount_point(s, self.mount_root)
        self._show(panel, mp, mp)
        if then is not None:
            then()

    def show_beside(self, *_):
        """Két szerver egymás mellett; kettőnél több mentett szervernél megkérdezi, melyik kettő legyen."""
        pairs = list(combinations(self.servers, 2))
        if len(pairs) == 1:
            self._beside(*pairs[0])
        elif pairs:
            menu = QMenu(self)
            for a, b in pairs:
                menu.addAction(f"{a['name']}  |  {b['name']}".replace("&", "&&"), lambda a=a, b=b: self._beside(a, b))
            menu.exec(self.beside_btn.mapToGlobal(QPoint(0, self.beside_btn.height())))
            menu.deleteLater()

    def _beside(self, left, right):
        if self.busy:
            return
        self.set_dual(True)
        self.combo.setCurrentIndex(self.combo.findData(right["id"]))      # a jobb oldal már ezé, ha nem válaszol, akkor is
        self.open_server(left, self.local, then=lambda: self.open_server(right, self.remote))

    def _resume_copy(self):
        paths = self.active.selected()
        if not self.dual or len(paths) != 1 or not self.other().showing():
            self.status.setText("Kétpaneles nézetben jelölj ki egy fájlt, és nyisd meg a célmappát a másik oldalon.")
            return
        dest = self.other().current()
        if self.busy or self.ops.busy:
            self.status.setText("Várd meg a futó művelet végét.")
            return
        if confirm(self.window(), f"Másolás vagy folytatás ide: {dest}\n{os.path.basename(paths[0])}\n"
                   "Megszakításkor a .kapocs-part fájl megmarad. Folytatáskor a meglévő részt ellenőrzöm.",
                   center=self):
            self.ops.resumable(paths[0], dest)

    def _toggle_auto(self, enabled):
        s = self.server()
        if s:
            (self._auto.add if enabled else self._auto.discard)(s["id"])

    def _check_nas(self):
        s = self.server()
        if (not self.isVisible() or not s or self.busy or self._checking
                or getattr(self.ctrl, "locked", False)):
            return
        sid = s["id"]
        if not self._mounted(s) and sid not in self._auto and sid not in self._lost:
            self.nas_label.setText("Nincs csatlakoztatva")
            return
        self._checking = True
        root = self.mount_root
        job = _MountJob(self)

        def probe_server():
            if not reachable(s["host"], s["port"]):
                return "offline"
            return "ok" if is_mounted(s, root=root) else "lost"

        def checked(state):
            self._checking = False
            job.deleteLater()
            if (self.server() != s or self.busy or not self.isVisible()
                    or getattr(self.ctrl, "locked", False)):
                return
            if state == "ok":
                if sid in self._lost:
                    self._lost.discard(sid)
                    self._server_changed()
                total, free, dead = SPACE.read(mount_point(s, root))
                extra = f" · {human_size(free)} szabad / {human_size(total)}" if total and not dead else ""
                self.nas_label.setText("Elérhető" + extra)
            elif state == "offline":
                self.nas_label.setText("Nem válaszol · alvó állapot vagy hálózati hiba")
            elif state == "lost":
                if sid not in self._lost:
                    self._lost.add(sid)
                    self._server_changed()
                self.nas_label.setText("A csatolás megszakadt")
                if sid in self._auto and not self.ops.busy and sid not in self.uploads.active:
                    self._restore_nas(s)
            else:
                self.nas_label.setText("Ellenőrzési hiba")

        job.done.connect(checked)
        job.start(probe_server)

    def _restore_nas(self, s):
        if s.get("user") and not s.get("secret"):
            self.nas_label.setText("Újra be kell jelentkezni")
            self._auto.discard(s["id"])
            self.auto_btn.setChecked(False)
            return
        self.busy = True
        self._server_changed()
        self.nas_label.setText("Újracsatlakozás…")
        job = _MountJob(self)
        root = self.mount_root

        def done(error):
            job.deleteLater()
            self.busy = False
            if not error:
                self._lost.discard(s["id"])
            if error:
                self._auto.discard(s["id"])
                self._log(f"Újracsatlakozás sikertelen: {error}")
            self._server_changed()
            if self.server() == s:
                self.nas_label.setText("Hiba · csatlakozz kézzel" if error else "Újracsatlakozva")
            self.changed.emit()

        job.done.connect(done)
        job.start(lambda: mount(s, None, root))

    def _server_changed(self, *_):
        s = self.server()
        has = s is not None
        on = self._mounted(s)
        auto = has and s["id"] in self._auto
        self.auto_btn.setChecked(auto)
        self.auto_btn.setEnabled((on or auto) and not self.busy)
        if on:
            total, free, dead = SPACE.read(mount_point(s, self.mount_root))
            extra = f" · {human_size(free)} szabad / {human_size(total)}" if total and not dead else ""
            self.nas_label.setText("Csatolási hiba" if dead else "Csatlakoztatva" + extra)
        else:
            self.nas_label.setText("Nincs csatlakoztatva")
        for b in (self.edit_btn, self.del_btn):
            b.setEnabled(has and not self.busy)
        if has and s["id"] in self._lost:
            self.nas_label.setText("A csatolás megszakadt")
        self.connect_btn.setEnabled(has and not on and not self.busy)
        self.disconnect_btn.setEnabled(on and not self.busy)
        self.beside_btn.setVisible(len(self.servers) > 1)
        self.beside_btn.setEnabled(not self.busy)
        self.refresh_places()
        for panel in (self.local, self.remote):              # egy már nem elérhető szerver mappája
            panel.verify_current()
        if not self.remote.showing() and not self.remote._pending:
            if not has:
                self.remote.show_message("Még nincs szerver. Kattints az „＋ Új szerver…” gombra, és add meg a "
                                         "NAS címét, a felhasználónevet és a jelszót – vagy válassz fent "
                                         "egy meghajtót, ha két meghajtó között másolnál.")
            elif on:
                mp = mount_point(s, self.mount_root)
                self.remote.open_place(mp, mp)
            else:
                self.remote.show_message(f"Nincs kapcsolat ({s['host']}). Kattints a „Csatlakozás” gombra, "
                                         "vagy válassz fent egy meghajtót.")
        both = self.local.showing() and self.remote.showing()
        self.up_btn.setEnabled(both)
        self.down_btn.setEnabled(both)
        self.quick.set_servers([(key, x["name"], f"{x['name']} ({x['host']})", self._mounted(x))
                                for key, x in self._server_keys()]
                               or [("nas", "Otthoni NAS", "Még nincs szerver: kattints a felvételéhez", False)])
        self.photo_btn.setEnabled(not self.busy)
        self._sync_side()

    def places(self) -> list:
        """A választható helyek: saját mappa, a csatolt meghajtók és a mentett szerverek (kiválasztáskor csatlakozik)."""
        home = os.path.expanduser("~")
        out = [(tr("💻 Saját mappa"), home, "")]
        try:
            drives = usable_drives()
        except Exception:                                      # noqa: BLE001
            drives = []
        mps = {mount_point(s, self.mount_root) for s in self.servers}
        for d in drives:
            if d.key == HOME_KEY or d.path in mps:
                continue
            out.append(("🖴 " + (tr("Rendszer (/)") if d.path == "/" else d.label), d.path, ""))
        out += [("☁ " + label, path, path) for label, path in self._clouds() if path not in {place[1] for place in out}]
        ready = {d.device for d in drives}
        out += [(tr(f"🖴 {label} – csatolás…"), USB_MARK + dev, "") for dev, (label, roots, *_) in self._volumes().items()
                if not roots and dev not in ready]
        for s in self.servers:
            if self._mounted(s):
                mp = mount_point(s, self.mount_root)
                out.append((f"🗄 {s['name']} ({s['proto'].upper()})", mp, mp))
            else:
                out.append((tr(f"🗄 {s['name']} – csatlakozás…"), SERVER_MARK + s["id"], ""))
        out += self.phone_places()
        return out

    def _clouds(self) -> list:
        """[(név, mappa)] – a csatolt Google Drive és más felhő. A Kapocs saját szerverei is az rclone-nal vannak
        csatolva, azok külön szerepelnek. Nem vár a hálózatra: a legutóbb látott állapotot adja."""
        own = [os.path.normpath(root) + os.sep for root in {os.path.dirname(mount_point({"id": "", "name": "x"}, base))
                                                          for base in (None, self.mount_root)}]
        try:
            return [(d.label, os.path.normpath(d.path)) for d in cloud_drives()
                    if not any((os.path.normpath(d.path) + os.sep).startswith(root) for root in own)]
        except Exception:                                      # noqa: BLE001 – a felhő hibája ne vigye el az oldalt
            return []

    def _google(self) -> list:
        return [(place_text(name), path) for name, path, _root in self.local._place_list
                if name.startswith("☁ Google Drive")]

    def _clouds_again(self):
        """A felhőket háttérszál keresi: ami a lap megnyitása után derült ki, az is kerüljön a helyek közé."""
        shown = [path for name, path, _root in self.local._place_list if name.startswith("☁")]
        if self.isVisible() and sorted(shown) != sorted(path for _name, path in self._clouds()):
            self.refresh_places()
            self._sync_side()

    def phone_places(self) -> list:
        """A KDE Connecttel párosított telefonok: a csatoltak a belső tárhelyükkel, a többi
        „csatolás” jelöléssel (kiválasztáskor csatolja)."""
        kdc = getattr(self.ctrl, "kdc", None) if self.ctrl is not None else None
        if kdc is None:
            return []
        out = []
        self.phones = []
        try:
            for did, name in kdc.sftp_devices():
                self.phones.append((did, name))
                st = kdc.sftp_status(did)
                if st["mounted"] and st["point"] and os.path.isdir(st["point"]):
                    out.append((f"📱 {name}", self._phone_start(st), st["point"]))
                else:
                    out.append((tr(f"📱 {name} – csatolás…"), PHONE_MARK + did, ""))
        except Exception:                                      # noqa: BLE001 – a D-Bus hibája ne vigye el az oldalt
            return out
        return out

    @staticmethod
    def _phone_start(st) -> str:
        dirs = [p for p in st["dirs"] if os.path.isdir(p)]
        return dirs[0] if dirs else st["point"]            # a belső tárhely (nem a csatolás gyökere)

    def mount_phone(self, panel, did, then=None):
        """A telefon fájljainak csatolása (KDE Connect SFTP), és ha kész, megnyitása a panelen –
        vagy ha a then meg van adva, annak a hívása."""
        kdc = getattr(self.ctrl, "kdc", None)
        if kdc is None or self.busy:
            return
        kdc.sftp_mount(did)
        self._set_busy(True, "A telefon fájljainak csatolása…")
        self._phone_job = (panel, did, time.monotonic() + PHONE_WAIT_S, then)
        if not hasattr(self, "_phone_timer"):
            self._phone_timer = QTimer(self)
            self._phone_timer.setInterval(500)
            self._phone_timer.timeout.connect(self._phone_poll)
        self._phone_timer.start()

    def _phone_poll(self):
        panel, did, deadline, then = self._phone_job
        st = self.ctrl.kdc.sftp_status(did)
        if st["mounted"] and st["point"] and os.path.isdir(st["point"]):
            self._phone_timer.stop()
            self._set_busy(False)
            self.refresh_places()
            self._log("📱 Telefon csatolva: " + st["point"])
            if then is not None:
                then()
            else:
                panel.open_place(self._phone_start(st), st["point"])
        elif time.monotonic() > deadline:
            self._phone_timer.stop()
            self._set_busy(False)
            QMessageBox.warning(self, APP_NAME, tr("Nem sikerült elérni a telefon fájljait.")
                                + (f"\n\n{st['error']}" if st.get("error") else
                                   "\n\nEngedélyezd a telefonon a KDE Connect appban a "
                                   "„Fájlrendszer megosztása” bővítményt."))

    def refresh_places(self):
        pl = self.places()
        self.local.set_places(pl)
        self.remote.set_places(pl)
        self.quick.set_phone([name for _did, name in self.phones])
        self.quick.buttons["gdrive"].setVisible(bool(self._google()))

    def _store(self):
        try:
            save_servers(self.servers, self.servers_file)
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"Nem sikerült menteni: {e}")

    def _apply_dialog(self, dlg, old=None):
        s = dlg.result_server
        if any(x["name"] == s["name"] and x["id"] != s["id"] for x in self.servers):
            QMessageBox.information(self, APP_NAME, f"Már van „{s['name']}” nevű szerver; adj más nevet.")
            return None
        if dlg.password and dlg.remember.isChecked():
            from .osszetevok import ensure
            if not ensure(self, ("rclone", "fuse3"), ftp_available):
                return None
            try:
                from .ftp import store_secret
                store_secret(s, obscure(dlg.password))
            except (OSError, subprocess.SubprocessError) as e:
                QMessageBox.warning(self, APP_NAME, f"A jelszót nem sikerült elmenteni: {e}")
                return None
        if old is None:
            self.servers.append(s)
        else:
            self._auto.discard(old["id"])
            self.servers[self.servers.index(old)] = s
        self._store()
        self._fill_combo(s["id"])
        return s

    def add_server(self):
        dlg = ServerDialog(self.window())
        if dlg.exec() == QDialog.DialogCode.Accepted:
            s = self._apply_dialog(dlg)
            if s is not None:
                # a megjegyzett jelszót már a tárcából veszi, ahogy később is (lásd: ftp._same_secret)
                self.connect_server(password=None if s.get("secret") else dlg.password or None)

    def edit_server(self):
        old = self.server()
        if old is None:
            return
        if self._mounted(old):
            QMessageBox.information(self, APP_NAME, "Előbb bontsd a kapcsolatot („Bontás”).")
            return
        dlg = ServerDialog(self.window(), old)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._apply_dialog(dlg, old)

    def remove_server(self):
        s = self.server()
        if s is None or not confirm(self.window(), f"Törlöd a(z) „{s['name']}” szervert a listából?\n"
                                                   "(A szerveren lévő fájlokhoz nem nyúl.)", center=self):
            return
        if is_mounted(s, root=self.mount_root, check_stale=False):
            self.disconnect_server(remove=True)
            return
        self._forget_server(s)

    def _forget_server(self, s):
        self._auto.discard(s["id"])
        self._lost.discard(s["id"])
        self.servers.remove(s)
        self._store()
        self._fill_combo()
        self.changed.emit()

    # --- kapcsolat
    def connect_server(self, *_args, password=None, server=None, panel=None, then=None):
        """server: alapból a fent kiválasztott; panel: hol nyíljon meg (alapból a jobb oldalon); then: ezután mi jöjjön."""
        s = server or self.server()
        if s is None or self.busy:
            return
        if s["id"] in self._lost and (self.ops.busy or s["id"] in self.uploads.active):
            self.status.setText("Újracsatlakozás előtt várd meg az átvitel végét.")
            return
        from .osszetevok import ensure
        if not ensure(self, ("rclone", "fuse3"), ftp_available):
            return
        if s.get("secret") and not s["secret"].startswith("kwallet:"):
            from .ftp import store_secret
            try:
                store_secret(s, s["secret"])
                self._store()
            except OSError as err:
                QMessageBox.warning(self, APP_NAME, f"A mentett jelszó a régi helyén maradt. {err}")
        if not s.get("secret") and not password and s.get("user"):
            pw, ok = QInputDialog.getText(self.window(), s["name"], f"{s['user']}@{s['host']} jelszava:",
                                          QLineEdit.EchoMode.Password)
            if not ok:
                return
            password = pw
        self._goal = (panel or self.remote, then)
        if self._goal[0] is self.remote and self.combo.currentData() != s["id"]:
            self.combo.setCurrentIndex(self.combo.findData(s["id"]))
        self._start_mount(s, password)

    def _start_mount(self, s, password=None, wake=False):
        self._set_busy(True, (f"Ébresztés: {s['host']} – várom, hogy elinduljon…" if wake
                              else f"Kapcsolódás: {s['host']}…"))
        job = _MountJob(self)
        job.done.connect(lambda err, s=s, job=job, pw=password, w=wake: self._connected(s, err, job, pw, w))
        root = self.mount_root

        def run():
            if wake:
                err = wake_host(s["host"], s["port"])
                if err:
                    return err
            err = mount(s, password, root)
            if err and not wake and mac_for(s["host"]):
                job.offline = not reachable(s["host"], s["port"])
            if not err:
                try:
                    learn_mac(s["host"])         # a MAC-cím a későbbi felébresztéshez (Wake-on-LAN)
                except Exception:                # noqa: BLE001
                    pass
            return err
        job.start(run)

    def _connected(self, s, err, job, password=None, woke=False):
        job.deleteLater()
        if not err:
            self._lost.discard(s["id"])
        self._set_busy(False)
        if err and not woke and getattr(job, "offline", False):
            self._log(f"⚠ {s['name']}: {err}")
            if confirm(self.window(), f"{s['name']} ({s['host']}) nem válaszol – lehet, hogy alszik vagy ki "
                                      "van kapcsolva.\n\nFelébresszem (Wake-on-LAN), és utána csatlakozzak? "
                                      "Az indulás egy-két percig is eltarthat.", center=self):
                self._start_mount(s, password, wake=True)
                return
        if err == HOST_KEY_CHANGED:
            self._log(f"⚠ {s['name']}: {err}")
            if self._accept_new_key(s):
                self._start_mount(s, password)
            else:
                self._server_changed()
                self._after_connect()
            return
        if err:
            self._log(f"⚠ {s['name']}: {err}")
            QMessageBox.warning(self, APP_NAME, f"{s['name']}: {err}")
        else:
            self._log(f"✅ Kapcsolódva: {s['name']} ({s['proto'].upper()} · {s['host']})")
            mp = mount_point(s, self.mount_root)
            panel = self._goal[0] if self.dual and self._goal[0] else self.remote
            panel.open_place(mp, mp)
        self._server_changed()
        self.changed.emit()
        self._after_connect()

    def _after_connect(self):
        """A kapcsolódás után következő lépés (siker és hiba után is: a másik szerver attól még megnyílhat)."""
        then, self._goal = self._goal[1], (None, None)
        if then is not None:
            then()

    def _accept_new_key(self, s) -> bool:
        """Más azonosítójú szerver válaszol: csak kifejezett jóváhagyásra kapcsolódunk hozzá."""
        box = QMessageBox(QMessageBox.Icon.Warning, APP_NAME, "", parent=self.window())
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"Figyelem: a(z) {s['name']} ({s['host']}) most más azonosítót mutat, mint korábban.")
        box.setInformativeText(
            tr("Ez megszokott, ha újratelepítetted vagy lecserélted a szervert. Ha nem történt ilyen, valaki más "
            "adhatja ki magát a szerverednek, és megszerezhetné a jelszavadat. A jelszót még nem küldtem el.\n\n"
            "A megjegyzett azonosító:\n") + "\n".join(sorted(f"{k}  {key_fingerprint(v)}" for k, v in known_keys(s))))
        yes = box.addButton("Új azonosító elfogadása", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(box.addButton("Mégse", QMessageBox.ButtonRole.RejectRole))
        box.exec()
        if box.clickedButton() is not yes:
            return False
        remember_host(s, ())                             # a következő kapcsolódáskor az újat jegyzi meg
        return True

    def disconnect_server(self, *, remove=False):
        s = self.server()
        if s is None or self.busy:
            return
        if s["id"] in self.uploads.active and not self._break_upload(self.uploads.active[s["id"]]):
            return
        self._auto.discard(s["id"])
        mp = os.path.normpath(mount_point(s, self.mount_root))
        for panel in (self.local, self.remote):              # ne a lecsatolt mappában álljon
            if panel._pending and (panel._pending[2] + os.sep).startswith(mp + os.sep):
                panel._pending = None
            cur = panel.current()
            if cur and (cur == mp or cur.startswith(mp + os.sep)):
                panel.set_root("")
                panel.show_message("")
                panel.model.setRootPath("")
                if panel is self.local:                      # a jobb oldal üzenetét a _server_changed írja ki
                    panel.open_place(os.path.expanduser("~"))
        # a háttérben: egy lekapcsolt NAS-nál vagy ürülő írási puffernél a fusermount sokáig tarthat
        self._set_busy(True, f"Kapcsolat bontása: {s['name']}…")
        job = _MountJob(self)
        job.done.connect(lambda err, s=s, job=job: self._disconnected(s, err, job, remove))
        root = self.mount_root
        job.start(lambda: unmount(s, root))

    def _break_upload(self, state) -> bool:
        """Bontás feltöltés közben: ami még nem ért fel, az nincs a szerveren."""
        box = QMessageBox(QMessageBox.Icon.Warning, APP_NAME, "", parent=self.window())
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"Még tart a feltöltés ide: {state.name}.")
        box.setInformativeText(
            f"{state.left} fájl még nem ért fel egészen. Ha most bontod a kapcsolatot, ezek nem lesznek a szerveren. "
            "A gépen, az átmeneti tárban megmaradnak, és a következő csatlakozás után elölről kezdi a feltöltésüket.")
        yes = box.addButton("Bontás most", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(box.addButton("Megvárom", QMessageBox.ButtonRole.RejectRole))
        box.exec()
        return box.clickedButton() is yes

    def _disconnected(self, s, err, job, remove=False):
        job.deleteLater()
        self._set_busy(False)
        if err:
            QMessageBox.warning(self, APP_NAME, err)
        else:
            self._log(f"Kapcsolat bontva: {s['name']}")
            if remove:
                self._forget_server(s)
                return
        self._server_changed()
        self.changed.emit()

    def _set_busy(self, on, text=""):
        self.busy = on
        self.status.setText(text or IDLE_TEXT)
        self.bar.active = True
        self.bar.setVisible(on)
        if on:
            self.bar.setRange(0, 0)
        self._server_changed()

    # --- gyorsgombok (F2–F10)
    def set_active(self, panel):
        if panel.isHidden() and not self.dual:
            return
        self.active = panel
        for p in (self.local, self.remote):
            p.set_active(p is panel)
        self._panel_changed(panel)

    def other(self):
        return self.remote if self.active is self.local else self.local

    def panel_at(self, obj):
        for p in (self.local, self.remote):
            if obj is p or (isinstance(obj, QWidget) and p.isAncestorOf(obj)):
                return p
        return self.active

    def eventFilter(self, obj, e):
        """Tab a panel listájában: a másik panelre ugrik (a fókusz ott marad, mint a Total Commanderben)."""
        if (e.type() == QEvent.Type.KeyPress and e.key() == Qt.Key.Key_Tab
                and not e.modifiers() & ~Qt.KeyboardModifier.KeypadModifier):
            if not self.dual:
                return super().eventFilter(obj, e)
            dst = self.local if self.panel_at(obj) is self.remote else self.remote
            self.set_active(dst)
            dst.view().setFocus(Qt.FocusReason.TabFocusReason)
            return True
        return super().eventFilter(obj, e)

    def _selected_files(self):
        return [p for p in self.active.selected() if os.path.isfile(p)]

    def view_file(self):
        """F3: a kijelölt fájl megnyitása (az alapértelmezett nézegetővel)."""
        files = self._selected_files()
        if not files:
            self.status.setText("F3: jelölj ki egy fájlt.")
            return
        open_file(files[0])

    def edit_file(self):
        """F4: a kijelölt fájl szerkesztése (Kate, Gedit, Xed… vagy az alapértelmezett program)."""
        files = self._selected_files()
        if not files:
            self.status.setText("F4: jelölj ki egy fájlt.")
            return
        for ed in ("kate", "kwrite", "gnome-text-editor", "gedit", "xed", "mousepad", "pluma"):
            if shutil.which(ed) and QProcess.startDetached(ed, [files[0]]):
                return
        open_file(files[0])

    def transfer(self, move: bool):
        """F5 másolás / F6 áthelyezés: az aktív panel kijelöltjei a másik panel mostani mappájába."""
        if not self.dual:
            self.status.setText("Másoláshoz válts Kétpaneles nézetre: ott látszik, hova kerül.")
            return
        src, dst = self.active, self.other()
        paths = src.selected()
        if not paths:
            self.status.setText(("F6" if move else "F5") + tr(": jelölj ki valamit."))
            return
        if not dst.showing():
            self.status.setText("A másik oldalon nincs megnyitva mappa.")
            return
        verb, new_names = "Áthelyezed" if move else "Átmásolod", {}
        if len(paths) == 1:                            # egy elemnél a neve is látszik, és rögtön át is írható
            ok, new = ask_transfer(self.window(), verb, paths[0], dst.current(), page=self)
            if new:
                new_names[paths[0]] = new
        else:
            names = "\n".join("• " + os.path.basename(p) for p in paths[:8]) + (
                tr(f"\n… és még {len(paths) - 8}") if len(paths) > 8 else "")
            ok = confirm(self.window(), f"{verb} ide: {dst.current()}?\n{names}", default_yes=True, center=self)
        if not ok:
            return
        # a méretet a másoló szál számolja ki (egy nagy távoli mappánál itt megfagyna az ablak)
        self._log((tr("⇢ Áthelyezés") if move else tr("→ Másolás"))
                  + tr(f" ({len(paths)} elem): {src.current()} → {dst.current()}")
                  + "".join(tr(f", új név: {new}") for new in new_names.values()))
        transfer(self.ops, self.window(), paths, dst.current(), move, names=new_names)

    def rename_selected(self):
        """F2: egy kijelölt elem átnevezése; többnél a tömeges átnevezés."""
        paths = self.active.selected() if self.active.showing() else []
        if not paths:
            self.status.setText("F2: jelölj ki valamit.")
        elif len(paths) == 1:
            self.active.rename(paths[0])
        else:
            self.bulk_rename()

    def bulk_rename(self):
        """Shift+F6: az aktív panel kijelöltjeinek átnevezése mintával (pl. fotók sorszámozása)."""
        paths = self.active.selected()
        if not paths:
            self.status.setText("Shift+F6: jelölj ki valamit.")
            return
        from .atnevezes import BulkRenameDialog
        if BulkRenameDialog(paths, self.window()).exec() == QDialog.DialogCode.Accepted:
            self._log(f"✏ Tömeges átnevezés: {len(paths)} elem ({self.active.current()})")

    def make_dir(self):
        """F7: új könyvtár az aktív panelen."""
        if self.active.showing():
            new = self.active.new_folder()
            if new:
                self._log("📁 Új könyvtár: " + new)

    def delete_selected(self):
        """F8: a kijelöltek törlése az aktív panelen (kérdés után)."""
        paths = self.active.selected()
        if not paths:
            self.status.setText("F8: jelölj ki valamit.")
            return
        self._delete(self.active, paths)

    def _delete(self, panel, paths):
        before = [p for p in paths if os.path.lexists(p)]
        panel.delete(paths)
        gone = [p for p in before if not os.path.lexists(p)]
        if gone:
            self._log(tr(f"🗑 Törölve ({len(gone)} elem): ") + ", ".join(os.path.basename(p) for p in gone[:5])
                      + (" …" if len(gone) > 5 else "") + freed_text(panel.freed))

    def open_terminal(self):
        """F9: terminál az aktív panel mappájában."""
        cwd = self.active.current() if self.active.showing() else os.path.expanduser("~")
        for term, args in (("konsole", ["--workdir", cwd]), ("gnome-terminal", [f"--working-directory={cwd}"]),
                           ("xfce4-terminal", [f"--working-directory={cwd}"]),
                           ("mate-terminal", [f"--working-directory={cwd}"]), ("tilix", ["-w", cwd]),
                           ("kitty", ["--directory", cwd]), ("alacritty", ["--working-directory", cwd]),
                           ("x-terminal-emulator", [])):
            if shutil.which(term):
                ok = QProcess.startDetached(term, args, cwd)
                if ok[0] if isinstance(ok, tuple) else ok:
                    return
        self.status.setText("Nem találok terminált (pl. konsole vagy gnome-terminal).")

    def go_home(self):
        """F10: vissza a Kezdőlapra."""
        win = getattr(self.ctrl, "window", None) if self.ctrl is not None else None
        if win is not None and hasattr(win, "select"):
            win.select(win.home_index)

    # --- átvitel (a két panel között, bármelyik irányba)
    def upload(self, paths):
        """A bal oldalról (vagy kívülről ráhúzva) a jobb oldal mostani mappájába."""
        if not paths or not self.remote.showing():
            return
        self._log(f"→ Másolás ({len(paths)} elem) ide: {self.remote.current()}")
        transfer(self.ops, self.window(), paths, self.remote.current(), False)

    def download(self, paths):
        """A jobb oldalról a bal oldal mostani mappájába."""
        if not paths or not self.local.showing():
            return
        self._log(f"← Másolás ({len(paths)} elem) ide: {self.local.current()}")
        transfer(self.ops, self.window(), paths, self.local.current(), False)

    def panes(self) -> list:
        """A látható oldalak a homokhatásnak."""
        return [pane for pane in self._sand_panes if pane.panel.isVisible()]

    def _set_cancellable(self, on):
        self._can_cancel = bool(on)
        self.stop_btn.setVisible(self._can_cancel)

    def _launched(self, _paths, dest, _move):
        self._goes_up = self.uploads.server_at(dest) is not None

        if self._transfer_watch:
            self._transfer_watch.finish(False)
        incoming = any(self._server_of(path) for path in _paths)
        outgoing = bool(self._server_of(dest))
        action = "szerverek között" if incoming and outgoing else "letöltés" if incoming else "feltöltés"
        self._transfer_watch = TransferWatch(action) if incoming or outgoing else None

    def _transfer_stats(self, st):
        if self._transfer_watch:
            self._transfer_watch.progress(int(st.get("done") or 0))
        if not self.transfer_panel.active and st.get("done", 0) >= st.get("total", 0):
            return
        self.transfer_panel.update_stats(st)
        total, done = int(st.get("total") or 0), int(st.get("done") or 0)
        pct = int(done * 100 / total) if total else 0
        dest = os.path.basename(os.path.normpath(st.get("dest") or "")) or "/"
        for panel in (self.local, self.remote):
            if panel.root and os.path.normpath(st.get("dest") or "/") == panel.root:
                dest = place_text(panel.places.currentText()) or dest
        parts = [f"{pct}%"]
        up = self._goes_up
        if st.get("speed", 0) > 0:
            parts.append(human_size(st["speed"]) + "/s")
            if st.get("eta", -1) >= 0 and not up:      # a szerverre ezután még fel is kell érnie: ez az idő félrevezetne
                parts.append(("hátralévő idő: " if self.width() >= 1180 else "még ") + human_time(st["eta"]))
        lead = "Beolvasás a gépre, utána feltöltés:" if up else f"{st.get('verb', 'Másolás')} folyamatban:"
        self.status.setText(f"<b>{lead}</b> {st.get('count', 0)} elem ide: "
                            f"{html.escape(dest)} ({' – '.join(parts)})")
        self.bar.setRange(0, 100)
        self.bar.transferred(done)
        self.bar.active = not self.transfer_panel.paused
        self.bar.setValue(pct)
        self.bar.show()
        self.detail_btn.show()
        self.stop_btn.show()

    def _queue_changed(self, count):
        if count and not self.transfer_panel.active:
            self.status.setText(f"Sorba állítva: {count} művelet vár a most futó után.")

    def _open_dest(self, folder):
        """A Hova hivatkozás: abban a panelben nyitja meg, amelyikbe a másolás megy."""
        if not folder:
            return
        root = self.remote.root
        inside = bool(root) and (folder + os.sep).startswith(root.rstrip(os.sep) + os.sep)
        (self.remote if inside else self.local).go(folder)

    def _progress(self, text):
        if not self.transfer_panel.active:             # másolás közben a _transfer_stats írja ki, részletesebben
            self.status.setText(text)

    def _percent(self, pct):
        if self.transfer_panel.active:
            return
        if pct < 0:
            self.bar.hide()
            return
        self.bar.setRange(0, 100)
        self.bar.setValue(pct)
        self.bar.show()

    def _show_uploads(self):
        """A szerver felé tartó fájlok valódi állása; futó másolás vagy kapcsolódás közben az látszik helyette."""
        states = list(self.uploads.active.values())
        if not states or self.busy or self.transfer_panel.active or self.ops.busy:
            return
        wide = self.width() >= 1180
        self.status.setText("; ".join(f"<b>Feltöltés ide: {html.escape(one.name)}</b> · rclone háttérfolyamat ({html.escape(one.text(wide))})"
                                      for one in states))
        total = sum(one.total for one in states)
        self.bar.setRange(0, 100)
        done = sum(one.done for one in states)
        self.bar.active = True
        self.bar.transferred(done)
        self.bar.setValue(min(99, int(done * 100 / total)) if total else 0)
        self.bar.show()

    def _upload_warning(self, message):
        text = "⚠ " + message
        self._log(text)
        if not (self.busy or self.transfer_panel.active or self.ops.busy):
            self.status.setText(html.escape(text))
            self.bar.hide()

    def _uploaded(self, name, count, size):
        text = f"✅ Feltöltés kész: {name} ({count} fájl, {human_size(size)})"
        self._log(text)
        if self.busy or self.transfer_panel.active or self.ops.busy:
            return
        if not self.uploads.active:
            self.status.setText(html.escape(text))
            self.bar.hide()
        if not self.isVisible() and hasattr(self.ctrl, "notify"):
            self.ctrl.notify("FTP / NAS", text)

    def _done(self, text):
        if self._transfer_watch:
            self._transfer_watch.finish(text.startswith("✅"))
            self._transfer_watch = None
        up, self._goes_up = self._goes_up, False
        if up and text.startswith("✅"):                # az átmeneti tárban már megvan, a szerveren még nincs
            text = "✅ Beolvasva, a feltöltés a háttérben megy tovább"
            self.uploads.watch(True)
        self.transfer_panel.finish(text)
        self.status.setText(text)
        self.bar.hide()
        self.detail_btn.hide()
        self._log(text)
        self.local.refresh()
        self.remote.refresh()

    def _log(self, text):
        self.log.insertItem(0, datetime.now().strftime("%H:%M:%S  ") + tr(text))
        while self.log.count() > LOG_LIMIT:
            self.log.takeItem(self.log.count() - 1)

    def showEvent(self, e):
        super().showEvent(e)
        self._server_changed()
        self._arrange()
        self.uploads.watch(True)
        QTimer.singleShot(1500, self._clouds_again)

    def hideEvent(self, e):
        self.uploads.watch(False)
        super().hideEvent(e)


__all__ = [n for n in list(globals()) if not n.startswith("_")]
