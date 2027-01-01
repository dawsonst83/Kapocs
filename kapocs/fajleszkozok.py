"""Fájlkezelési segédeszközök, kizárólag munkamenetben tárolt visszavonással."""
import os
import stat
import threading
from itertools import islice
from collections import deque
from PyQt6.QtCore import (Qt, QObject, QUrl, QFile, QTimer, QThreadPool,
                          pyqtSignal, QMimeData, QRect)
from PyQt6.QtGui import (QColor, QIcon, QImageReader, QPixmap, QPainter, QPen, QShortcut,
                         QKeySequence, QLinearGradient)
from PyQt6.QtWidgets import (QDialog, QLabel, QVBoxLayout, QHBoxLayout, QListWidget, QPushButton, QSlider,
    QWidget, QPlainTextEdit, QColorDialog, QMessageBox, QMenu)
from . import kuka
from .fajlfenyek import remember_tint
from .fajlikonok import folder_icon, document_icon, COLORS
from .elokep import kind_of, _read_scaled
from .elemek import center_over, confirm


def stamp(path):
    s = os.lstat(path)
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_mode)


def snapshot(path):
    """Másolat visszavonásakor a belül módosult fájlokat is észleljük."""
    data = {}
    pending = [path]
    while pending:
        f = pending.pop()
        data[f] = stamp(f)
        if stat.S_ISDIR(data[f][-1]):
            with os.scandir(f) as entries:
                for entry in entries:
                    pending.append(entry.path)
                    if len(data)+len(pending)>2000:
                        raise ValueError("Túl sok fájl a biztonságos visszavonáshoz.")
    return data


def record(kind, original, current):
    try:
        version = snapshot(current) if kind == "copy" else stamp(current)
        return kind, original, current, version
    except (OSError, ValueError):
        return None


def other_device(entry) -> bool:
    """Másik meghajtóra helyezte-e át az elemet. Hibát ad, ha nem hozható vissza biztonságosan."""
    _kind, original, current, version = entry
    if os.stat(os.path.dirname(original)).st_dev == os.lstat(current).st_dev:
        return False
    if stamp(current) != version:
        raise ValueError("Az elem időközben megváltozott.")
    if os.path.lexists(original):
        raise ValueError("Az eredeti helyen már van ilyen nevű elem.")
    return True


def undo(entry):
    kind, original, current, version = entry
    if (snapshot(current) if kind == "copy" else stamp(current)) != version:
        raise ValueError("Az elem időközben megváltozott.")
    if kind == "copy":
        from .fajlkezelo import move_to_trash
        if not move_to_trash(current):
            raise ValueError("A másolatot nem sikerült a kukába helyezni.")
        return
    if os.path.lexists(original):
        raise ValueError("Az eredeti helyen már van ilyen nevű elem.")
    if os.stat(os.path.dirname(original)).st_dev != os.lstat(current).st_dev:
        raise ValueError("Másik fájlrendszerre kézzel helyezd vissza az elemet.")
    if not QFile.rename(current, original):
        raise ValueError("Az eredeti helyre nem sikerült visszaállítani az elemet.")
    if kind == "trash" and os.path.basename(os.path.dirname(current)) == "files":
        meta = os.path.join(os.path.dirname(os.path.dirname(current)), "info", os.path.basename(current)+".trashinfo")
        try:
            os.unlink(meta)
        except OSError:
            pass


def examples(path, pictures):
    result = []
    try:
        with os.scandir(path) as it:
            for e in islice(it, 64):
                if e.name.startswith(".") or not e.is_file(follow_symlinks=False):
                    continue
                image = None
                if pictures and kind_of(e.name) == "image" and e.stat().st_size < 8000000:
                    image = _read_scaled(e.path)
                result.append((e.name, image))
                if len(result) == 3:
                    break
    except OSError:
        pass
    return result


def composite(base, files):
    if not files:
        return base
    canvas = QPixmap(192, 192)
    canvas.fill(Qt.GlobalColor.transparent)
    p = QPainter(canvas)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    base.paint(p, 0, 0, 192, 192)
    for i, (name, image) in enumerate(files):
        pos = i-(len(files)-1)/2
        p.save()
        p.translate(96+pos*39, 93+abs(pos)*5)
        p.rotate(pos*13)
        if image is None:
            document_icon(name.rpartition(".")[2]).paint(p, -39, -39, 78, 78)
        else:
            p.setBrush(QColor("#eefaff"))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(-35, -34, 70, 64, 5, 5)
            photo = image.scaled(64, 58, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                 Qt.TransformationMode.SmoothTransformation)
            p.drawImage(-32, -31, photo.copy((photo.width()-64)//2, (photo.height()-58)//2, 64, 58))
        p.restore()
    p.setOpacity(.66)
    p.setClipRect(0, 107, 192, 85)
    base.paint(p, 0, 0, 192, 192)
    p.end()
    return QIcon(canvas)


def bin_icon(names):
    pix = QPixmap(192, 192)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for i, name in enumerate(names[:3]):
        p.save()
        p.translate(62+i*33, 75)
        p.rotate((i-1)*21)
        icon = folder_icon() if os.path.isdir(name) else document_icon(name.rpartition(".")[2])
        icon.paint(p, -43, -54, 86, 86)
        p.restore()
    g = QLinearGradient(36, 0, 156, 0)
    for t, c in ((0,"#cf8dcce6"),(.34,"#6681bbda"),(1,"#d02c719a")):
        g.setColorAt(t, QColor(c))
    p.setBrush(g)
    p.setPen(QPen(QColor("#c1eaff"), 5))
    p.drawRoundedRect(35, 57, 122, 119, 18, 18)
    p.drawRoundedRect(25, 50, 142, 17, 7, 7)
    for x in (68, 96, 124):
        p.drawLine(x, 90, x, 146)
    p.end()
    return QIcon(pix)


class FileTools(QObject):
    finished = pyqtSignal(int, str, object)
    bins_read = pyqtSignal(object)

    def __init__(self, page, button):
        super().__init__(page)
        self.page, self.button = page, button
        self.bins = []                         # a többi meghajtó kukája: [(meghajtó, mappa, elemek)]
        self.reading = self.again = False
        self.bins_read.connect(self._bins_ready)
        self.st = page.ctrl.settings
        self.stack = deque(maxlen=20)
        self.recent = set()
        self.returning = set()                 # másik meghajtóról épp visszakerülő elemek eredeti helye
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.generation = 0
        self.finished.connect(self.receive)
        self.apply()

    def apply(self):
        self.enabled = {key: self.page.ctrl.opt(key, True) for key in
            ("folder_colors", "folder_preview", "files_thumbs", "file_undo", "trash_preview", "quick_preview", "icon_glint")}
        self.colors = dict(self.st.value("files/colors", {}, type=dict))
        self.reset()
        if not self.enabled["file_undo"]:
            self.stack.clear()
        self.page.ops.track_undo = self.enabled["file_undo"]
        self.button.setVisible(self.enabled["trash_preview"])
        if self.enabled["trash_preview"]:
            self.refresh_bin()
        for v in (self.page.icons, self.page.results.icons):
            v.itemDelegate().glint = self.enabled["icon_glint"]
            v.viewport().update()
        for action in getattr(self, "shortcuts", []):
            action.setEnabled(self.enabled[action.property("feature")])
        second = getattr(self.page, "second", None)
        if second is not None:
            second.tools.apply()
        self.page.fit_views()

    def reset(self):
        self.generation += 1
        self.pool.clear()
        self.cache = {}
        self.pending = set()

    def icon(self, path):
        if path in self.cache:
            return self.cache[path]
        base = folder_icon(self.colors.get(path) if self.enabled["folder_colors"] else None,
                           name=os.path.basename(path))
        if self.enabled["folder_preview"] and path not in self.pending and len(self.pending)<48 and len(self.cache)<300:
            self.pending.add(path)
            generation = self.generation
            pictures = self.enabled["files_thumbs"]
            def load():
                data = examples(path, pictures)
                try:
                    self.finished.emit(generation, path, data)
                except RuntimeError:
                    pass
            self.pool.start(load)
        return base

    def receive(self, generation, path, files):
        if generation != self.generation:
            return
        base = folder_icon(self.colors.get(path) if self.enabled["folder_colors"] else None,
                           name=os.path.basename(path))
        icon = self.cache[path] = composite(base, files)
        if files:                                            # üres mappánál az alap ikon közös, az a saját színével világít
            own = self.colors.get(path) if self.enabled["folder_colors"] else None
            remember_tint(icon, [name for name, _image in files], own)
        self.pending.discard(path)
        for v in (self.page.icons, self.page.results.icons, self.page.tree, self.page.results.tree):
            v.viewport().update()

    def color_menu(self, menu, path):
        sub = menu.addMenu("Mappa színe")
        def set_color(value):
            if value:
                self.colors[path] = value
            else:
                self.colors.pop(path, None)
            self.st.setValue("files/colors", self.colors)
            self.reset()
            self.page.view.viewport().update()
        def custom():
            color = QColorDialog.getColor(parent=self.page)
            if color.isValid():
                set_color(color.name())
        sub.addAction("Alapértelmezett", lambda: set_color(None))
        for title, color in COLORS:
            sub.addAction(folder_icon(color), title, lambda checked=False, c=color: set_color(c))
        sub.addAction("Egyéni szín…", custom)

    def remember(self, batch):
        batch = [entry for entry in batch if entry]
        if batch and all(entry[2] in self.returning for entry in batch):     # ez maga a visszavonás volt
            self.returning.difference_update(entry[2] for entry in batch)
            return
        if batch and self.enabled["file_undo"]:
            self.stack.append(batch)

    def revert(self):
        if not self.enabled["file_undo"] or self.page.ops.busy or self.page.ops.queued or not self.stack:
            self.page._set_status("Folyamatban lévő művelet vagy üres visszavonási lista.")
            return
        batch = self.stack[-1]
        message = {"copy":"A másolatok a kukába kerülnek.", "move":"Visszahelyezés az eredeti helyre.",
                   "rename":"Az eredeti név visszaállítása.", "trash":"Visszaállítás a kukából."}
        if not confirm(self.page.window(), message[batch[0][0]]+"\n"+"\n".join(x[2] for x in batch[:5])):
            return
        if self.page.ops.busy or not self.stack or self.stack[-1] is not batch:
            return
        self.stack.pop()
        try:
            back = {}                              # másik meghajtóról: a háttérben, a szokásos átviteli ablakkal
            while batch:
                entry = batch[-1]
                if entry[0] == "move" and other_device(entry):
                    back.setdefault(os.path.dirname(entry[1]), {})[entry[2]] = os.path.basename(entry[1])
                else:
                    undo(entry)
                    if entry[0] == "rename" and hasattr(self.page, "traces"):
                        self.page.traces.renamed([(entry[2], entry[1])])
                batch.pop()
            for folder, names in back.items():
                self.returning.update(os.path.join(folder, name) for name in names.values())
                self.page.ops.run(list(names), folder, True, names=names)
            self.page._set_status("Visszavonás folyamatban…" if back else "Visszavonva.")
        except (OSError, ValueError) as e:
            QMessageBox.warning(self.page, "Visszavonás", str(e))
        finally:
            self.refresh_bin()

    def contents(self):
        """Minden meghajtó kukájának elemei; a saját mappáé mindig friss, a többié az utolsó olvasás szerinti."""
        names = {p for p in self.recent if os.path.lexists(p)}
        names.update(kuka.contents(kuka.home_trash()))
        for _drive, _folder, files in self.bins:
            names.update(p for p in files if os.path.lexists(p))
        return sorted(names, key=lambda p: (os.path.basename(p).lower(), p))

    def drive_of(self, path) -> str:
        """Melyik meghajtó kukájában van az elem."""
        for drive, folder in [(kuka.HOME, kuka.home_trash())] + [row[:2] for row in self.bins]:
            if path.startswith(os.path.join(folder, "files") + os.sep):
                return drive
        return ""

    def refresh_bin(self):
        if self.enabled["trash_preview"]:
            self._show_count()
            self._read_bins()

    def _show_count(self):
        files = self.contents()
        self.button.setIcon(bin_icon(files))
        self.button.set_count(len(files))

    def _read_bins(self):
        """A többi meghajtó kukája háttérszálon: egy alvó lemez felpörgése ne állítsa meg az ablakot."""
        if self.reading:
            self.again = True
            return
        self.reading, self.again = True, False

        def work():
            rows = []
            try:
                rows = [(drive, folder, kuka.contents(folder)) for drive, folder in kuka.trashes()[1:]]
            finally:
                try:
                    self.bins_read.emit(rows)
                except RuntimeError:                         # közben bezárták a programot
                    pass
        threading.Thread(target=work, daemon=True).start()

    def _bins_ready(self, rows):
        self.reading, self.bins = False, rows
        self.button.watch([os.path.join(folder, "files") for _drive, folder, _files in rows])
        if self.enabled["trash_preview"]:
            self._show_count()
        if self.again:
            self._read_bins()

    def show_bin(self):
        self._show_count()
        dialog = self.bin_dialog(self.contents())
        center_over(dialog, self.page)
        dialog.exec()
        dialog.deleteLater()

    def bin_dialog(self, files):
        from .kukaablak import BinDialog
        return BinDialog(self, files)

    def bin_changed(self):
        """A Kuka ablakában visszaállított vagy törölt elemeket a Ctrl+Z már ne kínálja fel."""
        for batch in list(self.stack):
            batch[:] = [entry for entry in batch if entry[0] != "trash" or os.path.lexists(entry[2])]
            if not batch:
                self.stack.remove(batch)
        self.recent.difference_update([path for path in self.recent if not os.path.lexists(path)])
        self.refresh_bin()

    def preview(self):
        for view in (self.page.results.icons, self.page.results.tree):
            if view.hasFocus() and view.currentIndex().isValid():
                return quicklook(self.page, view.currentIndex().data(Qt.ItemDataRole.UserRole))
        selection = self.page.selected()
        if len(selection) == 1:
            quicklook(self.page, selection[0])


def pdf_available():
    try:
        import PyQt6.QtPdfWidgets
        return True
    except ImportError:
        return False


def _clock(ms) -> str:
    s = max(0, ms) // 1000
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


class PlayerBar(QWidget):
    """A gyorsnézet lejátszójának kezelősora: lejátszás / szünet, tekerés, idő, és ha nem megy, az oka."""

    def __init__(self, player, parent=None):
        super().__init__(parent)
        self.player = player
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.button = QPushButton("Szünet")
        self.button.setAutoDefault(False)
        self.button.setProperty("keepColor", True)          # az üveg ikonstílus betűje a sötét háttéren nem látszana
        self.button.clicked.connect(self.toggle)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setPageStep(10000)
        self.slider.setSingleStep(5000)
        self.slider.valueChanged.connect(self._seek)
        self.time = QLabel()
        row.addWidget(self.button)
        row.addWidget(self.slider, 1)
        row.addWidget(self.time)
        player.durationChanged.connect(lambda _ms: self._show())
        player.positionChanged.connect(lambda _ms: self._show())
        player.playbackStateChanged.connect(lambda _state: self._show())
        player.errorOccurred.connect(self._failed)
        self._show()

    def playing(self) -> bool:
        return self.player.playbackState() == self.player.PlaybackState.PlayingState

    def toggle(self):
        self.player.pause() if self.playing() else self.player.play()

    def _seek(self, value):
        self.player.setPosition(value)

    def _show(self):
        self.button.setText("Szünet" if self.playing() else "Lejátszás")
        self.time.setText(f"{_clock(self.player.position())} / {_clock(self.player.duration())}")
        if not self.slider.isSliderDown():
            self.slider.blockSignals(True)                   # a saját mozgása ne tekerjen
            self.slider.setRange(0, max(0, self.player.duration()))
            self.slider.setValue(self.player.position())
            self.slider.blockSignals(False)

    def _failed(self, _error, text):
        self.time.setText(f"⚠ Nem játszható le: {text}")


def quicklook(parent, path, title=""):
    d = quicklook_dialog(parent, path, title)
    d.exec()
    if d.player:
        d.player.stop()
    d.deleteLater()


def quicklook_dialog(parent, path, title=""):
    """title: a kukában lévő fájl eredeti neve."""
    import subprocess
    d = QDialog(parent)
    d.setWindowTitle(title or os.path.basename(path))
    d.setObjectName("quicklook")                             # saját sötét háttér: az oldal betűszíne ide is öröklődne
    d.setStyleSheet("QDialog#quicklook QLabel { color: #F2F6FA; }"
                    "QDialog#quicklook QPushButton { color: #F2F6FA; background: #2B3642; border: 1px solid #62788C;"
                    " border-radius: 12px; padding: 5px 16px; } QDialog#quicklook QPushButton:hover { background: #3B4A5A; }")
    d.resize(820, 560)
    layout = QVBoxLayout(d)
    for key in ("Space", "Esc"):
        QShortcut(QKeySequence(key), d, activated=d.close)
    widget = player = None
    ext = os.path.splitext(path)[1].lower()
    try:
        if os.path.isdir(path):
            widget = QListWidget()
            with os.scandir(path) as it:
                widget.addItems([x.name for x in islice(it, 150) if not x.name.startswith(".")])
        elif not os.path.isfile(path):
            raise ValueError("Nincs előnézet.")
        elif kind_of(path) == "image":
            reader = QImageReader(path)
            reader.setAutoTransform(True)
            size = reader.size()
            if size.isValid():
                reader.setScaledSize(size.scaled(780, 500, Qt.AspectRatioMode.KeepAspectRatio))
            photo = reader.read()
            if photo.isNull():
                raise ValueError(reader.errorString())
            widget = QLabel()
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
            widget.setPixmap(QPixmap.fromImage(photo))
        elif ext == ".pdf" and not pdf_available():
            import subprocess
            result = subprocess.run(["pdftoppm", "-singlefile", "-scale-to", "760", "-png",
                                     os.path.abspath(path)], stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, timeout=6)
            pix = QPixmap()
            if not pix.loadFromData(result.stdout):
                raise ValueError("A PDF nem olvasható.")
            widget = QLabel()
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
            widget.setPixmap(pix.scaled(780, 500, Qt.AspectRatioMode.KeepAspectRatio,
                                        Qt.TransformationMode.SmoothTransformation))
            layout.addWidget(QLabel("PDF • Első oldal"))
        elif ext == ".pdf":
            from PyQt6.QtPdf import QPdfDocument
            from PyQt6.QtPdfWidgets import QPdfView
            pdf = QPdfDocument(d)
            if pdf.load(path) != QPdfDocument.Error.None_:
                raise ValueError("A PDF zárolt vagy nem olvasható.")
            widget = QPdfView(d)
            widget.setDocument(pdf)
            widget.setPageMode(QPdfView.PageMode.MultiPage)
            widget.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        elif kind_of(path) == "video" or ext in (".mp3",".ogg",".wav",".flac",".m4a"):
            from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput
            from PyQt6.QtMultimediaWidgets import QVideoWidget
            widget = QVideoWidget(d)
            player = QMediaPlayer(d)
            player.setVideoOutput(widget)
            player.setAudioOutput(QAudioOutput(player))
            player.setSource(QUrl.fromLocalFile(path))
            d.bar = PlayerBar(player)
            player.play()
        else:
            with open(path, "rb") as stream:
                raw = stream.read(262144)
            if b"\0" in raw:
                raise ValueError("Ehhez a típushoz nincs szöveges előnézet.")
            widget = QPlainTextEdit()
            widget.setReadOnly(True)
            widget.setPlainText(raw.decode("utf8", errors="replace"))
    except (ImportError, ValueError, OSError, subprocess.SubprocessError) as exc:
        widget = QLabel(str(exc))
        widget.setTextFormat(Qt.TextFormat.PlainText)
    layout.addWidget(widget, 1)
    if player:
        layout.addWidget(d.bar)
    d.player = player
    return d
