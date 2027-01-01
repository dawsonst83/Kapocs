"""Fájlkezelő: a böngésző oldal (ikon- és listanézet, mappafa, fájlműveletek)."""
import html
import stat
from pathlib import Path
from .folyekony_uveg import caption
from .fajlikonok import folder_icon, document_icon
from . import nevsav, fajleszkozok, fajlmuhely
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .messenger import *  # noqa: F401,F403
from .localsend import *  # noqa: F401,F403
from .tavoli import *  # noqa: F401,F403
from .kozeli import *  # noqa: F401,F403

from configparser import ConfigParser, Error as ConfigError
from . import felulet
from PyQt6.QtCore import QEvent, QMimeDatabase, QSortFilterProxyModel
from PyQt6.QtWidgets import QStyledItemDelegate, QStyle, QStyleOptionViewItem  # noqa: E402
from PyQt6.QtGui import QTextLayout, QTextOption, QPalette  # noqa: E402
from PyQt6.QtGui import QLinearGradient, QPainterPath, QRegion  # noqa: E402
from .szelfujas import freed_text, list_break  # noqa: E402
from .almappa_kereso import SubfolderResults  # noqa: E402
from .gorgetheto_menu import ScrollMenu  # noqa: E402
from PyQt6.QtCore import QPointF, QRect, QVariantAnimation as _QVA, QEasingCurve as _QEC, QDir as _QDir  # noqa: E402
from .meghajtok import *  # noqa: F401,F403
from . import rejtett  # noqa: E402
from .sajat_fajlok import separate_files  # noqa: E402
from .tulajdonsagok import PropertiesDialog, hidden_types, _desktop_dirs, _default_desktop_id  # noqa: E402
from .archivum import *  # noqa: F401,F403
from .elokep import ThumbLoader, kind_of, video_tool_missing  # noqa: F401
from .atvitel import TransferPanel  # noqa: E402
from .ftp_nezet import tones  # noqa: E402
from .utkozes import FolderDrop, lettered_path, same_item, transfer  # noqa: E402
from .uveguzenet import dress  # noqa: E402
from .kepkicsi import can_shrink, shrink_image  # noqa: E402
from .fajlpanelek import GlassBin, PreviewPanel  # noqa: E402
from .fajlfenyek import IconLight  # noqa: E402
from .fajltoltes import CaptionFill  # noqa: E402
from .fajlverziok import VersionLayers  # noqa: E402
from .fajluveg import GlassDetails  # noqa: E402
from .fajlutvonal import PathDrawer  # noqa: E402
from .fajlnaplo import SyncPulse, Traces  # noqa: E402
from .porszallas import Porhid  # noqa: E402
from .nyelv import tr  # noqa: E402
from .mappavaltas import PaneEffect  # noqa: E402
from .meghajtovalaszto import DrivePicker  # noqa: E402
from .meghajtosorok import DriveRows  # noqa: E402
from .fajllegyezo import FolderFan, WheelFan  # noqa: E402
from .fajlnagyito import GlassLens, LensWatch  # noqa: E402
from .fajleffektek import DetailView, GlassFx, IconView  # noqa: E402
from PyQt6.QtWidgets import QSplitter  # noqa: E402

NAME_LINES = 3  # ennyi sorban fér ki a fájlnév az ikonnézetben


class _FileMenu(QMenu):
    """Helyben nyíló csoportok, a belső almenük a Qt kezelésében maradnak."""
    def __init__(self, parent, settings):
        super().__init__(parent)
        self.settings = settings
        self.sections = {}

    def inline_last(self, key):
        source = self.actions()[-1]
        sub = source.menu()
        self.removeAction(source)
        opened = self.settings.value(key, True, type=bool)
        header = self.addAction(source.icon(), source.text() + ("\t▼" if opened else "\t▶"))
        rows = []
        for action in sub.actions():
            if action.isSeparator():
                continue
            sub.removeAction(action)
            action.setText("  • " + action.text())
            action.setVisible(opened)
            self.addAction(action)
            rows.append(action)
        self.sections[header] = (source.text(), rows, key)

    def toggle_section(self, header):
        title, rows, key = self.sections[header]
        opened = not rows[0].isVisible()
        header.setText(title + ("\t▼" if opened else "\t▶"))
        for row in rows:
            row.setVisible(opened)
        self.settings.setValue(key, opened)
        self.adjustSize()
        area = self.screen().availableGeometry()
        self.move(max(area.left(), min(self.x(), area.right() - self.width() + 1)),
                  max(area.top(), min(self.y(), area.bottom() - self.height() + 1)))
        self.setActiveAction(header)

    def mouseReleaseEvent(self, event):
        header = self.actionAt(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and header in self.sections:
            self.toggle_section(header)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        header = self.activeAction()
        if header in self.sections:
            key = event.key()
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space,
                       Qt.Key.Key_Right, Qt.Key.Key_Left):
                opened = self.sections[header][1][0].isVisible()
                if key != (Qt.Key.Key_Right if opened else Qt.Key.Key_Left):
                    self.toggle_section(header)
                event.accept()
                return
        super().keyPressEvent(event)


class IconNameDelegate(QStyledItemDelegate):
    """Üvegnézetben kétsoros névsáv, más témákban többsoros felirat."""

    under = None                                             # fények az ikon mögött (fajlfenyek.IconLight)
    fill = None                                              # töltődő felirat (fajltoltes.CaptionFill)
    layers = None                                            # verziórétegek (fajlverziok.VersionLayers)
    glass = None                                             # a felirat és az ikon üvege (fajluveg.GlassDetails)

    def __init__(self, parent=None):
        super().__init__(parent)
        if isinstance(parent, QListView):
            self.full_name = nevsav.FullName(parent)
            self.glint = False
            self.hovered = QRect()
            self.flash = _QVA(self)
            self.flash.setDuration(510)
            self.flash.setStartValue(0.)
            self.flash.setEndValue(1.)
            self.flash.valueChanged.connect(lambda _: parent.viewport().update(self.hovered))
            parent.entered.connect(self._enter)

    def _enter(self, index):
        if self.glint and uses_glass_tiles():
            self.flash.stop()
            self.hovered = self.parent().visualRect(index)
            self.flash.setDuration(felulet.duration(510))
            self.flash.start()

    def helpEvent(self, event, view, option, index):
        if uses_glass_tiles() and hasattr(self, "full_name") and self.full_name.isVisible() and self.full_name.whole:
            return True
        return super().helpEvent(event, view, option, index)

    def sizeHint(self, option, index):
        view = self.parent()
        if isinstance(view, QListView) and view.gridSize().isValid():
            return view.gridSize() - QSize(4, 4)
        return super().sizeHint(option, index)

    def _lines(self, text, fm, width):
        zw = "\u200b"
        text = re.sub(r"([_\-.])", r"\1" + zw, text)
        opt = QTextOption()
        opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        layout = QTextLayout(text)
        layout.setTextOption(opt)
        layout.beginLayout()
        lines = []
        while True:
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(width)
            lines.append((line.textStart(), line.textLength()))
        layout.endLayout()
        out = [text[a:a + n] for a, n in lines]
        if len(out) > NAME_LINES:
            rest = text[lines[NAME_LINES - 1][0]:]
            out = out[:NAME_LINES - 1] + [
                fm.elidedText(rest, Qt.TextElideMode.ElideMiddle, width)]
        return [t.replace(zw, "").rstrip() for t in out]

    def paint(self, painter, option, index):
        self.paint_icon(painter, option, index)
        layers = getattr(self.parent(), "folder_layers", None)
        if layers is not None:
            layers.paint(painter, index, option.rect)

    def paint_icon(self, painter, option, index):
        unborn = getattr(self.parent(), "unborn", None)
        if unborn and index.model().filePath(index) in unborn:
            return                                           # most áll össze a porból (porszallas.py)
        bare = getattr(self.parent(), "bare", None)
        bare = bool(bare) and index.model().filePath(index) in bare              # az ikonját most a villám rétege rajzolja
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        style = opt.widget.style() if opt.widget else QApplication.style()
        painter.save()
        style.drawPrimitive(QStyle.PrimitiveElement.PE_PanelItemViewItem, opt, painter, opt.widget)
        r = opt.rect
        isz = opt.decorationSize
        top = r.top() + 4
        mode = QIcon.Mode.Selected if opt.state & QStyle.StateFlag.State_Selected else QIcon.Mode.Normal
        liquid = uses_glass_tiles()
        fm = opt.fontMetrics
        width = r.width() - 8
        painter.setFont(opt.font)
        if liquid:
            px = self.parent().iconSize().width() if self.parent() else isz.width()
            box, strip, media = nevsav.layout(r, fm, opt.icon, px)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            if self.glass is not None:
                self.glass.motion.place(painter, index, r)
            if self.under is not None:
                self.under.paint(painter, opt, index, opt.icon, box)
            if self.glass is not None:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                if bare:
                    self.glass.motion.lift(painter, self.glass.info(index), box)
                    self.glass.motion.drop(painter)
                else:
                    box = self.glass.begin(painter, opt, index, box, media)
            moving = getattr(self.parent(), "growing", frozenset()) | getattr(self.parent(), "leaving", frozenset())
            full = painter.opacity()                         # röntgennézetben már eleve halványabb
            if moving and index.model().filePath(index) in moving:      # épp másolódik: a homok építi fel vagy bontja le
                painter.setOpacity(.3 * full)
            if bare:
                painter.setOpacity(full)
            elif media:
                painter.drawPixmap(box, opt.icon.pixmap(256, 160))
                painter.setOpacity(full)
            else:
                opt.icon.paint(painter, box, Qt.AlignmentFlag.AlignCenter, mode)
                painter.setOpacity(full)
                if self.under is not None:
                    self.under.paint_inside(painter, opt, opt.icon, box)
            if (not bare and getattr(self, "glint", False) and self.hovered == r and self.flash.state() == _QVA.State.Running
                    and opt.state & QStyle.StateFlag.State_MouseOver):
                from PyQt6.QtGui import QLinearGradient
                pix = opt.icon.pixmap(box.size())
                shine = QPainter(pix)
                shine.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
                x = (self.flash.currentValue()*1.7-.35)*pix.width()
                grad = QLinearGradient(x-20, 0, x+20, pix.height()*.22)
                for stop, alpha in ((0,0),(.5,150),(1,0)):
                    grad.setColorAt(stop, QColor(255,255,255,alpha))
                shine.fillRect(pix.rect(), grad)
                shine.end()
                painter.drawPixmap(box, pix)
            if self.glass is not None and not bare:
                self.glass.finish(painter, opt, index, box, media)
            selected = mode == QIcon.Mode.Selected
            light = selected or opt.palette.color(QPalette.ColorRole.Text).lightness() > 128
            if self.glass is not None and self.glass.on("fObs"):       # a fekete üvegen mindig világos a betű
                light = True
            if self.layers is not None:
                self.layers.paint(painter, index, strip)
            if self.glass is not None:
                self.glass.caption(painter, index, strip, light, selected, r)
            else:
                caption(painter, strip, light, selected)
            if self.under is not None:
                self.under.paint_day(painter, None if media or bare else opt.icon, box, strip, light,
                                     self.glass.motion.shift if self.glass is not None else QPointF())
            loading = self.fill is not None and self.fill.loads
            if loading:
                self.fill.paint_strip(painter, index, strip, opt.icon)
            painter.setPen(QColor("#ffffff" if light else "#102f46"))
            name = (opt.text or "").replace("\n", " ").replace("\r", " ")
            lines = nevsav.label_lines(name, fm, strip.width()-10)
            y = strip.y() + (strip.height() - len(lines)*fm.height())//2
            for line in lines:
                area = QRect(strip.x(), y, strip.width(), fm.height())
                if self.glass is not None:
                    self.glass.text(painter, area, line, light)
                else:
                    painter.drawText(area, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextSingleLine, line)
                y += fm.height()
            if loading:
                self.fill.paint_percent(painter, index, strip)
            painter.restore()
            return
        box = QRect(r.left() + (r.width() - isz.width()) // 2, top, isz.width(), isz.height())
        if self.under is not None:
            self.under.paint(painter, opt, index, opt.icon, box)
        if not bare:
            opt.icon.paint(painter, box, Qt.AlignmentFlag.AlignCenter, mode)
        y = top + isz.height() + 4
        role = (QPalette.ColorRole.HighlightedText if opt.state & QStyle.StateFlag.State_Selected
                else QPalette.ColorRole.Text)
        painter.setPen(opt.palette.color(role))
        lines = self._lines(opt.text or "", fm, width)
        for t in lines:
            painter.drawText(QRect(r.x() + (r.width() - width) // 2, y, width, fm.height()),
                             Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, t)
            y += fm.height()
        painter.restore()


def ask_name(parent, title, label, text, stem_only=False, center=None):
    """Névbekérő ablak, ami elég széles a hosszú fájlnevekhez is.
    stem_only: csak a nevet jelöli ki, a kiterjesztést nem (mint a Dolphin). center: ennek az oldalnak a közepén."""
    dlg = QInputDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setLabelText(label)
    dlg.setTextValue(text)
    dress(dlg)                                               # a méret és a hely már az üvegkerettel számoljon
    width = max(480, min(900, dlg.fontMetrics().horizontalAdvance(text) + 140))
    dlg.resize(width, dlg.sizeHint().height())
    if stem_only:
        stem = len(text)
        if text.lower().endswith((".tar.gz", ".tar.xz", ".tar.bz2", ".tar.zst")):
            stem = len(text) - len(text.rsplit(".", 2)[1]) - len(text.rsplit(".", 1)[1]) - 2
        elif "." in text.lstrip("."):
            stem = text.rfind(".")
        edit = dlg.findChild(QLineEdit)
        if edit is not None:
            QTimer.singleShot(0, lambda: edit.setSelection(0, stem))
    if center is not None:
        center_over(dlg, center)
    ok = dlg.exec() == QInputDialog.DialogCode.Accepted
    return dlg.textValue(), ok


def open_with_command(launcher: str, paths: list, which=shutil.which) -> list:
    """Egy program indítása a megadott fájlokkal a menübejegyzése (.desktop) alapján; [] ha nem indítható."""
    if which("gio"):
        return ["gio", "launch", launcher, *paths]
    import shlex
    config = ConfigParser(interpolation=None, strict=False)
    try:
        with open(launcher, encoding="utf-8") as entry:
            config.read_file(entry)
        words = shlex.split(config["Desktop Entry"].get("Exec", ""))
    except (OSError, ValueError, KeyError, ConfigError):
        return []
    out, placed = [], False
    for word in words:
        if word in ("%f", "%F", "%u", "%U"):
            out += paths if word in ("%F", "%U") else paths[:1]
            placed = True
        elif not re.fullmatch(r"%[a-zA-Z]", word):
            out.append(word.replace("%%", "%"))
    return out + ([] if placed else paths) if out and which(out[0]) else []


class FileOps(QObject):
    """Másolás/áthelyezés a háttérben, hogy a nagy fájloknál se fagyjon le az ablak."""
    sig_archive = pyqtSignal(tuple)
    sig_undo = pyqtSignal(list)
    sig_launch = pyqtSignal(list, str, bool)           # másolás vagy áthelyezés indul: források, célmappa, áthelyezés-e
    sig_placed = pyqtSignal(list, bool)                # [(forrás, új hely)], áthelyezés-e; be- és kicsomagoláskor a forrás üres
    track_undo = False
    sig_progress = pyqtSignal(str)
    sig_percent = pyqtSignal(int)      # 0–100: a folyamatjelző értéke; -1: nincs (elrejtés)
    sig_done = pyqtSignal(str)
    sig_password = pyqtSignal(str, str, bool, bool)   # (archívum, célmappa, saját mappa?, hibás volt?)
    sig_cancellable = pyqtSignal(bool)                 # a „Mégse” gomb látszódjon-e (másolás közben)
    sig_stats = pyqtSignal(dict)                       # másolás / áthelyezés adatai az átvitel-panelnek
    sig_queue = pyqtSignal(int)                        # ennyi művelet vár a most futó után
    sig_idle = pyqtSignal()                            # (belső) a szál végzett: jöhet a következő

    CHUNK = 4 * 1024 * 1024

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cancel = threading.Event()
        self._pause = threading.Event()
        self._reset_stats()
        self._busy = False
        self._queue = deque()
        self.sources = []                              # a most futó másolás vagy áthelyezés forrásai
        self.sig_idle.connect(self._next)

    def _reset_stats(self):
        self._job = {}
        self._total = 0
        self._done_b = 0
        self._t0 = 0.0
        self._last = 0.0
        self._paused_s = 0.0
        self._recent = deque()

    @property
    def busy(self) -> bool:
        return self._busy

    def _start(self, target, *args) -> bool:
        """Egyszerre egy művelet fut (a számlálók és a Mégse közösek), a többi sorba áll."""
        if self._busy or self._queue:
            self._queue.append((target, args))
            self._emit(self.sig_queue, len(self._queue))
        else:
            self._launch(target, args)
        return True

    def _next(self):
        if self._busy or not self._queue:
            return
        target, args = self._queue.popleft()
        self._emit(self.sig_queue, len(self._queue))
        self._launch(target, args)

    @property
    def queued(self) -> int:
        return len(self._queue)

    def clear_queue(self):
        """A várakozók törlése; a most futó művelet folytatódik."""
        self._queue.clear()
        self._emit(self.sig_queue, 0)

    def _launch(self, target, args):
        self._busy = True
        self.sources = list(args[0]) if target == self._work else []
        if target == self._resume:
            self.sources = [args[0]]
            self.sig_launch.emit(self.sources, args[1], False)
        if target == self._work:
            self.sig_launch.emit(self.sources, args[1], bool(args[2]))
        self._cancel.clear()
        self._pause.clear()
        self._reset_stats()

        def wrapped():
            separate_files()                         # egy megakadt router vagy NAS ne állítsa meg az ablakot
            try:
                target(*args)
            finally:
                self._reset_stats()
                self._pause.clear()
                self.sources = []
                self._busy = False
                try:
                    self.sig_idle.emit()
                except RuntimeError:                 # közben bezárult az oldal
                    pass
        threading.Thread(target=wrapped, daemon=True).start()

    def run(self, paths, dest, move, policy=None, names=None) -> bool:
        """policy: {forrás: "rename" | "overwrite"} a már foglalt nevekhez (utkozes.transfer kérdezi meg).
        names: {forrás: új név}, ha a célban más néven kell lennie."""
        return self._start(self._work, list(paths), dest, move, policy or {}, *([names] if names else []))

    def resumable(self, src, dest):
        return self._start(self._resume, src, dest)

    def _resume(self, src, dest):
        """Egyetlen fájl. Megszakítás után csak ellenőrzött előtaghoz fűzünk."""
        import fcntl
        name = os.path.basename(src)
        target = os.path.join(dest, name)
        part = target + ".kapocs-part"
        self._emit(self.sig_cancellable, True)
        try:
            if os.path.lexists(target):
                raise FileExistsError("A cél már létezik, nem írom felül.")
            if not stat.S_ISREG(os.lstat(src).st_mode):
                raise OSError("Jelölj ki egy normál fájlt.")
            def safe_open(path, flags):
                return os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
            with open(src, "rb", opener=safe_open) as fi:
                before = os.fstat(fi.fileno())
                if not stat.S_ISREG(before.st_mode):
                    raise OSError("A forrás megváltozott.")
                if os.path.lexists(part) and not stat.S_ISREG(os.lstat(part).st_mode):
                    raise OSError("Érvénytelen részfájl.")
                with open(part, "a+b", opener=safe_open) as fo:
                    fcntl.flock(fo, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    saved = os.fstat(fo.fileno())
                    if (not stat.S_ISREG(saved.st_mode) or saved.st_nlink != 1
                            or os.path.samestat(saved, before) or saved.st_size > before.st_size):
                        raise OSError("A részfájl nem használható.")
                    self._total, self._done_b, self._t0 = before.st_size, 0, time.monotonic()
                    self._job = dict(verb="Folytatható másolás", move=False, n=1, count=1, dest=dest,
                                     src=src, dst=target, file_done=0, file_total=self._total,
                                     item=target, item_start=0, item_total=self._total)
                    fo.seek(0)
                    while self._done_b < self._total:
                        self._wait_if_paused()
                        if self._cancel.is_set():
                            raise InterruptedError
                        check = self._done_b < saved.st_size
                        end = saved.st_size if check else self._total
                        chunk = fi.read(min(self.CHUNK, end - self._done_b))
                        if not chunk:
                            raise OSError("A forrás közben megváltozott.")
                        if check:
                            if fo.read(len(chunk)) != chunk:
                                raise OSError("Eltérő részfájl, nem folytatom.")
                        else:
                            fo.write(chunk)
                        self._done_b += len(chunk)
                        self._job["file_done"] = self._done_b
                        self._tick("Ellenőrzés" if check else "Másolás", name)
                    fo.flush()
                    os.fsync(fo.fileno())
                result = os.lstat(part)
                if (not os.path.samestat(saved, result) or result.st_size != before.st_size
                        or self._stamp(before) != self._stamp(os.lstat(src))):
                    raise OSError("A forrás vagy a részfájl megváltozott.")
                if self._cancel.is_set():
                    raise InterruptedError
                self._rename_new(part, target)
            message = "✅ Másolás kész"
        except InterruptedError:
            message = "⛔ Megszakítva. Ugyanezzel a fájllal és célmappával folytatható."
        except OSError as err:
            message = f"⚠ Folytatható másolás: {err}"
        self._emit(self.sig_cancellable, False)
        self._emit(self.sig_done, message)

    def copy_pairs(self, pairs, dest) -> bool:
        """[(forrásfájl, célmappa)] másolása egyetlen műveletként (telefonos fotók mentése). A hiányzó
        célmappákat létrehozza, meglévő fájlt nem ír felül. dest: a közös célmappa, csak a kijelzéshez."""
        return self._start(self._work_pairs, list(pairs), dest)

    def _work_pairs(self, pairs, dest):
        verb, errors, cancelled = "Másolás", 0, False
        self._emit(self.sig_cancellable, True)
        self._total = sum(self._size(src, self._cancel) for src, _folder in pairs if not self._cancel.is_set())
        self._t0 = time.monotonic()
        self._job = dict(verb=verb, move=False, n=0, count=len(pairs), dest=dest)
        self._emit(self.sig_percent, 0)
        reversible = []
        for n, (src, folder) in enumerate(pairs, 1):
            if self._cancel.is_set():
                cancelled = True
                break
            self._job["n"] = n
            try:
                os.makedirs(folder, exist_ok=True)
                target = unique_path(folder, os.path.basename(src))
                self._job.update(item=target, item_start=self._done_b, item_total=self._size(src))
                self._copy_file(src, target, verb)
                if self.track_undo:
                    reversible.append(fajleszkozok.record("copy", src, target))
            except InterruptedError:
                cancelled = True
                break
            except (OSError, shutil.Error):
                errors += 1
        self._emit(self.sig_cancellable, False)
        self._job = {}
        self._pause.clear()
        if reversible:
            self._emit(self.sig_undo, reversible)
        self._emit(self.sig_done, "⛔ Másolás megszakítva – a félkész fájl törölve, az eddig átmásoltak megmaradtak."
                   if cancelled else f"⚠ Másolás: {errors} elem nem sikerült." if errors
                   else f"✅ Másolás kész ({len(pairs)} elem).")

    def cancel(self):
        self._cancel.set()
        self._pause.clear()

    def pause(self, on: bool = True):
        """Szünet a másolásban (két darab között áll meg; a Mégse szünet közben is működik)."""
        if on:
            self._pause.set()
        else:
            self._pause.clear()

    @property
    def paused(self) -> bool:
        return self._pause.is_set()

    def _wait_if_paused(self):
        if not self._pause.is_set():
            return
        t = time.monotonic()
        while self._pause.is_set() and not self._cancel.is_set():
            time.sleep(0.1)
        self._paused_s += time.monotonic() - t
        self._recent.clear()

    def compress(self, paths, target, fmt):
        def work():
            # sorban állás közben a név foglalttá válhatott: meglévő archívumot nem ír felül
            path = unique_path(os.path.dirname(target), os.path.basename(target))
            name = os.path.basename(path)
            try:
                def prog(i, n):
                    self._emit(self.sig_progress, f"Tömörítés… {i * 100 // n}% – {name}")
                    self._emit(self.sig_percent, i * 100 // n)
                source = paths[0] if len(paths) == 1 else ""
                self._emit(self.sig_archive, (False, path, os.path.dirname(path),
                                              (source, not source or os.path.isdir(source), len(paths), tuple(paths))))
                make_archive(paths, path, fmt, prog)
                self._emit(self.sig_placed, [("", path)], False)
                self._emit(self.sig_done, f"✅ Elkészült: {name} ({human_size(os.path.getsize(path))})")
            except (OSError, ValueError) as e:
                self._emit(self.sig_done, f"⚠ A tömörítés nem sikerült: {e}")
        return self._start(work)

    def extract(self, archives, folder, own_folder=True, password=None):
        firsts = list(dict.fromkeys(first_volume(a) for a in archives))

        def names():
            try:
                return set(os.listdir(folder))
            except OSError:
                return set()

        def work():
            bad, placed, extracted = 0, set(), False
            for n, a in enumerate(firsts, 1):
                name = os.path.basename(a)
                count = f" ({n}/{len(firsts)})" if len(firsts) > 1 else ""

                def prog(pct, name=name, count=count):
                    self._emit(self.sig_progress, f"Kibontás{count}… {pct}% – {name}")
                    self._emit(self.sig_percent, pct)
                self._emit(self.sig_progress, f"Kibontás{count}… {name}")
                self._emit(self.sig_percent, 0)
                dest = unique_path(folder, archive_stem(a)) if own_folder else folder
                try:
                    # helyben kibontásnál az addigi nevek is kellenek: abból látszik, mi az új (porszallas.py)
                    before = set() if own_folder else names()
                    self._emit(self.sig_archive, (True, a, dest, own_folder, before))
                    extract_archive(a, dest, password, prog)
                    placed.update({os.path.basename(dest)} if own_folder else names() - before)
                    extracted = True
                except PasswordNeeded:
                    self._emit(self.sig_archive, ())
                    if own_folder:
                        shutil.rmtree(dest, ignore_errors=True)
                    try:
                        self.sig_password.emit(a, folder, own_folder, password is not None)
                    except RuntimeError:
                        pass
                    continue
                except Exception as e:                  # noqa: BLE001 – sérült archívum (BadZipFile, TarError, zlib…)
                    bad += 1
                    self._emit(self.sig_progress, f"⚠ {os.path.basename(a)}: {e}")
                    continue
            new = sorted(placed)
            # Üres lista: sikeres helyben kibontás új felső szintű név nélkül.
            if new or (extracted and not own_folder and not bad):
                self._emit(self.sig_placed, [("", os.path.join(folder, name)) for name in new], False)
            self._emit(self.sig_done, f"⚠ Kibontás: {bad} archívum nem sikerült." if bad
                       else "✅ Kibontás kész.")
        return self._start(work)

    def _emit(self, sig, *values):
        try:
            sig.emit(*values)
        except RuntimeError:
            pass

    @staticmethod
    def _size(path, stop=None) -> int:
        try:
            if os.path.islink(path) or not os.path.isdir(path):
                return os.lstat(path).st_size if not os.path.islink(path) else 0
        except OSError:
            return 0
        total = 0
        for root, _dirs, files in os.walk(path):
            if stop and stop.is_set():
                break
            for f in files:
                if stop and stop.is_set():
                    break
                fp = os.path.join(root, f)
                try:
                    if not os.path.islink(fp):
                        total += os.lstat(fp).st_size
                except OSError:
                    pass
        return total

    @staticmethod
    def _same_fs(a, b) -> bool:
        try:
            return os.lstat(a).st_dev == os.stat(b).st_dev
        except OSError:
            return False

    def _tick(self, verb, name):
        now = time.monotonic()
        self._recent.append((now, self._done_b))
        while len(self._recent) > 2 and now - self._recent[0][0] > 1.5:
            self._recent.popleft()
        if now - self._last < 0.25 and self._done_b < self._total:
            return
        self._last = now
        pct = int(self._done_b * 100 / self._total) if self._total else 100
        el = now - self._t0 - self._paused_s
        speed = self._done_b / el if el > 0.5 else 0
        parts = [f"{verb}… {pct}%"]
        if speed:
            parts.append(f"{human_size(speed)}/s")
            parts.append(f"még {human_time((self._total - self._done_b) / speed)}")
        parts.append(name)
        self._emit(self.sig_progress, " – ".join(parts))
        self._emit(self.sig_percent, pct)
        if self._job and self._recent:
            t0, d0 = self._recent[0]
            cur = (self._done_b - d0) / (now - t0) if now - t0 > 0.2 else speed
            avg = self._done_b / max(el, 0.001)
            st = dict(self._job, done=self._done_b, total=self._total, speed=cur, avg=avg,
                      eta=(self._total - self._done_b) / avg if avg > 0 else -1)
            self._emit(self.sig_stats, st)

    @staticmethod
    def _rename_new(src, dst):
        """Linux: a névválasztás után megjelent célfájlt sem írhatjuk felül."""
        import ctypes
        import errno
        if b"\0" in os.fsencode(src) or b"\0" in os.fsencode(dst):
            raise OSError(errno.EINVAL, "Érvénytelen fájlnév")
        rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
        if rename is None:
            raise OSError(errno.ENOTSUP, "A biztonságos átnevezés nem érhető el")
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        # AT_FDCWD, RENAME_NOREPLACE
        if rename(-100, os.fsencode(src), -100, os.fsencode(dst), 1):
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code), dst)

    @staticmethod
    def _stamp(st):
        return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns

    @staticmethod
    def _discard_copy(path, identity, directory=False):
        # Csak a saját példányunkat, mappát csak üresen.
        try:
            if os.path.samestat(identity, os.lstat(path)):
                (os.rmdir if directory else os.unlink)(path)
        except OSError:
            pass

    def _copy_file(self, src, dst, verb):
        before = os.lstat(src)
        if stat.S_ISLNK(before.st_mode):
            os.symlink(os.readlink(src), dst)
            return before, os.lstat(dst)
        if not stat.S_ISREG(before.st_mode):
            raise OSError("Csak normál fájl másolható")
        name = os.path.basename(src)
        if self._job:
            self._job.update(src=src, dst=dst, file_done=0, file_total=before.st_size)
        created = None
        try:
            with open(src, "rb") as fi, open(dst, "xb") as fo:
                created = os.fstat(fo.fileno())
                if not os.path.samestat(before, os.fstat(fi.fileno())):
                    raise OSError("A forrás megváltozott")
                while True:
                    self._wait_if_paused()
                    if self._cancel.is_set():
                        raise InterruptedError
                    data = fi.read(self.CHUNK)
                    if not data:
                        break
                    fo.write(data)
                    self._done_b += len(data)
                    if self._job:
                        self._job["file_done"] += len(data)
                    self._tick(verb, name)
                fo.flush()
                if (self._stamp(before) != self._stamp(os.fstat(fi.fileno()))
                        or os.fstat(fo.fileno()).st_size != before.st_size):
                    raise OSError("Másolás közben megváltozott a fájl")
                if self._job and self._job.get("move"):
                    os.fsync(fo.fileno())
            if not os.path.samestat(created, os.lstat(dst)) or self._stamp(before) != self._stamp(os.lstat(src)):
                raise OSError("A másolás útvonala megváltozott")
            try:
                shutil.copystat(src, dst, follow_symlinks=False)
            except OSError:
                pass
            result = os.lstat(dst)
            if not os.path.samestat(created, result) or result.st_size != before.st_size:
                raise OSError("A célfájl megváltozott")
            return before, result
        except BaseException:
            if created is not None:
                self._discard_copy(dst, created)
            raise

    def _copy_tree(self, src, dst, verb, journal=None):
        root = journal is None
        if root:
            journal = []
        first = len(journal)
        before = os.lstat(src)
        if not stat.S_ISDIR(before.st_mode):
            raise NotADirectoryError(src)
        os.mkdir(dst)
        created = os.lstat(dst)
        try:
            with os.scandir(src) as entries:
                for entry in entries:
                    if self._cancel.is_set():
                        raise InterruptedError
                    path = os.path.join(dst, entry.name)
                    if entry.is_dir(follow_symlinks=False):
                        self._copy_tree(entry.path, path, verb, journal)
                    else:
                        journal.append((entry.path, path, *self._copy_file(entry.path, path, verb)))
            if self._stamp(before) != self._stamp(os.lstat(src)):
                raise OSError("A forrásmappa megváltozott")
            try:
                shutil.copystat(src, dst)
            except OSError:
                pass
            journal.append((src, dst, before, created))
            return journal
        except BaseException:
            for _, path, original, copy in journal[first:]:
                self._discard_copy(path, copy, stat.S_ISDIR(original.st_mode))
            del journal[first:]
            self._discard_copy(dst, created, True)
            raise

    def _finish_move(self, journal):
        # Törlés előtt az összes párt ellenőrizzük. Az új fájlokat az rmdir megőrzi.
        for src, dst, original, copy in journal:
            if self._cancel.is_set():
                raise InterruptedError
            current = os.lstat(dst)
            if (self._stamp(original) != self._stamp(os.lstat(src))
                    or not os.path.samestat(copy, current)
                    or (not stat.S_ISDIR(copy.st_mode) and self._stamp(copy) != self._stamp(current))):
                raise OSError("Áthelyezés közben megváltozott a forrás vagy a cél")
        for src, dst, original, copy in journal:
            if self._cancel.is_set():
                raise InterruptedError
            if stat.S_ISDIR(original.st_mode):
                if not os.path.samestat(original, os.lstat(src)):
                    raise OSError("A forrásmappa megváltozott")
                os.rmdir(src)
            else:
                if (self._stamp(original) != self._stamp(os.lstat(src))
                        or self._stamp(copy) != self._stamp(os.lstat(dst))):
                    raise OSError("A fájl megváltozott")
                os.unlink(src)

    def _replace_file(self, src, dst, verb, rename):
        if os.path.isdir(dst) and not os.path.islink(dst):
            raise IsADirectoryError(dst)
        if rename:
            os.replace(src, dst)
            return
        temporary = os.path.join(os.path.dirname(dst), ".kapocs-" + uuid.uuid4().hex)
        original, copy = self._copy_file(src, temporary, verb)
        try:
            if self._cancel.is_set():
                raise InterruptedError
            os.replace(temporary, dst)
        except BaseException:
            self._discard_copy(temporary, copy)
            raise
        result = os.lstat(dst)
        if not os.path.samestat(copy, result):
            raise OSError("A cél megváltozott")
        return src, dst, original, result

    def _merge(self, src, dst, verb, rename, journal=None):
        if journal is None:
            journal = []
        if os.path.islink(src) or not os.path.isdir(src):
            pair = self._replace_file(src, dst, verb, rename)
            if pair:
                journal.append(pair)
            return journal
        if not os.path.lexists(dst):
            if rename:
                self._rename_new(src, dst)
            else:
                self._copy_tree(src, dst, verb, journal)
            return journal
        if os.path.islink(dst) or not os.path.isdir(dst):
            raise FileExistsError(dst)
        before = os.lstat(src)
        for entry in list(os.scandir(src)):
            if self._cancel.is_set():
                raise InterruptedError
            self._merge(entry.path, os.path.join(dst, entry.name), verb, rename, journal)
        if rename:
            os.rmdir(src)
        else:
            journal.append((src, dst, before, os.lstat(dst)))
        return journal

    def _work(self, paths, dest, move, policy=None, names=None):
        policy, names = policy or {}, names or {}
        verb = "Áthelyezés" if move else "Másolás"
        errors, cancelled = 0, False
        self._emit(self.sig_cancellable, True)
        dest_n = os.path.normpath(dest)
        jobs = []
        for src in paths:
            if self._cancel.is_set():
                cancelled = True
                break
            src_n = os.path.normpath(src)
            if (dest_n == src_n or dest_n.startswith(src_n + os.sep)
                    or (not os.path.islink(src_n) and os.path.isdir(src_n)
                        and os.path.commonpath((os.path.realpath(src_n), os.path.realpath(dest_n))) == os.path.realpath(src_n))):
                errors += 1
                continue
            if move and os.path.dirname(src_n) == dest_n and src_n not in names:
                continue
            rename = move and self._same_fs(src_n, dest_n)
            jobs.append((src_n, rename))
        sizes = [0 if rename or self._cancel.is_set() else self._size(s, self._cancel) for s, rename in jobs]
        self._total = sum(sizes)
        self._done_b, self._t0, self._last = 0, time.monotonic(), 0.0
        self._paused_s, self._recent = 0.0, deque()
        self._job = dict(verb=verb, move=bool(move), n=0, count=len(jobs), dest=dest) if self._total else {}
        if self._total:
            self._emit(self.sig_percent, 0)
        reversible, placed = [], []
        for n, (src_n, rename) in enumerate(jobs, 1):
            if self._cancel.is_set():
                cancelled = True
                break
            name = names.get(src_n) or os.path.basename(src_n)
            if name in ("", ".", "..") or "\0" in name or os.path.basename(name) != name:
                errors += 1
                continue
            if self._job:
                self._job.update(n=n, root_folder=src_n if os.path.isdir(src_n) else "")
            if not self._total:
                self._emit(self.sig_progress, f"{verb}… ({n}/{len(jobs)}) {name}")
            target = os.path.join(dest, name)
            choice = policy.get(src_n) if os.path.lexists(target) else None
            overwrite = choice == "overwrite"
            if choice == "rename":
                target = lettered_path(dest, name, os.path.isdir(src_n) and not os.path.islink(src_n))
            elif not overwrite:
                target = unique_path(dest, name)
            if self._job:                                     # a készülő elem a homokhatáshoz (porszallas.py)
                self._job.update(item=target, item_start=self._done_b, item_total=sizes[n - 1])
            try:
                if overwrite:
                    if same_item(src_n, target):
                        continue                          # önmagát nem írja felül
                    if os.path.realpath(src_n).startswith(os.path.realpath(target) + os.sep):
                        raise OSError("a cél tartalmazza a forrást")
                    journal = self._merge(src_n, target, verb, rename)
                elif rename:
                    if self._cancel.is_set():
                        raise InterruptedError
                    self._rename_new(src_n, target)
                elif os.path.isdir(src_n) and not os.path.islink(src_n):
                    journal = self._copy_tree(src_n, target, verb)
                else:
                    journal = [(src_n, target, *self._copy_file(src_n, target, verb))]
                if move and not rename:
                    self._finish_move(journal)
                if not (move and os.path.lexists(src_n)):     # a homokhatásnak; itt a lassú hálózat sem fagyaszt
                    placed.append((src_n, target))
                if self.track_undo and not overwrite:
                    reversible.append(fajleszkozok.record("move" if move else "copy", src_n, target))
            except InterruptedError:
                cancelled = True
                break
            except (OSError, shutil.Error):
                errors += 1
        self._emit(self.sig_cancellable, False)
        self._job = {}
        self._pause.clear()
        if reversible:
            self._emit(self.sig_undo, reversible)
        if placed:
            self._emit(self.sig_placed, placed, bool(move))
        if cancelled:
            self._emit(self.sig_done, f"⛔ {verb} megszakítva. A már elkészült elemeket ellenőrizd a célmappában.")
        else:
            self._emit(self.sig_done, f"⚠ {verb}: {errors} elem nem sikerült." if errors
                       else f"✅ {verb} kész ({len(jobs)} elem).")


class _ShrinkBridge(QObject):
    done = pyqtSignal(list, list)


def filter_names(model, views, filters):
    """Szűrés név szerint; kiszűrt elem ne maradjon észrevétlenül kijelölve."""
    from PyQt6.QtCore import QItemSelectionModel, QModelIndex
    flag = QItemSelectionModel.SelectionFlag
    for view in views if filters else ():
        chosen = view.selectionModel()
        for index in chosen.selectedIndexes():
            if index.column() == 0 and not _QDir.match(filters, model.fileName(index)):
                chosen.select(index, flag.Deselect | flag.Rows)
        current = chosen.currentIndex()
        if current.isValid() and not _QDir.match(filters, model.fileName(current)):
            view.setCurrentIndex(QModelIndex())
    model.release(filters)
    model.setNameFilters(filters)


class ListedFilter(QSortFilterProxyModel):
    """Fájlmodell, ami elhagyja a rejtettnek jelölt elemeket (rejtett.py). A megnyitott mappa és a szülői akkor is
    benne vannak, ha rejtettek: különben a nézetnek nem volna gyökere."""

    def __init__(self, source, parent=None):
        super().__init__(parent)
        self.show_listed, self.open, self.lists = False, frozenset(), {}
        self.way = frozenset()                               # a megnyitott mappához vezető rejtett mappák
        self.later = QTimer(self, singleShot=True, interval=0)
        self.later.timeout.connect(self._left)
        self.setSourceModel(source)
        self.setFilter, self.rootPath = source.setFilter, source.rootPath

    def listed(self, source, row, parent) -> bool:
        if self.show_listed:
            return False
        folder = source.filePath(parent)
        if folder not in self.lists:                         # szűrésenként egyszer olvassa be
            self.lists[folder] = rejtett.names(folder) if folder else frozenset()
        if not self.lists[folder]:
            return False
        path = source.filePath(source.index(row, 0, parent))
        return os.path.basename(path) in self.lists[folder] and path not in self.open

    def filterAcceptsRow(self, row, parent):
        return not self.listed(self.sourceModel(), row, parent)

    def refilter(self):
        self.lists.clear()
        self.invalidateFilter()

    def set_show_listed(self, on):
        self.show_listed = on
        self.refilter()

    def enter(self, path):
        """path nyílik meg: ha rejtett, vagy a szülője az, mostantól a modellben van. Az elhagyott rejtett mappa csak
        a nézetek átváltása után tűnik el."""
        path = os.path.normpath(path)
        way = {path}
        while os.path.dirname(path) != path:
            path = os.path.dirname(path)
            way.add(path)
        # Csak az ide vezető út listáit nézi meg: egy elhagyott, nem válaszoló hálózati mappa megakasztaná.
        changed = any(p in self.lists and self.lists[p] != rejtett.names(p) for p in way)
        way = frozenset(p for p in way if rejtett.hidden(p))
        if way - self.open:
            self.open |= way
            self.refilter()
        elif changed:
            self.refilter()                                  # közben máshol (például a Dolphinban) változott a lista
        self.way = way
        if way != self.open:
            self.later.start()

    def _left(self):
        way = self.way
        if way != self.open and all(p in way or not self._shown(p) for p in self.open):
            self.open = way
            self.refilter()

    def _shown(self, path) -> bool:
        root = os.path.normpath(self.rootPath() or "/")
        return root == path or root.startswith(path + os.sep)

    def setRootPath(self, path):
        self.enter(path)
        return self.mapFromSource(self.sourceModel().setRootPath(path))

    def index(self, *args):
        if args and isinstance(args[0], str):
            return self.mapFromSource(self.sourceModel().index(*args))
        return super().index(*args)

    def isDir(self, idx):
        return self.sourceModel().isDir(self.mapToSource(idx))

    def fileName(self, idx):
        return self.sourceModel().fileName(self.mapToSource(idx))

    def filePath(self, idx):
        return self.sourceModel().filePath(self.mapToSource(idx))


class FileTypeFilter(ListedFilter):
    """Közös kiterjesztésszűrő az ikon- és listanézethez."""

    def __init__(self, parent=None):
        source = HuFileModel()
        super().__init__(source, parent)
        source.setParent(self)
        self.excluded = frozenset()
        self.directoryLoaded = source.directoryLoaded
        self.setReadOnly = source.setReadOnly
        self.setNameFilterDisables = source.setNameFilterDisables
        self.setNameFilters = source.setNameFilters
        self.release = source.release
        self.set_thumbs = source.set_thumbs

    @property
    def thumbs(self):
        return getattr(self.sourceModel(), "thumbs", None)

    def set_excluded(self, extensions):
        if self.excluded != extensions:
            self.excluded = extensions
            self.invalidateFilter()

    def filterAcceptsRow(self, row, parent):
        source = self.sourceModel()
        if self.listed(source, row, parent):
            return False
        if not self.excluded:
            return True
        idx = source.index(row, 0, parent)
        return source.isDir(idx) or os.path.splitext(source.fileName(idx))[1].casefold() not in self.excluded

    def sort(self, column, order=Qt.SortOrder.AscendingOrder):
        self.sourceModel().sort(column, order)


class HuFileModel(QFileSystemModel):
    """Magyar oszlopfejlécek és méretek; képeknél és videóknál előkép az ikon helyett."""
    HEADERS = ("Név", "Méret", "Típus", "Módosítva")

    def release(self, filters):
        """Szűrés előtt: a Qt nem rejti el azt a mappát, amelyikre bármelyik nézet még hivatkozik (kijelölés, egér,
        a nézet saját jegyzete), ezért a kiszűrendő elemekre mutató hivatkozások itt érvénytelenné válnak."""
        from PyQt6.QtCore import QModelIndex
        root = self.index(self.rootPath())
        held = [i for i in self.persistentIndexList()
                if filters and i.parent() == root and not _QDir.match(filters, self.fileName(i))]
        self.changePersistentIndexList(held, [QModelIndex()] * len(held))

    def set_thumbs(self, loader):
        old = getattr(self, "thumbs", None)
        if old is loader:
            return
        if old is not None:
            try:
                old.ready.disconnect(self._thumb_ready)
            except TypeError:
                pass
        self.thumbs = loader
        if loader is not None:
            loader.ready.connect(self._thumb_ready)
        self.layoutChanged.emit()

    def _thumb_ready(self, path):
        idx = self.index(path)
        if idx.isValid():
            self.dataChanged.emit(idx, idx, [Qt.ItemDataRole.DecorationRole])

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if (orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole
                and 0 <= section < len(self.HEADERS)):
            return tr(self.HEADERS[section])
        return super().headerData(section, orientation, role)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and index.column() in (1, 3):
            if index.column() == 1:
                return "" if self.isDir(index) else human_size(self.size(index))
            return self.lastModified(index).toString("yyyy.MM.dd. HH:mm")
        if role == Qt.ItemDataRole.DecorationRole and index.column() == 0:
            th = getattr(self, "thumbs", None)
            if th is not None and not self.isDir(index):
                p = self.filePath(index)
                if kind_of(p):
                    t = th.get(p)
                    if t is not None:
                        return t
            if uses_glass_tiles() and not self.fileInfo(index).isSymLink():
                if self.isDir(index):
                    tools = getattr(self, "folder_tools", None)
                    return tools.icon(self.filePath(index)) if tools else folder_icon(name=self.fileName(index))
                return document_icon(self.fileInfo(index).suffix())
            ic = super().data(index, role)
            if isinstance(ic, QIcon) and not ic.isNull() and ic.availableSizes():
                return ic
            if not hasattr(self, "_fallback"):
                st = QApplication.style()
                self._fallback = (QIcon.fromTheme("folder", st.standardIcon(QStyle.StandardPixmap.SP_DirIcon)),
                                  QIcon.fromTheme("text-x-generic", st.standardIcon(QStyle.StandardPixmap.SP_FileIcon)))
            return self._fallback[0 if self.isDir(index) else 1]
        if role == Qt.ItemDataRole.TextAlignmentRole and index.column() == 1:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        return super().data(index, role)


def move_to_trash(path: str) -> bool:
    try:
        r = QFile.moveToTrash(path)
        if (r[0] if isinstance(r, tuple) else r):
            return (r[1] or True) if isinstance(r, tuple) else True
    except Exception:
        pass
    gio = shutil.which("gio")
    if gio:
        return subprocess.run([gio, "trash", path], capture_output=True).returncode == 0
    return False


class _TreeHandle(QWidget):
    """A panel szélén álló keskeny fül: mappa-ikon és függőleges „Mappák” felirat."""

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = on_dark()
        light = self.parent().light_ink                      # világos betű alá sötét, sötét alá világos sáv
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(4, 20, 30, 120) if light else QColor(255, 255, 255, 150))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 6, 6)
        pm = lucide_pixmap("folder-open", 14, page_icon("#9FE8DD" if dark else "#17838F"), 2)
        if pm is not None:
            p.drawPixmap((self.width() - 14) // 2, 10, pm)
        font = p.font()
        font.setPixelSize(13)                                # a fül szélességéhez mérve, nagy betűméretnél is kifér
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        p.setPen(QColor("#FFFFFF" if light else "#12303C"))
        p.translate(self.width(), 32)
        p.rotate(90)                                         # innen x lefelé, y balra nő: a szó a fül közepén áll
        p.drawText(QRectF(0, 0, max(0, self.height() - 38), self.width()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine,
                   tr("Mappák"))
        p.end()


class FolderTreePanel(QFrame):
    """Kicsúszó mappafa a fájlkezelő szélén: egérrávitelre a fájlok fölé csúszik. Két egymás
    melletti panelnél nem látszik: ott a mappafa a panel aljáról nyílik (fajlutvonal.py). Az aktuális mappa ki van jelölve, kattintásra oda ugrik; az egér elvitelére visszacsúszik."""
    NARROW, WIDE = 22, 330

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.setObjectName("ftree")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.handle = _TreeHandle(self)
        self.handle.setFixedWidth(self.NARROW)
        h.addWidget(self.handle)
        self.dmodel = ListedFilter(QFileSystemModel(self), self)
        self.dmodel.setFilter(_QDir.Filter.AllDirs | _QDir.Filter.NoDotAndDotDot)
        self.tree = QTreeView(self)
        self.tree.setModel(self.dmodel)
        for c in (1, 2, 3):
            self.tree.hideColumn(c)
        self.tree.setHeaderHidden(True)
        self.tree.setAnimated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setFrameShape(QFrame.Shape.NoFrame)
        self.tree.setMouseTracking(True)
        self.tree.clicked.connect(self._clicked)
        self.body = QWidget(self)
        bl = QVBoxLayout(self.body)
        bl.setContentsMargins(4, 4, 2, 2)
        bl.setSpacing(2)
        head = QHBoxLayout()
        head.setContentsMargins(6, 0, 0, 0)
        cap = QLabel("<b>Mappák</b>")
        head.addWidget(cap)
        head.addStretch(1)
        self.pin = QToolButton(self.body)
        self.pin.setText("📌")
        self.pin.setCheckable(True)
        self.pin.setAutoRaise(True)
        self.pin.setToolTip("Rögzítés: a mappafa nyitva marad, a fájlok mellé kerülnek")
        self.pin.toggled.connect(self._pin_toggled)
        head.addWidget(self.pin)
        bl.addLayout(head)
        self.drives = DriveRows(page, self.body)
        bl.addWidget(self.drives)
        bl.addSpacing(4)
        bl.addWidget(self.tree, 1)
        self.body.hide()
        h.addWidget(self.body, 1)
        self.root = None
        self.anim = _QVA(self)
        self.anim.setDuration(190)
        self.anim.setEasingCurve(_QEC.Type.OutCubic)
        self.anim.valueChanged.connect(lambda v: self._set_width(int(v)))
        self.open_timer = QTimer(self, singleShot=True, interval=250)
        self.open_timer.timeout.connect(lambda: self._slide(True))
        self.close_timer = QTimer(self, singleShot=True, interval=300)
        self.close_timer.timeout.connect(lambda: self._slide(False))
        self._w = self.NARROW
        self.pinned = False
        self.glass = False
        self._style()

    def _style(self):
        dark = on_dark()
        bg, border, text = (("#1B2027", "rgba(255,255,255,35)", "#E6EAEE") if dark
                            else ("#F6FAFB", "rgba(0,0,0,40)", "#1D2B33"))
        self.glass = self.page.ctrl.opt("glass", True)
        if self.glass:                                             # a keretét a paintEvent rajzolja
            text = page_text(text)
            bg, border = "transparent", "transparent"
        self.light_ink = QColor(text).lightness() > 128
        self.setStyleSheet(
            f"QFrame#ftree {{ background: {bg}; border: 1px solid {border};"
            " border-top-left-radius: 10px; border-bottom-left-radius: 10px; }" + self.tree_sheet())
        self._clip_views()
        self.update()

    def tree_sheet(self) -> str:
        """A mappafa sorai; a panel alján nyíló fiók fája is ilyen (fajlutvonal.py)."""
        dark = on_dark()
        text = "#E6EAEE" if dark else "#1D2B33"
        if self.page.ctrl.opt("glass", True):
            text = page_text(text)
        return (
            f"QTreeView {{ background: transparent; color: {text}; padding: 2px; outline: 0; }}"
            f"QLabel {{ color: {text}; background: transparent; }}"
            "QToolButton { border-radius: 6px; padding: 2px 4px; }"
            "QToolButton:checked { background: qlineargradient(x1:0, y1:0, x2:1, y2:1,"
            " stop:0 #3FC1B0, stop:1 #1E9BA8); }"
            "QTreeView::item { padding: 3px 2px; border-radius: 5px; }"
            "QTreeView::item:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:1,"
            " stop:0 #EEB04A, stop:1 #E07D2C); color: #FFFFFF; }"
            "QTreeView::item:selected { background: qlineargradient(x1:0, y1:0, x2:1, y2:1,"
            " stop:0 #3FC1B0, stop:1 #1E9BA8); color: #FFFFFF; }"
            "QScrollBar:vertical, QScrollBar:horizontal { background: transparent; border: 0;"
            " width: 9px; height: 9px; margin: 2px; }"
            f"QScrollBar::handle {{ background: {'rgba(255,255,255,70)' if dark else 'rgba(0,0,0,55)'};"
            " border-radius: 4px; min-height: 28px; min-width: 28px; }"
            "QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }"
            "QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }")

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.glass:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.8, 0.8, 11, -0.8)       # a külső oldala a fájlkezelő széléhez simul
        path = QPainterPath()
        path.addRoundedRect(r, 11, 11)
        edge = QLinearGradient(r.topLeft(), r.bottomLeft())
        for at, alpha in ((0, 215), (0.25, 110), (0.6, 70), (1, 170)):
            edge.setColorAt(at, QColor(255, 255, 255, alpha))
        p.setPen(QPen(edge, 1.4))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.end()

    def _clip_views(self):
        """A mappafa alatt ne jelenjenek meg a fájlnevek."""
        self.page.clip_files()

    def place(self):
        v = QRect(self.page.views.mapTo(self.page, QPoint(0, 0)), self.page.views.size())
        if self.pinned and self._w != self.wide():           # szűkebb vagy szélesebb lett a panel
            self._w = self.wide()
            self._make_room()
        high = v.height() - self.page.drawer.covered(self.page.views)         # a nyitott elérési út fölött ér véget
        self.setGeometry(v.right() + 1 - self._w, v.top(), self._w, high)
        self.drives.cap(high)
        self._clip_views()
        self.raise_()

    def wide(self) -> int:
        """Nyitva ennyire széles; keskeny panelben a fájloknak is marad hely."""
        room = self.page.views.width()
        return max(150, min(self.WIDE, room // 2 if self.pinned else room - self.NARROW))

    def put_away(self):
        """Nem látszik: a fájloké az egész hely."""
        self.hide()
        self.anim.stop()
        self.open_timer.stop()
        self.pinned = False
        self._set_width(self.NARROW)
        self.page.set_view_margins(right=0, left=0)

    def _make_room(self):
        """A fájlok a fül, rögzítve az egész mappafa mellett kezdődnek."""
        room = (self.wide() if self.pinned else self.NARROW) + 4
        self.page.set_view_margins(left=0, right=room)

    def _pin_key(self) -> str:
        """Két panelnél a két mappafa külön rögzíthető."""
        first = len(self.page.panes()) > 1 and self.page.main is self.page
        return "files_tree_pinned_first" if first else "files_tree_pinned"

    def _set_width(self, w):
        self._w = w
        self.body.setVisible(w > self.NARROW + 20)
        self.place()

    def set_pinned(self, on):
        """Rögzítve: mindig nyitva, és a fájlnézet helyet ad neki (nem takarja ki)."""
        self.pin.blockSignals(True)
        self.pin.setChecked(on)
        self.pin.blockSignals(False)
        self._pin_toggled(on, save=False)

    def _pin_toggled(self, on, save=True):
        self.pinned = on
        if save:
            self.page.ctrl.settings.setValue("opt/" + self._pin_key(), on)
        self.handle.setVisible(not on)
        self._make_room()
        if on:
            self.anim.stop()
            self._style()
            self._set_width(self.wide())
            self.drives.refresh()
            self.sync(self.page.current())
        elif not self.underMouse():
            self._slide(False)
        QTimer.singleShot(0, self.place)

    def _slide(self, wide):
        if self.pinned:
            return
        if wide and not self.underMouse():
            return
        if wide:
            self._style()
            self.drives.refresh()
            self.sync(self.page.current())
        self.anim.stop()
        self.anim.setStartValue(self._w)
        self.anim.setEndValue(self.wide() if wide else self.NARROW)
        self.anim.setDuration(felulet.duration(190))
        self.anim.start()

    def enterEvent(self, e):
        super().enterEvent(e)
        self.close_timer.stop()
        if self._w < self.wide() and not self.pinned:
            self.open_timer.start()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self.open_timer.stop()
        self.close_timer.start()

    def set_root(self, path):
        path = os.path.normpath(path or "/")
        if path == self.root:
            return
        self.root = path
        self.tree.setRootIndex(self.dmodel.setRootPath(path))

    def set_hidden(self, on):
        f = _QDir.Filter.AllDirs | _QDir.Filter.NoDotAndDotDot
        self.dmodel.setFilter(f | _QDir.Filter.Hidden if on else f)
        self.dmodel.set_show_listed(on)

    def sync(self, path):
        """Az aktuális mappa kijelölése a fában (a szülők kinyílnak), fölötte a meghajtójáé."""
        self.drives.mark()
        self.dmodel.enter(path)
        idx = self.dmodel.index(path)
        if idx.isValid():
            self.tree.setCurrentIndex(idx)
            self.tree.scrollTo(idx, QAbstractItemView.ScrollHint.PositionAtCenter)

    def _clicked(self, idx):
        path = self.dmodel.filePath(idx)
        self.page.activate()                                 # az eszköztár is erre a panelre váltson
        if path and os.path.normpath(path) != self.page.current():
            self.page.go(path)


class _SpaceProbe(QObject):
    """Panelenként egy lekérdezés és legfeljebb egy várakozó frissítés."""
    ready = pyqtSignal(str, object)

    def __init__(self, pane):
        super().__init__(pane)
        self.pane = pane
        self.requested = self.running = None
        self.again = False
        self.delay = QTimer(self, singleShot=True, interval=60)
        self.delay.timeout.connect(self.start)
        self.ready.connect(self.complete, Qt.ConnectionType.QueuedConnection)

    def request(self, path):
        if self.requested != path:
            self.requested = path
            self.display(None)
        if self.running is None:
            from .profil import file_limits
            if not self.delay.isActive():
                self.delay.start(file_limits(self.pane.ctrl.settings)[2])
        else:
            self.again = True

    def start(self):
        path = self.running = self.requested
        def read():
            try:
                result = os.statvfs(path)
            except (OSError, ValueError):
                result = None
            try:
                self.ready.emit(path, result)
            except RuntimeError:
                pass
        threading.Thread(target=read, daemon=True, name="kapocs-hely").start()

    def complete(self, path, result):
        self.running = None
        if path == self.requested and path == self.pane.current():
            self.display(result)
        if self.again:
            self.again = False
            self.request(self.requested)

    def display(self, stats):
        bar = self.pane.crumb
        text = ""
        if stats and stats.f_blocks:
            free = human_size(stats.f_bavail * stats.f_frsize)
            total = human_size(stats.f_blocks * stats.f_frsize)
            text = f"{free} {tr('szabad')} / {total}"
        part = min(1., max(0., 1 - stats.f_bavail / stats.f_blocks)) if text else 0.
        visible = bool(text and self.pane.ctrl.opt("space_strip", True))
        if (bar.space.text(), bar.strip.part, bar.show_usage) == (text, part, visible):
            return
        bar.space.setText(text)
        bar.space.setToolTip(text)
        bar.strip.part = part
        bar.show_usage = visible
        bar.strip.setToolTip(f"{part:.0%} {tr('foglalt')}")
        bar.fit_strip()
        bar.strip.update()


class _DriveStrip(QWidget):
    """A meghajtókártyák foglaltságjelzője az útvonal mellett."""
    part = 0.

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        light = self.palette().color(QPalette.ColorRole.WindowText).lightness() > 128
        bar = QRectF(4, 0, self.width()-12, 9)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 46) if light else QColor(18, 48, 60, 46))
        p.drawRoundedRect(bar, 4.5, 4.5)
        if self.part > 0:
            p.setBrush(QColor(255, 122, 96) if self.part > .92 else QColor(255, 196, 92)
                       if self.part > .8 else QColor(84, 222, 202))
            bar.setWidth(max(9., bar.width()*self.part))
            p.drawRoundedRect(bar, 4.5, 4.5)
        p.end()


class PathBreadcrumbBar(QFrame):
    """Dolphin-szerű kattintható elérési út sáv; üres részre vagy gombra kattintva kézzel szerkeszthető."""

    path_clicked = pyqtSignal(str)
    edit_requested = pyqtSignal()
    edit_finished = pyqtSignal()
    menu_closed = pyqtSignal()
    path_shown = pyqtSignal(str)

    def __init__(self, line_edit: QLineEdit, parent=None):
        super().__init__(parent)
        self._line_edit = line_edit
        self._editing = False
        self._current_path = ""
        self.root_menu = None                                # root_menu() → QMenu: a „/” ezt nyitja, nem a gyökeret
        self.menu = None

        self.setObjectName("crumb_bar")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 1, 4, 1)
        lay.setSpacing(0)

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setStyleSheet("background: transparent;")

        self._inner = QWidget(self._scroll)
        self._inner.setStyleSheet("background: transparent;")
        self._crumb_lay = QHBoxLayout(self._inner)
        self._crumb_lay.setContentsMargins(2, 0, 2, 0)
        self._crumb_lay.setSpacing(1)
        self._scroll.setWidget(self._inner)

        self._edit_btn = QToolButton(self)
        ic = lucide_icon("pencil", "#5D6166")
        if ic.isNull():
            self._edit_btn.setText("✎")
        else:
            self._edit_btn.setIcon(ic)
            self._edit_btn.setIconSize(QSize(15, 15))
        self._edit_btn.setAutoRaise(True)
        self._edit_btn.setToolTip("Útvonal kézi szerkesztése (Ctrl+L)")
        self._edit_btn.clicked.connect(self.start_edit)

        # hosszú útvonalnál a vége, a megnyitott mappa látsszon
        steps = self._scroll.horizontalScrollBar()
        steps.rangeChanged.connect(lambda _low, high: steps.setValue(high))

        lay.addWidget(self._scroll, 1)
        lay.addWidget(self._line_edit, 1)
        self.strip = _DriveStrip()
        self.strip.setFixedHeight(9)
        self.strip.hide()
        lay.addWidget(self.strip, 0, Qt.AlignmentFlag.AlignVCenter)
        self.show_usage = False
        self.space = StatusText()
        self.space.setStyleSheet("background: transparent;")
        lay.addWidget(self.space)
        lay.addWidget(self._edit_btn, 0)

        self._line_edit.hide()
        self._apply_style()

    def _apply_style(self):
        dark = on_dark()
        bg = "rgba(255,255,255,0.06)" if dark else "rgba(255,255,255,0.72)"
        border = "rgba(255,255,255,0.16)" if dark else "rgba(0,0,0,0.14)"
        if page_pane():
            bg, border = glass_css(255, 255, 255, 170, dark), "rgba(255,255,255,0.55)"
        self.setStyleSheet(
            f"QFrame#crumb_bar {{ background: {bg}; border: 1px solid {border}; border-radius: 8px; }}"
        )

    def fit_strip(self):
        room = self.width() - self.space.sizeHint().width() - self._edit_btn.sizeHint().width() - 112
        self.strip.setFixedWidth(max(52, min(224, self.width() // 4, room)))
        self.strip.setVisible(self.show_usage and not self._editing and room >= 52)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_strip()

    def set_path(self, path: str):
        self._current_path = os.path.normpath(path) if path else ""
        self._apply_style()
        if not self._editing:
            self._rebuild()
        self.path_shown.emit(self._current_path)

    def _clear(self):
        while self._crumb_lay.count():
            item = self._crumb_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _rebuild(self):
        self._clear()
        if not self._current_path:
            return

        parts = os.path.normpath(self._current_path).split(os.sep)
        nodes = []
        if self._current_path.startswith(os.sep):
            nodes.append(("/", "/"))
            acc = ""
            for p in parts[1:]:
                if not p:
                    continue
                acc = f"{acc}/{p}" if acc else f"/{p}"
                nodes.append((p, acc))
        else:
            acc = ""
            for p in parts:
                if not p:
                    continue
                acc = os.path.join(acc, p) if acc else p
                nodes.append((p, acc))

        c = tones()                                # ugyanaz a keretes gomb, mint az FTP / NAS oldalon

        for i, (label, target) in enumerate(nodes):
            btn = QPushButton(label.replace("&", "&&"), self._inner)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(target)
            is_last = i == len(nodes) - 1
            back, edge, weight = (c["hover"], c["edge"], 600) if is_last else (c["button"], c["line"], 400)
            btn.setStyleSheet(
                f"QPushButton {{ background: {back}; color: {c['text']}; border: 1px solid {edge};"
                f" border-radius: 6px; padding: 2px 8px; font-weight: {weight}; min-height: 18px; }}"
                f"QPushButton:hover {{ background: {c['hover']}; border-color: {c['edge']}; }}"
            )
            if target == "/" and self.root_menu is not None:
                btn.setToolTip("Meghajtók: minden csatlakoztatott meghajtó és pendrive")
                btn.clicked.connect(lambda _=False, b=btn: self._open_menu(b))
            else:
                btn.clicked.connect(lambda _=False, dest=target: self.path_clicked.emit(dest))
            self._crumb_lay.addWidget(btn)

            if not is_last:
                sep = QLabel("›", self._inner)
                sep.setStyleSheet(f"color: {c['muted']}; padding: 0 1px; background: transparent;")
                self._crumb_lay.addWidget(sep)

        self._crumb_lay.addStretch(1)
        timer = QTimer(self._scroll, singleShot=True, interval=0)          # az útvonalsávval együtt szűnik meg
        timer.timeout.connect(lambda: self._scroll.horizontalScrollBar().setValue(
            self._scroll.horizontalScrollBar().maximum()))
        timer.timeout.connect(timer.deleteLater)
        timer.start()

    def _open_menu(self, button):
        """A gomb alatt nyílik; ha ott nem fér el a képernyőn, fölötte."""
        menu = self.root_menu()
        menu.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)         # a „/” második kattintása csak becsukja
        menu.aboutToHide.connect(self._menu_closed)
        self.menu = menu
        spot, high = button.mapToGlobal(QPoint(0, button.height() + 3)), menu.sizeHint().height()
        if spot.y() + high > button.screen().availableGeometry().bottom():
            spot = button.mapToGlobal(QPoint(0, -3 - high))
        menu.popup(spot)

    def _menu_closed(self):
        menu, self.menu = self.menu, None
        if menu is not None:
            menu.deleteLater()
        self.menu_closed.emit()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self._editing:
            self.start_edit()
            return
        super().mousePressEvent(event)

    def start_edit(self):
        if self._editing:
            return
        self._editing = True
        self.fit_strip()
        self._scroll.hide()
        self._edit_btn.hide()
        self._line_edit.setText(self._current_path)
        self._line_edit.show()
        self._line_edit.setFocus()
        self._line_edit.selectAll()
        self.edit_requested.emit()

    def end_edit(self, submit: bool = False):
        if not self._editing:
            return
        self._editing = False
        self.fit_strip()
        self._line_edit.hide()
        self._scroll.show()
        self._edit_btn.show()
        self._rebuild()
        self.edit_finished.emit()
        if submit:
            self.path_clicked.emit(os.path.expanduser(self._line_edit.text().strip()))


class StatusText(QLabel):
    """Az állapotsor egy sora: ha nem fér ki, a közepe marad el. Hosszú fájlnévnél se kérjen több helyet, mert
    a széles képernyős asztali módban azzal az egész ablakot szélesítené."""
    def __init__(self):
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())

    def paintEvent(self, _event):
        area = self.contentsRect()
        painter = QPainter(self)
        painter.setPen(self.palette().color(QPalette.ColorRole.PlaceholderText))
        painter.drawText(area, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine,
                         self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideMiddle, area.width()))


class StatusRow(QWidget):
    """Az állapotsor: balra a művelet, jobbra a kijelölt fájl adatai. Ha a kettő együtt nem fér ki, a jobb oldali
    legfeljebb a hely felét kapja, különben kiszorítaná a művelet állását."""
    left = right = None

    def fit(self):
        if self.left is None or self.right is None:
            return
        layout = self.layout()
        others = [w for w in self.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
                  if w not in (self.left, self.right) and not w.isHidden()]
        room = self.width() - sum(w.sizeHint().width() if w.maximumWidth() > 4000 else w.maximumWidth()
                                  for w in others) - layout.spacing() * (len(others) + 1)
        self.right.setMaximumWidth(max(0, room // 2, room - self.left.sizeHint().width()))

    def event(self, event):
        if event.type() == QEvent.Type.LayoutRequest:           # új szöveg, vagy megjelent a csík, a Mégse gomb
            self.fit()
        return super().event(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()


class _Toolbar(QWidget):
    """Keskeny ablakban előbb a szabad hely, aztán a cím tűnik el; a gombok mindig elérhetők."""
    def __init__(self, parent):
        super().__init__(parent)
        self.optional = ()

    def minimumSizeHint(self):
        size = super().minimumSizeHint()
        spare = sum(w.minimumSizeHint().width() + self.layout().spacing() for w in self.optional if not w.isHidden())
        return QSize(max(0, size.width() - spare), size.height())

    def fit(self):
        layout = self.layout()
        need = layout.minimumSize().width()
        need -= sum(w.minimumSizeHint().width() + layout.spacing() for w in self.optional if not w.isHidden())
        for w in reversed(self.optional):                    # a legfontosabb kap helyet először
            need += w.minimumSizeHint().width() + layout.spacing()
            w.setVisible(need <= self.width())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()


class FilesPage(PaneEffect, QWidget):
    """Egyszerű fájlkezelő: böngészés, megnyitás, küldés, másolás, átnevezés, kuka.

    Két panelnél a második egy másik FilesPage (main=az első): saját mappája, nézete és előzményei
    vannak, az eszköztár, az állapotsor, a kuka és a fájlműveletek viszont közösek. Az eszköztár mindig
    az aktív panelre hat (pane())."""
    pane_changed = pyqtSignal()

    def __init__(self, ctrl, parent=None, main=None):
        super().__init__(parent)
        self.ctrl = ctrl
        self.main = main or self
        self.second = None
        self._active = self
        self._margins = [0, 0, 0]                            # a nézet melletti hely: jobbra, alul, balra
        self.drive = None
        self.history, self.future = [], []
        self.trail, self.ahead = [], []                      # más meghajtók, ahol előtte járt: [(meghajtó, mappa)]
        self.cut_mode = False
        self._can_cancel = False
        if main is not None:
            self.ops = main.ops
        else:
            self.ops = FileOps(self)
            self.ops.sig_progress.connect(self._set_status)
            # Az oldal törlése a későbbi állapotfrissítést is megszünteti.
            self._status_timer = QTimer(self, singleShot=True, interval=5000)
            self._status_timer.timeout.connect(self._status_again)
            self.ops.sig_done.connect(self._ops_done)
            self.ops.sig_percent.connect(self._set_percent)
            self.ops.sig_password.connect(self._ask_archive_password)
            self.ops.sig_cancellable.connect(self._set_cancellable)
            self.ops.sig_stats.connect(self._transfer_stats)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(*((0, 0, 0, 0) if main else (16, 14, 16, 10)))
        lay.setSpacing(8)

        self.toolbar = _Toolbar(self)
        bar = QHBoxLayout(self.toolbar)
        bar.setContentsMargins(0, 0, 0, 0)
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.RichText)
        f = self.title.font()
        f.setPointSizeF(f.pointSizeF() * 1.35)
        self.title.setFont(f)
        bar.addWidget(self.title)
        bar.addSpacing(6)
        self.free = QLabel()
        self.free.setStyleSheet("color: palette(placeholder-text);")
        st = self.style()

        lucide_for = {"go-previous": "arrow-left", "go-next": "arrow-right", "go-up": "arrow-up",
                      "go-home": "house", "view-list-icons": "layout-grid", "view-list-details": "list",
                      "folder-new": "folder-plus", "preview": "image", "split": "columns-2", "rows": "rows-2"}

        def tbtn(sp, theme, tip, fn):
            b = QToolButton()
            ic = lucide_icon(lucide_for.get(theme, ""), "#3B4350") if theme in lucide_for else QIcon()
            b.setIcon(ic if not ic.isNull() else QIcon.fromTheme(theme, st.standardIcon(sp)))
            b.setIconSize(QSize(30, 30) if uses_glass_tiles() else QSize(20, 20))
            b.setToolTip(tip)
            b.setAutoRaise(True)
            b.clicked.connect(fn)
            bar.addWidget(b)
            return b

        SP = QStyle.StandardPixmap
        self.b_back = tbtn(SP.SP_ArrowBack, "go-previous", "Vissza (Alt+Bal)", lambda: self.pane().back())
        self.b_fwd = tbtn(SP.SP_ArrowForward, "go-next", "Előre (Alt+Jobb)", lambda: self.pane().forward())
        self.b_up = tbtn(SP.SP_ArrowUp, "go-up", "Fel egy szintet (Backspace)", lambda: self.pane().up())

        self.b_home = tbtn(SP.SP_DirHomeIcon, "go-home", "Meghajtók: minden csatlakoztatott meghajtó és pendrive",
                           lambda: self.drive_picker.toggle())

        self.path = QLineEdit()
        self.path.setToolTip("Írj be egy útvonalat, és nyomj Entert")
        self.path.returnPressed.connect(self._submit_path_edit)

        self.crumb = PathBreadcrumbBar(self.path, self)
        self.space_probe = _SpaceProbe(self)
        self.crumb.path_clicked.connect(self.go)
        self.crumb.root_menu = lambda: self.main.drive_picker.menu(self)
        bar.addStretch(1)

        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍 Keresés…")
        self.search.setToolTip("Keresés név szerint ebben a mappában és az almappáiban")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(240)
        self.search.textChanged.connect(lambda text: self.pane()._filter(text))
        bar.addWidget(self.search)
        self.b_icons = tbtn(SP.SP_FileDialogContentsView, "view-list-icons",
                            "Ikonok nézet (Ctrl + görgő: ikonméret)", lambda: self.pane().set_mode("icons"))
        self.b_details = tbtn(SP.SP_FileDialogDetailedView, "view-list-details",
                              "Részletek nézet", lambda: self.pane().set_mode("details"))
        for b in (self.b_icons, self.b_details):
            b.setCheckable(True)
        tbtn(SP.SP_FileDialogNewFolder, "folder-new", "Új mappa (Ctrl+Shift+N)", lambda: self.pane().new_folder())
        self.b_hidden = QToolButton()
        eye = lucide_icon("eye", "#3B4350")
        if eye.isNull():
            self.b_hidden.setText("👁")
        else:
            self.b_hidden.setIcon(eye)
            self.b_hidden.setIconSize(self.b_home.iconSize())
        self.b_hidden.setCheckable(True)
        self.b_hidden.setAutoRaise(True)
        self.b_hidden.setToolTip("Rejtett fájlok mutatása (Ctrl+H)")
        self.b_hidden.setChecked(ctrl.opt("files_hidden", False))
        self.b_hidden.toggled.connect(self._toggle_hidden)
        bar.addWidget(self.b_hidden)
        self.b_rows = tbtn(SP.SP_TitleBarNormalButton, "rows", "", self._toggle_direction)
        self.b_preview = tbtn(SP.SP_FileDialogInfoView, "preview", "Előnézet a kijelölt fájlról", lambda: None)
        self.b_split = tbtn(SP.SP_TitleBarNormalButton, "split", "Két mappa egymás mellett (F3)", lambda: None)
        for button, theme in ((self.b_rows, "view-split-top-bottom"), (self.b_preview, "view-preview"),
                              (self.b_split, "view-split-left-right")):
            if button.icon().isNull():
                button.setIcon(QIcon.fromTheme(theme))
        self.b_preview.setCheckable(True)
        self.b_split.setCheckable(True)
        bar.addSpacing(6)
        bar.addWidget(self.free)
        self.search.setMinimumWidth(90)
        self.toolbar.optional = (self.free, self.title)
        lay.addWidget(self.toolbar)
        self.toolbar.setVisible(main is None)

        self.model = FileTypeFilter(self)
        self.thumb_loader = ThumbLoader(parent=self)
        self.apply_thumbs_opt()
        self.model.setReadOnly(True)
        self.model.setNameFilterDisables(False)
        self._apply_hidden()

        self.tree = DetailView()
        self.tree.setModel(self.model)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.tree.setRootIsDecorated(False)
        self.tree.setItemsExpandable(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(True)
        hdr = self.tree.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, hdr.ResizeMode.Stretch)
        for c, w in ((1, 100), (2, 150), (3, 150)):
            hdr.resizeSection(c, w)

        self.icons = IconView()
        self.icons.setModel(self.model)
        self.icons.setViewMode(QListView.ViewMode.IconMode)
        self.icons.setResizeMode(QListView.ResizeMode.Adjust)
        self.icons.setMovement(QListView.Movement.Static)
        self.icons.setWordWrap(True)
        self.icons.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.icons.setItemDelegate(IconNameDelegate(self.icons))
        self.icons.setUniformItemSizes(True)
        self.icons.setSpacing(6)
        self.icons.viewport().installEventFilter(self)
        self.path.installEventFilter(self)
        for v in (self.tree, self.icons):
            v.installEventFilter(self)
            v.viewport().installEventFilter(self)
        self._set_icon_size(int(ctrl.settings.value("files/icon_size", 64)))

        for v in (self.tree, self.icons):
            v.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
            v.setDragEnabled(True)
            v.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
            v.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            v.customContextMenuRequested.connect(self._menu)
            v.activated.connect(self._activated)
            v.folder_drop = FolderDrop(v, self.model, self._transfer_to, self.other_views, self.current)
            v.selectionModel().selectionChanged.connect(lambda *_: self._update_status())
        self.model.directoryLoaded.connect(lambda _p: self._update_status())
        self.views = QStackedWidget()
        self.views.addWidget(self.tree)
        self.views.addWidget(self.icons)
        # egy panel: üvegkeret, benne az elérési út és a fájlok
        self.frame = QFrame(self)
        self.frame.setObjectName("filePane")
        inside = QVBoxLayout(self.frame)
        inside.setContentsMargins(5, 5, 5, 5)
        inside.setSpacing(5)
        self.crumb.setFixedHeight(self.crumb.fontMetrics().height() + 20)
        inside.addWidget(self.crumb)
        inside.addWidget(self.views, 1)
        self.split = QSplitter(Qt.Orientation.Horizontal, self)
        self.split.setChildrenCollapsible(False)
        self.split.setHandleWidth(8)
        self.split.addWidget(self.frame)
        self.split.splitterMoved.connect(lambda *_: self._panes_moved())
        lay.addWidget(self.split, 1)
        self.results = SubfolderResults(self, lambda: getattr(self.model, "thumbs", None))
        self.results.chosen.connect(self._show_result)
        self.results.icons.setItemDelegate(IconNameDelegate(self.results.icons))
        self.results.icons.itemDelegate().full_name.size_column = 2     # itt az 1. oszlop a hely
        self.results.icons.viewport().installEventFilter(self)       # Ctrl + görgő: ikonméret
        self.results.set_icon_size(self.icons.iconSize(), self.icons.gridSize())
        self.thumb_loader.ready.connect(self.results.model.thumb_ready)
        self.thumb_loader.ready.connect(self.effect_news)
        self.thumb_loader.views = [self.tree, self.icons, self.results.tree, self.results.icons]
        inside.addWidget(self.results, 1)
        for v in (self.results.icons, self.results.tree):
            v.installEventFilter(self)

        self.drawer = PathDrawer(self)
        self.ftree = FolderTreePanel(self)
        self.drawer.add_tree(self.ftree)
        for view in (self.tree, self.icons, self.results.tree, self.results.icons, self.ftree.tree, self.drawer.tree):
            view.viewport().setProperty("kapocsFileItems", True)
        self.ftree.set_hidden(self.b_hidden.isChecked())
        self.apply_tree_opt()
        self.view = self.tree

        self.status = StatusText()
        from .atviteli_uveg import TransferBar
        self.bar = TransferBar(self.ctrl)
        self.bar.setRange(0, 100)
        self.bar.setFixedWidth(220)
        self.bar.setFixedHeight(16)
        self.bar.setFormat("%p%")
        self.bar.hide()

        # magától nem nyílik meg: a fő oldalon csak a futó művelet vékony sávja látszik
        if main is not None:
            self.transfer = main.transfer
        else:
            self.transfer = TransferPanel(self, may_show=lambda: not getattr(self.ctrl, "locked", False))
            self.transfer.finished_hidden.connect(lambda text: self.ctrl.notify("Fájlkezelő", text))
            self.transfer.bind(self.ops)
            self.ops.sig_queue.connect(self._queue_changed)
            self.transfer.open_dest.connect(lambda d: d and os.path.isdir(d) and self.pane().go(d))
            lay.addWidget(self.transfer.strip)

        self.status_bar = StatusRow(self)
        self.status_bar.setVisible(main is None)
        status_row = QHBoxLayout(self.status_bar)
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.addWidget(self.status, 1)
        status_row.addWidget(self.bar)
        self.stop_btn = QPushButton("Megszakítás")
        self.stop_btn.setToolTip("A másolás/áthelyezés leállítása (a félkész fájl törlődik, az eredeti megmarad)")
        self.stop_btn.clicked.connect(self.ops.cancel)
        self.stop_btn.hide()
        status_row.addWidget(self.stop_btn)
        self.preview_info = StatusText()
        status_row.addWidget(self.preview_info)
        self.status_bar.left, self.status_bar.right = self.status, self.preview_info
        lay.addWidget(self.status_bar)
        self.bin = main.bin if main else GlassBin(self)
        self.fx = main.fx if main else GlassFx(self)
        for v in (self.tree, self.icons):
            v.fx = v.folder_drop.fx = self.fx
            self.fx.watch(v)
        self.light = main.light if main else IconLight(self)
        for v in (self.icons, self.results.icons):
            self.light.watch(v)
        self.icons.light = self.light
        fajlmuhely.setup(self)
        self.fill = main.fill if main else CaptionFill(self, self.light)
        self.traces = main.traces if main else Traces(self.light)
        self.sync = main.sync if main else SyncPulse(self, self.light)
        self.icons.itemDelegate().fill = self.tree.fill = self.fill
        self.layers = self.icons.itemDelegate().layers = VersionLayers(self, self.light)
        self.glass = GlassDetails(self, self.light)
        self.icons.glass = self.icons.itemDelegate().glass = self.glass
        self.fan = main.fan if main else FolderFan(self, self.light)
        self.wheel_fan = WheelFan(self, self.fan)
        self.lens = main.lens if main else GlassLens(self, self.light)
        self.lens_watch = LensWatch(self, self.lens)
        if main is None:
            self.dust = Porhid(self)

        def key(keys, fn):
            for k in keys:
                for v in (self.tree, self.icons):
                    QShortcut(QKeySequence(k), v, activated=fn,
                              context=Qt.ShortcutContext.WidgetShortcut)
        self.tools = fajleszkozok.FileTools(self, self.bin)
        self.model.sourceModel().folder_tools = self.tools
        self.results.model.folder_tools = self.tools
        if main is None:
            self.ops.sig_undo.connect(self.tools.remember)
        else:                                                # a visszavonás a két panelen közös
            self.tools.stack, self.tools.recent = main.tools.stack, main.tools.recent
        self.tools.shortcuts = []
        for view in (self.icons, self.tree, self.results.icons, self.results.tree):
            for feature, seq, fn in (("quick_preview", "Space", self.tools.preview),
                                     ("file_undo", "Ctrl+Z", self.tools.revert)):
                action = QShortcut(QKeySequence(seq), view, activated=fn,
                                   context=Qt.ShortcutContext.WidgetShortcut)
                action.setProperty("feature", feature)
                action.setEnabled(self.tools.enabled[feature])
                self.tools.shortcuts.append(action)
        key(["Backspace", "Alt+Up"], self.up)
        key(["Alt+Left"], self.back)
        key(["Alt+Right"], self.forward)
        key(["F2"], self.rename)
        key(["Shift+F6"], self.bulk_rename)
        key(["Alt+Return", "Alt+Enter"], self.properties)
        key(["Delete"], self.delete_key)
        key(["Shift+Delete"], self.delete_forever)
        key(["Ctrl+C"], lambda: self.copy(False))
        key(["Ctrl+X"], lambda: self.copy(True))
        key(["Ctrl+V"], self.paste)
        key(["Ctrl+Shift+N"], self.new_folder)
        if main is None:                                     # az első panel gyorsbillentyűi a másodikban is élnek
            for seq, fn in (("Ctrl+H", self.b_hidden.toggle), ("Ctrl+L", lambda: self.pane()._focus_path()),
                            ("F3", self.b_split.click)):
                QShortcut(QKeySequence(seq), self, activated=fn,
                          context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        for v in (self.icons, self.tree):
            v.verticalScrollBar().rangeChanged.connect(lambda *_: self.fit_views())
        self.preview = None
        if main is None:
            self.drive_picker = DrivePicker(self)
            self.preview = PreviewPanel(self)
            self.preview.info_changed.connect(self.preview_info.setText)
            self.b_preview.toggled.connect(self._toggle_preview)
            self.b_split.toggled.connect(self._toggle_split)
            self._show_direction()
        self._style_frame()
        self._update_nav()
        self.set_mode(str(ctrl.settings.value("files/view", "icons")))
        if main is None:
            self.b_preview.setChecked(ctrl.opt("files_preview", False))
            if ctrl.opt("files_split", False):
                self.b_split.setChecked(True)

    # --- két panel
    def pane(self):
        """Az a panel, amelyikre az eszköztár és a bal sáv hat."""
        return self.main._active

    def panes(self) -> list:
        """A látható panelek."""
        main = self.main
        return [main, main.second] if main.second is not None and main.b_split.isChecked() else [main]

    def other_views(self) -> list:
        return [view for page in self.panes() if page is not self
                for view in (page.icons, page.tree, page.results.icons, page.results.tree)]

    def activate(self):
        main = self.main
        if main._active is self or self not in self.panes():
            return
        main.search.clear()                                  # a keresés az előző panelé volt
        main.drive_picker.dismiss()
        main._active = self
        main._sync_bar()
        main.pane_changed.emit()

    def _sync_bar(self):
        """Az eszköztár, a cím és az állapotsor az aktív panelt mutatja."""
        main, page = self.main, self.main._active
        main._sync_title()
        main.b_icons.setChecked(page.view is page.icons)
        main.b_details.setChecked(page.view is page.tree)
        for shown in main.panes():
            shown._style_frame()
        main._update_nav()
        main._update_free()
        page._update_status()
        main.toolbar.fit()

    def _drives_open(self) -> bool:
        picker = getattr(self.main, "drive_picker", None)
        return picker is not None and picker.is_open()

    def _sync_title(self):
        """A megnyitott meghajtó neve, a Meghajtók lapon pedig a lapé."""
        main = self.main
        if self._drives_open():
            main.title.setText(f"<b>{html.escape(tr('Meghajtók'))}</b>")
        elif main._active.drive is not None:
            main.title.setText(f"<b>{html.escape(main._active.drive.label)}</b>")

    def screen_changed(self, seen):
        """A főablak előkerült: a minimalizáláskor megállt üveghatások folytatják."""
        if seen:
            self.fx.recheck()
            for page in self.panes():
                page.glass.wake()

    def drives_toggled(self):
        """Kinyílt vagy becsukódott a Meghajtók lap."""
        self._sync_title()
        self._update_free()
        self._update_nav()
        self.pane()._update_status()
        for page in self.panes():
            page.drawer.handle.update()
        self.toolbar.fit()
        self.pane_changed.emit()

    def _style_frame(self):
        dark = on_dark()
        two = len(self.panes()) > 1
        line = "255,255,255" if dark else "20,50,64"
        alpha = 165 if two and self.main._active is self else 70
        self.frame.setStyleSheet(f"QFrame#filePane {{ background: rgba({line},{9 if dark else 5});"
                                 f" border: 1px solid rgba({line},{alpha}); border-radius: 10px; }}")
        self.split.setStyleSheet(f"QSplitter::handle {{ background: rgba({line},46); border-radius: 2px;"
                                 " margin: 0 3px; }"
                                 "QSplitter::handle:vertical { margin: 3px 0; }"
                                 f"QSplitter::handle:hover {{ background: rgba({line},150); }}")

    def restyle(self):
        """Témaváltás után."""
        for page in filter(None, (self, self.second)):
            page.crumb._apply_style()
            page.ftree._style()
            page.drawer.style()
            page._style_frame()
            for view in (page.icons, page.tree, page.results.icons, page.results.tree):
                view.viewport().update()

    def _toggle_split(self, on):
        self.ctrl.settings.setValue("opt/files_split", on)
        if on and self.second is None:
            self.second = FilesPage(self.ctrl, main=self)
            self.split.addWidget(self.second)
            state = self.ctrl.settings.value("files/split_state")
            if state is None or not self.split.restoreState(state):
                self.split.setSizes([1000, 1000])
            self._show_direction()
        if self.second is None:
            return
        second = self.second
        if not on:
            if self._active is second:
                self.activate()
            second.hide()
        else:
            if second.drive is None and self.drive is not None:
                second.open_beside(self)
            second.show()
            second._apply_hidden()
        self.apply_tree_opt()
        self._show_direction()
        self._sync_bar()
        QTimer.singleShot(0, self._panes_moved)
        if on and self.isVisible():                          # a bal sávban választott meghajtó ide nyílik
            second.activate()
            second.view.setFocus()

    def open_beside(self, first):
        """A második panel első mappája: a legutóbbi, különben ugyanaz, mint az elsőé."""
        saved = self.ctrl.settings.value("files/split_place", {}, type=dict)
        root, path = saved.get("root", ""), saved.get("path", "")
        if path and root and os.path.isdir(path):
            self.open_drive(Drive(saved.get("key") or root, root, saved.get("label") or root), path)
        else:
            self.open_drive(first.drive, first.current())

    def _vertical(self) -> bool:
        return self.split.orientation() == Qt.Orientation.Vertical

    def _toggle_direction(self):
        self.ctrl.settings.setValue("opt/files_split_rows", not self._vertical())
        self._show_direction()
        self.split.setSizes([1000, 1000])
        self.apply_tree_opt()                                # egymás mellett alul nyílik a mappafa
        QTimer.singleShot(0, self._panes_moved)

    def _show_direction(self):
        rows = self.ctrl.opt("files_split_rows", False)
        self.split.setOrientation(Qt.Orientation.Vertical if rows else Qt.Orientation.Horizontal)
        icon = lucide_icon("columns-2" if rows else "rows-2", "#3B4350")
        if not icon.isNull():
            self.b_rows.setIcon(icon)
        self.b_rows.setToolTip("A két panel egymás mellé" if rows else "A két panel egymás alá")
        self.b_rows.setEnabled(self.b_split.isChecked())

    def _panes_moved(self):
        if self.second is not None and self.b_split.isChecked():
            self.ctrl.settings.setValue("files/split_state", self.split.saveState())
        self.place_overlays()

    def drives_changed(self, drives):
        """A bal sáv meghajtólistája frissült: új adatok, illetve kihúzott meghajtó a második panelben."""
        for page in filter(None, (self, self.second)):
            for drive in drives:
                if page.drive is not None and page.drive.key == drive.key:
                    page.drive = drive
            for rows in (page.ftree.drives, page.drawer.drives):
                if rows.isVisible():                         # a csukott mappafa nyitáskor úgyis frissül
                    rows.refresh()
        self.tools.refresh_bin()                             # az új meghajtónak is lehet kukája

    def drive_removed(self, key):
        second = self.second
        if second is not None and second.drive is not None and second.drive.key == key:
            second.drive = None
            self.b_split.setChecked(False)

    # --- a fájlok fölött lebegő kuka és előnézet
    def panes_rect(self) -> QRect:
        return self.split.geometry()

    def float_rect(self, resting=False) -> QRect:
        """Ahol a Kuka és az előnézet lebeghet: az elérési út füle fölött. resting: csukott füllel számolva."""
        area, drawers = self.panes_rect(), [page.drawer for page in self.panes() if page.drawer.on]
        if drawers:
            high = max(drawer._h if drawer.pinned or not resting else drawer.NARROW for drawer in drawers)
            area.setBottom(area.bottom() - high - PathDrawer.EDGE)
        return area

    def path_moved(self):
        """Nyílik vagy csukódik az elérési út: ami a panel alján van, arrébb megy előle."""
        main = self.main
        self.ftree.place()
        main.bin.place(main.float_rect())
        if main.drive_picker.isVisible():
            main.drive_picker.place()
        if main.preview is not None and main.preview.isVisible():
            main.preview.place()

    def clip_files(self):
        """A nyitott üveg (mappafa, elérési út) alatt az éles fájlnevek ne látszódjanak, csak az elmosott képük."""
        tree, drawer = getattr(self, "ftree", None), getattr(self, "drawer", None)
        picker = getattr(self.main, "drive_picker", None)
        if picker is not None and picker.isVisible() and self.main.pane() is self:
            # az áttetsző meghajtóválasztó alatt a fájlok nem látszanak; a hide() a kijelölést és a fókuszt is elvinné
            for area in (self.views, self.results, tree, *(() if drawer.on else (self.crumb,))):
                area.setMask(QRegion(-2, -2, 1, 1))
            return
        if not self.crumb.mask().isEmpty():
            self.crumb.clearMask()
        if tree is not None and not tree.mask().isEmpty():
            tree.clearMask()
        for area in (self.views, self.results):
            wide = area.width()
            if (area is self.views and tree is not None and tree.glass and not tree.pinned
                    and tree._w > tree.NARROW):
                wide = max(1, wide - tree._w)
            low = drawer.covered(area) if drawer is not None and drawer.glass else 0
            if low or wide != area.width():
                area.setMask(QRegion(0, 0, wide, max(1, area.height() - low)))
            elif not area.mask().isEmpty():
                area.clearMask()

    def selected_rect(self) -> QRect:
        page = self.pane()
        index = page.view.currentIndex()
        if not index.isValid():
            return QRect()
        rect = page.view.visualRect(index)
        return QRect(page.view.viewport().mapTo(self, rect.topLeft()), rect.size())

    def place_overlays(self):
        for page in self.panes():
            page.drawer.place()
            page.ftree.place()
            page.fit_views()
        self.main.bin.place(self.main.float_rect())
        if self.main.drive_picker.isVisible():
            self.main.drive_picker.place()
        if self.main.preview is not None:
            self.main.preview.place()

    def set_view_margins(self, right=None, bottom=None, left=None):
        new = [old if value is None else value for old, value in zip(self._margins, (right, bottom, left))]
        if new != self._margins:
            self._margins = new
            self.views.setContentsMargins(new[2], 0, new[0], new[1])

    def fit_views(self):
        """Ha a lista a kuka alá érne, alul marad neki hely, így az utolsó sor sem lesz takarva."""
        if not hasattr(self, "bin") or not hasattr(self, "view"):
            return
        room, moved = self.bin.height() + 10, self.bin.moved_to() is not None
        if moved:
            room = self._moved_bin_room()
        view, bar = self.view, self.view.verticalScrollBar()
        if view is self.tree:
            need = self.model.rowCount(view.rootIndex()) * max(1, view.sizeHintForRow(0)) + view.header().height()
        else:
            need = bar.maximum() + bar.pageStep()
        above = self.main._vertical() and len(self.panes()) > 1 and self is self.main   # a felső panelt nem éri el
        full = self.views.height()
        wanted = room if (moved or not above) and not self.bin.isHidden() and need > full - room else 0
        if wanted != self._margins[1]:
            self.set_view_margins(bottom=wanted)
            self.ftree.place()

    def _moved_bin_room(self) -> int:
        """Az áthelyezett Kukának csak akkor kell hely a lista alatt, ha a panel aljánál áll."""
        main, bin_ = self.main, self.bin
        views = QRect(self.views.mapTo(main, QPoint(0, 0)), self.views.size())
        spot = bin_.spot(main.float_rect(resting=True))
        room = views.bottom() - spot.top() + 3
        return room if spot.intersects(views) and 0 < room <= bin_.height() + 40 else 0

    def _toggle_preview(self, on):
        if not on and not self.preview.may_leave():
            self.b_preview.blockSignals(True)
            self.b_preview.setChecked(True)
            self.b_preview.blockSignals(False)
            return
        self.ctrl.settings.setValue("opt/files_preview", on)
        self.preview.set_active(on)

    def _sync_cancel_ui(self):
        self.stop_btn.setVisible(self._can_cancel)

    def _set_cancellable(self, on: bool):
        self._can_cancel = bool(on)
        self._sync_cancel_ui()

    def _submit_path_edit(self):
        raw = self.path.text().strip()
        self.crumb.end_edit(submit=False)
        if raw:
            self.go(os.path.expanduser(raw))

    # --- nézet: ikonok / részletek
    def set_mode(self, mode):
        mode = "details" if mode == "details" else "icons"
        new = self.icons if mode == "icons" else self.tree
        root = self.view.rootIndex()
        self.view = new
        new.setRootIndex(root)
        self.views.setCurrentWidget(new)
        self.results.set_mode(mode)
        self.b_icons.setChecked(mode == "icons")
        self.b_details.setChecked(mode == "details")
        self.ctrl.settings.setValue("files/view", mode)
        new.setFocus()
        if self.pane() is self:
            self.main.b_icons.setChecked(mode == "icons")
            self.main.b_details.setChecked(mode == "details")
        self._update_status()
        self.fit_views()

    def _set_icon_size(self, px, both=True):
        px = max(32, min(192, px))
        self.icons.setIconSize(QSize(px, px))
        fm = self.icons.fontMetrics()
        width = px + 72
        if uses_glass_tiles():
            width = max(90, round(1.17*px)+22)
            height = max(px, 46) + 2*fm.height() + 30
        else:
            height = px + fm.height() * NAME_LINES + 16
        self.icons.setGridSize(QSize(width, height))
        self.ctrl.settings.setValue("files/icon_size", px)
        if hasattr(self, "results"):                     # az első beállításkor még nincs meg
            self.results.set_icon_size(self.icons.iconSize(), self.icons.gridSize())
        other = self.main.second if self.main is self else self.main
        if both and other is not None and hasattr(other, "results"):
            other._set_icon_size(px, both=False)

    def eventFilter(self, obj, event):
        results = getattr(self, "results", None)
        if (event.type() == event.Type.MouseButtonPress and event.button() == Qt.MouseButton.MiddleButton
                and hasattr(self, "view") and obj is self.view.viewport()):
            idx = self.view.indexAt(event.position().toPoint())
            if idx.isValid() and self.model.isDir(idx):
                fajlmuhely.view(self, Path(self.model.filePath(idx)), "Kitekintő")
                return True
        if event.type() in (event.Type.FocusIn, event.Type.MouseButtonPress) and hasattr(self, "view"):
            self.activate()
        if (obj in (self.icons.viewport(), results and results.icons.viewport()) and event.type() == event.Type.Wheel
                and event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            step = 16 if event.angleDelta().y() > 0 else -16
            self._set_icon_size(self.icons.iconSize().width() + step)
            return True
        if obj is self.path and event.type() == event.Type.FocusOut:
            crumb = getattr(self, "crumb", None)
            if crumb is not None:
                crumb.end_edit(submit=False)
        return super().eventFilter(obj, event)

    # --- navigáció
    def current(self) -> str:
        return self.model.rootPath() or os.path.expanduser("~")

    def apply_thumbs_opt(self):
        """Beállítások → Meghajtók: előképek képeknél és videóknál (alapból be)."""
        if hasattr(self, "drive_picker"):
            self._update_free()
        self.model.set_thumbs(self.thumb_loader if self.ctrl.opt("files_thumbs", True) else None)
        if self.second is not None:
            self.second.apply_thumbs_opt()

    def apply_tree_opt(self):
        """Mindkét panelnek saját mappafája van: egymás alatt jobb oldalt, egymás mellett a panel aljáról nyílik,
        az elérési úttal együtt."""
        panes = self.panes()
        self.drawer.set_on(len(panes) > 1 and self in panes and not self.main._vertical())
        if self.ctrl.opt("files_tree", True) and self in panes and not self.drawer.on:
            self.ftree.show()
            self.ftree.set_pinned(self.ctrl.opt(self.ftree._pin_key(), False))
        else:
            self.ftree.put_away()
        if self.second is not None and self.b_split.isChecked():
            self.second.apply_tree_opt()
        QTimer.singleShot(0, self.ftree.place)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self.place_overlays)

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self.place_overlays)
        if self.main is self:
            self.tools.refresh_bin()                         # a Kuka közben más programból is változhatott

    def open_drive(self, drive: Drive, path: str = None):
        if self.drive is not None and self.drive.key != drive.key and self.model.rootPath():
            self.trail = self.trail[-29:] + [(self.drive, self.current())]
            self.ahead = []
        self.drive = drive
        self.main._sync_title()
        target = path if path and os.path.isdir(path) and self._inside(path) else drive.path
        self.ftree.set_root(drive.path)
        self.history.clear()
        self.future.clear()
        self.go(target, remember=False)
        self._update_free()
        second = self.second                                 # indításkor visszaállított második panel
        if second is not None and second.drive is None and self.b_split.isChecked():
            second.open_beside(self)
            self.activate()
            self.view.setFocus()

    def _inside(self, path):
        if self.drive is None:
            return True
        root = os.path.normpath(self.drive.path)
        p = os.path.normpath(path)
        return root == "/" or p == root or p.startswith(root + os.sep)

    def go(self, path: str, remember=True, forward=None):
        """forward: a mappaváltás effektje beljebb vagy kijjebb menjen; magától a mappákból derül ki."""
        if not path or not os.path.isdir(path):
            self._set_status(f"⚠ Nem található mappa: {path}")
            self.path.setText(self.current())
            self.crumb.set_path(self.current())
            return
        path = os.path.normpath(path)
        if self.model.rootPath() and (path != os.path.normpath(self.current()) or self.effect_parts()):
            self.leave_view()
        if remember and self.model.rootPath() and path != self.current():
            self.history.append(self.current())
            self.future.clear()
        if self.pane() is self:
            self.main.search.clear()
        else:
            self._filter("")
        if self.pane() is self:
            self.main.drive_picker.dismiss()
        self.fx.scenes.closing(self, path)
        self.thumb_loader.clear_pending()
        self.tools.reset()
        self.glass.entered(self.model.rootPath(), path)
        idx = self.model.setRootPath(path)
        for v in (self.tree, self.icons):
            v.clearSelection()
            v.setRootIndex(idx)
            v.scrollToTop()
        self.path.setText(path)
        self.crumb.set_path(path)
        self.ftree.sync(path)
        self.view.setFocus()
        self._update_nav()
        self._update_status()
        if self.drive is not None and path != os.path.normpath(self.drive.path):      # a főoldal ezt nem írja felül
            self.ctrl.settings.setValue(f"files/last_sub/{self.drive.key}", path)
        if self.drive is not None and self.main is not self:
            self.ctrl.settings.setValue("files/split_place", dict(key=self.drive.key, root=self.drive.path,
                                                                  label=self.drive.label, path=path))
        elif self.drive is not None:
            self.ctrl.settings.setValue(f"files/last/{self.drive.key}", path)
        self.arrive_view(forward)

    def reveal(self, path: str):
        """A mappa betöltése után kijelöli és középre görgeti a fájlt (a letöltések „Mappa” gombjához)."""
        def sel():
            idx = self.model.index(path)
            if idx.isValid() and self.current() == os.path.dirname(os.path.normpath(path)):
                self.view.setCurrentIndex(idx)
                self.view.scrollTo(idx, QAbstractItemView.ScrollHint.PositionAtCenter)
        for ms in (150, 600, 1500):
            timer = QTimer(self, singleShot=True)
            timer.timeout.connect(sel)
            timer.timeout.connect(timer.deleteLater)
            timer.start(ms)

    def back(self):
        if self.history:
            self.future.append(self.current())
            self.go(self.history.pop(), remember=False, forward=False)

    def forward(self):
        if self.future:
            self.history.append(self.current())
            self.go(self.future.pop(), remember=False, forward=True)

    def up(self):
        cur = self.current()
        parent = os.path.dirname(cur.rstrip(os.sep)) or os.sep
        if parent != cur:
            self.go(parent)
            idx = self.model.index(cur)
            if idx.isValid():
                self.view.setCurrentIndex(idx)

    def mouse_back(self) -> bool:
        """Az egér vissza gombja: egy mappával feljebb. A meghajtó gyökeréből oda, ahol előtte járt a fájlkezelőben,
        ha pedig ilyen nincs, a meghajtók listájára. Csak a listáról visz tovább az előző oldalra (False)."""
        picker = self.main.drive_picker
        if picker.isVisible():
            picker.dismiss()
            return False
        cur = os.path.normpath(self.current())
        if cur == "/" or (self.drive is not None and cur == os.path.normpath(self.drive.path)):
            if not self._cross(self.trail, self.ahead):
                picker.toggle()
            return True
        future = self.future + [cur]
        self.up()
        self.future = future
        self._update_nav()
        return True

    def mouse_forward(self) -> bool:
        """Az egér előre gombja: a vissza gomb lépéseit fordítja meg, a meghajtók között is."""
        if self.main.drive_picker.isVisible():
            self.main.drive_picker.close_picker()
            return True
        if self.future:
            self.forward()
            return True
        return self._cross(self.ahead, self.trail)

    def _cross(self, source, other) -> bool:
        """A source utolsó még elérhető helyére lép, a mostanit az other őrzi meg. A kihúzott meghajtót átugorja."""
        known = {d.key: d for d in self.ctrl.window.drive_list(everything=True)} if source else {}
        while source:
            drive, path = source.pop()
            now = known.get(drive.key)
            if now is not None:
                drive = now
            if not drive.usable or (now is None and drive.network) or not os.path.isdir(drive.path):
                continue                                     # elérhetetlen kiszolgálót ne kérdezzen: megakasztaná
            here, trail, ahead = (self.drive, self.current()), self.trail, self.ahead
            self.open_drive(drive, path)
            self.trail, self.ahead = trail, ahead            # az open_drive új lépésnek venné
            other.append(here)
            self.ctrl.window._mark_pane_drive()
            return True
        return False

    def refresh(self):
        self.go(self.current(), remember=False)
        self._update_free()

    def _update_nav(self):
        main, page = self.main, self.pane()
        main.b_back.setEnabled(bool(page.history))
        main.b_fwd.setEnabled(bool(page.future))
        current = page.current()
        main.b_up.setEnabled(current.rstrip(os.sep) != "" and not self._drives_open())

    def _focus_path(self):
        self.main.drive_picker.dismiss()
        self.drawer.open_now()
        self.crumb.start_edit()

    def _activated(self, idx):
        if idx.isValid():
            self._open_path(self.model.filePath(idx))

    def _open_path(self, path):
        self.glass.material.opened_now(path)
        if os.path.exists(path):
            self.traces.opened(path)
        if os.path.isdir(path):
            if not self.effect_style():                      # különben a választott effekt mutatja a belépést
                self.fx.dive(self, path)
            self.go(path)
            return
        if not os.path.exists(path):
            QMessageBox.warning(self.window(), APP_NAME, f"A fájl nem található: {path}")
            return

        def failed(details):
            text = f"Nem sikerült megnyitni: {os.path.basename(path)}"
            if details:
                text += f"\n\n{details}"
            QMessageBox.warning(self.window(), APP_NAME, text)

        open_file_checked(path, self, failed)

    # --- szűrés, rejtett fájlok
    def _filter(self, text):
        text = text.strip()
        if text and self._drives_open():                     # a keresés a mappában talál, az látszódjon
            self.main.drive_picker.dismiss()
        filter_names(self.model, (self.tree, self.icons), [f"*{text}*"] if text else [])
        self.results.search(self.current(), text, self.b_hidden.isChecked(), self.model.excluded)

    def _show_result(self, path):
        """Egy almappában lévő találat: megnyílik a mappája, és ki lesz jelölve."""
        self.go(os.path.dirname(path))
        self.reveal(path)

    def _apply_hidden(self):
        from PyQt6.QtCore import QDir
        F = QDir.Filter
        flt = F.AllEntries | F.NoDotAndDotDot | F.AllDirs
        if self.b_hidden.isChecked():
            flt |= F.Hidden
        self.model.set_excluded(frozenset() if self.b_hidden.isChecked() else hidden_types(self.ctrl.settings))
        self.model.setFilter(flt)
        self.model.set_show_listed(self.b_hidden.isChecked())
        if hasattr(self, "ftree"):
            self.ftree.set_hidden(self.b_hidden.isChecked())

    def _toggle_hidden(self, on):
        self.ctrl.settings.setValue("opt/files_hidden", on)
        for page in filter(None, (self, self.second)):
            if page is not self:
                page.b_hidden.blockSignals(True)
                page.b_hidden.setChecked(on)
                page.b_hidden.blockSignals(False)
            page._apply_hidden()
        page = self.pane()
        page.results.search(page.current(), self.search.text(), on, page.model.excluded)
        page._update_status()

    # --- kijelölés, állapotsor
    def selected(self) -> list:
        rows = [i for i in self.view.selectionModel().selectedIndexes() if i.column() == 0]
        return list(dict.fromkeys(self.model.filePath(i) for i in rows))

    def _update_status(self):
        if self._drives_open() and self.pane() is self:
            self.main.status.setText(f"{len(self.main.drive_picker.cards)} {tr('meghajtó')}")
            return
        n = self.model.rowCount(self.view.rootIndex())
        sel = self.selected()
        txt = f"{n} elem"
        if sel:
            size = sum(os.path.getsize(p) for p in sel if os.path.isfile(p))
            txt += tr(f"  •  kijelölve: {len(sel)}") + (f" ({human_size(size)})" if size else "")
        if self.pane() is self:
            self.main.status.setText(txt)
            if getattr(self.main, "preview", None) is not None:
                self.main.preview.follow()

    def _set_status(self, text):
        if self.transfer.active:
            return
        self.main.status.setText(text)

    def _queue_changed(self, count):
        if count and not self.transfer.active:
            self.status.setText(f"Sorba állítva: {count} művelet vár a most futó után.")

    def _transfer_stats(self, st):
        if not self.transfer.active and st.get("done", 0) >= st.get("total", 0):
            return
        self.bar.hide()
        self.transfer.update_stats(st)
        self._sync_cancel_ui()

    def _set_percent(self, pct):
        if self.transfer.active:
            return
        if pct < 0:
            self.bar.hide()
        else:
            self.bar.setValue(pct)
            self.bar.show()

    def bulk_rename(self, paths=None):
        """Shift+F6: a kijelöltek átnevezése mintával, előnézettel."""
        paths = paths or self.selected()
        if not paths:
            return
        from .atnevezes import BulkRenameDialog
        dlg = BulkRenameDialog(paths, self.window())
        if dlg.exec() == QDialog.DialogCode.Accepted:
            for p in paths:
                self.thumb_loader.forget(p)
            self.traces.renamed([(old, new) for old, new, _error in dlg.rows])
            self._set_status(f"✏ Átnevezve: {len(paths)} elem")

    def disk_usage(self, folder=None):
        """„Mi foglalja a helyet?” ablak a mappára (alapból a megnyitottra)."""
        from .helyfoglalas import UsageDialog
        UsageDialog(folder or self.current(), self.ctrl, self.window()).show()

    def shrink_images(self, paths):
        """Kisebb JPG-másolatok a háttérben; a végén az első kijelölve, a fájlkezelőben."""
        if not hasattr(self, "_shrink_bridge"):
            self._shrink_bridge = _ShrinkBridge(self)
            self._shrink_bridge.done.connect(self._shrink_done)
        self._set_status(f"Kisebb másolat készül: {len(paths)} kép…")
        bridge = self._shrink_bridge

        def work():
            made, bad = [], []
            for p in paths:
                try:
                    made.append(shrink_image(p))
                except ValueError as e:
                    bad.append(str(e))
            try:
                bridge.done.emit(made, bad)
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _shrink_done(self, made, bad):
        before = sum(os.path.getsize(p) for p in made if os.path.exists(p))
        self._set_status(tr(f"✅ Kisebb másolat: {len(made)} kép ({human_size(before)})")
                         + (tr(f"  ⚠ {len(bad)} nem sikerült: {bad[0]}") if bad else ""))
        if made:
            self.reveal(made[0])

    def _ops_done(self, text):
        self._can_cancel = False
        self.transfer.finish(text)
        self.bar.hide()
        self.stop_btn.hide()
        self.status.setText(text)
        self._update_free()
        self._status_timer.start()

    def _status_again(self):
        self.pane()._update_status()

    def _update_free(self):
        if self._drives_open():                              # az összes meghajtó együtt
            free, total = self.main.drive_picker.space
            self.main.free.setText(f"{human_size(free)} {tr('szabad')} / {human_size(total)}" if total else "")
            return
        self.main.free.clear()
        for pane in self.panes():
            pane.space_probe.request(pane.current())

    # --- műveletek
    def new_folder(self):
        name, ok = ask_name(self.window(), "Új mappa", "Az új mappa neve:", "Új mappa", center=self)
        name = name.strip() if ok else ""
        if not name:
            return
        target = unique_path(self.current(), name.replace("/", "-"))
        try:
            os.makedirs(target)
        except OSError as e:
            QMessageBox.warning(self.window(), APP_NAME, f"Nem sikerült létrehozni:\n{e}")

    @staticmethod
    def _applications(mimes=()):
        """A telepített programok: [(név, azonosító, útvonal, ikon, illeszkedés)]. Az illeszkedés a mimes lista sorszáma
        (0: pontosan ehhez a típushoz való), vagy None, ha a program nem jelzi, hogy megnyitja."""
        found, seen = [], set()
        for directory in _desktop_dirs():
            for root, _, files in os.walk(directory):
                for name in sorted(files):
                    if not name.endswith(".desktop"):
                        continue
                    path = os.path.join(root, name)
                    desktop_id = os.path.relpath(path, directory).replace(os.sep, "-")
                    if desktop_id in seen:
                        continue
                    seen.add(desktop_id)
                    config = ConfigParser(interpolation=None, strict=False)
                    try:
                        with open(path, encoding="utf-8") as entry:
                            config.read_file(entry)
                    except (OSError, ValueError, ConfigError):
                        continue
                    if not config.has_section("Desktop Entry"):
                        continue
                    data = config["Desktop Entry"]
                    if data.get("Type") != "Application" or data.get("Hidden", "").lower() == "true":
                        continue
                    app_name = data.get("Name[hu]") or data.get("Name")
                    if not app_name:
                        continue
                    offered = data.get("MimeType", "").split(";")
                    match = next((i for i, mime in enumerate(mimes) if mime in offered), None)
                    if match is not None or data.get("NoDisplay", "").lower() != "true":
                        found.append((app_name, desktop_id, path, data.get("Icon", ""), match))
        return sorted(found, key=lambda app: (app[4] is None, app[4] or 0, app[0].casefold(), app[1]))

    def _choose_application(self, title, prompt, mime=""):
        applications = {f"{name} ({desktop_id})": (desktop_id, path)
                        for name, desktop_id, path, _icon, _match in self._applications([mime] if mime else [])}
        if not applications:
            QMessageBox.information(self.window(), APP_NAME, "Nem található választható alkalmazás.")
            return None, None
        labels = list(applications)
        current_id = _default_desktop_id(mime) if mime else ""
        current = next((i for i, label in enumerate(labels) if applications[label][0] == current_id), 0)
        choice, ok = QInputDialog.getItem(self.window(), title, prompt, labels, current, False)
        return applications[choice] if ok else (None, None)

    @staticmethod
    def _mime_chain(path):
        """A fájl típusa és az általánosabb típusok (pl. Python-kód → sima szöveg); üres, ha nem azonosítható."""
        database = QMimeDatabase()
        file_type = database.mimeTypeForFile(path)
        if not file_type.isValid() or file_type.isDefault():
            return []
        return [file_type.name()] + [m for m in file_type.allAncestors() if m != "application/octet-stream"]

    def _add_associate_menu(self, menu, path):
        """Program hozzárendelése: jobbra nyílik, felül a fájltípushoz való programok, a mostani megjelölve."""
        return self._add_app_menu(menu, "Program hozzárendelése", "layout-grid", path,
                                  lambda mimes, app: self._set_default_app(app[1], mimes[0], app[0]),
                                  lambda: self._associate_application(path), always=True)

    def _add_open_with_menu(self, menu, paths):
        """Megnyitás ezzel: csak most, az alapértelmezett program nem változik."""
        def other():
            _id, launcher = self._choose_application("Megnyitás ezzel", "Melyik programmal nyíljon meg most?",
                                                     (self._mime_chain(paths[0]) or [""])[0])
            if launcher:
                self._open_with(launcher, paths)
        return self._add_app_menu(menu, "Megnyitás ezzel", "external-link", paths[0],
                                  lambda _mimes, app: self._open_with(app[2], paths), other)

    def _open_with(self, launcher, paths):
        command = open_with_command(launcher, paths)
        if not command or not QProcess.startDetached(command[0], command[1:])[0]:
            QMessageBox.warning(self.window(), APP_NAME, "A programot nem sikerült elindítani.")

    def _add_app_menu(self, menu, title, menu_icon, path, chosen, other, always=False):
        """Jobbra nyíló programlista. always: a választás minden ilyen fájlra szól (ezt a fejléc is kimondja)."""
        sub = menu.addMenu(lucide_icon(menu_icon, "#5D6166"), title)
        sub.addAction("…").setEnabled(False)

        def fill():
            sub.clear()
            mimes = self._mime_chain(path)
            if not mimes:
                if always:
                    sub.addAction("A fájltípus nem azonosítható.").setEnabled(False)
                else:
                    sub.addAction("Másik program…", other)
                return
            if always:
                ext = os.path.splitext(path)[1].lower()
                sub.addAction(f"Ezzel nyíljon meg minden {ext or mimes[0]} fájl:").setEnabled(False)
                sub.addSeparator()
            current = next((found for found in map(_default_desktop_id, mimes) if found), "")
            apps = self._applications(mimes)
            names = [app[0] for app in apps]
            for found in apps:
                name, desktop_id, _path, icon, match = found
                if match is None and desktop_id != current:
                    continue
                label = f"{name} ({desktop_id[:-8]})" if names.count(name) > 1 else name
                picture = liquid_icon(QIcon(icon) if os.path.isabs(icon) else QIcon.fromTheme(icon))
                action = sub.addAction(picture if not picture.isNull() else lucide_icon("layout-grid", "#5D6166"),
                                       label.replace("&", "&&") + (("   ✓ mostani" if always else "   (alapértelmezett)") if desktop_id == current else ""))
                if desktop_id == current:
                    font = action.font()
                    font.setBold(True)
                    action.setFont(font)
                action.triggered.connect(lambda _=False, app=found: chosen(mimes, app))
            if sub.actions() and not sub.actions()[-1].isSeparator():
                sub.addSeparator()
            sub.addAction("Másik program…", other)

        sub.aboutToShow.connect(fill)
        return sub

    def _associate_application(self, path):
        mimes = self._mime_chain(path)
        if not mimes:
            QMessageBox.warning(self.window(), APP_NAME, "A fájltípus nem azonosítható.")
            return
        desktop_id, launcher = self._choose_application(
            "Program hozzárendelése", f"Alapértelmezett alkalmazás minden ilyen típusú fájlhoz ({mimes[0]}):", mimes[0])
        if desktop_id:
            name = next((app[0] for app in self._applications() if app[2] == launcher), desktop_id)
            self._set_default_app(desktop_id, mimes[0], name)

    def _set_default_app(self, desktop_id, mime, name):
        tool = shutil.which("xdg-mime")
        if not tool:
            QMessageBox.warning(self.window(), APP_NAME, "A társításhoz az xdg-mime szükséges.")
            return
        try:
            subprocess.run([tool, "default", desktop_id, mime], capture_output=True, check=True, timeout=5)
            if _default_desktop_id(mime) != desktop_id:
                raise RuntimeError("A rendszer nem alkalmazta a kiválasztott társítást.")
        except (OSError, RuntimeError, subprocess.SubprocessError) as e:
            QMessageBox.warning(self.window(), "Program hozzárendelése", f"Nem sikerült beállítani a társítást:\n{e}")
            return
        self._set_status(f"Mostantól ezzel nyílik meg: {name} ({mime}).")

    def _new_item(self, kind, extension="", contents=b""):
        folder = self.current()
        link_target = None
        default_name = tr("Új fájl") + extension
        if kind == "Internet-cím":
            address, ok = QInputDialog.getText(self.window(), kind, "Webcím:")
            if not ok or not address.strip():
                return
            url = QUrl.fromUserInput(address.strip())
            if not url.isValid() or url.scheme() not in ("http", "https") or not url.host():
                QMessageBox.warning(self.window(), kind, "Adj meg egy érvényes HTTP- vagy HTTPS-címet.")
                return
            contents = b"[Desktop Entry]\nType=Link\nName=Internet-cim\nIcon=internet-web-browser\nURL=" + bytes(url.toEncoded()) + b"\n"
            default_name = "Új internet-cím.desktop"
        elif kind == "Link fájlra vagy mappára":
            target, ok = QInputDialog.getText(self.window(), kind, "A célfájl vagy -mappa elérési útja:")
            if not ok or not target.strip():
                return
            link_target = os.path.abspath(os.path.join(folder, os.path.expanduser(target.strip())))
            if not os.path.exists(link_target):
                QMessageBox.warning(self.window(), kind, "A megadott cél nem található.")
                return
            default_name = os.path.basename(link_target) + " (link)" if link_target != os.sep else "Gyökér (link)"
        elif kind == "Alkalmazásra mutató link":
            _, launcher = self._choose_application(kind, "Melyik alkalmazásra mutasson a link?")
            if not launcher:
                return
            try:
                with open(launcher, "rb") as entry:
                    contents = entry.read()
            except OSError as e:
                QMessageBox.warning(self.window(), kind, f"Nem sikerült beolvasni az indítót:\n{e}")
                return
            default_name = os.path.basename(launcher)

        name, ok = ask_name(self.window(), kind, "Név:", default_name, center=self)
        name = name.strip().replace("/", "-")
        if not ok or name in ("", ".", ".."):
            return
        if extension and not name.lower().endswith(extension):
            name += extension
        target = unique_path(folder, name)
        try:
            if link_target is not None:
                os.symlink(link_target, target)
            else:
                with open(target, "xb") as item:
                    item.write(contents)
        except OSError as e:
            QMessageBox.warning(self.window(), kind, f"Nem sikerült létrehozni:\n{e}")

    def _add_new_menu(self, menu):
        sub = menu.addMenu(lucide_icon("plus", "#5D6166"), "Új")
        sub.addAction("Könyvtár…\tCtrl+Shift+N", self.new_folder)
        sub.addSeparator()
        sub.addAction("Szöveges fájl…", lambda: self._new_item("Szöveges fájl", ".txt"))
        sub.addAction("Üres fájl…", lambda: self._new_item("Üres fájl"))
        sub.addAction("HTML-fájl…", lambda: self._new_item(
            "HTML-fájl", ".html",
            b'<!doctype html>\n<html lang="hu">\n<head>\n  <meta charset="utf-8">\n'
            b'  <title></title>\n</head>\n<body>\n</body>\n</html>\n'))
        sub.addSeparator()
        sub.addAction("Internet-cím (URL)…", lambda: self._new_item("Internet-cím", ".desktop"))
        sub.addAction("Link fájlra vagy mappára…", lambda: self._new_item("Link fájlra vagy mappára"))
        sub.addAction("Alkalmazásra mutató link…", lambda: self._new_item("Alkalmazásra mutató link", ".desktop"))

    def rename(self):
        sel = self.selected()
        if len(sel) != 1:
            return
        old = sel[0]
        name, ok = ask_name(self.window(), "Átnevezés", "Új név:", os.path.basename(old),
                            stem_only=os.path.isfile(old), center=self)
        name = name.strip() if ok else ""
        if not name or name == os.path.basename(old):
            return
        new = os.path.join(os.path.dirname(old), name.replace("/", "-"))
        if os.path.lexists(new):
            QMessageBox.warning(self.window(), APP_NAME, "Már van ilyen nevű elem.")
            return
        try:
            os.rename(old, new)
        except OSError as e:
            QMessageBox.warning(self.window(), APP_NAME, f"Nem sikerült átnevezni:\n{e}")
            return
        self.tools.remember([fajleszkozok.record("rename", old, new)])
        self.traces.renamed([(old, new)])
        if rejtett.hidden(old):                              # a rejtett mappa új néven is rejtett marad
            try:
                rejtett.mark(new, True)
                rejtett.mark(old, False)
            except OSError as e:
                self._set_status(f"⚠ Az új néven nem sikerült elrejteni: {e.strerror or e}")
            self._apply_hidden()
        self.thumb_loader.forget(old)
        self.thumb_loader.forget(new)

    def delete_key(self):
        """Del: alapból végleges törlés; kukába csak, ha a Beállításokban be van kapcsolva."""
        if self.ctrl.opt("files_trash", False):
            self.trash()
        else:
            self.delete_forever()

    def trash(self, paths=None):
        """paths: a kukára ejtett elemek; nélküle a kijelöltek."""
        sel = [p for p in paths if os.path.lexists(p)] if paths else self.selected()
        if not sel:
            return
        what = os.path.basename(sel[0]) if len(sel) == 1 else f"{len(sel)} elem"
        if not confirm(self.window(), f"Kukába teszed: {what}?", center=self):
            return
        glass = self._glass(sel)
        bad, records = [], []
        for path in sel:
            target = move_to_trash(path)
            if not target:
                bad.append(path)
            elif isinstance(target, str):
                self.tools.recent.add(target)
                records.append(fajleszkozok.record("trash", path, target))
        self.tools.remember(records)
        self.tools.refresh_bin()
        self._break(glass, trash=True)
        for p in sel:
            if p not in bad:
                self.thumb_loader.forget(p)
        if not bad:
            self._set_status(f"🗑 Kukába téve: {what}{freed_text(glass.freed(), trash=True)}")
            return
        names = "\n".join("• " + os.path.basename(p) for p in bad[:10])
        if len(bad) > 10:
            names += tr(f"\n…és még {len(bad) - 10}")
        box = QMessageBox(self.window())
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(APP_NAME)
        box.setText("Ezen a meghajtón nem lehet kukába tenni (nincs kuka, vagy nincs hozzá jog).")
        box.setInformativeText(plain_html(f"{names}\n\nVéglegesen törlöd őket? Ez NEM vonható vissza."))
        center_over(box, self)
        if self._confirm_delete(box, permanent_default=False):
            self._delete_paths(bad)

    def delete_forever(self):
        sel = self.selected()
        if not sel:
            return
        what = os.path.basename(sel[0]) if len(sel) == 1 else f"{len(sel)} elem"
        box = QMessageBox(self.window())
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(APP_NAME)
        box.setText(f"Véglegesen törlöd: <b>{html.escape(what)}</b>?")
        box.setInformativeText("Nem kerül a kukába, és NEM vonható vissza.")
        center_over(box, self)
        if self._confirm_delete(box):
            self._delete_paths(sel)

    @staticmethod
    def _confirm_delete(box, permanent_default=True):
        yes = box.addButton("Végleges törlés", QMessageBox.ButtonRole.DestructiveRole)
        no = box.addButton("Mégse", QMessageBox.ButtonRole.RejectRole)
        box.setEscapeButton(no)
        for button in (yes, no):
            button.setAutoDefault(True)
            button.setStyleSheet("QPushButton:focus { background: #fff3ad; color: #302800;"
                                 " border: 1px solid #b59732; border-radius: 5px; }")
        # Ha a kukába helyezés sikertelen, a felhasználó még nem kért végleges törlést.
        default = yes if permanent_default else no
        box.setDefaultButton(default)
        default.setFocus()
        box.exec()
        return box.clickedButton() == yes

    def _glass(self, paths):
        """A törlés előtt: a törlendők mérete és képe a törlési hatáshoz."""
        return list_break(self.ctrl, self.icons if self.icons.isVisible() else self.tree, paths)

    def _break(self, glass, trash=False):
        if not trash:                                        # ami a Kukába kerül, az nem semmisül meg
            glass.play(self.ctrl.opt("glass_break_sound", True))

    def _delete_paths(self, paths):
        bad = []
        glass = self._glass(paths)
        for p in paths:
            try:
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p)
                else:
                    os.remove(p)
                self.thumb_loader.forget(p)
            except OSError as e:
                bad.append(f"{os.path.basename(p)}: {e.strerror or e}")
        self._break(glass)
        if bad:
            QMessageBox.warning(self.window(), APP_NAME,
                                "Ezeket nem sikerült törölni:\n" + "\n".join(bad[:10]))
        else:
            self._set_status(f"❌ Véglegesen törölve: {len(paths)} elem{freed_text(glass.freed())}")

    def copy(self, cut):
        sel = self.selected()
        if not sel:
            return
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(p) for p in sel])
        md.setData("application/x-kde-cutselection", b"1" if cut else b"0")
        QApplication.clipboard().setMimeData(md)
        self.cut_mode = cut
        self._set_status(("✂ Kivágva: " if cut else "📋 Másolva: ") + f"{len(sel)} elem")

    def paste(self):
        md = QApplication.clipboard().mimeData()
        paths = local_paths_from_mime(md)
        if not paths:
            return
        cut = bytes(md.data("application/x-kde-cutselection")) == b"1"
        started = transfer(self.ops, self.window(), paths, self.current(), cut)
        if cut and started:
            QApplication.clipboard().clear()

    def _ask_archive_password(self, archive, folder, own, wrong):
        text = ("Hibás jelszó. Próbáld újra:" if wrong else
                f"A(z) „{os.path.basename(archive)}” jelszóval védett.\nAdd meg a jelszót:")
        pw, ok = QInputDialog.getText(self.window(), "Jelszavas archívum", text, QLineEdit.EchoMode.Password)
        if ok and pw:
            self.ops.extract([archive], folder, own, pw)
        else:
            self._set_status(f"Kibontás megszakítva: {os.path.basename(archive)}")

    def compress(self, sel, fmt):
        ext = ".zip" if fmt == "zip" else ".tar.gz"
        default = (os.path.splitext(os.path.basename(sel[0]))[0] if os.path.isfile(sel[0])
                   else os.path.basename(os.path.normpath(sel[0]))) if len(sel) == 1 else "Archívum"
        name, ok = ask_name(self.window(), "Tömörítés", "Az archívum neve:", default, center=self)
        name = name.strip().replace("/", "-") if ok else ""
        if not name:
            return
        if not name.lower().endswith(ext):
            name += ext
        self.ops.compress(sel, unique_path(self.current(), name), fmt)

    def send_remote(self, paths):
        for p in paths:
            self.ctrl.send_path(p)

    def _open_konsole(self, folder):
        program = shutil.which("konsole")
        if not program:
            self._set_status("A Konsole nincs telepítve.")
            return
        started, _ = QProcess.startDetached(program, ["--workdir", folder], folder)
        if not started:
            self._set_status("Nem sikerült elindítani a Konsole terminált.")

    def _menu(self, pos):
        idx = self.view.indexAt(pos)
        if idx.isValid() and not self.view.selectionModel().isSelected(idx):
            self.view.setCurrentIndex(idx)
        sel = self.selected() if idx.isValid() else []
        m = _FileMenu(self, self.ctrl.settings)
        if sel:
            if len(sel) == 1:
                m.addAction("Megnyitás", lambda: self._open_path(sel[0]))
                if self.tools.enabled["quick_preview"]:
                    m.addAction("Gyorsnézet  ·  Szóköz", self.tools.preview)
                if os.path.isdir(sel[0]) and self.tools.enabled["folder_colors"]:
                    self.tools.color_menu(m, sel[0])
            if all(os.path.isfile(p) for p in sel):
                self._add_open_with_menu(m, sel)
            from .virusvizsgalat import add_action
            add_action(m, self.ctrl, sel, "Víruskeresés a kijelölésen" if len(sel) > 1 else "Víruskeresés")
            torrents = [p for p in sel if p.lower().endswith(".torrent") and os.path.isfile(p)]
            if torrents and len(torrents) == len(sel):
                m.addAction(lucide_icon("download", "#5D6166"), "Letöltés torrentként (Kapocs)",
                            lambda: self.ctrl.handle_command("torrent", torrents))
            if self.ctrl.ls_core is not None:
                sub = m.addMenu(self.ctrl.nearby_icon, "Küldés közeli eszközre")
                devs = sorted(self.ctrl.ls_core.devices.values(), key=lambda d: d.alias.lower())
                for dev in devs:
                    sub.addAction(f"{dev.alias}  ({dev.model or dev.type})",
                                  lambda d=dev: self.ctrl.send_nearby(d, sel))
                if not devs:
                    a = sub.addAction("Nincs látható eszköz – nyisd meg a LocalSendet")
                    a.setEnabled(False)
            if find_wormhole():
                m.addAction(self.ctrl.remote_icon, "Küldés távolra (kóddal)",
                            lambda: self.send_remote(sel))
            pics = [p for p in sel if can_shrink(p)]
            if pics:
                m.addAction(lucide_icon("send", "#5D6166"),
                            "Kisebb másolat küldéshez (Full HD JPG, helyadat nélkül)",
                            lambda: self.shrink_images(pics))
            if getattr(self.ctrl, "media", None) is not None:
                self.ctrl.media.fill(m, sel)
            if getattr(self.ctrl, "shelf", None) is not None and self.ctrl.shelf.enabled():
                m.addAction(lucide_icon("package", "#5D6166"), "Kapocs polcra",
                            lambda: self.ctrl.shelf.add(sel, show=True))
            if getattr(self.ctrl, "notes", None) is not None:
                self.ctrl.notes.fill(m, sel)
            m.addSeparator()
            m.addAction("Másolás\tCtrl+C", lambda: self.copy(False))
            m.addAction("Kivágás\tCtrl+X", lambda: self.copy(True))
        if not sel:
            from .virusvizsgalat import add_action
            add_action(m, self.ctrl, [self.current()], "Mappa vírusvizsgálata")
        a = m.addAction("Beillesztés ide\tCtrl+V", self.paste)
        a.setEnabled(bool(local_paths_from_mime(QApplication.clipboard().mimeData())))
        if sel:
            cp_sub = m.addMenu(lucide_icon("copy", "#5D6166"), "Másolás ide")
            self._bind_transfer_root_menu(cp_sub, sel, False)
            mv_sub = m.addMenu(lucide_icon("folder-input", "#5D6166"), "Áthelyezés ide")
            self._bind_transfer_root_menu(mv_sub, sel, True)
        m.addSeparator()
        if len(sel) == 1:
            m.addAction("Átnevezés\tF2", self.rename)
        if len(sel) > 1:
            m.addAction("Tömeges átnevezés…\tShift+F6", self.bulk_rename)
        if sel:
            use_trash = self.ctrl.opt("files_trash", False)
            if use_trash:
                m.addAction((lucide_icon("trash-2") if uses_glass_tiles() else QIcon.fromTheme("user-trash")), "Kukába\tDel", lambda: self.trash())
            m.addAction((lucide_icon("x") if uses_glass_tiles() else QIcon.fromTheme("edit-delete")),
                        "Végleges törlés\tShift+Del" if use_trash else "Törlés\tDel",
                        self.delete_forever)
            m.addAction("Elérési út másolása",
                        lambda: QApplication.clipboard().setText("\n".join(sel)))
        self._add_new_menu(m)
        m.inline_last("files/menu_new_open")
        if len(sel) == 1 and os.path.isfile(sel[0]):
            self._add_associate_menu(m, sel[0])
        target = sel[0] if len(sel) == 1 and os.path.isdir(sel[0]) else (None if sel else self.current())
        fajlmuhely.menu(m, self, sel, target or self.current())
        m.inline_last("files/menu_workshop_open")
        if target:
            m.addAction(lucide_icon("hard-drive", "#5D6166"), "Mi foglalja a helyet?",
                        lambda: self.disk_usage(target))
        folder = target or self.current()
        m.addAction("Megnyitás a Dolphinban", lambda: open_file(folder))
        m.addAction((lucide_icon("monitor") if uses_glass_tiles() else QIcon.fromTheme("utilities-terminal")), "Megnyitás Konsole terminálban",
                    lambda: self._open_konsole(folder))
        if sel:
            m.addSeparator()
            sub = m.addMenu(lucide_icon("download", "#5D6166"), "Tömörítés")
            sub.addAction("ZIP-be (Windowson, telefonon is megnyílik)", lambda: self.compress(sel, "zip"))
            sub.addAction("TAR.GZ-be (Linuxos, megtartja a jogosultságokat)",
                          lambda: self.compress(sel, "tar.gz"))
            arcs = [p for p in sel if is_archive(p)]
            if arcs and len(arcs) == len(sel):
                m.addAction(lucide_icon("folder-open", "#5D6166"),
                            "Kibontás saját mappába", lambda: self.ops.extract(arcs, self.current(), True))
                m.addAction("Kibontás ide", lambda: self.ops.extract(arcs, self.current(), False))
        m.addSeparator()
        m.addAction((lucide_icon("file-text") if uses_glass_tiles() else QIcon.fromTheme("document-properties")), "Tulajdonságok\tAlt+Enter",
                    lambda: self.properties(sel or [self.current()]))
        if self.tools.enabled["file_undo"] and self.tools.stack:
            m.addAction("Visszavonás  ·  Ctrl+Z", self.tools.revert)
        # Az almenük önálló ablakok, mindegyikhez külön alfa-csatorna kell.
        for menu in [m, *m.findChildren(QMenu)]:
            menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            menu.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint, True)
        m.setStyleSheet("""
            QMenu { background: transparent; border: 1px solid rgba(160,180,200,105); }
            QMenu::item { background: transparent; padding: 5px 30px 5px 28px; }
            QMenu::item:selected { background: rgba(25,139,220,110); }
            QMenu::separator { height: 1px; background: rgba(160,180,200,110); margin: 2px 6px; }
        """)
        m.exec(self.view.viewport().mapToGlobal(pos))

    def _transfer_roots(self) -> list:
        roots = []
        seen = set()

        def add(label: str, path: str):
            if not path:
                return
            norm = os.path.normpath(path)
            if norm in seen or not os.path.isdir(norm):
                return
            seen.add(norm)
            roots.append((label, norm))

        add("Saját mappa", os.path.expanduser("~"))
        win = self.window()
        drive_map = getattr(win, "drive_ids", None)
        if isinstance(drive_map, dict):
            for d in drive_map.values():
                if getattr(d, "usable", True):
                    add(getattr(d, "label", "") or os.path.basename(d.path), getattr(d, "path", ""))
        if getattr(self, "drive", None) is not None:
            add(self.drive.label, self.drive.path)
        return roots

    def _transfer_to(self, sel: list, dest: str, move: bool):
        transfer(self.ops, self.window(), list(sel), dest, move)

    def _bind_transfer_root_menu(self, menu: QMenu, sel: list, move: bool):
        menu.addAction("…").setEnabled(False)

        def fill():
            menu.clear()
            roots = self._transfer_roots()
            if not roots:
                empty = menu.addAction("Nincs elérhető meghajtó")
                empty.setEnabled(False)
                return
            for label, root_path in roots:
                sub = ScrollMenu(label, menu)
                sub.setIcon((folder_icon() if uses_glass_tiles() else QIcon.fromTheme("folder")))
                menu.addMenu(sub)
                self._bind_transfer_folder_menu(sub, root_path, sel, move)

        menu.aboutToShow.connect(fill)

    def _bind_transfer_folder_menu(self, menu: QMenu, folder: str, sel: list, move: bool):
        menu.addAction("…").setEnabled(False)

        def fill():
            menu.clear()
            norm_folder = os.path.normpath(folder)
            sel_norms = [os.path.normpath(x) for x in sel]
            same_parent = bool(sel_norms) and all(os.path.dirname(x) == norm_folder for x in sel_norms)
            into_self = any(norm_folder == x or norm_folder.startswith(x + os.sep) for x in sel_norms)

            here = menu.addAction(
                lucide_icon("folder-check", "#5D6166"),
                "Ide (ebbe a mappába)",
                lambda d=norm_folder: self._transfer_to(sel, d, move),
            )
            here.setEnabled(not (same_parent and move) and not into_self)
            menu.addSeparator()

            show_hidden = self.b_hidden.isChecked() if hasattr(self, "b_hidden") else False
            subdirs, listed = [], rejtett.names(norm_folder)
            try:
                with os.scandir(norm_folder) as it:
                    for entry in it:
                        if not show_hidden and (entry.name.startswith(".") or entry.name in listed):
                            continue
                        try:
                            if entry.is_dir():
                                subdirs.append((entry.name, entry.path))
                        except OSError:
                            continue
            except OSError:
                err = menu.addAction("Nem olvasható mappa")
                err.setEnabled(False)
                return

            subdirs.sort(key=lambda item: item[0].lower())
            if not subdirs:
                none_act = menu.addAction("Nincs almappa")
                none_act.setEnabled(False)
                return

            def add(into, entry):
                name, norm_sub = entry[0], os.path.normpath(entry[1])
                if any(norm_sub == x or norm_sub.startswith(x + os.sep) for x in sel_norms):
                    blocked = into.addAction((folder_icon() if uses_glass_tiles() else QIcon.fromTheme("folder")), name)
                    blocked.setEnabled(False)
                    return blocked
                child = ScrollMenu(name, into)
                child.setIcon((folder_icon() if uses_glass_tiles() else QIcon.fromTheme("folder")))
                self._bind_transfer_folder_menu(child, norm_sub, sel, move)
                return into.addMenu(child)
            menu.set_entries(subdirs, add)

        menu.aboutToShow.connect(fill)

    def properties(self, paths=None):
        """Tulajdonságok ablak a kijelöltekhez (ha nincs kijelölés: a megnyitott mappához)."""
        paths = paths or self.selected() or [self.current()]
        dlg = PropertiesDialog(paths, self)
        if dlg.exec() and (dlg.hidden_type is not None or dlg.hide_box is not None):
            for page in self.main.panes():
                page._apply_hidden()
            self._filter(self.search.text())
            self._update_status()
        dlg.deleteLater()
