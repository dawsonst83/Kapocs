"""Átvitel-panel: másolás / áthelyezés sebességgörbével (a Dolphin értesítőjéhez hasonlóan, szélesen).

A FileOps másolószála adatokat küld (sig_stats: dict); a panel ezekből fél másodpercenként egy pontot
tesz a grafikonra. A grafikon a teljes átvitelt mutatja az elejétől (nem gördül ki belőle semmi);
ha sok a pont, kettesével összevonja őket.
"""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403

from PyQt6.QtCore import QPointF, QRectF  # noqa: E402
from PyQt6.QtGui import QPainterPath, QPalette, QPen  # noqa: E402
from PyQt6.QtWidgets import QGridLayout, QSizePolicy  # noqa: E402

COPY_COLOR = "#2563EB"          # másolás: kék
MOVE_COLOR = "#E11D48"          # áthelyezés: piros
SAMPLE_MS = 500                 # ilyen sűrűn kerül pont a grafikonra
MAX_POINTS = 480                # ennél több pontnál kettesével összevonja (a teljes idő látszik)
HIDE_AFTER_MS = 4000            # a kész / megszakított panel ennyi idő után eltűnik
DETAILS_KEY = "files/transfer_details"


def rate_text(bps) -> str:
    return f"{human_size(max(0, bps))}/s"


def nice_max(v: float) -> float:
    """A grafikon teteje: a csúcs fölött kicsivel (a felirat ne lógjon le)."""
    return max(1024.0, float(v) * 1.1)


class SpeedGraph(QWidget):
    """Kitöltött sebességgörbe tengelyfeliratokkal és szaggatott átlagvonallal."""

    LABEL_W = 78

    def __init__(self, parent=None):
        super().__init__(parent)
        self.values = []
        self.avg = 0.0
        self.color = QColor(COPY_COLOR)
        self.setMinimumHeight(110)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(130)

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

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        muted = pal.color(QPalette.ColorRole.PlaceholderText)
        grid = QColor(muted)
        grid.setAlpha(60)
        f = p.font()
        f.setPointSizeF(max(7.0, f.pointSizeF() * 0.82))
        p.setFont(f)
        top, bottom = 6, self.height() - 8
        left, right = self.LABEL_W, self.width() - 4
        h, w = bottom - top, max(1, right - left)
        mx = nice_max(max(self.values + [self.avg, 0.0]))
        for i in range(5):                                   # vízszintes rácsvonalak + feliratok
            y = top + h * i / 4
            p.setPen(QPen(grid, 1))
            p.drawLine(QPointF(left, y), QPointF(right, y))
            p.setPen(muted)
            p.drawText(QRectF(0, y - 9, left - 8, 18),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       rate_text(mx * (4 - i) / 4) if i < 4 else "0 B/s")
        axis = QColor(muted)
        axis.setAlpha(140)
        p.setPen(QPen(axis, 1))
        p.drawLine(QPointF(left, top), QPointF(left, bottom))
        p.drawLine(QPointF(left, bottom), QPointF(right, bottom))
        n = len(self.values)
        if n >= 2:
            pts = [QPointF(left + w * i / (n - 1), bottom - h * min(v, mx) / mx)
                   for i, v in enumerate(self.values)]
            path = QPainterPath(QPointF(left, bottom))
            for pt in pts:
                path.lineTo(pt)
            path.lineTo(QPointF(right, bottom))
            path.closeSubpath()
            fill = QColor(self.color)
            fill.setAlpha(215)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fill)
            p.drawPath(path)
        if self.avg > 0:                                      # átlag: szaggatott vonal
            y = bottom - h * min(self.avg, mx) / mx
            pen = QPen(pal.color(QPalette.ColorRole.WindowText), 1, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(left, y), QPointF(right, y))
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


class TransferPanel(QFrame):
    """A fájlkezelő alján, másolás / áthelyezés közben. Jelzések: pause_requested(bool: szünet-e),
    cancel_requested(), open_dest(mappa)."""
    pause_requested = pyqtSignal(bool)
    cancel_requested = pyqtSignal()
    open_dest = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        card_frame(self)
        self.active = False
        self.paused = False
        self.stats = {}
        self._stats_t = 0.0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(6)

        head = QHBoxLayout()
        self.title = QLabel()
        f = self.title.font()
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() * 1.12)
        self.title.setFont(f)
        head.addWidget(self.title)
        self.sub = QLabel()
        self.sub.setTextFormat(Qt.TextFormat.RichText)
        self.sub.linkActivated.connect(lambda _l: self.open_dest.emit(self.stats.get("dest", "")))
        head.addWidget(self.sub)
        head.addStretch(1)
        self.eta = QLabel()
        self.eta.setStyleSheet("color: palette(placeholder-text);")
        head.addWidget(self.eta)
        lay.addLayout(head)

        self.graph = SpeedGraph(self)
        lay.addWidget(self.graph)

        srow = QHBoxLayout()
        srow.setContentsMargins(SpeedGraph.LABEL_W, 0, 0, 0)
        self.swatch = _Swatch(self)
        srow.addWidget(self.swatch)
        self.speed = QLabel()
        srow.addWidget(self.speed)
        srow.addSpacing(18)
        self.avg = QLabel()
        srow.addWidget(self.avg)
        srow.addStretch(1)
        self.amount = QLabel()
        self.amount.setStyleSheet("color: palette(placeholder-text);")
        srow.addWidget(self.amount)
        lay.addLayout(srow)

        brow = QHBoxLayout()
        self.details_btn = QPushButton("Részletek")
        self.details_btn.setCheckable(True)
        self.details_btn.toggled.connect(self._toggle_details)
        brow.addWidget(self.details_btn)
        brow.addStretch(1)
        self.pause_btn = QPushButton()
        self.pause_btn.clicked.connect(self._pause_clicked)
        brow.addWidget(self.pause_btn)
        self.cancel_btn = QPushButton("Mégse")
        self.cancel_btn.setIcon(lucide_icon("x", "#5D6166", 40))
        self.cancel_btn.setToolTip("Leállítás: a félkész fájl törlődik, az eredeti megmarad")
        self.cancel_btn.clicked.connect(self.cancel_requested)
        brow.addWidget(self.cancel_btn)
        lay.addLayout(brow)

        self.details = QWidget()
        grid = QGridLayout(self.details)
        grid.setContentsMargins(0, 4, 0, 0)
        grid.setHorizontalSpacing(10)
        self.d_src, self.d_dst, self.d_file = QLabel(), QLabel(), QLabel()
        for row, (label, w) in enumerate((("Forrás:", self.d_src), ("Cél:", self.d_dst),
                                          ("Fájl:", self.d_file))):
            lb = QLabel(label)
            lb.setStyleSheet("color: palette(placeholder-text);")
            lb.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
            w.setWordWrap(True)
            w.setTextFormat(Qt.TextFormat.PlainText)
            w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            grid.addWidget(lb, row, 0)
            grid.addWidget(w, row, 1)
        grid.setColumnStretch(1, 1)
        lay.addWidget(self.details)

        self._sampler = QTimer(self, interval=SAMPLE_MS)
        self._sampler.timeout.connect(self._sample)
        self._hider = QTimer(self, singleShot=True, interval=HIDE_AFTER_MS)
        self._hider.timeout.connect(self._hide_now)
        on = QSettings(APP_ID, APP_ID).value(DETAILS_KEY, False, type=bool)
        self.details_btn.setChecked(on)
        self._toggle_details(on)
        self._set_pause_btn()
        self.hide()

    # --- adatok a másolószálból
    def begin(self):
        self._hider.stop()
        self.active, self.paused = True, False
        self.stats = {}
        self.graph.clear()
        self.pause_btn.show()
        self.cancel_btn.show()
        self._set_pause_btn()
        self._sampler.start()
        self.show()

    def update_stats(self, st: dict):
        if not self.active:
            self.begin()
        self.stats = dict(st)
        self._stats_t = time.monotonic()
        color = MOVE_COLOR if st.get("move") else COPY_COLOR
        self.graph.set_color(color)
        self.swatch.set_color(color)
        self._refresh()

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
        self.title.setText(st.get("verb", "Másolás"))
        dest = st.get("dest", "")
        dname = os.path.basename(os.path.normpath(dest)) or dest
        self.sub.setText(f"{st.get('n', 0)} / {st.get('count', 0)} fájl ide: "
                         f"<a href='#'>{_esc(dname)}</a>")
        self.sub.setToolTip(dest)
        if self.paused:
            self.eta.setText(f"Szüneteltetve · {pct}%")
        elif st.get("eta", -1) >= 0 and st.get("speed", 0) > 0:
            self.eta.setText(f"{human_time(st['eta'])} van hátra · {pct}%")
        else:
            self.eta.setText(f"{pct}%")
        self.speed.setText(f"Sebesség <b>{rate_text(0 if self.paused else st.get('speed', 0))}</b>")
        self.avg.setText(f"Átlag <b>{rate_text(st.get('avg', 0))}</b>")
        self.amount.setText(f"{human_size(done)} / {human_size(total)}")
        self.d_src.setText(st.get("src", ""))
        self.d_dst.setText(st.get("dst", ""))
        self.d_file.setText(f"{human_size(st.get('file_done', 0))} / {human_size(st.get('file_total', 0))}"
                            f"  ·  {st.get('n', 0)} / {st.get('count', 0)} fájl")

    def finish(self, text: str):
        """A művelet véget ért (kész, hiba vagy Mégse): kiírja, és pár mp múlva eltűnik."""
        if not self.active:
            return
        self.active, self.paused = False, False
        self._sampler.stop()
        self.graph.push(0, self.stats.get("avg", 0))
        self.title.setText(text.lstrip("✅⚠⛔ ").split(" (")[0] if text else "Kész")
        self.sub.setText("")
        self.eta.setText(text)
        self.speed.setText(f"Sebesség <b>{rate_text(0)}</b>")
        self.pause_btn.hide()
        self.cancel_btn.hide()
        self._hider.start()

    def _hide_now(self):
        if not self.active:
            self.hide()

    # --- gombok
    def _set_pause_btn(self):
        self.pause_btn.setText("Folytatás" if self.paused else "Szünet")
        self.pause_btn.setIcon(lucide_icon("play" if self.paused else "pause", "#5D6166", 40))

    def _pause_clicked(self):
        self.paused = not self.paused
        self._set_pause_btn()
        self.pause_requested.emit(self.paused)
        if self.stats:
            self._refresh()

    def _toggle_details(self, on):
        self.details.setVisible(bool(on))
        self.details_btn.setIcon(lucide_icon("chevron-up" if on else "chevron-down", "#5D6166", 40))
        QSettings(APP_ID, APP_ID).setValue(DETAILS_KEY, bool(on))


def _esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
