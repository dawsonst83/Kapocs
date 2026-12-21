"""Kezdőlap – „Programok” kártya: a legtöbbet használó programok (CPU, memória, lemez, GPU),
jobb klikkel bezárhatók; a „Mind…” gomb a teljes, rendezhető listát nyitja meg."""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .kezdolap_elemek import *  # noqa: F401,F403
from .folyamatok import ProcessSampler, terminate, fmt_rate, NCPU  # noqa: F401

from PyQt6.QtWidgets import QTreeWidget, QTreeWidgetItem, QHeaderView, QDialog, QSizePolicy  # noqa: E402

TOP_N = 5                # egymás alatti elrendezésben
MAX_ROWS = 25            # a meghajtók mellett: ennyi sor kerül a listába (görgethető)
COLS = ("Program", "CPU", "Memória", "Lemez", "GPU")


class _ProcBridge(QObject):
    done = pyqtSignal(object)

    def emit(self, apps):
        try:
            self.done.emit(apps)
        except RuntimeError:
            pass


class ProcFeed(QObject):
    """Háttérszálon mér (az nvidia-smi akár 1 mp is lehet); egyszerre csak egy mérés fut."""
    updated = pyqtSignal(object)

    def __init__(self, gpu=True, parent=None):
        super().__init__(parent)
        self.sampler = ProcessSampler(gpu=gpu)
        self.busy = False
        self.apps = []
        self.bridge = _ProcBridge()
        self.bridge.done.connect(self._done)

    def request(self):
        if self.busy:
            return
        self.busy = True

        def work():
            try:
                apps = self.sampler.sample()
            except Exception:
                apps = None
            self.bridge.emit(apps)
        threading.Thread(target=work, daemon=True).start()

    def _done(self, apps):
        self.busy = False
        if apps is not None:
            self.apps = apps
            self.updated.emit(apps)


def app_icon(name: str) -> QIcon:
    if name and os.path.isabs(name) and os.path.exists(name):
        return QIcon(name)
    ic = QIcon.fromTheme(name) if name else QIcon()
    return liquid_icon(ic if not ic.isNull() else QIcon.fromTheme("application-x-executable"))


def _cpu_text(a) -> str:
    return f"{a['cpu']:.0f}%" if a["cpu"] >= 0.5 else "0%"


def _gpu_text(a) -> str:
    if a["gpu"] >= 0.5:
        return f"{a['gpu']:.0f}%"
    return "–" if not a["vram"] else "0%"


class _Item(QTreeWidgetItem):
    """Számok szerint rendezhető sor (a megjelenített szöveg helyett az értéket hasonlítja)."""

    def __lt__(self, other):
        col = self.treeWidget().sortColumn() if self.treeWidget() else 0
        a, b = self.data(col, Qt.ItemDataRole.UserRole), other.data(col, Qt.ItemDataRole.UserRole)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return a < b
        return self.text(col).lower() < other.text(col).lower()


def fill_item(it: QTreeWidgetItem, a: dict):
    vals = (a["name"], _cpu_text(a), human_size(a["mem"]), fmt_rate(a["read"] + a["write"]), _gpu_text(a))
    keys = (a["name"].lower(), a["cpu"], a["mem"], a["read"] + a["write"], a["gpu"])
    for c, (v, k) in enumerate(zip(vals, keys)):
        it.setText(c, v)
        it.setData(c, Qt.ItemDataRole.UserRole, k)
        if c:
            it.setTextAlignment(c, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    if a.get("rss", a["mem"]) != a["mem"]:
        it.setToolTip(2, f"Arányos memória (PSS, ahol mérhető): {human_size(a['mem'])}\n"
                         f"Összesített RSS megosztott lapokkal: {human_size(a['rss'])}")
    else:
        it.setToolTip(2, "")
    it.setIcon(0, app_icon(a["icon"]))
    it.setData(0, Qt.ItemDataRole.UserRole + 1, a)
    vram = f"\nVideómemória: {human_size(a['vram'])}" if a["vram"] else ""
    it.setToolTip(0, f"{a['name']}\n{len(a['pids'])} folyamat · {a['cores']:.2f} mag\n"
                     f"Lemez: olvas {fmt_rate(a['read'])}, ír {fmt_rate(a['write'])}{vram}")


class _Tree(QTreeWidget):
    """Kicsi az alapmérete: a magasságot a kártya elrendezése adja (a meghajtók mellett kinyúlik)."""

    def sizeHint(self):
        return QSize(420, 28 + 26 * 3)


def make_tree(parent=None, show_gpu=True) -> QTreeWidget:
    t = _Tree(parent)
    t.setColumnCount(len(COLS))
    t.setHeaderLabels(list(COLS))
    t.setRootIsDecorated(False)
    t.setUniformRowHeights(True)
    t.setIconSize(QSize(18, 18))
    t.setFrameShape(QFrame.Shape.NoFrame)
    t.setSelectionMode(QTreeWidget.SelectionMode.SingleSelection)
    t.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    h = t.header()
    h.setStretchLastSection(False)
    h.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    for c in range(1, len(COLS)):
        h.setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
        t.setColumnWidth(c, 92)
        t.headerItem().setTextAlignment(c, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    t.setColumnHidden(4, not show_gpu)
    t.setStyleSheet("QTreeWidget { background: transparent; } QHeaderView { background: transparent; } "
                    "QHeaderView::section { background: transparent; border: 0; padding: 2px 4px; "
                    "color: palette(placeholder-text); } QTreeWidget::item { padding: 3px 0; }")
    return t


def stop_app(parent, a: dict, force=False, notify=None):
    own = os.getpid() in a["pids"]
    how = "Kényszerített leállítás" if force else "Bezárás"
    text = (f"{how}: {a['name']} ({len(a['pids'])} folyamat)?\n\n"
            + ("A nem mentett munka elveszhet.\n" if force else
               "A program úgy záródik be, mintha kilépnél belőle.\n")
            + ("\nEz maga a Kapocs – ő is bezárul." if own else ""))
    if not confirm(parent, text):
        return
    pids = sorted(a["pids"], key=lambda p: p == os.getpid())   # a Kapocs (ha benne van) a végén
    n = terminate(pids, force)
    if notify and not n:
        notify("Nem sikerült leállítani", a["name"])


def tree_menu(tree: QTreeWidget, pos, notify=None):
    it = tree.itemAt(pos)
    if it is None:
        return
    a = it.data(0, Qt.ItemDataRole.UserRole + 1)
    if not a:
        return
    m = QMenu(tree)
    m.addAction("Bezárás", lambda: stop_app(tree.window(), a, False, notify))
    m.addAction("Kényszerített leállítás", lambda: stop_app(tree.window(), a, True, notify))
    m.addSeparator()
    pids = ", ".join(str(p) for p in sorted(a["pids"])[:12]) + (" …" if len(a["pids"]) > 12 else "")
    info = m.addAction(f"Folyamatok (PID): {pids}")
    info.setEnabled(False)
    m.exec(tree.viewport().mapToGlobal(pos))


class ProgramsCard(HCard):
    def __init__(self, page, feed: ProcFeed, show_gpu=True):
        super().__init__("Programok", "list")
        self.page, self.feed, self.show_gpu = page, feed, show_gpu
        self.side.setText("a legtöbbet használók")
        self.tree = make_tree(self, show_gpu)
        self.tree.setSortingEnabled(False)
        self.fill = False
        self.tree.setFixedHeight(28 + 26 * TOP_N)
        self.tree.customContextMenuRequested.connect(
            lambda pos: tree_menu(self.tree, pos, self._notify))
        self.lay.addWidget(self.tree, 1)                 # a többlet magasság a listáé
        row = QHBoxLayout()
        hint = QLabel("Jobb klikk egy programon: bezárás.")
        hint.setProperty("muted", True)
        row.addWidget(hint, 1)
        more = QPushButton("Mind…")
        more.clicked.connect(self.show_all)
        row.addWidget(more)
        self.lay.addLayout(row)
        self.dialog = None
        feed.updated.connect(self.update_list)

    def _notify(self, title, body):
        self.page.ctrl._notify(title, body, self.page.ctrl.app_icon, 5000)

    def set_fill(self, fill: bool):
        """fill: a kártya kitölti a rendelkezésre álló magasságot (a meghajtók mellett), és annyi
        programot mutat, amennyi kifér; különben 5 sor, rögzített magassággal."""
        if fill == self.fill:
            return
        self.fill = fill
        if fill:
            self.tree.setMinimumHeight(28 + 26 * 3)
            self.tree.setMaximumHeight(16777215)
            self.tree.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        else:
            self.tree.setFixedHeight(28 + 26 * TOP_N)
            self.tree.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.update_list(self.feed.apps)

    def rows(self) -> int:
        return MAX_ROWS if self.fill else TOP_N

    def update_list(self, apps):
        top = apps[:self.rows()]
        while self.tree.topLevelItemCount() > len(top):
            self.tree.takeTopLevelItem(self.tree.topLevelItemCount() - 1)
        for i, a in enumerate(top):
            it = self.tree.topLevelItem(i)
            if it is None:
                it = _Item(self.tree)
            fill_item(it, a)
        n = len(apps)
        cpu = sum(a["cpu"] for a in apps)
        self.side.setText(f"{n} program · összesen {cpu:.0f}% CPU")

    def show_all(self):
        if self.dialog is None or sip.isdeleted(self.dialog):
            self.dialog = ProgramsDialog(self.window(), self.feed, self.show_gpu, self._notify)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()


class ProgramsDialog(QDialog):
    def __init__(self, parent, feed: ProcFeed, show_gpu=True, notify=None):
        super().__init__(parent)
        self.feed = feed
        self.setWindowTitle(f"Programok – {APP_NAME}")
        self.resize(760, 560)
        lay = QVBoxLayout(self)
        self.info = QLabel()
        self.info.setProperty("muted", True)
        lay.addWidget(self.info)
        self.tree = make_tree(self, show_gpu)
        self.tree.setStyleSheet("")
        self.tree.setFrameShape(QFrame.Shape.StyledPanel)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(1, Qt.SortOrder.DescendingOrder)
        self.tree.customContextMenuRequested.connect(lambda pos: tree_menu(self.tree, pos, notify))
        lay.addWidget(self.tree, 1)
        hint = QLabel(f"A CPU a gép egészéhez mérve ({NCPU} szál = 100%). Jobb klikk: bezárás vagy kényszerített "
                      "leállítás. Csak a saját programjaid látszanak (a rendszeréi nem).")
        hint.setWordWrap(True)
        hint.setProperty("muted", True)
        lay.addWidget(hint)
        self.items = {}
        self.timer = QTimer(self, interval=2000)
        self.timer.timeout.connect(feed.request)
        feed.updated.connect(self.update_list)
        self.update_list(feed.apps)

    def showEvent(self, e):
        super().showEvent(e)
        self.timer.start()
        self.feed.request()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.timer.stop()

    def update_list(self, apps):
        if sip.isdeleted(self):
            return
        sel = self.tree.currentItem()
        sel_key = sel.data(0, Qt.ItemDataRole.UserRole + 1)["key"] if sel else None
        self.tree.setSortingEnabled(False)
        keys = set()
        for a in apps:
            keys.add(a["key"])
            it = self.items.get(a["key"])
            if it is None:
                it = self.items[a["key"]] = _Item(self.tree)
            fill_item(it, a)
        for k in [k for k in self.items if k not in keys]:
            it = self.items.pop(k)
            self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(it))
        self.tree.setSortingEnabled(True)
        if sel_key in self.items:
            self.tree.setCurrentItem(self.items[sel_key])
        self.info.setText(f"{len(apps)} program · CPU összesen {sum(a['cpu'] for a in apps):.0f}% · "
                          f"memória {human_size(sum(a['mem'] for a in apps))}")


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
