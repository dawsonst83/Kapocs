"""Átvitel-ablak: másolás / áthelyezés kis felugró ablakban, gyűrűvel és sebességgörbével.

A FileOps másolószála adatokat küld (sig_stats: dict); az ablak ezekből fél másodpercenként egy pontot
tesz a grafikonra. A grafikon a teljes átvitelt mutatja az elejétől (nem gördül ki belőle semmi);
ha sok a pont, kettesével összevonja őket.
"""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403

from PyQt6.QtCore import QPointF, QRectF  # noqa: E402
from PyQt6.QtGui import QPainterPath, QPalette, QPen  # noqa: E402
from PyQt6.QtWidgets import QSizePolicy  # noqa: E402

COPY_COLOR = "#2563EB"          # másolás: kék
MOVE_COLOR = "#E11D48"          # áthelyezés: piros
SAMPLE_MS = 500                 # ilyen sűrűn kerül pont a grafikonra
MAX_POINTS = 480                # ennél több pontnál kettesével összevonja (a teljes idő látszik)
OPEN_AFTER_MS = 500             # ennél rövidebb műveletnél nem villan fel az ablak
HIDE_AFTER_MS = 2000            # a kész / megszakított művelet ablaka ennyi idő után bezárul
AUTOCLOSE_KEY = "files/transfer_autoclose"
WINDOW_W = 615
# a fejléc füleinek közös kinézete (programok, webkártyák, másolás)
HEADER_TAB_QSS = (
    "QToolButton { border: 1px solid transparent; border-radius: 6px; padding: 3px; }"
    "QToolButton:hover { background: rgba(67, 117, 204, 38); }"
    "QToolButton:checked { background: rgba(67, 117, 204, 84); border-color: #4874bd; }")


TAB_WIDTH, TAB_MIN_WIDTH, TAB_HEIGHT = 220, 100, 40          # asztali módban minden fül egyforma


def rate_text(bps) -> str:
    return f"{human_size(max(0, bps))}/s"


def nice_max(v: float) -> float:
    """A grafikon teteje: a csúcs fölött kicsivel (a felirat ne lógjon le)."""
    return max(1024.0, float(v) * 1.1)


class SpeedGraph(QWidget):
    """Sebességgörbe rácson; az átlag szaggatott vonal. Ugyanolyan, mint a Kezdőlap grafikonjai: hullámos vonal,
    halványuló kitöltés, a csúcsnál és a mostani értéknél buborék (ha a lágy grafikonok ki vannak kapcsolva: egyszerű)."""

    LABEL_W = 66
    COLUMNS = 4                                  # függőleges rácsközök
    STEPS = 2                                    # ennyi sáv van a tengelyen
    SMOOTH = 48                                  # a hullámos vonal legfeljebb ennyi pontból áll

    def __init__(self, parent=None):
        super().__init__(parent)
        self.values = []
        self.avg = 0.0
        self.color = QColor(COPY_COLOR)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(118)

    def set_color(self, color: str):
        self.color = QColor(color)
        self.update()

    def clear(self):
        self.values = []
        self.avg = 0.0
        self.update()

    def push(self, v, avg=None):
        self.values.append(max(0.0, float(v or 0)))
        if len(self.values) > MAX_POINTS:
            self.values = [max(self.values[i:i + 2]) for i in range(0, len(self.values), 2)]
        if avg is not None:
            self.avg = max(0.0, float(avg))
        self.update()

    def curve(self) -> list:
        """A rajzolt értékek: sok pontnál szakaszonkénti átlag, hogy a vonal nyugodt maradjon; az utolsó a mostani."""
        v = self.values
        if len(v) <= self.SMOOTH:
            return list(v)
        edges = [round(i * (len(v) - 1) / (self.SMOOTH - 1)) for i in range(self.SMOOTH)]
        return [sum(v[a:b]) / (b - a) for a, b in zip(edges, edges[1:])] + [v[-1]]

    def paintEvent(self, _e):
        from .kezdolap_elemek import FANCY_CHARTS, Sparkline     # itt, mert az a modul közvetve erre épül

        fancy = FANCY_CHARTS[0]
        values = self.curve() if fancy else self.values
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        muted = pal.color(QPalette.ColorRole.PlaceholderText)
        grid = QColor(muted)
        grid.setAlpha(60)
        f = p.font()
        f.setPointSizeF(max(7.0, f.pointSizeF() * 0.8))
        p.setFont(f)
        top, bottom = (24 if fancy else 8), self.height() - 8      # fent hely a buboréknak
        left, right = self.LABEL_W, self.width() - (8 if fancy else 4)
        h, w = bottom - top, max(1, right - left)
        mx = nice_max(max(values + [self.avg, 0.0]))
        n_lines = self.STEPS
        for i in range(n_lines + 1):                         # vízszintes rácsvonalak + feliratok
            y = top + h * i / n_lines
            p.setPen(QPen(grid, 1))
            p.drawLine(QPointF(left, y), QPointF(right, y))
            p.setPen(muted)
            p.drawText(QRectF(0, y - 9, left - 8, 18),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       rate_text(mx * (n_lines - i) / n_lines) if i < n_lines else "0 B/s")
        p.setPen(QPen(grid, 1))
        for i in range(self.COLUMNS + 1):
            x = left + w * i / self.COLUMNS
            p.drawLine(QPointF(x, top), QPointF(x, bottom))
        n = len(values)
        pts = [QPointF(left + w * i / max(1, n - 1), bottom - h * min(v, mx) / mx) for i, v in enumerate(values)]
        if n >= 2 and fancy:
            Sparkline._series(self, p, pts, self.color, bottom, 120)
        elif n >= 2:
            path = QPainterPath(pts[0])
            for pt in pts[1:]:
                path.lineTo(pt)
            pen = QPen(self.color, 2)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        if self.avg > 0:                                      # átlag: szaggatott vonal
            y = bottom - h * min(self.avg, mx) / mx
            pen = QPen(muted, 1, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(left, y), QPointF(right, y))
        if n >= 2 and fancy:
            peak = max(range(n), key=values.__getitem__)
            # a csúcs buboréka csak akkor kell, ha nem érne össze a mostani értékével
            room = p.fontMetrics().horizontalAdvance(rate_text(mx)) + 24
            if values[peak] > 0 and pts[-1].x() - pts[peak].x() > room:
                Sparkline._bubble(self, p, pts[peak], rate_text(values[peak]), self.color, bottom)
            Sparkline._bubble(self, p, pts[-1], rate_text(values[-1]), self.color, bottom)
        p.end()


class _Swatch(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.color = QColor(COPY_COLOR)
        self.setFixedSize(12, 12)

    def set_color(self, c):
        self.color = QColor(c)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.color)
        p.drawRoundedRect(QRectF(1, 1, 10, 10), 2, 2)
        p.end()


class TransferPanel(QDialog):
    """Kis felugró ablak másolás / áthelyezés közben. A „Háttérben” gomb, az Esc és az ablak bezárása
    csak elrejti (a művelet fut tovább). Visszahozni a fejléc fülével (TransferTab) lehet, ablakos
    módban, ahol a fejléc csak a Kezdőlapon látszik, a fájlkezelő alján lévő vékony sávval (strip) is.
    Jelzések: pause_requested(bool: szünet-e), cancel_requested(), open_dest(mappa),
    finished_hidden(szöveg): a művelet a háttérben ért véget."""
    pause_requested = pyqtSignal(bool)
    cancel_requested = pyqtSignal()
    open_dest = pyqtSignal(str)
    finished_hidden = pyqtSignal(str)
    changed = pyqtSignal()                           # állapot, százalék vagy láthatóság

    def __init__(self, parent=None, may_show=lambda: True, use_strip=True):
        from .kezdolap_elemek import Donut           # itt, mert az a modul közvetve erre épül

        super().__init__(parent)
        self.use_strip = use_strip
        self.opened = False                          # elég hosszú ahhoz, hogy ablaka és füle legyen
        self.may_show = may_show                     # zárolt Kapocsnál nem jelenhet meg (fájlnevek)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setFixedWidth(WINDOW_W)
        self.active = False
        self.paused = False
        self.background = False
        self.queued = 0
        self._keep_hidden = False                    # a sor következő eleme is a háttérben indul
        self.stats = {}
        self._stats_t = 0.0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        lay.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)

        head = QHBoxLayout()
        head.setSpacing(12)
        self.ring = Donut(COPY_COLOR, 76)
        head.addWidget(self.ring)
        info = QVBoxLayout()
        info.setSpacing(1)
        self.title = QLabel()
        f = self.title.font()
        f.setBold(True)
        self.title.setFont(f)
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.source = QLabel()
        self.source.setTextFormat(Qt.TextFormat.PlainText)
        self.sub = QLabel()
        self.sub.setTextFormat(Qt.TextFormat.RichText)
        self.sub.linkActivated.connect(lambda _l: self.open_dest.emit(self.stats.get("dest", "")))
        self.amount = QLabel()
        self.eta = QLabel()
        self.eta.setStyleSheet("color: palette(placeholder-text);")
        self.eta.setWordWrap(True)
        for label in (self.title, self.source, self.sub, self.amount, self.eta):
            info.addWidget(label)
        head.addLayout(info, 1)
        lay.addLayout(head)

        self.graph = SpeedGraph(self)
        self.graph.setFixedWidth(WINDOW_W - 24)
        lay.addWidget(self.graph)

        srow = QHBoxLayout()
        srow.setSpacing(5)
        self.swatch = _Swatch(self)
        srow.addWidget(self.swatch)
        self.speed = QLabel()
        srow.addWidget(self.speed)
        srow.addSpacing(12)
        self.avg = QLabel()
        srow.addWidget(self.avg)
        srow.addStretch(1)
        lay.addLayout(srow)

        # a sorban álló műveletek
        self.queue_row = QWidget()
        qrow = QHBoxLayout(self.queue_row)
        qrow.setContentsMargins(0, 0, 0, 0)
        self.queue_text = QLabel()
        qrow.addWidget(self.queue_text, 1)
        self.queue_btn = QPushButton("Sor törlése")
        self.queue_btn.setToolTip("A várakozó műveletek elmaradnak, a most futó folytatódik")
        self.queue_btn.setAutoDefault(False)
        self.queue_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)    # véletlen szóköz ne törölje a sort
        self.queue_btn.setStyleSheet("padding: 2px 8px;")
        qrow.addWidget(self.queue_btn)
        self.queue_row.hide()
        lay.addWidget(self.queue_row)

        brow = QHBoxLayout()
        brow.setSpacing(5)
        self.autoclose = QCheckBox("Bezárás, ha kész")
        self.autoclose.setChecked(QSettings(APP_ID, APP_ID).value(AUTOCLOSE_KEY, True, type=bool))
        self.autoclose.toggled.connect(lambda on: QSettings(APP_ID, APP_ID).setValue(AUTOCLOSE_KEY, bool(on)))
        brow.addWidget(self.autoclose)
        brow.addStretch(1)
        self.back_btn = QPushButton("Háttérben")
        self.back_btn.setToolTip("Az ablak elrejtése, a művelet fut tovább. A fenti fülével hozható vissza.")
        self.back_btn.clicked.connect(self.to_background)
        self.pause_btn = QPushButton()
        self.pause_btn.clicked.connect(self._pause_clicked)
        self.cancel_btn = QPushButton()
        self.cancel_btn.clicked.connect(self._cancel_clicked)
        for b in (self.back_btn, self.pause_btn, self.cancel_btn):
            b.setAutoDefault(False)
            b.setStyleSheet("padding: 3px 8px;")
            brow.addWidget(b)
        lay.addLayout(brow)

        # a háttérbe tett művelet sávja: a fájlkezelő teszi ki az aljára
        self.strip = QFrame()
        card_frame(self.strip)
        row = QHBoxLayout(self.strip)
        row.setContentsMargins(10, 3, 6, 3)
        self.strip_text = QLabel()
        row.addWidget(self.strip_text, 1)
        show_btn = QPushButton("Megnyitás")
        show_btn.setStyleSheet("padding: 2px 8px;")
        show_btn.clicked.connect(self.to_front)
        row.addWidget(show_btn)
        self.strip.hide()

        self._sampler = QTimer(self, interval=SAMPLE_MS)
        self._sampler.timeout.connect(self._sample)
        self._opener = QTimer(self, singleShot=True, interval=OPEN_AFTER_MS)
        self._opener.timeout.connect(self._open_now)
        self._hider = QTimer(self, singleShot=True, interval=HIDE_AFTER_MS)
        self._hider.timeout.connect(self._hide_now)
        self._set_buttons()

    def bind(self, ops):
        """Egy FileOps gombjai és sora."""
        self.pause_requested.connect(ops.pause)
        self.cancel_requested.connect(ops.cancel)
        self.queue_btn.clicked.connect(ops.clear_queue)
        ops.sig_queue.connect(self.set_queue)

    def set_queue(self, count: int):
        self.queued = count
        self.queue_text.setText(f"Utána még {count} művelet vár")
        self.queue_row.setVisible(count > 0)
        if self.stats:
            self._refresh()
        self.changed.emit()

    # --- megjelenés
    def _open_now(self):
        if not self.active:
            return
        self.opened = True
        if self.may_show():
            self._center()
            self.show()
        else:
            self.to_background()

    def to_background(self):
        """Elrejti az ablakot; ha még fut a művelet, a fájlkezelő alján sáv jelzi."""
        self.background = self.active
        self.strip.setVisible(self.active and self.use_strip)
        self.hide()
        self.changed.emit()

    def to_front(self):
        if not self.may_show():
            return
        self.background = False
        self.strip.hide()
        self.hide()                                  # Waylanden csak az újra megnyitott ablak kerül előre
        self._center()
        self.show()
        self.raise_()

    def _center(self):
        """Megnyitás előtt: az ablak az oldala (fájlkezelő, FTP / NAS) közepére kerüljön."""
        center_over(self, self.parentWidget())

    def showEvent(self, event):
        super().showEvent(event)
        self.changed.emit()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.changed.emit()

    def reject(self):                                # Esc
        self.to_background()

    def closeEvent(self, event):                     # az ablak X gombja: nem szakítja meg a műveletet
        self.to_background()
        event.accept()

    # --- adatok a másolószálból
    def begin(self):
        self._hider.stop()
        self.active, self.paused, self.background = True, False, self._keep_hidden
        self._keep_hidden = False
        self.stats = {}
        self.graph.clear()
        self.strip.setVisible(self.background and self.use_strip)
        self._set_buttons()
        self._sampler.start()
        self.opened = self.isVisible() or self.background
        if not self.opened:
            self._opener.start()

    def update_stats(self, st: dict):
        if not self.active:
            self.begin()
        self.stats = dict(st)
        self._stats_t = time.monotonic()
        color = MOVE_COLOR if st.get("move") else COPY_COLOR
        self.graph.set_color(color)
        self.swatch.set_color(color)
        self._refresh()
        if self.isVisible() and not self.may_show():
            self.to_background()
        self.changed.emit()

    def _sample(self):
        st = self.stats
        if not st:
            return
        fresh = time.monotonic() - self._stats_t < 1.5
        v = st.get("speed", 0) if fresh and not self.paused else 0
        self.graph.push(v, st.get("avg", 0))

    def _refresh(self):
        st = self.stats
        total, done = int(st.get("total") or 0), int(st.get("done") or 0)
        pct = int(done * 100 / total) if total else 0
        verb = st.get("verb", "Másolás")
        self.setWindowTitle(f"{verb} – {pct}%")
        self.ring.set(pct)
        room = WINDOW_W - 24 - 12 - self.ring.width()
        name = os.path.basename(os.path.normpath(st.get("src", ""))) if st.get("src") else verb
        self.title.setText(self.title.fontMetrics().elidedText(name, Qt.TextElideMode.ElideMiddle, room))
        self.title.setToolTip(st.get("src", ""))
        origin, dest = os.path.dirname(st.get("src", "")), st.get("dest", "")
        fm = self.sub.fontMetrics()

        def fitted(lead, path):                      # a hosszú út eleje marad el: a vége a lényeg
            return fm.elidedText(short_path(path), Qt.TextElideMode.ElideLeft,
                                 room - fm.horizontalAdvance(lead) - 4)
        self.source.setText("Honnan: " + fitted("Honnan: ", origin))
        self.source.setToolTip(origin)
        self.sub.setText(f"Hova: <a href='#'>{_esc(fitted('Hova: ', dest))}</a>")
        self.sub.setToolTip(dest)
        if self.paused:
            self.eta.setText(f"Szüneteltetve · {pct}%")
        elif st.get("eta", -1) >= 0 and st.get("speed", 0) > 0:
            self.eta.setText(f"{human_time(st['eta'])} van hátra · {pct}%")
        else:
            self.eta.setText(f"{pct}%")
        self.strip_text.setText(f"{verb} · {self.eta.text()}" + (f" · még {self.queued} vár" if self.queued else ""))
        self.speed.setText(f"Sebesség <b>{rate_text(0 if self.paused else st.get('speed', 0))}</b>")
        self.avg.setText(f"Átlag <b>{rate_text(st.get('avg', 0))}</b>")
        self.amount.setText(f"{human_size(done)} / {human_size(total)}  ·  "
                            f"{st.get('n', 0)} / {st.get('count', 0)} fájl")

    def finish(self, text: str):
        """A művelet véget ért. Siker vagy Mégse után az ablak bezárul; hibánál nyitva marad."""
        if not self.active:
            self._keep_hidden = self._keep_hidden and self.queued > 0
            return
        hidden = self.background
        self._keep_hidden = hidden and self.queued > 0
        self.active, self.paused, self.background = False, False, False
        self._opener.stop()
        self._sampler.stop()
        self.strip.hide()
        self.graph.push(0, self.stats.get("avg", 0))
        head = text.lstrip("✅⚠️⛔❌ ").split(" (")[0] if text else "Kész"
        self.setWindowTitle(self.stats.get("verb", "Másolás"))
        self.title.setText(self.title.fontMetrics().elidedText(
            head, Qt.TextElideMode.ElideRight, WINDOW_W - 36 - self.ring.width()))
        self.title.setToolTip(text)
        self.eta.setText(text)
        if text.startswith("✅"):
            self.ring.set(100)
        self.speed.setText(f"Sebesség <b>{rate_text(0)}</b>")
        self._set_buttons()
        if hidden:
            self.finished_hidden.emit(text)
        stopped = "egszakítva" in text
        if stopped or (text.startswith("✅") and self.autoclose.isChecked()):
            self._hider.start()
        self.changed.emit()

    def _hide_now(self):
        if not self.active:
            self.hide()

    # --- gombok
    def _set_buttons(self):
        self.pause_btn.setVisible(self.active)
        self.back_btn.setVisible(self.active)
        self.pause_btn.setText("Folytatás" if self.paused else "Szünet")
        self.pause_btn.setIcon(lucide_icon("play" if self.paused else "pause",
                                           "#E6E9ED" if is_dark() else "#5D6166", 40))
        self.cancel_btn.setText("Mégse" if self.active else "Bezárás")
        self.cancel_btn.setToolTip("Leállítás: a félkész fájl törlődik, az eredeti megmarad" if self.active else "")

    def _cancel_clicked(self):
        if self.active:
            self.cancel_requested.emit()
        else:
            self.hide()

    def _pause_clicked(self):
        self.paused = not self.paused
        self._set_buttons()
        self.pause_requested.emit(self.paused)
        if self.stats:
            self._refresh()


class TransferTab(QToolButton):
    """A futó másolás / áthelyezés füle a fejlécben; kattintásra előhozza az ablakát."""
    appeared = pyqtSignal()                          # megjelent vagy eltűnt: a fülek szélessége változhat

    def __init__(self, panel, parent=None):
        super().__init__(parent)
        self.panel = panel
        self.setAutoRaise(True)
        self.setCheckable(True)
        self.setIconSize(QSize(20, 20))
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setStyleSheet(HEADER_TAB_QSS)
        self._move = None
        self._room = 0
        self.clicked.connect(self._clicked)
        panel.changed.connect(self.sync)
        self.sync()

    def _clicked(self):
        self.panel.to_front()
        self.sync()

    def set_width(self, width):
        """Asztali módban ugyanakkora, mint a programok és a webkártyák füle."""
        self.setFixedSize(width, TAB_HEIGHT)
        self._room = width - self.iconSize().width() - 24
        self.sync()

    def sync(self):
        p = self.panel
        visible = p.isVisible() or (p.active and p.opened)
        changed = visible == self.isHidden()
        self.setVisible(visible)
        if changed:
            self.appeared.emit()
        self.setChecked(p.isVisible())
        move = bool(p.stats.get("move"))
        if move != self._move:
            self._move = move
            self.setIcon(lucide_icon("folder-open" if move else "copy", MOVE_COLOR if move else COPY_COLOR, 40))
        verb = p.stats.get("verb", "Másolás")
        total, done = int(p.stats.get("total") or 0), int(p.stats.get("done") or 0)
        percent = f"{int(done * 100 / total) if total else 0}%"
        full = f"{verb} {percent}" if p.active else verb
        text = full
        if self._room and self.fontMetrics().horizontalAdvance(full) > self._room:      # keskeny fülön a százalék a fontos
            text = percent if p.active else self.fontMetrics().elidedText(full, Qt.TextElideMode.ElideRight, self._room)
        if text != self.text():
            self.setText(text)
        self.setAccessibleName(full)
        self.setToolTip(p.eta.text() + (f"\nUtána még {p.queued} művelet vár" if p.queued else ""))


def _esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
