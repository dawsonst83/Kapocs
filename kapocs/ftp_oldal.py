"""FTP / NAS oldal: kétpaneles, FileZilla-szerű nézet – bal oldalt a gép, jobb oldalt a szerver.

A szervert az ftp.py csatolja helyi mappaként (rclone), így a másolás a fájlkezelő megszokott
másolójával (FileOps) megy: százalékkal, sebességgel, megszakíthatóan. Feltöltés és letöltés:
áthúzással a két panel között, a középső nyilakkal, vagy jobb klikkre.
"""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .fajlkezelo import FileOps, HuFileModel, ask_name, move_to_trash  # noqa: F401
from .utkozes import FolderDrop, transfer
from .atvitel import TransferPanel
from .meghajtok import Drive, usable_drives, HOME_KEY
from .ftp import *  # noqa: F401,F403
from .halozati import reachable  # noqa: E402
from .ebresztes import learn as learn_mac, mac_for, wake as wake_host  # noqa: E402

from PyQt6.QtWidgets import QSplitter, QComboBox, QStackedWidget  # noqa: E402
from PyQt6.QtCore import QDir, QEvent  # noqa: E402

FTP_COLOR = "#475569"
LOG_LIMIT = 200


def ftp_drives() -> list:
    """A csatolt FTP / SFTP szerverek meghajtóként (a bal sávba és a fájlkezelőbe)."""
    out = []
    for s in load_servers():
        if is_mounted(s):
            d = Drive("ftp:" + s["id"], mount_point(s), s["name"], True, network=s["host"])
            d.ftp = s["id"]
            out.append(d)
    return out


# ---------------------------------------------------------------- egy panel
class DropTree(QTreeView):
    """Fájllista, amire a másik panelből (vagy bárhonnan) fájlokat lehet húzni."""
    dropped = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)

    @staticmethod
    def _paths(md):
        return [u.toLocalFile() for u in md.urls() if u.isLocalFile()] if md.hasUrls() else []

    def dragEnterEvent(self, e):
        if self._paths(e.mimeData()) and e.source() is not self:
            e.setDropAction(Qt.DropAction.CopyAction)
            e.accept()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        if self._paths(e.mimeData()) and e.source() is not self:
            e.setDropAction(Qt.DropAction.CopyAction)
            e.accept()
        else:
            e.ignore()

    def dropEvent(self, e):
        paths = self._paths(e.mimeData())
        if paths:
            e.setDropAction(Qt.DropAction.CopyAction)
            e.accept()
            self.dropped.emit(paths)


PHONE_MARK = "kdc:"                       # a helylistában: még nem csatolt telefon
PHONE_WAIT_S = 20


class FilePanel(QFrame):
    """Egy oldal: fejléc, útvonal, fel / frissítés / új mappa, és a fájllista."""
    dropped = pyqtSignal(list)            # ide húzott fájlok
    into_folder = pyqtSignal(list, str, bool)   # a panel saját elemei egy mappájára húzva (áthelyezés-e)
    activated = pyqtSignal(object)        # a panel lett az aktív (kattintás / fókusz)
    send = pyqtSignal(list)               # a kijelöltek másolása a másik oldalra
    phone_wanted = pyqtSignal(str)        # egy még nem csatolt telefont választottak (KDE Connect)

    def __init__(self, title: str, send_label: str, parent=None):
        super().__init__(parent)
        card_frame(self)
        self.root = ""                    # ennél feljebb nem lehet lépni (a szerver gyökere)
        self.send_label = send_label
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)
        head = QHBoxLayout()
        self.title = QLabel(f"<b>{title}</b>")
        head.addWidget(self.title, 1)
        self.places = QComboBox()
        self.places.setToolTip("Melyik meghajtó, mappa vagy szerver legyen ezen az oldalon")
        self.places.setMinimumWidth(180)
        self.places.activated.connect(self._place_chosen)
        head.addWidget(self.places)
        lay.addLayout(head)
        self._place_list = []
        bar = QHBoxLayout()

        def tb(icon, tip, fn):
            b = QToolButton()
            b.setIcon(lucide_icon(icon, "#3B4350"))
            b.setIconSize(QSize(18, 18))
            b.setToolTip(tip)
            b.setAutoRaise(True)
            b.clicked.connect(fn)
            bar.addWidget(b)
            return b
        self.up_btn = tb("arrow-up", "Fel egy szintet", self.up)
        self.path = QLineEdit()
        self.path.returnPressed.connect(lambda: self.go(os.path.expanduser(self.path.text().strip())))
        bar.addWidget(self.path, 1)
        tb("refresh-cw", "Frissítés", self.refresh)
        tb("folder-plus", "Új mappa", self.new_folder)
        lay.addLayout(bar)
        self.model = HuFileModel(self)
        self.model.setReadOnly(True)
        self.model.setFilter(QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot | QDir.Filter.AllDirs)
        self.tree = DropTree()
        self.tree.setModel(self.model)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.tree.setRootIsDecorated(False)
        self.tree.setItemsExpandable(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.doubleClicked.connect(self._activated)
        self.tree.installEventFilter(self)
        self.tree.viewport().installEventFilter(self)
        self.tree.dropped.connect(self.dropped)
        self.folder_drop = FolderDrop(self.tree, self.model, lambda *args: self.into_folder.emit(*args))
        hdr = self.tree.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, hdr.ResizeMode.Stretch)
        hdr.resizeSection(1, 90)
        self.tree.hideColumn(2)
        hdr.resizeSection(3, 130)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.tree)
        self.empty = QLabel()
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        self.empty.setStyleSheet("color: palette(placeholder-text);")
        self.stack.addWidget(self.empty)
        lay.addWidget(self.stack, 1)
        self.history = []
        self.future = []
        self.show_message("")                          # amíg nincs kiválasztott mappa

    def eventFilter(self, obj, e):
        if e.type() in (QEvent.Type.FocusIn, QEvent.Type.MouseButtonPress):
            self.activated.emit(self)
        return False

    def set_active(self, on: bool):
        self.setProperty("activePanel", on)
        self.title.setStyleSheet("color: #2563EB;" if on else "")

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
        self.set_root(root)
        self.go(path)

    def _place_chosen(self, i):
        if 0 <= i < len(self._place_list):
            _n, path, root = self._place_list[i]
            if path.startswith(PHONE_MARK):             # a telefont előbb csatolni kell
                self._sync_place()
                self.phone_wanted.emit(path[len(PHONE_MARK):])
                return
            self.open_place(path, root)

    # --- navigáció
    def current(self) -> str:
        return self.model.rootPath()

    def set_root(self, root: str):
        self.root = os.path.normpath(root) if root else ""

    def showing(self) -> bool:
        """Látszik-e egy mappa (nem üzenet)."""
        return self.stack.currentWidget() is self.tree and bool(self.current())

    def show_message(self, text: str):
        self.empty.setText(text)
        self.stack.setCurrentWidget(self.empty)
        self.path.setEnabled(False)

    def go(self, path: str, remember: bool = True):
        path = os.path.normpath(path or "")
        if not os.path.isdir(path):
            return False
        if self.root and not (path == self.root or path.startswith(self.root + os.sep)):
            path = self.root
        prev = self.current() if self.showing() else ""
        if remember and prev and path != prev:
            self.history.append((prev, self.root))
            self.future.clear()
        self.stack.setCurrentWidget(self.tree)
        self.path.setEnabled(True)
        idx = self.model.setRootPath(path)
        self.tree.setRootIndex(idx)
        self.path.setText(path)
        self.up_btn.setEnabled(path != (self.root or "/"))
        self._sync_place()
        return True

    def back(self):
        if not self.history:
            return False
        if self.showing():
            self.future.append((self.current(), self.root))
        path, root = self.history.pop()
        self.set_root(root)
        return self.go(path, remember=False)

    def forward(self):
        if not self.future:
            return False
        if self.showing():
            self.history.append((self.current(), self.root))
        path, root = self.future.pop()
        self.set_root(root)
        return self.go(path, remember=False)

    def up(self):
        cur = self.current()
        if cur and cur != (self.root or "/"):
            self.go(os.path.dirname(cur))

    def refresh(self):
        cur = self.current()
        if cur and self.stack.currentWidget() is self.tree:
            self.model.setRootPath("")
            self.go(cur)

    def _activated(self, idx):
        p = self.model.filePath(idx)
        if os.path.isdir(p):
            self.go(p)
        else:
            open_file(p)

    def selected(self) -> list:
        rows = self.tree.selectionModel().selectedRows(0) if self.tree.selectionModel() else []
        return [self.model.filePath(i) for i in rows]

    # --- műveletek
    def new_folder(self):
        """Új mappa; visszaadja az útját (vagy None-t)."""
        cur = self.current()
        if not cur or self.stack.currentWidget() is not self.tree:
            return None
        name, ok = ask_name(self.window(), "Új mappa", "A mappa neve:", "Új mappa")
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
        name, ok = ask_name(self.window(), "Átnevezés", "Az új név:", old, stem_only=os.path.isfile(path))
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
        if not confirm(self.window(), f"Véglegesen törlöd?\n{names}{more}\n\nEz nem vonható vissza."):
            return
        bad = 0
        for p in paths:
            try:
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p)
                else:
                    os.remove(p)
            except OSError:
                bad += 1
        if bad:
            QMessageBox.warning(self, APP_NAME, f"{bad} elemet nem sikerült törölni.")

    def _menu(self, pos):
        idx = self.tree.indexAt(pos)
        if idx.isValid() and not self.tree.selectionModel().isSelected(idx):
            self.tree.setCurrentIndex(idx)
        sel = self.selected() if idx.isValid() else []
        m = QMenu(self)
        if sel:
            m.addAction(lucide_icon("arrow-right" if "→" in self.send_label else "arrow-left",
                                    "#3B4350"), self.send_label, lambda: self.send.emit(sel))
            m.addSeparator()
            if len(sel) == 1:
                m.addAction("Megnyitás", lambda: self._activated(self.model.index(sel[0])))
                m.addAction("Átnevezés…", lambda: self.rename(sel[0]))
            m.addAction("Törlés…", lambda: self.delete(sel))
            m.addSeparator()
        m.addAction("Új mappa…", self.new_folder)
        m.addAction("Frissítés", self.refresh)
        m.exec(self.tree.viewport().mapToGlobal(pos))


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
        if not self.remember.isChecked():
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


# ---------------------------------------------------------------- az oldal
class FtpPage(QWidget):
    changed = pyqtSignal()                 # kapcsolódás / bontás: a bal sáv meghajtói frissüljenek

    def __init__(self, ctrl, parent=None, servers_file: str = None, mount_root: str = None):
        super().__init__(parent)
        self.ctrl = ctrl
        self.servers_file, self.mount_root = servers_file, mount_root
        self.servers = load_servers(servers_file)
        self.busy = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 16)
        lay.setSpacing(10)
        page_header("🗄 FTP / NAS",
                    "Kétpaneles nézet, mint a FileZillában: bal oldalt a géped, jobb oldalt a szerver (pl. a NAS vagy a "
                    "routerbe dugott USB-s meghajtó). "
                    "A panelek fölötti listából bármelyik meghajtót választhatod, így két meghajtó között is "
                    "másolhatsz – a KDE Connecttel párosított telefonod is ott van. "
                    "Húzd át a fájlokat, vagy használd a nyilakat.", lay)
        top = QHBoxLayout()
        top.addWidget(QLabel("Szerver:"))
        self.combo = QComboBox()
        self.combo.setMinimumWidth(220)
        self.combo.currentIndexChanged.connect(self._server_changed)
        top.addWidget(self.combo)
        self.connect_btn = QPushButton("Csatlakozás")
        self.connect_btn.clicked.connect(self.connect_server)
        top.addWidget(self.connect_btn)
        self.disconnect_btn = QPushButton("Bontás")
        self.disconnect_btn.clicked.connect(self.disconnect_server)
        top.addWidget(self.disconnect_btn)
        top.addSpacing(12)
        b = QPushButton("＋ Új szerver…")
        b.clicked.connect(self.add_server)
        top.addWidget(b)
        self.edit_btn = QPushButton("Szerkesztés…")
        self.edit_btn.clicked.connect(self.edit_server)
        top.addWidget(self.edit_btn)
        self.del_btn = QPushButton("Törlés")
        self.del_btn.clicked.connect(self.remove_server)
        top.addWidget(self.del_btn)
        top.addStretch(1)
        lay.addLayout(top)

        split = QSplitter(Qt.Orientation.Horizontal)
        self.local = FilePanel("Bal oldal", "Másolás a jobb oldalra →")
        mid = QWidget()
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(4, 0, 4, 0)
        ml.addStretch(1)
        self.up_btn = QPushButton("→")
        self.up_btn.setToolTip("A bal oldalon kijelöltek másolása a jobb oldalra (pl. feltöltés a szerverre)")
        self.up_btn.clicked.connect(lambda: self.upload(self.local.selected()))
        self.down_btn = QPushButton("←")
        self.down_btn.setToolTip("A jobb oldalon kijelöltek másolása a bal oldalra (pl. letöltés a gépre)")
        self.down_btn.clicked.connect(lambda: self.download(self.remote.selected()))
        for b in (self.up_btn, self.down_btn):
            b.setFixedWidth(44)
            f = b.font()
            f.setPointSizeF(f.pointSizeF() * 1.3)
            b.setFont(f)
            ml.addWidget(b)
        ml.addStretch(1)
        self.remote = FilePanel("Jobb oldal", "← Másolás a bal oldalra")
        split.addWidget(self.local)
        split.addWidget(mid)
        split.addWidget(self.remote)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(2, 1)
        split.setCollapsible(1, False)
        lay.addWidget(split, 1)
        self.local.send.connect(self.upload)
        self.remote.send.connect(self.download)
        self.remote.dropped.connect(self.upload)
        self.local.dropped.connect(self.download)
        for panel in (self.local, self.remote):
            panel.phone_wanted.connect(lambda did, p=panel: self.mount_phone(p, did))

        # Total Commander-szerű gyorsgombok (F3–F10); az aktív panelre vonatkoznak, a cél a másik panel
        self.active = self.local
        for pnl in (self.local, self.remote):
            pnl.activated.connect(self.set_active)
        self.local.set_active(True)
        fbar = QHBoxLayout()
        fbar.setSpacing(4)
        self.fkeys = {}
        for key, label, fn in (("F3", "Nézet", self.view_file), ("F4", "Szerkesztés", self.edit_file),
                               ("F5", "Másolás", lambda: self.transfer(False)),
                               ("F6", "Áthelyezés", lambda: self.transfer(True)),
                               ("F7", "Könyvtár", self.make_dir), ("F8", "Törlés", self.delete_selected),
                               ("F9", "Terminál", self.open_terminal), ("F10", "Főoldal", self.go_home)):
            b = QPushButton(f"{key} {label}")
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)                  # a fókusz a panelen marad
            b.clicked.connect(fn)
            fbar.addWidget(b, 1)
            self.fkeys[key] = b
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)
        for pnl in (self.local, self.remote):        # Tab: a másik panelre (mint a Total Commanderben)
            pnl.tree.installEventFilter(self)
        sc = QShortcut(QKeySequence("Shift+F6"), self)  # tömeges átnevezés az aktív panelen
        sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        sc.activated.connect(self.bulk_rename)
        lay.addLayout(fbar)

        # alul: állapot, folyamatjelző, napló (mint a FileZilla átviteli sora)
        st = QHBoxLayout()
        self.status = QLabel()
        self.status.setStyleSheet("color: palette(placeholder-text);")
        st.addWidget(self.status, 1)
        self.bar = QProgressBar()
        self.bar.setFixedWidth(220)
        self.bar.setTextVisible(False)
        self.bar.hide()
        st.addWidget(self.bar)
        self.stop_btn = QPushButton("Mégse")
        self.stop_btn.hide()
        st.addWidget(self.stop_btn)
        lay.addLayout(st)
        self.log = QListWidget()
        self.log.setMaximumHeight(130)
        self.log.setToolTip("A másolások, áthelyezések, törlések és kapcsolatok naplója")
        lay.addWidget(self.log)

        self.ops = FileOps(self)
        self.ops.sig_progress.connect(self.status.setText)
        self.ops.sig_percent.connect(self._percent)
        self.ops.sig_done.connect(self._done)
        self._can_cancel = False
        self.ops.sig_cancellable.connect(self._set_cancellable)
        self.ops.sig_stats.connect(self._transfer_stats)
        # ugyanaz a kis ablak, mint a fájlkezelőben
        self.transfer_panel = TransferPanel(self, may_show=lambda: not getattr(ctrl, "locked", False),
                                            use_strip=not getattr(ctrl, "desktop_area", None))
        self.transfer_panel.bind(self.ops)
        self.ops.sig_queue.connect(self._queue_changed)
        if hasattr(ctrl, "notify"):
            self.transfer_panel.finished_hidden.connect(lambda text: ctrl.notify("FTP / NAS", text))
        self.transfer_panel.open_dest.connect(self._open_dest)
        lay.insertWidget(lay.indexOf(self.log), self.transfer_panel.strip)
        self.stop_btn.clicked.connect(self.ops.cancel)
        for side in (self.local, self.remote):
            side.into_folder.connect(
                lambda paths, dest, move: transfer(self.ops, self.window(), paths, dest, move))

        self.local.go(os.path.expanduser("~"))
        self._fill_combo()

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

    def _mounted(self, s) -> bool:
        return bool(s) and is_mounted(s, root=self.mount_root)

    def _server_changed(self, *_):
        s = self.server()
        has = s is not None
        on = self._mounted(s)
        for b in (self.edit_btn, self.del_btn):
            b.setEnabled(has and not self.busy)
        self.connect_btn.setEnabled(has and not on and not self.busy)
        self.disconnect_btn.setEnabled(on and not self.busy)
        self.refresh_places()
        for panel in (self.local, self.remote):              # egy már nem elérhető szerver mappája
            if panel.showing() and not os.path.isdir(panel.current()):
                panel.open_place(os.path.expanduser("~"))
        if not self.remote.showing():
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

    def places(self) -> list:
        """A választható helyek: saját mappa, a csatolt meghajtók, a csatlakoztatott szerverek."""
        home = os.path.expanduser("~")
        out = [("💻 Saját mappa", home, "")]
        try:
            drives = usable_drives()
        except Exception:                                      # noqa: BLE001
            drives = []
        mps = {mount_point(s, self.mount_root) for s in self.servers}
        for d in drives:
            if d.key == HOME_KEY or d.path in mps:
                continue
            out.append(("🖴 " + ("Rendszer (/)" if d.path == "/" else d.label), d.path, ""))
        for s in self.servers:
            if self._mounted(s):
                mp = mount_point(s, self.mount_root)
                out.append((f"🗄 {s['name']} ({s['proto'].upper()})", mp, mp))
        out += self.phone_places()
        return out

    def phone_places(self) -> list:
        """A KDE Connecttel párosított telefonok: a csatoltak a belső tárhelyükkel, a többi
        „csatolás” jelöléssel (kiválasztáskor csatolja)."""
        kdc = getattr(self.ctrl, "kdc", None) if self.ctrl is not None else None
        if kdc is None:
            return []
        out = []
        try:
            for did, name in kdc.sftp_devices():
                st = kdc.sftp_status(did)
                if st["mounted"] and st["point"] and os.path.isdir(st["point"]):
                    out.append((f"📱 {name}", self._phone_start(st), st["point"]))
                else:
                    out.append((f"📱 {name} – csatolás…", PHONE_MARK + did, ""))
        except Exception:                                      # noqa: BLE001 – a D-Bus hibája ne vigye el az oldalt
            return out
        return out

    @staticmethod
    def _phone_start(st) -> str:
        dirs = [p for p in st["dirs"] if os.path.isdir(p)]
        return dirs[0] if dirs else st["point"]            # a belső tárhely (nem a csatolás gyökere)

    def mount_phone(self, panel, did):
        """A telefon fájljainak csatolása (KDE Connect SFTP), és ha kész, megnyitása a panelen."""
        kdc = getattr(self.ctrl, "kdc", None)
        if kdc is None or self.busy:
            return
        kdc.sftp_mount(did)
        self._set_busy(True, "A telefon fájljainak csatolása…")
        self._phone_job = (panel, did, time.monotonic() + PHONE_WAIT_S)
        if not hasattr(self, "_phone_timer"):
            self._phone_timer = QTimer(self)
            self._phone_timer.setInterval(500)
            self._phone_timer.timeout.connect(self._phone_poll)
        self._phone_timer.start()

    def _phone_poll(self):
        panel, did, deadline = self._phone_job
        st = self.ctrl.kdc.sftp_status(did)
        if st["mounted"] and st["point"] and os.path.isdir(st["point"]):
            self._phone_timer.stop()
            self._set_busy(False)
            self.refresh_places()
            panel.open_place(self._phone_start(st), st["point"])
            self._log("📱 Telefon csatolva: " + st["point"])
        elif time.monotonic() > deadline:
            self._phone_timer.stop()
            self._set_busy(False)
            QMessageBox.warning(self, APP_NAME, "Nem sikerült elérni a telefon fájljait."
                                + (f"\n\n{st['error']}" if st.get("error") else
                                   "\n\nEngedélyezd a telefonon a KDE Connect appban a "
                                   "„Fájlrendszer megosztása” bővítményt."))

    def refresh_places(self):
        pl = self.places()
        self.local.set_places(pl)
        self.remote.set_places(pl)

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
            if not ftp_available():
                QMessageBox.information(self, APP_NAME, "Az FTP / SFTP-hez telepíteni kell:\n\n"
                                        + ftp_install_hint())
                return None
            try:
                s["secret"] = obscure(dlg.password)
            except (OSError, subprocess.SubprocessError) as e:
                QMessageBox.warning(self, APP_NAME, f"A jelszót nem sikerült elmenteni: {e}")
                return None
        if old is None:
            self.servers.append(s)
        else:
            self.servers[self.servers.index(old)] = s
        self._store()
        self._fill_combo(s["id"])
        return s

    def add_server(self):
        dlg = ServerDialog(self.window())
        if dlg.exec() == QDialog.DialogCode.Accepted:
            s = self._apply_dialog(dlg)
            if s is not None:
                self.connect_server(password=dlg.password or None)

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
                                                   "(A szerveren lévő fájlokhoz nem nyúl.)"):
            return
        if self._mounted(s):
            err = unmount(s, self.mount_root)
            if err:
                QMessageBox.warning(self, APP_NAME, err)
                return
        self.servers.remove(s)
        self._store()
        self._fill_combo()
        self.changed.emit()

    # --- kapcsolat
    def connect_server(self, *_args, password=None):
        s = self.server()
        if s is None or self.busy:
            return
        if not ftp_available():
            QMessageBox.information(self, APP_NAME, "Az FTP / SFTP-hez telepíteni kell:\n\n" + ftp_install_hint()
                                    + "\n\nUtána indítsd újra a Kapocsot.")
            return
        if not s.get("secret") and not password and s.get("user"):
            pw, ok = QInputDialog.getText(self.window(), s["name"], f"{s['user']}@{s['host']} jelszava:",
                                          QLineEdit.EchoMode.Password)
            if not ok:
                return
            password = pw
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
            if not err:
                try:
                    learn_mac(s["host"])         # a MAC-cím a későbbi felébresztéshez (Wake-on-LAN)
                except Exception:                # noqa: BLE001
                    pass
            return err
        job.start(run)

    def _connected(self, s, err, job, password=None, woke=False):
        job.deleteLater()
        self._set_busy(False)
        if err and not woke and mac_for(s["host"]) and not reachable(s["host"], s["port"]):
            self._log(f"⚠ {s['name']}: {err}")
            if confirm(self.window(), f"{s['name']} ({s['host']}) nem válaszol – lehet, hogy alszik vagy ki "
                                      "van kapcsolva.\n\nFelébresszem (Wake-on-LAN), és utána csatlakozzak? "
                                      "Az indulás egy-két percig is eltarthat."):
                self._start_mount(s, password, wake=True)
                return
        if err:
            self._log(f"⚠ {s['name']}: {err}")
            QMessageBox.warning(self, APP_NAME, f"{s['name']}: {err}")
        else:
            self._log(f"✅ Kapcsolódva: {s['name']} ({s['proto'].upper()} · {s['host']})")
            mp = mount_point(s, self.mount_root)
            self.remote.open_place(mp, mp)
        self._server_changed()
        self.changed.emit()

    def disconnect_server(self):
        s = self.server()
        if s is None or self.busy:
            return
        mp = os.path.normpath(mount_point(s, self.mount_root))
        for panel in (self.local, self.remote):              # ne a lecsatolt mappában álljon
            cur = panel.current()
            if cur and (cur == mp or cur.startswith(mp + os.sep)):
                panel.set_root("")
                panel.show_message("")
                panel.model.setRootPath("")
        # a háttérben: egy lekapcsolt NAS-nál vagy ürülő írási puffernél a fusermount sokáig tarthat
        self._set_busy(True, f"Kapcsolat bontása: {s['name']}…")
        job = _MountJob(self)
        job.done.connect(lambda err, s=s, job=job: self._disconnected(s, err, job))
        root = self.mount_root
        job.start(lambda: unmount(s, root))

    def _disconnected(self, s, err, job):
        job.deleteLater()
        self._set_busy(False)
        if err:
            QMessageBox.warning(self, APP_NAME, err)
        else:
            self._log(f"Kapcsolat bontva: {s['name']}")
        self._server_changed()
        self.changed.emit()

    def _set_busy(self, on, text=""):
        self.busy = on
        self.status.setText(text)
        self.bar.setVisible(on)
        if on:
            self.bar.setRange(0, 0)
        self._server_changed()

    # --- gyorsgombok (F3–F10)
    def set_active(self, panel):
        self.active = panel
        for p in (self.local, self.remote):
            p.set_active(p is panel)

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
            dst = self.other() if obj is self.active.tree else (
                self.local if obj is self.remote.tree else self.remote)
            self.set_active(dst)
            dst.tree.setFocus(Qt.FocusReason.TabFocusReason)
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
        src, dst = self.active, self.other()
        paths = src.selected()
        if not paths:
            self.status.setText(("F6" if move else "F5") + ": jelölj ki valamit.")
            return
        if not dst.showing():
            self.status.setText("A másik oldalon nincs megnyitva mappa.")
            return
        verb = "Áthelyezed" if move else "Átmásolod"
        names = "\n".join("• " + os.path.basename(p) for p in paths[:8]) + (
            f"\n… és még {len(paths) - 8}" if len(paths) > 8 else "")
        if not confirm(self.window(), f"{verb} ide: {dst.current()}?\n{names}"):
            return
        # a méretet a másoló szál számolja ki (egy nagy távoli mappánál itt megfagyna az ablak)
        self._log(("⇢ Áthelyezés" if move else "→ Másolás")
                  + f" ({len(paths)} elem): {src.current()} → {dst.current()}")
        transfer(self.ops, self.window(), paths, dst.current(), move)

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
        before = [p for p in paths if os.path.lexists(p)]
        self.active.delete(paths)
        gone = [p for p in before if not os.path.lexists(p)]
        if gone:
            self._log(f"🗑 Törölve ({len(gone)} elem): " + ", ".join(os.path.basename(p) for p in gone[:5])
                      + (" …" if len(gone) > 5 else ""))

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

    def _set_cancellable(self, on):
        self._can_cancel = bool(on)
        self.stop_btn.setVisible(self._can_cancel and not self.transfer_panel.active)

    def _transfer_stats(self, st):
        if not self.transfer_panel.active and st.get("done", 0) >= st.get("total", 0):
            return
        self.transfer_panel.update_stats(st)
        self.bar.hide()
        self.stop_btn.hide()

    def _queue_changed(self, count):
        if count and not self.transfer_panel.active:
            self.status.setText(f"Sorba állítva: {count} művelet vár a most futó után.")

    def _open_dest(self, folder):
        """A Hova hivatkozás: abban a panelben nyitja meg, amelyikbe a másolás megy."""
        if not folder or not os.path.isdir(folder):
            return
        root = self.remote.root
        inside = bool(root) and (folder + os.sep).startswith(root.rstrip(os.sep) + os.sep)
        (self.remote if inside else self.local).go(folder)

    def _percent(self, pct):
        if self.transfer_panel.active:
            return
        if pct < 0:
            self.bar.hide()
            return
        self.bar.setRange(0, 100)
        self.bar.setValue(pct)
        self.bar.show()

    def _done(self, text):
        self.transfer_panel.finish(text)
        self.status.setText(text)
        self.bar.hide()
        self._log(text)
        self.local.refresh()
        self.remote.refresh()

    def _log(self, text):
        self.log.insertItem(0, datetime.now().strftime("%H:%M:%S  ") + text)
        while self.log.count() > LOG_LIMIT:
            self.log.takeItem(self.log.count() - 1)

    def showEvent(self, e):
        super().showEvent(e)
        self._server_changed()


__all__ = [n for n in list(globals()) if not n.startswith("_")]
