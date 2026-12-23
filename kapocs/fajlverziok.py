"""Verziórétegek a fájlkezelőben: annyi üveglap a legújabb fájl felirata mögött, ahány korábbi változata van
ugyanabban a mappában. Rámutatva a lapok kinyílnak, egy lapra kattintva az a változat lesz kijelölve.

Csak a nevekből dolgozik, semmit nem rejt el és nem mozgat."""
import math
import os
import re
import time
from datetime import datetime

from PyQt6.QtCore import QEvent, QLocale, QObject, QPoint, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QCursor, QLinearGradient, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from . import felulet, nevsav, nyelv
from .common import icon_style
from .utkozes import split_name

VERSION = re.compile(r"(?<=[ _.\-])(?:verzió|verzio|version|ver|rev|v)[ ._]?(\d+(?:\.\d+)*)(?=$|[ _.\-)])"
                     r"|(?<=[ _\-])(\d{1,3}(?:\.\d+){2,3})(?=$|[ _\-)])", re.IGNORECASE)
COPY = re.compile(r"(?: ?\((\d{1,3})\)|[ _-]+(másolat|masolat|copy|kopie)(?: ?\(?\d+\)?)?)$", re.IGNORECASE)
BACKUP = re.compile(r"(?:~|\.(bak|old|orig|backup))$", re.IGNORECASE)
MOST = 3000                                    # ennél nagyobb mappában nem keres
PLATE = 23                                     # egy kinyílt üveglap magassága
OPEN = 5                                       # legfeljebb ennyi lap nyílik ki


def parse(name, folder):
    """(család, verzió vagy None, jelölés, fajta, az a név, amelynek a másolata) – fajta: "", "copy" vagy "bak"."""
    kind = mark = source = ""
    found = None if folder else BACKUP.search(name)
    if found and found.start():
        kind, mark, name = "bak", found[1] or "~", name[:found.start()]
        source = name
    stem, ext = split_name(name, folder)
    found = None if kind else COPY.search(stem)
    if found and found.start():
        kind, mark, stem = "copy", f"({found[1]})" if found[1] else found[2], stem[:found.start()]
        source = stem + ext
    version, found = None, VERSION.search(stem)
    if found:
        version = tuple(int(part) for part in (found[1] or found[2]).split("."))
        mark = mark or found[0]
        stem = stem[:found.start()] + " " + stem[found.end():]
    family = re.sub(r"[ _.\-()]+", " ", stem).strip().casefold()
    if sum(c.isalpha() for c in family) < 2:                 # „v2.txt”: nincs mihez kötni
        return None
    return (family, ext.casefold(), folder), version, mark, kind, source


def families(names, changed) -> dict:
    """{a legújabb neve: [(korábbi neve, jelölés, módosítva), …]}, a legfrissebb korábbi elöl.
    names: [(név, mappa-e)]; changed(név, mappa-e): a módosítás ideje, csak a családtagoknál kérdezi meg."""
    present, groups = {name for name, _folder in names}, {}
    for name, folder in names:
        info = parse(name, folder)
        if info is None or info[3] and info[4] not in present:   # „kép (1)” eredeti nélkül nem változat
            continue
        groups.setdefault(info[0], []).append((name, folder, *info[1:4]))
    result = {}
    for members in groups.values():
        if len(members) < 2 or not any(version or kind for _n, _f, version, _m, kind in members):
            continue
        rows = [(name, version, mark, kind, changed(name, folder)) for name, folder, version, mark, kind in members]
        numbers = [row[1] for row in rows]
        # „V3” és „V3.2.2” közül a név nem dönti el, melyik az újabb: ott az idő számít, mint a számozatlan névnél
        clear = all(numbers) and not any(a != b and b[:len(a)] == a for a in numbers for b in numbers)

        def rank(row, clear=clear):
            _name, version, _mark, kind, when = row
            return (kind != "bak", *((version, when) if clear else (when, version or ())), kind != "copy")
        rows.sort(key=rank, reverse=True)
        result[rows[0][0]] = [(name, mark, when) for name, _version, mark, _kind, when in rows[1:]]
    return result


def label(mark, when) -> str:
    day = datetime.fromtimestamp(when)
    text = QLocale(nyelv.language).toString(day.date(), "MMM d." if nyelv.language != "en" else "MMM d")
    if day.year != datetime.now().year:
        text = f"{day.year}. {text}" if nyelv.language == "hu" else f"{text} {day.year}"
    return f"{mark or nyelv.tr('számozatlan')} · {text}"


def _plate(p, rect, radius, bright=False):
    glass = QLinearGradient(0, rect.top(), 0, rect.bottom())
    glass.setColorAt(0, QColor(170, 226, 242, 235) if bright else QColor(150, 214, 234, 215))
    glass.setColorAt(.4, QColor(38, 112, 144, 245) if bright else QColor(46, 104, 130, 232))
    glass.setColorAt(1, QColor(20, 62, 84, 245))
    p.setPen(QPen(QColor(214, 246, 255, 235 if bright else 200), 1))
    p.setBrush(glass)
    p.drawRoundedRect(rect, radius, radius)


class VersionFan(QWidget):
    """A kinyílt üveglapok a felirat fölött."""
    def __init__(self, view, choose):
        super().__init__(view.viewport())
        self.view, self.choose = view, choose
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.strip, self.rows, self.k, self.want, self.over = QRect(), [], 0.0, 0.0, -1
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self.step)
        self.last = 0.0
        self.hide()

    def open(self, strip, rows):
        if self.isVisible() and strip == self.strip and self.want:
            return
        port = self.parentWidget().rect()
        count = min(len(rows), OPEN, max(1, strip.top() // PLATE))
        shown = [(path, label(mark, when)) for path, mark, when in rows[:count]]
        if len(rows) > count:                                # a legfelső lap a többit jelzi
            shown[-1] = ("", f"+{len(rows) - count + 1} " + nyelv.tr("régebbi"))
        self.rows, self.strip, self.over = shown, QRect(strip), -1
        width = max([strip.width()] + [self.fontMetrics().horizontalAdvance(text) + 26 for _path, text in shown])
        left = max(1, min(strip.center().x() - width // 2, port.width() - width - 1))
        height = count * PLATE + 4
        self.setGeometry(left, max(0, strip.top() - height + 2), width, height)
        self.k, self.want = 0.0, 1.0
        self.show()
        self.raise_()
        self.last = time.monotonic()
        self.timer.start()

    def close_fan(self, now=False):
        self.want = 0.0
        if now or felulet.quiet_motion():
            self.k = 0.0
            self.timer.stop()
            self.hide()
        elif self.isVisible():
            self.last = time.monotonic()
            self.timer.start()

    def step(self):
        now = time.monotonic()
        gone, self.last = min(.05, now - self.last), now
        self.k += (self.want - self.k) * (1.0 if felulet.quiet_motion() else min(1.0, gone * 14))
        if abs(self.want - self.k) < .01:
            self.k = self.want
            self.timer.stop()
            if not self.want:
                self.hide()
        self.update()

    def _rects(self):
        """A lapok alulról fölfelé; csukva a felirat mögött vannak."""
        for n in range(len(self.rows)):
            wave = self.k + .06 * math.sin(math.pi * self.k)       # nyíláskor kicsit túllendül
            top = self.height() - 2 - (n + 1) * PLATE * min(1.03, wave)
            yield n, QRectF(.5, top, self.width() - 1, PLATE - 2)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = p.font()
        font.setPixelSize(12)
        font.setBold(True)
        p.setFont(font)
        for n, rect in reversed(list(self._rects())):
            _plate(p, rect, 9, n == self.over)
            p.setPen(QColor(255, 255, 255, round(255 * max(0.0, self.k * 1.6 - .6))))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.rows[n][1])
        p.end()

    def _at(self, pos):
        return next((n for n, rect in self._rects() if rect.contains(pos)), -1)

    def mouseMoveEvent(self, event):
        over = self._at(event.position())
        if over != self.over:
            self.over = over
            self.update()

    def mousePressEvent(self, event):
        n = self._at(event.position())
        if event.button() == Qt.MouseButton.LeftButton and n >= 0 and self.rows[n][0]:
            path = self.rows[n][0]
            self.close_fan(now=True)
            self.choose(path)
        event.accept()

    def leaveEvent(self, _event):
        self.over = -1
        if not self.strip.contains(self.parentWidget().mapFromGlobal(QCursor.pos())):
            self.close_fan()


class VersionLayers(QObject):
    """Egy panel ikonnézetének verziórétegei."""
    def __init__(self, page, light):
        super().__init__(page)
        self.page, self.light, self.view = page, light, page.icons
        self.found, self.folder = {}, None
        self.fan = VersionFan(self.view, self._choose)
        self.timer = QTimer(self, singleShot=True, interval=250)
        self.timer.timeout.connect(self.refresh)
        for signal in (page.model.rowsInserted, page.model.rowsRemoved, page.model.dataChanged,
                       page.model.layoutChanged, page.model.modelReset):
            signal.connect(self.changed)
        self.view.viewport().installEventFilter(self)
        for bar in (self.view.verticalScrollBar(), self.view.horizontalScrollBar()):
            bar.valueChanged.connect(self._scrolled)

    def _scrolled(self, *_):
        self.fan.close_fan(now=True)

    def changed(self, *_):
        if not self.timer.isActive():                        # sok változásnál is legfeljebb negyed másodpercenként
            self.timer.start()

    def refresh(self):
        folder, names = self.page.current(), []
        found = {}
        if self.light.on("fVers") and self.view.isVisible():
            model, root = self.page.model, self.view.rootIndex()
            if model.rowCount(root) <= MOST:
                for row in range(model.rowCount(root)):
                    index = model.mapToSource(model.index(row, 0, root))
                    names.append((model.sourceModel().fileName(index), model.sourceModel().isDir(index)))
                for name, older in families(names, lambda n, d: self._changed_at(os.path.join(folder, n), d)).items():
                    found[os.path.join(folder, name)] = [(os.path.join(folder, n), mark, when) for n, mark, when in older]
        if found != self.found or folder != self.folder:
            self.fan.close_fan(now=True)
            self.found, self.folder = found, folder
            self.view.viewport().update()

    @staticmethod
    def _changed_at(path, folder) -> float:
        """Mappánál a közvetlen tartalom legutóbbi változása is számít."""
        try:
            newest = os.stat(path).st_mtime
            if folder:
                with os.scandir(path) as entries:
                    for n, entry in enumerate(entries):
                        if n >= 200:
                            break
                        newest = max(newest, entry.stat(follow_symlinks=False).st_mtime)
            return min(newest, time.time())
        except OSError:
            return 0.0

    def older(self, index) -> list:
        if not self.light.on("fVers"):
            return []
        if self.folder != self.page.current():
            self.changed()
            return []
        return self.found.get(os.path.normpath(index.model().filePath(index)), []) if self.found else []

    def paint(self, p, index, strip):
        """A felirat előtt rajzolva: a lapok élei kilátszanak fölötte."""
        count = min(3, len(self.older(index)))
        if not count:
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for n in range(count, 0, -1):
            _plate(p, QRectF(strip).adjusted(2.4 * n, -3.4 * n, -2.4 * n, -3.4 * n), min(14, strip.height() / 2))
        p.restore()

    def _choose(self, path):
        index = self.page.model.index(path)
        if index.isValid():
            self.view.setCurrentIndex(index)
            self.view.scrollTo(index)
            self.view.setFocus()

    def eventFilter(self, _obj, event):
        kind = event.type()
        if kind == QEvent.Type.MouseMove:
            if event.buttons():
                self.fan.close_fan(now=True)
            elif self.found and icon_style() == "liquid":
                self._point(event.position().toPoint())
        elif kind in (QEvent.Type.Wheel, QEvent.Type.Resize, QEvent.Type.Hide, QEvent.Type.MouseButtonPress):
            self.fan.close_fan(now=True)
        elif kind == QEvent.Type.Leave:
            self.fan.close_fan()
        elif kind == QEvent.Type.Show:
            self.changed()
        return False

    def _point(self, pos: QPoint):
        index = self.view.indexAt(pos)
        rows = self.older(index) if index.isValid() else []
        if rows:
            icon = index.data(Qt.ItemDataRole.DecorationRole)
            if hasattr(icon, "availableSizes"):
                strip = nevsav.layout(self.view.visualRect(index), self.view.fontMetrics(), icon,
                                      self.view.iconSize().width())[1]
                if strip.adjusted(0, -10, 0, 0).contains(pos):
                    self.fan.open(strip, rows)
                    return
        if self.fan.isVisible():
            self.fan.close_fan()
