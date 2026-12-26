"""Médiaeszköztár: a videók, hangok és képek jobb gombos menüje és a műveletek ablaka.

A művelet a háttérben fut (mediamuvelet.py). Az ablak közben bezárható: a munka folytatódik, a menüből újra megnyitható,
a végén értesítés jön. Az eredeti fájlok mindig megmaradnak."""
import os
import threading
import time

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout,
                             QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSlider, QSpinBox,
                             QVBoxLayout)

from . import mediamuvelet as mm
from .common import human_size, lucide_icon, short_path
from .nyelv import tr
from .uveglap import Csuszka

# kulcs: (menüpont, ablakcím, ikon, a futás felirata, a művelet, a méretbecslés)
TOOLS = {
    "compress": ("Videó tömörítése…", "Videó tömörítése", "film", mm.compress_videos, mm.estimate_videos),
    "audio": ("Hang kinyerése…", "Hang kinyerése", "headphones", mm.extract_audio, mm.estimate_audio),
    "gif": ("GIF készítése…", "GIF készítése", "sparkles", mm.make_gif, mm.estimate_gif),
    "join": ("Videók összefűzése…", "Videók összefűzése", "link", mm.join_videos, mm.estimate_join),
    "resize": ("Kép átméretezése…", "Kép átméretezése", "image", mm.change_images, mm.estimate_images),
    "convert": ("Képformátum váltása…", "Képformátum váltása", "refresh-cw", mm.change_images, mm.estimate_images),
    "pdf": ("PDF készítése a képekből…", "PDF készítése a képekből", "file-text", mm.images_to_pdf, mm.estimate_pdf),
    "strip": ("Metaadatok eltávolítása…", "Metaadatok eltávolítása", "eye", mm.remove_metadata, mm.estimate_same)}


def tools_for(paths) -> list:
    """A kijelöléshez illő műveletek; üres, ha nem csupa médiafájl."""
    kinds = {mm.kind_of(p) for p in paths}
    if not paths or "" in kinds or not all(os.path.isfile(p) for p in paths):
        return []
    found = []
    if kinds == {"video"}:
        found = ["compress", "audio"] + (["gif"] if len(paths) == 1 else ["join"])
    elif kinds == {"image"}:
        found = ["resize", "convert", "pdf"]
    if kinds != {"image"} and not mm.has_ffmpeg():
        return ["ffmpeg"]
    return found + ["strip"]


def time_text(seconds) -> str:
    seconds = max(1, round(seconds))
    if seconds < 60:
        return f"{seconds} {tr('mp')}"
    if seconds < 3600:
        return f"{round(seconds / 60)} {tr('perc')}"
    return f"{seconds // 3600} {tr('óra')} {seconds % 3600 // 60} {tr('perc')}"


class MediaTools(QObject):
    """A futó és nyitott műveletek gazdája (ctrl.media)."""

    def __init__(self, ctrl):
        super().__init__(ctrl.window)
        self.ctrl, self.windows = ctrl, []

    @property
    def busy(self) -> bool:
        return any(w.job is not None for w in self.windows)

    def fill(self, menu, paths):
        """A „Médiaeszközök” almenü; csak akkor kerül be, ha van benne mit választani."""
        keys, running = tools_for(paths), [w for w in self.windows if w.job is not None]
        if not keys:
            return None
        sub = menu.addMenu(lucide_icon("film", "#5D6166"), "Médiaeszközök")
        for key in keys:
            if key == "ffmpeg":
                sub.addAction("Ehhez telepíteni kell az ffmpeg csomagot").setEnabled(False)
                continue
            sub.addAction(lucide_icon(TOOLS[key][2], "#5D6166"), TOOLS[key][0], lambda k=key: self.open(k, paths))
        if running:
            sub.addSeparator()
        for window in running:
            sub.addAction(f"{tr('Folyamatban:')} {tr(TOOLS[window.tool][1])} – {window.percent}%", window.bring)
        return sub

    def open(self, key, paths):
        window = MediaWindow(self, key, list(paths))
        self.windows.append(window)
        from .elemek import center_over
        center_over(window, self.ctrl.window.files_page)
        window.show()
        return window

    def forget(self, window):
        if window in self.windows:
            self.windows.remove(window)
            window.deleteLater()

    def hide_all(self):
        """Zároláskor a fájlnevek ne látszódjanak; ami fut, az folytatódik."""
        for window in list(self.windows):
            window.reject()

    def shutdown(self):
        for window in self.windows:
            window.stop_all()
        for window in self.windows:
            if window.worker is not None:
                window.worker.join(3)              # a félkész fájl törléséhez


class MediaWindow(QDialog):
    _moved = pyqtSignal(float)
    _ended = pyqtSignal(object, str)
    _guessed = pyqtSignal(int, object)
    _framed = pyqtSignal(int, object)
    _known = pyqtSignal(object, object)

    def __init__(self, tools, key, paths):
        super().__init__(tools.ctrl.window)
        self.tools, self.ctrl, self.tool, self.paths = tools, tools.ctrl, key, paths
        self.job = self.guess_job = self.frame_job = self.worker = self.order = self.name = None
        self.percent, self.started, self.serial, self.results = 0, 0.0, 0, []
        self.folder = os.path.dirname(paths[0])
        self._known.connect(lambda then, found: then(found))
        self.setWindowTitle(TOOLS[key][1])
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        size = sum(map(self._size, paths))
        what = os.path.basename(paths[0]) if len(paths) == 1 else f"{len(paths)} {tr('fájl')}"
        head = QLabel(f"{what}  ·  {human_size(size)}")
        head.setTextFormat(Qt.TextFormat.PlainText)
        head.setWordWrap(True)
        head.setToolTip("\n".join(map(os.path.basename, paths[:30])))
        lay.addWidget(head)
        self.form = QFormLayout()
        self.form.setSpacing(9)
        lay.addLayout(self.form)
        self.values = getattr(self, "_" + key)()
        where = QHBoxLayout()
        self.where = QLabel()
        self.where.setTextFormat(Qt.TextFormat.PlainText)
        where.addWidget(self.where, 1)
        self.other = QPushButton("Más mappa…")
        self.other.clicked.connect(self._choose)
        where.addWidget(self.other)
        self.form.addRow("Mentés ide:", where)
        self._show_folder()
        self.guess = QLabel()
        self.guess.setWordWrap(True)
        lay.addWidget(self.guess)
        self.bar = Csuszka(self)
        self.bar.hide()
        lay.addWidget(self.bar)
        self.state = QLabel()
        self.state.setWordWrap(True)
        self.state.setTextFormat(Qt.TextFormat.PlainText)
        self.state.hide()
        lay.addWidget(self.state)
        lay.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.show_btn = QPushButton("Megjelenítés a fájlkezelőben")
        self.show_btn.clicked.connect(self._reveal)
        self.show_btn.hide()
        self.stop_btn = QPushButton("Megszakítás")
        self.stop_btn.clicked.connect(self.cancel)
        self.stop_btn.hide()
        self.close_btn = QPushButton("Bezárás")
        self.close_btn.clicked.connect(self.reject)
        self.go = QPushButton("Indítás")
        self.go.setDefault(True)
        self.go.clicked.connect(self.start)
        for button in (self.show_btn, self.stop_btn, self.close_btn, self.go):
            row.addWidget(button)
        lay.addLayout(row)
        self._moved.connect(self._progress)
        self._ended.connect(self._end)
        self._guessed.connect(self._show_guess)
        self._framed.connect(self._show_frame)
        self.wait = QTimer(self, singleShot=True, interval=450)
        self.wait.timeout.connect(self._estimate)
        self.changed()

    # --- az egyes műveletek beállításai; mindegyik egy függvényt ad vissza, ami a választott értékeket olvassa ki
    def _pick(self, title, rows, key="", start=0) -> QComboBox:
        """Legördülő; a legutóbbi választás marad meg."""
        box = QComboBox()
        for text, value in rows:
            box.addItem(tr(text), value)
        saved = self.ctrl.settings.value(f"media/{self.tool}_{key}", None) if key else None
        box.setCurrentIndex(next((i for i, (_t, v) in enumerate(rows) if str(v) == str(saved)), start))
        box.currentIndexChanged.connect(self.changed)
        if key:
            box.currentIndexChanged.connect(
                lambda: self.ctrl.settings.setValue(f"media/{self.tool}_{key}", box.currentData()))
        self.form.addRow(title, box)
        return box

    def _spin(self, low, high, value, suffix, step=1, decimals=0):
        spin = QDoubleSpinBox() if decimals else QSpinBox()
        if decimals:
            spin.setDecimals(decimals)
        spin.setRange(low, high)
        spin.setSingleStep(step)
        spin.setSuffix(suffix)
        spin.setValue(value)
        spin.valueChanged.connect(self.changed)
        return spin

    def _hint(self, text):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet("color: palette(placeholder-text);")
        self.form.addRow(label)
        return label

    def _probe(self, then):
        """A fájl adatai háttérszálról: lassú meghajtón se akadjon meg az ablak."""
        def work():
            try:
                self._tell(self._known, then, mm.clip(self.paths[0]))
            except mm.MediaError:                      # a hibát a méretbecslés írja ki
                pass
        threading.Thread(target=work, name="kapocs-media-adat", daemon=True).start()

    def _file_name(self, text):
        self.name = QLineEdit(text)
        self.form.addRow("A kész fájl neve:", self.name)

    def _order_list(self):
        """Húzással vagy a nyilakkal rendezhető fájllista."""
        self.order = QListWidget()
        self.order.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.order.setFixedHeight(min(210, 34 + 28 * len(self.paths)))
        for path in self.paths:
            item = QListWidgetItem(os.path.basename(path))
            item.setData(Qt.ItemDataRole.UserRole, path)
            item.setToolTip(path)
            self.order.addItem(item)
        self.order.setCurrentRow(0)
        self.order.setAccessibleName(tr("Sorrend"))
        row = QHBoxLayout()
        row.addWidget(self.order, 1)
        side = QVBoxLayout()
        for icon, tip, step in (("arrow-up", "Feljebb", -1), ("arrow-down", "Lejjebb", 1)):
            button = QPushButton()
            button.setIcon(lucide_icon(icon, "#5D6166"))
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.setFixedWidth(40)
            button.clicked.connect(lambda _on=False, s=step: self._shift(s))
            side.addWidget(button)
        side.addStretch(1)
        row.addLayout(side)
        self.form.addRow("Sorrend:", row)

    def _shift(self, step):
        at = self.order.currentRow()
        if at >= 0 and 0 <= at + step < self.order.count():
            self.order.insertItem(at + step, self.order.takeItem(at))
            self.order.setCurrentRow(at + step)

    def ordered(self) -> list:
        if self.order is None:
            return self.paths
        return [self.order.item(n).data(Qt.ItemDataRole.UserRole) for n in range(self.order.count())]

    def _compress(self):
        quality = self._pick("Minőség:", (("Jó minőség", "good"), ("Kiegyensúlyozott", "middle"), ("Legkisebb fájl", "small"),
                                          ("Megadott méret alá", "target")), "quality", 1)
        target = self._spin(1, 100_000, int(self.ctrl.settings.value("media/target_mb", 25)), " MB")
        self.form.addRow("Legfeljebb ekkora legyen:", target)
        target.valueChanged.connect(lambda v: self.ctrl.settings.setValue("media/target_mb", v))
        side = self._pick("Felbontás:", (("Az eredeti", 0), ("Legfeljebb Full HD (1080p)", 1080), ("Legfeljebb HD (720p)", 720),
                                         ("Legfeljebb 480p", 480)), "side")
        codec = self._pick("Kódolás:", (("H.264 – minden eszközön lejátszható", "h264"),
                                        ("H.265 – kisebb fájl, újabb eszközökre", "h265")), "codec")

        def only():
            self.form.setRowVisible(target, quality.currentData() == "target")
        quality.currentIndexChanged.connect(only)
        only()
        return lambda: dict(quality=quality.currentData(), target=target.value() * 1024 * 1024, side=side.currentData(),
                            codec=codec.currentData())

    def _audio(self):
        fmt = self._pick("Formátum:", (("Az eredeti hang, minőségromlás nélkül", "copy"), ("MP3 – mindenhol lejátszható", "mp3"),
                                       ("FLAC – veszteségmentes", "flac")), "fmt")
        track = self._pick("Hangsáv:", (("1.", 0),))
        self.form.setRowVisible(track, False)

        def found(c):
            """Több hangsávnál (pl. magyar és eredeti nyelvű film) választani lehet."""
            from .tulajdonsagok import lang_text
            if len(c.audio) > 1:
                track.clear()
                for n, s in enumerate(c.audio):
                    track.addItem(f"{n + 1}. {lang_text(s.get('tags') or {}) or s.get('codec_name', '')}", n)
                self.form.setRowVisible(track, True)
        if len(self.paths) == 1:
            self._probe(found)
        return lambda: dict(fmt=fmt.currentData(), track=track.currentData() or 0)

    def _gif(self):
        self.picture = QLabel()
        self.picture.setFixedSize(360, 203)
        self.picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.form.addRow(self.picture)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 0)
        self._probe(lambda c: slider.setRange(0, max(0, int(c.seconds * 10) - 2)))
        slider.setAccessibleName(tr("Kezdete:"))
        at = QLabel("0:00")
        row = QHBoxLayout()
        row.addWidget(slider, 1)
        row.addWidget(at)
        self.form.addRow("Kezdete:", row)
        slider.valueChanged.connect(lambda v: (at.setText(f"{v // 600}:{v // 10 % 60:02d}"), self.changed()))
        length = self._spin(.5, 30, 5.0, f" {tr('mp')}", .5, 1)
        self.form.addRow("Hossza:", length)
        width = self._pick("Szélesség:", (("320 px", 320), ("480 px", 480), ("640 px", 640), ("Az eredeti", 0)), "width", 1)
        fps = self._pick("Mozgás:", (("Takarékos (10 kép/mp)", 10), ("Folyamatos (15 kép/mp)", 15),
                                     ("Nagyon sima (25 kép/mp)", 25)), "fps", 1)
        self.at = lambda: slider.value() / 10
        return lambda: dict(start=self.at(), length=length.value(), width=width.currentData(), fps=fps.currentData())

    def _join(self):
        self._order_list()
        self._file_name(mm.stem_of(self.paths[0]) + " " + tr("(összefűzve)"))
        self._hint("Az azonos készülékkel, azonos beállítással készült videók újrakódolás és minőségromlás nélkül kerülnek "
                   "egymás után. A különbözők a legnagyobb felbontására igazodnak.")
        return lambda: dict(name=self._clean_name())

    def _resize(self):
        rows = (("3840 px (4K)", 3840), ("2560 px", 2560), ("1920 px (Full HD)", 1920), ("1280 px", 1280), ("800 px", 800),
                ("Egyéni…", -1))
        side = self._pick("A hosszabbik oldal:", rows, "side", 2)
        own = self._spin(16, 20_000, int(self.ctrl.settings.value("media/own_side", 1600)), " px", 10)
        own.valueChanged.connect(lambda v: self.ctrl.settings.setValue("media/own_side", v))
        self.form.addRow("Egyéni méret:", own)

        def only():
            self.form.setRowVisible(own, side.currentData() == -1)
        side.currentIndexChanged.connect(only)
        only()
        self._hint("A képarány megmarad, a kisebb képet nem nagyítja fel. A készülék és a hely adatai nem kerülnek bele.")
        return lambda: dict(side=own.value() if side.currentData() == -1 else side.currentData())

    def _convert(self):
        fmt = self._pick("Új formátum:", tuple((name, key) for key, name in mm.writable_formats()), "fmt")
        quality = self._pick("Minőség:", (("Legjobb", 95), ("Jó", 88), ("Takarékos", 75)), "quality", 1)
        keep = QCheckBox("Méretezés is, legfeljebb Full HD-ra")
        keep.toggled.connect(self.changed)
        self.form.addRow(keep)

        def only():
            self.form.setRowVisible(quality, fmt.currentData() in mm.LOSSY)
        fmt.currentIndexChanged.connect(only)
        only()
        return lambda: dict(fmt=fmt.currentData(), quality=quality.currentData(), side=1920 if keep.isChecked() else 0)

    def _pdf(self):
        if len(self.paths) > 1:
            self._order_list()
        page = self._pick("Oldalak:", (("A4, a kép állása szerint", "a4"), ("A kép alakjához igazítva", "image")), "page")
        margin = self._pick("Margó:", (("Nincs", 0), ("Keskeny (10 mm)", 10), ("Széles (20 mm)", 20)), "margin")
        dpi = self._pick("Részletesség:", (("Képernyőre (150 dpi)", 150), ("Nyomtatáshoz (300 dpi)", 300)), "dpi")
        folder = os.path.basename(self.folder) or "PDF"
        self._file_name(mm.stem_of(self.paths[0]) if len(self.paths) == 1 else folder)
        return lambda: dict(page=page.currentData(), margin=margin.currentData(), dpi=dpi.currentData(),
                            name=self._clean_name())

    def _strip(self):
        self._hint("Megtisztított másolat készül: nincs benne a felvétel helye és ideje, a készülék neve, a cím és a megjegyzés. "
                   "A JPG, PNG és WebP képek, a videók és a hangok minősége nem változik.")
        return dict

    def _clean_name(self) -> str:
        return self.name.text().strip().replace("/", "-").lstrip(".")[:180] or mm.stem_of(self.paths[0])

    # --- hová
    def _choose(self):
        folder = QFileDialog.getExistingDirectory(self, tr("Hová kerüljön?"), self.folder)
        if folder:
            self.folder = folder
            self._show_folder()

    def _show_folder(self):
        self.where.setText(short_path(self.folder))
        self.where.setToolTip(self.folder)

    @staticmethod
    def _size(path) -> int:
        try:
            return os.path.getsize(path)
        except OSError:
            return 0

    # --- várható méret
    def changed(self, *_):
        if self.job is None and not self.results and hasattr(self, "wait"):
            self.serial += 1
            for job in (self.guess_job, self.frame_job):
                if job is not None:
                    job.cancel()
            self.guess.setText(tr("Várható méret: számolás…"))
            self.wait.start()

    def _estimate(self):
        serial, options, paths = self.serial, self.values(), self.ordered()
        self.guess_job = job = mm.Job()
        way = TOOLS[self.tool][4]

        def work():
            try:
                found = way(job, paths, options)
            except mm.Cancelled:
                return
            except Exception as e:                     # noqa: BLE001 – a becslés hibája ne akassza meg az ablakot
                found = str(e) if isinstance(e, mm.MediaError) else None
            self._tell(self._guessed, serial, found)
        threading.Thread(target=work, name="kapocs-media-becsles", daemon=True).start()
        if self.tool == "gif":
            self.frame_job = frame = mm.Job()
            at = self.at()

            def look():
                try:
                    self._tell(self._framed, serial, mm.still(frame, paths[0], at))
                except (mm.Cancelled, mm.MediaError, OSError):
                    pass
            threading.Thread(target=look, name="kapocs-media-kocka", daemon=True).start()

    @staticmethod
    def _tell(signal, *values):
        try:
            signal.emit(*values)
        except RuntimeError:                           # közben bezárták
            pass

    def _show_guess(self, serial, found):
        if serial != self.serial or self.job is not None:
            return
        now = sum(map(self._size, self.paths))
        if isinstance(found, str):
            self.guess.setText(f"⚠ {found[:1].upper()}{found[1:]}")
        elif found is None:
            self.guess.setText(tr("A várható méret nem becsülhető meg."))
        elif self.tool == "strip":
            self.guess.setText(f"{tr('Várható méret:')} {human_size(found)}")
        elif self.tool == "compress" and found >= now * .97:
            self.guess.setText(tr("Ezzel a beállítással nem lenne kisebb. Válassz kisebb felbontást vagy minőséget."))
        else:
            self.guess.setText(f"{tr('Várható méret: kb.')} {human_size(found)}  ({tr('most')} {human_size(now)})")

    def _show_frame(self, serial, image):
        if serial == self.serial and not image.isNull():
            scale = self.devicePixelRatioF()
            picture = QPixmap.fromImage(image.scaled(self.picture.size() * scale, Qt.AspectRatioMode.KeepAspectRatio,
                                                     Qt.TransformationMode.SmoothTransformation))
            picture.setDevicePixelRatio(scale)
            self.picture.setPixmap(picture)

    # --- futás
    def _lock_form(self, on):
        for n in range(self.form.count()):
            item = self.form.itemAt(n)
            for widget in ([item.widget()] if item.widget() else [item.layout().itemAt(i).widget() for i in range(
                    item.layout().count())] if item.layout() else []):
                if widget is not None and not isinstance(widget, QLabel):
                    widget.setEnabled(not on)

    def start(self):
        if self.job is not None:
            return
        self.wait.stop()
        self.serial += 1
        for job in (self.guess_job, self.frame_job):
            if job is not None:
                job.cancel()
        options, paths, folder, work = self.values(), self.ordered(), self.folder, TOOLS[self.tool][3]
        self.job = job = mm.Job(lambda share: self._tell(self._moved, share))
        self.started, self.percent = time.monotonic(), 0
        self._lock_form(True)
        self.go.hide()
        self.guess.hide()
        self.stop_btn.show()
        self.bar.set_percent(0)
        self.bar.show()
        self.state.setText(tr("Folyamatban…"))
        self.state.show()
        self.close_btn.setText(tr("Folytatás a háttérben"))

        def run():
            from .sajat_fajlok import separate_files
            separate_files()                           # egy megakadt meghajtó ne állítsa meg az ablakot
            try:
                self._tell(self._ended, work(job, paths, folder, options), "")
            except mm.Cancelled:
                self._tell(self._ended, [], "stop")
            except (mm.MediaError, OSError, MemoryError) as e:
                self._tell(self._ended, [], str(e) if isinstance(e, mm.MediaError) else mm.human_error(str(e)))
        self.worker = threading.Thread(target=run, name="kapocs-media", daemon=True)
        self.worker.start()

    def cancel(self):
        if self.job is not None:
            self.job.cancel()
            self.state.setText(tr("Megszakítás…"))

    def stop_all(self):
        for job in (self.job, self.guess_job, self.frame_job):
            if job is not None:
                job.cancel()

    def _progress(self, share):
        self.percent = min(99, int(share * 100))
        self.bar.set_percent(share * 100)
        spent = time.monotonic() - self.started
        if self.job is not None and not self.job.stopped.is_set():
            left = f"  ·  {tr('még kb.')} {time_text(spent / share - spent)}" if share > .02 and spent > 3 else ""
            self.state.setText(f"{self.percent}%{left}")

    def _end(self, results, error):
        hidden = not self.isVisible()
        self.job, self.worker = None, None
        self.stop_btn.hide()
        self.bar.hide()
        self.close_btn.setText(tr("Bezárás"))
        title = tr(TOOLS[self.tool][1])
        if error:
            text = tr("Megszakítva. A félkész fájl törölve, az eredeti megmaradt.") if error == "stop" else (
                f"⚠ {tr('Nem sikerült')}: {error}")
            self._lock_form(False)
            self.go.show()
            self.guess.show()
        else:
            text = self._summary(results)
        self.state.setText(text)
        self.state.show()
        self.show_btn.setVisible(bool(self.results))
        if hidden:
            if error != "stop":
                self.ctrl.notify(title, text)
            self.tools.forget(self)

    def _summary(self, results) -> str:
        made = [(src, out) for src, out in results if out]
        self.results = [out for _src, out in made]
        same = len(results) - len(made)
        lines = []
        if made:
            size, before = sum(map(self._size, self.results)), sum(self._size(src) for src, _out in made)
            first = os.path.basename(made[0][1]) if len(made) == 1 else f"{len(made)} {tr('fájl')}"
            less = f", {tr('eredetileg')} {human_size(before)}" if self.tool in ("compress", "resize") else ""
            lines.append(f"✅ {tr('Elkészült:')} {first} ({human_size(size)}{less})")
        if same:
            lines.append(f"{same} {tr('videót már nem lehetett kisebbre tömöríteni ezzel a beállítással, azok maradtak.')}")
        if not made:                                   # más beállítással újra lehet próbálni
            self._lock_form(False)
            self.go.show()
        return "\n".join(lines)

    def _reveal(self):
        if self.results and not self.ctrl.window.show_in_files(self.results[0]):
            from .common import open_file
            open_file(os.path.dirname(self.results[0]))
        self.reject()

    def bring(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def reject(self):
        """Bezáráskor a futó munka a háttérben folytatódik."""
        if self.job is not None:
            self.hide()
            return
        self.stop_all()
        super().reject()
        self.tools.forget(self)
