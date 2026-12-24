"""Töltődő felirat a fájlkezelőben: a fájl névsávja annyira telik meg, amennyi már megérkezett belőle.

Forrásai: a Kapocs saját másolása, áthelyezése, tömörítése és kibontása (FileOps), és a saját letöltései.
Csak akkor dolgozik, amíg valami tart."""
import os
import time

from PyQt6.QtCore import QObject, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QTreeView

from . import felulet

LINGER = .9                                    # a megtelt sáv ennyi másodpercig halványul el
# A böngészőmotor letöltés közben a „.part” után még ezt is a névhez teszi (lásd fajltarhely.TEMP_SUFFIXES).
ENGINE_SUFFIXES = (".download", ".crdownload")


class _Load:
    def __init__(self, want):
        self.want, self.now, self.ended = want, 0.0, None


class CaptionFill(QObject):
    """A folyamatban lévő elemek állása útvonal szerint; a két panel közös."""
    def __init__(self, page, light):
        super().__init__(page)
        self.page, self.light = page, light
        self.loads = {}
        self.copying = set()                                 # ezek a FileOps műveletéhez tartoznak
        self.item = self.archive = None
        self.timer = QTimer(self, interval=40)
        self.timer.timeout.connect(self.step)
        ops = page.ops
        ops.sig_stats.connect(self.copied)
        ops.sig_archive.connect(self.packing)
        ops.sig_percent.connect(self.packed)
        ops.sig_arrived.connect(self.arrived)
        ops.sig_done.connect(self.finished)
        downloads = getattr(page.ctrl, "downloads", None)
        if downloads is not None:
            for item in getattr(downloads, "items", ()):
                self.downloaded(item)
            downloads.item_changed.connect(self.downloaded)
            downloads.removed.connect(self._download_removed)

    def _download_removed(self, item):
        self.drop(self._download_path(item))

    # --- honnan jön az adat
    def set(self, path, part):
        path = os.path.normpath(path)
        part = max(0.0, min(1.0, part))
        load = self.loads.get(path)
        if load is None or load.ended is not None:
            load = self.loads[path] = _Load(part)
        load.want = part
        self._wake()
        return path

    def done(self, path):
        load = self.loads.get(os.path.normpath(path))
        if load is not None and load.ended is None:
            load.want, load.ended = 1.0, time.monotonic()
            self._wake()

    def drop(self, path):
        path = os.path.normpath(path) if path else ""
        if self.loads.pop(path, None) is not None:
            self._repaint([path])

    def copied(self, st):
        """A másolás állása: az éppen készülő elem, és a célmappa, ha az is látszik."""
        item = st.get("item")
        if not item or not st.get("total"):
            return
        if self.item and self.item != item:
            self.done(self.item)
        self.item = item
        whole = st["done"] / st["total"]
        size = st.get("item_total") or 0
        self.copying.add(self.set(item, (st["done"] - st.get("item_start", 0)) / size if size else whole))
        if st.get("dest"):
            self.copying.add(self.set(st["dest"], whole))

    def packing(self, job):
        """Tömörítés: a készülő archívum; kibontás: az új mappa."""
        if self.archive:
            self.done(self.archive)
        self.archive = (job[2] if job[0] else job[1]) if job else None

    def packed(self, percent):
        if self.archive and percent >= 0:
            self.copying.add(self.set(self.archive, percent / 100))

    def arrived(self, paths):
        for path in paths:
            self.done(path)

    def finished(self, text):
        good = text.startswith("✅")
        for path in self.copying:
            if good:
                self.done(path)
            elif path in self.loads and self.loads[path].ended is None:
                self.drop(path)                              # megszakadt: nem telik meg
        self.copying.clear()
        self.item = self.archive = None

    @staticmethod
    def _download_path(item):
        return getattr(item, "part", "") or getattr(item, "path", "") or ""

    def downloaded(self, item):
        path = self._download_path(item)
        if not path:
            return
        if item.state in ("running", "queued", "waiting", "paused") and item.total > 0:
            self.set(path, item.done / item.total)
        elif item.state == "done":
            if self.loads.pop(os.path.normpath(path), None) is not None:       # a „.part” végleges nevet kapott
                load = self.loads[os.path.normpath(item.path)] = _Load(1.0)
                load.now, load.ended = 1.0, time.monotonic()
                self._wake()
        else:
            self.drop(path)

    # --- mozgás
    def _wake(self):
        if not self.timer.isActive():
            self.timer.start()

    def step(self):
        now, moved, gone = time.monotonic(), [], []
        for path, load in self.loads.items():
            before = load.now
            load.now += (load.want - load.now) * (1.0 if felulet.quiet_motion() else .16)
            if abs(load.want - load.now) < .002:
                load.now = load.want
            if load.ended is not None:
                moved.append(path)
                if now - load.ended > LINGER:
                    gone.append(path)
            elif load.now != before:
                moved.append(path)
        for path in gone:
            del self.loads[path]
        if moved:
            self._repaint(moved)
        else:
            self.timer.stop()

    def _repaint(self, paths):
        if not self.light.on("fLoad"):
            return
        for page in self.page.panes():
            view = page.view
            if not view.isVisible():
                continue
            shown = os.path.normpath(page.current())
            names = [name for path in paths if os.path.dirname(path) == shown for name in self._names(path)]
            for name in names:
                index = page.model.index(name)
                if index.isValid():
                    rect = view.visualRect(index)
                    if isinstance(view, QTreeView):
                        rect.setLeft(0)
                    view.viewport().update(rect)

    @staticmethod
    def _names(path):
        """Ezeken a neveken lehet a lemezen: a félkész letöltésen a böngészőmotor végződése is rajta lehet."""
        return (path, *(path + x for x in ENGINE_SUFFIXES)) if path.endswith(".part") else (path,)

    def _load(self, path):
        load = self.loads.get(path)
        if load is None:
            base, suffix = os.path.splitext(path)
            if suffix in ENGINE_SUFFIXES and base.endswith(".part"):
                load = self.loads.get(base)
        return load

    # --- rajz
    def state(self, index):
        """(állás 0–1, erősség 0–1) vagy None."""
        model = index.model()
        if not self.loads or not hasattr(model, "filePath") or not self.light.on("fLoad"):
            return None
        load = self._load(os.path.normpath(model.filePath(index)))
        if load is None:
            return None
        fade = 1.0 if load.ended is None else max(0.0, 1 - (time.monotonic() - load.ended) / LINGER)
        return load.now, fade

    @staticmethod
    def _fill(p, area, radius, color, part, fade):
        area = QRectF(area)
        edge = area.left() + area.width() * part
        shape = QPainterPath()
        shape.addRoundedRect(area, radius, radius)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setClipPath(shape, Qt.ClipOperation.IntersectClip)

        def ink(alpha):
            return QColor(color.red(), color.green(), color.blue(), round(alpha * fade))
        body = QLinearGradient(area.left(), 0, max(edge, area.left() + 1), 0)
        body.setColorAt(0, ink(70))
        body.setColorAt(1, ink(175))
        p.fillRect(QRectF(area.left(), area.top(), edge - area.left(), area.height()), body)
        if part < 1:                                         # fénylő perem a töltés elején
            light = QLinearGradient(edge, 0, edge + 12, 0)
            light.setColorAt(0, ink(130))
            light.setColorAt(1, ink(0))
            p.fillRect(QRectF(edge, area.top(), 12, area.height()), light)
            p.setPen(QPen(QColor(240, 253, 255, round(235 * fade)), 1.6))
            p.drawLine(QPointF(edge, area.top()), QPointF(edge, area.bottom()))

    def paint_strip(self, p, index, strip, icon):
        """Ikonnézet: a névsáv alatt, a szöveg előtt."""
        state = self.state(index)
        if state is not None:
            p.save()
            self._fill(p, strip.adjusted(1, 1, 0, 0), min(14, strip.height() / 2), self.light._color(icon), *state)
            p.restore()

    def paint_percent(self, p, index, strip):
        """Kis üveglapka a névsáv tetején: hány százalék van meg."""
        state = self.state(index)
        if state is None:
            return
        part, fade = state
        p.save()
        font = p.font()
        font.setPixelSize(11)
        font.setBold(True)
        p.setFont(font)
        text = f"{int(part * 100 + .001)}%"
        width = p.fontMetrics().horizontalAdvance(text) + 14
        tag = QRectF(strip.center().x() - width / 2, strip.top() - 12, width, 17)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(fade)
        p.setPen(QPen(QColor(200, 244, 255, 210), 1))
        p.setBrush(QColor(12, 44, 62, 235))
        p.drawRoundedRect(tag, 8.5, 8.5)
        p.setPen(QColor("#f2fdff"))
        p.drawText(tag, Qt.AlignmentFlag.AlignCenter, text)
        p.restore()

    def paint_row(self, p, view, option, index):
        """Részletes nézet: a név oszlopa telik meg."""
        index = index.siblingAtColumn(0)
        state = self.state(index)
        if state is not None:
            p.save()
            area = view.visualRect(index).adjusted(0, 1, -2, -1)
            self._fill(p, area, 5, self.light._color(index.data(Qt.ItemDataRole.DecorationRole)), state[0], state[1] * .5)
            p.restore()
