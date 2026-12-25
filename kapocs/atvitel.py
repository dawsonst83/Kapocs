"""Átvitel-ablak: másolás / áthelyezés kis felugró üvegablakban, két üveglappal és sebességgörbével.

A FileOps másolószála adatokat küld (sig_stats: dict); az ablak ezekből fél másodpercenként egy pontot
tesz a grafikonra. A grafikon a teljes átvitelt mutatja az elejétől (nem gördül ki belőle semmi);
ha sok a pont, kettesével összevonja őket.
"""
import math

from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .uveglap import ArchiveGlass, Csuszka, Uvegatvitel, faded, icon_ink, ink_bus, paint_backdrop, paint_frame, text_ink

from PyQt6.QtCore import QObject, QPointF, QRectF  # noqa: E402
from PyQt6.QtGui import QPainterPath, QPen  # noqa: E402
from PyQt6.QtWidgets import QGraphicsDropShadowEffect, QSizePolicy  # noqa: E402

COPY_COLOR = "#2563EB"          # másolás: kék
MOVE_COLOR = "#E11D48"          # áthelyezés: piros
SAMPLE_MS = 500                 # ilyen sűrűn kerül pont a grafikonra
MAX_POINTS = 480                # ennél több pontnál kettesével összevonja (a teljes idő látszik)
OPEN_AFTER_MS = 500             # ennél rövidebb műveletnél nem villan fel az ablak
HIDE_AFTER_MS = 2000            # a kész / megszakított művelet ablaka ennyi idő után bezárul
AUTOCLOSE_KEY = "files/transfer_autoclose"
WINDOW_W = 740
FRAME_GAP = 12                  # az üvegkeret ennyivel van beljebb az ablak szélénél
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
        self.setFixedHeight(78)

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

    format_rate = staticmethod(rate_text)
    scale_max = staticmethod(nice_max)

    def paintEvent(self, _e):
        from .kezdolap_elemek import FANCY_CHARTS, Sparkline     # itt, mert az a modul közvetve erre épül

        fancy = FANCY_CHARTS[0]
        values = self.curve() if fancy else self.values
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        muted = faded(text_ink(), 215)                   # a felugró ablakok palettáját a téma felülírhatja
        grid = QColor(muted)
        grid.setAlpha(60)
        f = p.font()
        f.setPointSizeF(max(7.0, f.pointSizeF() * 0.8))
        p.setFont(f)
        top, bottom = (24 if fancy else 8), self.height() - 8      # fent hely a buboréknak
        left, right = self.LABEL_W, self.width() - (8 if fancy else 4)
        h, w = bottom - top, max(1, right - left)
        mx = self.scale_max(max(values + [self.avg, 0.0]))
        n_lines = self.STEPS
        for i in range(n_lines + 1):                         # vízszintes rácsvonalak + feliratok
            y = top + h * i / n_lines
            p.setPen(QPen(grid, 1))
            p.drawLine(QPointF(left, y), QPointF(right, y))
            p.setPen(muted)
            p.drawText(QRectF(0, y - 9, left - 8, 18),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       self.format_rate(mx * (n_lines - i) / n_lines) if i < n_lines else self.format_rate(0))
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
            room = p.fontMetrics().horizontalAdvance(self.format_rate(mx)) + 24
            if values[peak] > 0 and pts[-1].x() - pts[peak].x() > room:
                self._bubble(p, pts[peak], self.format_rate(values[peak]), bottom)
            self._bubble(p, pts[-1], self.format_rate(values[-1]), bottom)
        p.end()

    def _bubble(self, p, pt, text, bottom):
        """Felirat egy pont fölött; a betű sötét vagy fehér, ahogy a választott színen jobban olvasható."""
        f = self.font()
        f.setPixelSize(10)
        f.setBold(True)
        p.setFont(f)
        tw, th = p.fontMetrics().horizontalAdvance(text) + 10, p.fontMetrics().height() + 3
        box = QRectF(max(0.0, min(self.width() - tw, pt.x() - tw / 2)), max(0.0, pt.y() - th - 7), tw, th)
        p.setPen(QPen(self.color, 1, Qt.PenStyle.DotLine))
        p.drawLine(QPointF(pt.x(), pt.y() + 4), QPointF(pt.x(), bottom))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(faded(self.color, 70))
        p.drawEllipse(pt, 5.5, 5.5)
        p.setBrush(self.color)
        p.drawEllipse(pt, 3, 3)
        p.drawRoundedRect(box, 6, 6)
        p.setPen(QColor("#22343E" if self.color.lightness() > 140 else "#FFFFFF"))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)


class TransferPanel(QDialog):
    """Kis felugró ablak másolás / áthelyezés közben. A „Háttérben” gomb, az Esc és az ablak bezárása
    csak elrejti (a művelet fut tovább). Visszahozni a fejléc fülével (TransferTab) lehet, ablakos
    módban, ahol a fejléc csak a Kezdőlapon látszik, a fájlkezelő alján lévő vékony sávval (strip) is.
    Jelzések: pause_requested(bool: szünet-e), cancel_requested(), open_dest(mappa),
    finished_hidden(szöveg): a művelet a háttérben ért véget."""
    glass_type = Uvegatvitel
    pause_requested = pyqtSignal(bool)
    cancel_requested = pyqtSignal()
    open_dest = pyqtSignal(str)
    finished_hidden = pyqtSignal(str)
    changed = pyqtSignal()                           # állapot, százalék vagy láthatóság

    def __init__(self, parent=None, may_show=lambda: True, use_strip=True):
        super().__init__(parent)
        self.setObjectName("transferGlass")
        self.use_strip = use_strip
        self.opened = False                          # elég hosszú ahhoz, hogy ablaka és füle legyen
        self.may_show = may_show                     # zárolt Kapocsnál nem jelenhet meg (fájlnevek)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)     # az átlátszó üveghez (pane_clear)
        self.setFixedWidth(WINDOW_W)
        self.active = False
        self.paused = False
        self.background = False
        self.queued = 0
        self._keep_hidden = False                    # a sor következő eleme is a háttérben indul
        self.stats = {}
        self._stats_t = 0.0
        self._shades = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(FRAME_GAP + 14, FRAME_GAP + 10, FRAME_GAP + 14, FRAME_GAP + 12)
        lay.setSpacing(3)
        lay.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)
        self._inner = WINDOW_W - 2 * (FRAME_GAP + 14)

        # fent: honnan – mi történik – hova
        head = QHBoxLayout()
        head.setSpacing(10)
        self.source, self.title, self.sub = QLabel(), QLabel(), QLabel()
        self.source.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setObjectName("glassTitle")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.sub.setTextFormat(Qt.TextFormat.RichText)
        self.sub.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.sub.linkActivated.connect(lambda _l: self.open_dest.emit(self.stats.get("dest", "")))
        head.addWidget(self.source, 1)
        head.addWidget(self.title)
        head.addWidget(self.sub, 1)
        lay.addLayout(head)

        self.glass = self.glass_type(self)
        lay.addWidget(self.glass)
        self.slider = Csuszka(self)
        lay.addWidget(self.slider)

        # alatta három adat: sebesség, százalék, hátralévő idő
        facts = QHBoxLayout()
        facts.setContentsMargins(12, 0, 12, 0)
        self.speed, self.avg, self.percent, self.amount, self.left, self.left_note = (QLabel() for _ in range(6))
        for big, small, side in ((self.speed, self.avg, Qt.AlignmentFlag.AlignLeft),
                                 (self.percent, self.amount, Qt.AlignmentFlag.AlignHCenter),
                                 (self.left, self.left_note, Qt.AlignmentFlag.AlignRight)):
            column = QVBoxLayout()
            column.setSpacing(0)
            big.setObjectName("glassBig")
            for label in (big, small):
                label.setAlignment(side)
                column.addWidget(label)
            facts.addLayout(column, 1)
        lay.addLayout(facts)
        # az állapot egy mondatban: menet közben a sáv és a fül írja ki, a végén itt is látszik
        self.eta = QLabel()
        self.eta.setWordWrap(True)
        self.eta.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.eta.hide()
        lay.addWidget(self.eta)

        self.graph = SpeedGraph(self)
        self.graph.setFixedWidth(self._inner)
        lay.addWidget(self.graph)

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
            brow.addWidget(b)
        lay.addSpacing(5)
        lay.addLayout(brow)
        for label in (self.source, self.title, self.sub, self.speed, self.avg, self.percent, self.amount, self.left,
                      self.left_note, self.eta, self.queue_text):
            shade = QGraphicsDropShadowEffect(label)                # világos betű az üvegen is olvasható legyen
            shade.setBlurRadius(5)
            shade.setOffset(0, 1)
            label.setGraphicsEffect(shade)
            self._shades.append(shade)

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
        ink_bus().changed.connect(self.apply_ink)
        self.apply_ink()

    def apply_ink(self):
        """A Beállításokban választott szöveg- és ikonszín."""
        text, icon = QColor(text_ink()), QColor(icon_ink())

        def css(alpha):
            return f"rgba({text.red()},{text.green()},{text.blue()},{alpha})"
        self.setStyleSheet(f"""
            QDialog#transferGlass QLabel, QDialog#transferGlass QCheckBox {{color:{css(255)}; background:transparent;}}
            QDialog#transferGlass QLabel#glassTitle {{font-size:17px; font-weight:600;}}
            QDialog#transferGlass QLabel#glassBig {{font-size:18px; font-weight:600;}}
            QDialog#transferGlass QPushButton {{color:{css(255)}; background:rgba(255,255,255,44);
                border:1px solid rgba(255,255,255,115); border-radius:14px; padding:4px 14px; min-height:18px;}}
            QDialog#transferGlass QPushButton:hover {{background:rgba(255,255,255,80);}}
            QDialog#transferGlass QPushButton:pressed {{background:rgba(255,255,255,30);}}
            QDialog#transferGlass QPushButton:focus {{border:1px solid {css(255)};}}
        """)
        for shade in self._shades:
            shade.setColor(QColor(20, 35, 45, 170 if text.lightness() > 120 else 0))
        self.graph.set_color(icon.name())
        self._set_buttons()
        if self.stats and self.active:
            self._refresh()
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_backdrop(p, self.rect())
        paint_frame(p, QRectF(self.rect()).adjusted(FRAME_GAP, FRAME_GAP - 2, -FRAME_GAP, -FRAME_GAP))
        p.end()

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
        self.glass.reset()
        self.slider.set_percent(0)
        self.eta.hide()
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
        src = st.get("src", "")
        name = os.path.basename(os.path.normpath(src)) if src else verb
        folder = st.get("root_folder")
        if folder:
            name = os.path.basename(folder)
        self.glass.set_item(name, bool(folder), bool(st.get("move")))
        loader = getattr(getattr(self.parent(), "model", None), "thumbs", None)
        source = getattr(self, "archive_source", src)
        if loader is not None and source and not folder:
            thumb = loader.icons.get(source)
            if thumb is not None or source != getattr(self, "_last_source", None):
                self.glass.thumbnail = thumb
        else:
            self.glass.thumbnail = None
        tools = getattr(self.parent(), "tools", None)
        folder_path = folder or (source if getattr(self.glass, "source_folder", False) else "")
        if tools and folder_path:
            self.glass.thumbnail = tools.icon(folder_path)
        self._last_source = source
        self.glass.setToolTip(src)
        exact = done * 100 / total if total else 0
        self.glass.set_percent(exact)
        self.slider.set_percent(exact)
        self.title.setText(verb)
        self.title.setToolTip(src)
        room = (self._inner - self.title.sizeHint().width()) // 2 - 20
        origin, dest = os.path.dirname(src), st.get("dest", "")
        fm = self.sub.fontMetrics()

        def fitted(lead, path):                      # a hosszú út eleje marad el: a vége a lényeg
            return fm.elidedText(short_path(path), Qt.TextElideMode.ElideLeft,
                                 room - fm.horizontalAdvance(lead) - 4)
        self.source.setText("Honnan: " + fitted("Honnan: ", origin))
        self.source.setToolTip(origin)
        self.sub.setText(f"Hova: <a href='#' style='color:{text_ink()}'>{_esc(fitted('Hova: ', dest))}</a>")
        self.sub.setToolTip(dest)
        if self.paused:
            self.eta.setText(f"Szüneteltetve · {pct}%")
            self.left.setText("Szünetel")
            self.left_note.setText(" ")
        elif st.get("eta", -1) >= 0 and st.get("speed", 0) > 0:
            self.eta.setText(f"{human_time(st['eta'])} van hátra · {pct}%")
            self.left.setText(human_time(st["eta"]))
            self.left_note.setText("van hátra")
        else:
            self.eta.setText(f"{pct}%")
            self.left.setText("…")
            self.left_note.setText("van hátra")
        self.strip_text.setText(f"{verb} · {self.eta.text()}" + (f" · még {self.queued} vár" if self.queued else ""))
        self.percent.setText(f"{pct}%")
        self.speed.setText(rate_text(0 if self.paused else st.get("speed", 0)))
        self.avg.setText(f"sebesség  ·  átlag {rate_text(st.get('avg', 0))}")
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
        self.graph.push(self.stats.get("final_value", 0), self.stats.get("avg", 0))
        head = text.lstrip("✅⚠️⛔❌ ").split(" (")[0] if text else "Kész"
        self.setWindowTitle(self.stats.get("verb", "Másolás"))
        self.title.setText(self.title.fontMetrics().elidedText(
            head, Qt.TextElideMode.ElideRight, self._inner // 2))
        self.title.setToolTip(text)
        self.eta.setText(text)
        if text.startswith("✅"):
            self.glass.set_percent(100)
            self.slider.set_percent(100)
            self.percent.setText("100%")
            self.left.setText("Kész")
        else:                                        # hiba vagy megszakítás: a teljes üzenet is kell
            self.eta.show()
            self.left.setText("–")
        self.left_note.setText(" ")
        self.speed.setText(rate_text(0))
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
                                           icon_ink(), 40))
        self.back_btn.setIcon(lucide_icon("chevron-down", icon_ink(), 40))
        self.cancel_btn.setIcon(lucide_icon("x", icon_ink(), 40))
        self.queue_btn.setIcon(lucide_icon("x", icon_ink(), 40))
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


class ProbaPanel(TransferPanel):
    """Kipróbálás a Beállításokból: ugyanaz az ablak kitalált adatokkal, fájlhoz nem nyúl.
    closed: bezárták, háttérbe tették vagy lefutott."""
    closed = pyqtSignal()
    LENGTH = 6.0                                     # ennyi mp alatt ér végig

    def __init__(self, parent, move=False):
        super().__init__(parent, use_strip=False)
        self.back_btn.setEnabled(False)
        self.moving = move
        self.at = 0.0
        self._ended = False
        self._feeder = QTimer(self, interval=100)
        self._feeder.timeout.connect(lambda: self.advance(0.1))
        self.cancel_requested.connect(self.hide)
        self.begin()
        self._opener.stop()
        self.advance(0)
        self._center()
        self.show()
        self._feeder.start()

    def advance(self, dt):
        if self.paused or not self.active:
            return
        self.at = min(self.LENGTH, self.at + dt)
        total, part = 4_200_000_000, self.at / self.LENGTH
        avg = total / self.LENGTH
        self.update_stats(dict(
            verb="Áthelyezés (próba)" if self.moving else "Másolás (próba)", move=self.moving,
            src=os.path.expanduser("~/Videók/minta.mp4"), dest=os.path.expanduser("~/Mentés"),
            total=total, done=int(total * part), avg=avg, speed=avg * (1 + 0.25 * math.sin(self.at * 3)),
            eta=self.LENGTH - self.at, n=1 if part >= 1 else 0, count=1))
        if part >= 1:
            self._feeder.stop()
            self.finish("✅ Próba kész, fájl nem változott")

    def hideEvent(self, event):
        super().hideEvent(event)
        if not self._ended:
            self._ended = True
            for timer in (self._feeder, self._sampler, self._opener, self._hider):
                timer.stop()
            self.closed.emit()
            self.deleteLater()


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

    def paintEvent(self, event):
        p, ink = QPainter(self), tab_ink(self.isChecked())           # ugyanolyan, mint a többi fül
        paint_glass_tab(p, self.rect(), self.isChecked(), self.underMouse())
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        size = self.iconSize()
        box = QRect(QPoint(7, (self.height() - size.height()) // 2), size)
        if icon_style() == "glass":
            p.drawPixmap(box, one_color_icon(self.icon(), size.width() * 2, ink))
        else:
            self.icon().paint(p, box)
        p.setPen(QColor(ink))
        p.drawText(self.rect().adjusted(size.width() + 14, 0, -4, 0),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text())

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


class ArchivePanel(TransferPanel):
    """Az átvitel méretei és színei, a grafikonon a tényleges százalék."""
    glass_type = ArchiveGlass
    closed = pyqtSignal()

    def __init__(self, parent, unpack, path, dest, demo=False, may_show=lambda: True, source_info=("", True, 0)):
        self.demo = demo
        super().__init__(parent, may_show=may_show, use_strip=False)
        self.glass.unpack = unpack
        self.glass.destination = os.path.basename(os.path.normpath(dest))
        self.archive_source = ""
        if not unpack:
            source, folder, count = source_info
            self.archive_source = source
            self.glass.source_name = os.path.basename(source) or (f"{count} elem" if count else "Fotók")
            self.glass.source_folder = folder
        self.graph.format_rate = lambda value: f"{value:.0f}%"
        self.graph.scale_max = lambda value: 100.0
        self._hider.setInterval(3200)
        self._feeder = QTimer(self, interval=100)
        self._feeder.timeout.connect(self.advance)
        self.begin()
        self.start_time = time.monotonic()
        verb = "Kicsomagolás" if unpack else "Becsomagolás"
        self.update_stats(dict(src=path, dest=dest, verb=verb + (" (próba)" if demo else ""),
                               total=100, done=0))
        if demo:
            self._opener.stop()
            self._center()
            self.show()
            self._feeder.start()

    def _set_buttons(self):
        super()._set_buttons()
        self.pause_btn.hide()
        self.cancel_btn.setVisible(not self.active or self.demo)
        self.back_btn.setVisible(self.active and not self.demo)
        self.back_btn.setToolTip("Az ablak elrejtése, a művelet fut tovább.")

    def _refresh(self):
        super()._refresh()
        pct = self.stats["done"]
        self.speed.setText(human_time(int(time.monotonic() - self.start_time)))
        self.avg.setText("Eltelt idő")
        self.amount.setText(f"{pct} / 100")
        self.left.setText(human_time(math.ceil((time.monotonic() - self.start_time) * (100 - pct) / pct))
                          if pct else "…")

    def _sample(self):
        if not self.may_show() and self.isVisible():
            self.to_background()
        if self.stats:
            self.graph.push(self.stats["done"])
            self.speed.setText(human_time(int(time.monotonic() - self.start_time)))

    def progress(self, pct):
        if self.active and pct > self.stats["done"]:
            self.update_stats(dict(self.stats, done=min(99, pct)))

    def advance(self):
        pct = self.stats["done"] + 1
        if pct == 100:
            self.finish("✅ Próba kész, fájl nem változott")
        else:
            self.progress(pct)

    def finish(self, text):
        self._feeder.stop()
        self.stats["final_value"] = 100 if text.startswith("✅") else self.stats["done"]
        super().finish(text)
        self.speed.setText(human_time(int(time.monotonic() - self.start_time)))
        if text.startswith("✅"):
            self.amount.setText("100 / 100")
        if self.demo:
            self._hider.start()

    def _cancel_clicked(self):
        self.hide()

    def hideEvent(self, event):
        super().hideEvent(event)
        if self.demo:
            self._feeder.stop()
            self._sampler.stop()
            self.closed.emit()
            self.deleteLater()


class ArchiveEffects(QObject):
    def __init__(self, page, ops):
        super().__init__(page)
        self.panel = None
        ops.sig_archive.connect(self.start)
        ops.sig_percent.connect(self.progress)
        ops.sig_done.connect(self.finish)

    def start(self, job):
        if self.panel is not None:
            self.panel.hide()
            self.panel.deleteLater()
            self.panel = None
        page = self.parent()
        ctrl = page.ctrl
        if not job or not hasattr(ctrl, "opt"):
            return
        from .porszallas import alone
        dust = getattr(page, "dust", None) if not job[0] and alone(ctrl) else None
        if dust is not None and (not dust.on() or dust.packs(job[1])):
            return                                           # az archívum porból áll össze (porszallas.py)
        key = "unpack_glass" if job[0] else "pack_glass"
        if ctrl.opt(key, True):
            self.panel = ArchivePanel(page, *job[:3], source_info=job[3] if len(job)>3 else ("", True, 0), may_show=lambda: not getattr(ctrl, "locked", False))
            self.panel.open_dest.connect(self.open_folder)
            if dust is not None:                             # a porhatás helyett fut: rövid csomagolásnál is látszik
                self.panel._opener.stop()
                self.panel._open_now()

    def running(self) -> bool:
        return self.panel is not None and self.panel.active

    def open_folder(self, folder):
        if os.path.isdir(folder):
            self.parent().ctrl.window.open_folder(folder)

    def progress(self, pct):
        if self.panel is not None and self.panel.active:
            self.panel.progress(pct)

    def finish(self, text):
        if self.panel is not None and self.panel.active:
            self.panel.finish(text)
