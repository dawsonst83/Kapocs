"""Kezdőlap: köszönés és dátum, időjárás, gépterhelés (CPU, GPU, memória, hálózat),
tárolók (pendrive is, kiadás gombbal), legutóbbi átvitelek, elérhető eszközök, Messenger."""
from .idojaras import *  # noqa: F401,F403
from .naptar import *  # noqa: F401,F403
from .kdeconnect import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403

import pwd as _pwd
import html as _html
from PyQt6.QtCore import QRectF as _QRectF, QPointF as _QPointF
from PyQt6.QtWidgets import QGridLayout, QSizePolicy, QDateEdit, QTimeEdit
from PyQt6.QtCore import QDate as _QDate, QTime as _QTime
from datetime import date as _dt_date, timedelta as _dt_td

HU_DAYS = ("hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat", "vasárnap")
HU_MONTHS = ("január", "február", "március", "április", "május", "június", "július",
             "augusztus", "szeptember", "október", "november", "december")
HISTORY_LEN = 60                     # ennyi mérés látszik a grafikonokon (2 mp-enként = 2 perc)
MUTED = "color: #50565E;"          # (régi; a színeket már a home_style adja)


def user_first_name() -> str:
    try:
        gecos = _pwd.getpwuid(os.getuid()).pw_gecos.split(",")[0].strip()
        if gecos:
            return gecos.split()[0]
    except (KeyError, IndexError):
        pass
    return os.environ.get("USER", "")


def greeting(hour: int) -> str:
    return ("Jó reggelt" if 5 <= hour < 10 else "Szép napot" if hour < 18 and hour >= 10
            else "Jó estét" if 18 <= hour < 23 else "Jó éjszakát")


def home_style(glass: bool, dark: bool = None) -> str:
    """A Kezdőlap teljes színezése egy helyen (világos / sötét, üveg / sima)."""
    if dark is None:
        dark = is_dark()
    if dark:
        bg = "rgba(28,33,40,175)" if glass else "palette(base)"
        border = "rgba(255,255,255,40)"
        muted, blue, green, pink, warn = "#AEB6C0", "#6CB8F0", "#5FD38D", "#F27BB8", "#F0A060"
        amber, red = "#F0C05A", "#F07070"
    else:
        bg = "rgba(255,255,255,150)" if glass else "palette(base)"
        border = "rgba(255,255,255,200)" if glass else "rgba(0,0,0,30)"
        muted, blue, green, pink, warn = "#50565E", "#1D6FA5", "#1E8449", "#B03A7A", "#C0571F"
        amber, red = "#B7791F", "#C0392B"
    return (f"QFrame#hcard {{ background: {bg}; border: 1px solid {border}; border-radius: 14px; }}"
            "QFrame#hcard QLabel { background: transparent; }"
            f"QFrame#pchip {{ background: {bg}; border: 1px solid {border}; border-radius: 12px; }}"
            "QFrame#pchip QLabel { background: transparent; }"
            f'QLabel[muted="true"] {{ color: {muted}; }}'
            f'QLabel[big="blue"] {{ color: {blue}; }} QLabel[big="green"] {{ color: {green}; }}'
            f'QLabel[big="pink"] {{ color: {pink}; }}'
            f'QLabel[big="amber"] {{ color: {amber}; }} QLabel[big="red"] {{ color: {red}; }}'
            f'QLabel[warn="true"] {{ color: {red}; font-weight: 600; }}'
            f"QPushButton#upd {{ border: 0; padding: 0; text-align: left; color: {muted}; background: transparent; }}"
            f'QPushButton#upd[warn="true"] {{ color: {warn}; }}'
            "QPushButton#upd:hover { text-decoration: underline; }")


class HCard(QFrame):
    def __init__(self, title: str = None, icon: str = None, parent=None):
        super().__init__(parent)
        self.setObjectName("hcard")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(16, 14, 16, 14)
        self.lay.setSpacing(4)
        if title:
            head = QHBoxLayout()
            head.setSpacing(8)
            if icon:
                ic = QLabel()
                pm = lucide_pixmap(icon, 18, "#5D6166", 2)
                if pm is not None:
                    ic.setPixmap(pm)
                head.addWidget(ic)
            self.title = QLabel(f"<b>{title}</b>")
            head.addWidget(self.title, 1)
            self.side = QLabel()
            self.side.setProperty("muted", True)
            head.addWidget(self.side)
            self.lay.addLayout(head)


BATTERY_COLORS = {"green": "#2EAA5E", "amber": "#E0A030", "red": "#D9453A"}
_LOW_WARNED = set()          # melyik eszközre szóltunk már, hogy lemerülőben van


class PhoneStatus(QWidget):
    """A KDE Connect-eszköz állapota: akku (színes szint, töltés, figyelmeztetés),
    mobilhálózat és térerő, a legutóbbi értesítések (✕-szel eltüntethetők).
    A Kezdőlapon és a Telefon oldalon is ez látszik."""

    def __init__(self, kdc, max_notes=5, notify=None, parent=None):
        super().__init__(parent)
        self.kdc, self.max_notes, self.notify = kdc, max_notes, notify
        self.did, self.note_sig = None, None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        top = QHBoxLayout()
        self.big = big_label("green")
        top.addWidget(self.big)
        self.charging = QLabel()
        self.charging.setProperty("muted", True)
        top.addWidget(self.charging, 0, Qt.AlignmentFlag.AlignBottom)
        top.addStretch(1)
        lay.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        lay.addWidget(self.bar)
        self.warn = QLabel("⚠ Lemerülőben – tedd töltőre!")
        self.warn.setProperty("warn", True)
        self.warn.hide()
        lay.addWidget(self.warn)
        self.net = QLabel()
        self.net.setProperty("muted", True)
        lay.addWidget(self.net)
        self.notes_head = QLabel()
        self.notes_head.setProperty("muted", True)
        lay.addWidget(self.notes_head)
        self.notes_box = QVBoxLayout()
        self.notes_box.setSpacing(2)
        lay.addLayout(self.notes_box)

    def set(self, d):
        self.did = d["id"]
        ch = d.get("charge")
        has = isinstance(ch, int) and ch >= 0
        level = battery_level(ch)
        self.big.setText(f"{ch}%" if has else "Csatlakozva")
        if self.big.property("big") != level:
            self.big.setProperty("big", level)
            self.big.style().unpolish(self.big)
            self.big.style().polish(self.big)
        self.charging.setText("⚡ tölt" if d.get("charging") else ("" if not has else "nem tölt"))
        self.bar.setVisible(has)
        self.bar.setValue(ch if has else 0)
        self.bar.setStyleSheet(
            "QProgressBar { border: 0; border-radius: 3px; background: rgba(127,127,127,55); }"
            f"QProgressBar::chunk {{ border-radius: 3px; background: {BATTERY_COLORS[level]}; }}")
        low = has and ch <= 15 and not d.get("charging")
        self.warn.setVisible(low)
        if low and self.did not in _LOW_WARNED:
            _LOW_WARNED.add(self.did)
            if self.notify:
                self.notify(f"{d.get('name', 'Telefon')}: {ch}%", "Lemerülőben az akku – tedd töltőre!")
        elif has and (ch > 20 or d.get("charging")):
            _LOW_WARNED.discard(self.did)
        net = network_text(d)
        self.net.setText("📶 " + net if net else "")
        self.net.setVisible(bool(net))
        self._set_notes(d)

    def _set_notes(self, d):
        notes = (d.get("notes") or [])[: self.max_notes]
        n = d.get("notifications")
        sig = (n, [(x["id"], x["title"], x["text"]) for x in notes])
        if sig == self.note_sig:
            return
        self.note_sig = sig
        self.notes_head.setText("" if n is None else
                                (f"🔔 {n} értesítés" if n else "nincs értesítés"))
        self.notes_head.setVisible(n is not None)
        while self.notes_box.count():
            it = self.notes_box.takeAt(0)
            if it.layout():
                while it.layout().count():
                    w = it.layout().takeAt(0).widget()
                    if w:
                        w.deleteLater()
            elif it.widget():
                it.widget().deleteLater()
        for x in notes:
            row = QHBoxLayout()
            row.setSpacing(4)
            lbl = QLabel()
            lbl.setTextFormat(Qt.TextFormat.PlainText)
            body = " – ".join(t for t in (x["title"], x["text"]) if t)
            full = f"{x['app']}: {body}" if x["app"] else body
            lbl.setText(full)
            lbl.setToolTip(full)
            lbl.setMinimumWidth(40)
            lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            row.addWidget(lbl, 1)
            if x["dismissable"]:
                b = QToolButton()
                b.setText("✕")
                b.setAutoRaise(True)
                b.setToolTip("Eltüntetés a telefonon")
                b.clicked.connect(lambda _=False, nid=x["id"]: self._dismiss(nid))
                row.addWidget(b)
            self.notes_box.addLayout(row)

    def _dismiss(self, nid):
        if self.did:
            self.kdc.dismiss(self.did, nid)
            self.note_sig = None


class PeriphChip(QFrame):
    """Egy külső eszköz (egér, billentyűzet, fejhallgató…) a Kezdőlap felső sorában:
    ikon, név, százalék (színes) és kis akkucsík."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pchip")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 6, 12, 6)
        h.setSpacing(8)
        self.icon = QLabel()
        h.addWidget(self.icon)
        v = QVBoxLayout()
        v.setSpacing(3)
        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.text)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(5)
        self.bar.setMinimumWidth(70)
        v.addWidget(self.bar)
        h.addLayout(v)
        self.kind = None
        self.compact = False

    def set(self, d, compact=False):
        if d["kind"] != self.kind:
            self.kind = d["kind"]
            pm = lucide_pixmap(d["kind"], 20, "#C9D3DA" if is_dark() else "#3B4350", 2)
            if pm is not None:
                self.icon.setPixmap(pm)
        pct = d["pct"]
        col = BATTERY_COLORS[battery_level(pct)]
        extra = " ⚡" if d.get("charging") else ""
        name = "" if compact else f"<b>{_html.escape(d['name'])}</b>&nbsp; "
        self.text.setText(f"{name}<span style='color:{col}'><b>{pct}%</b></span>{extra}")
        self.bar.setValue(pct)
        if compact != self.compact:
            self.compact = compact
            self.bar.setMinimumWidth(30 if compact else 70)
            self.bar.setMaximumWidth(30 if compact else 16777215)
            self.layout().setContentsMargins(*((8, 5, 8, 5) if compact else (10, 6, 12, 6)))
        self.bar.setStyleSheet(
            "QProgressBar { border: 0; border-radius: 2px; background: rgba(127,127,127,55); }"
            f"QProgressBar::chunk {{ border-radius: 2px; background: {col}; }}")
        self.setToolTip(f"{d['name']}: {pct}%" + (" – tölt" if d.get("charging") else ""))


class Sparkline(QWidget):
    """Kis vonalgrafikon kitöltéssel; az értékek 0..max között."""
    def __init__(self, color: str, parent=None):
        super().__init__(parent)
        self.color = QColor(color)
        self.values = deque(maxlen=HISTORY_LEN)
        self.fixed_max = None
        self.floor = 1e-9            # a skála legalább eddig ér (alacsony terhelésnél ráközelít)
        self.setMinimumHeight(48)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(52)

    def push(self, v):
        self.values.append(max(0.0, float(v or 0)))
        self.update()

    def paintEvent(self, _e):
        if len(self.values) < 2:
            return
        from PyQt6.QtGui import QPainterPath
        from PyQt6.QtCore import QPointF
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height() - 2
        mx = self.fixed_max or max(max(self.values) * 1.25, self.floor)
        n = HISTORY_LEN - 1
        off = HISTORY_LEN - len(self.values)
        pts = [QPointF(w * (off + i) / n, 1 + h - h * min(v, mx) / mx) for i, v in enumerate(self.values)]
        line = QPainterPath(pts[0])
        for pt in pts[1:]:
            line.lineTo(pt)
        area = QPainterPath(line)
        area.lineTo(QPointF(pts[-1].x(), h + 1))
        area.lineTo(QPointF(pts[0].x(), h + 1))
        fill = QColor(self.color)
        fill.setAlpha(45)
        p.fillPath(area, fill)
        pen = QPen(self.color, 2)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.drawPath(line)
        p.end()


class Donut(QWidget):
    def __init__(self, color: str, size: int = 84, parent=None):
        super().__init__(parent)
        self.color, self.pct = QColor(color), 0.0
        self.setFixedSize(size, size)

    def set(self, pct, color=None):
        self.pct = max(0.0, min(100.0, pct))
        if color:
            self.color = QColor(color)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = self.width()
        r = _QRectF(6, 6, s - 12, s - 12)
        track = QPen(QColor(120, 130, 150, 45), 10)
        p.setPen(track)
        p.drawEllipse(r)
        pen = QPen(self.color, 10)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(r, 90 * 16, -int(360 * 16 * self.pct / 100))
        f = self.font()
        f.setBold(True)
        f.setPixelSize(max(12, s // 5))
        p.setFont(f)
        p.setPen(self.palette().text().color())
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, f"{round(self.pct)}%")
        p.end()


class MemBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.used = self.cache = 0.0
        self.setFixedHeight(14)

    def set(self, used_frac, cache_frac):
        self.used, self.cache = used_frac, cache_frac
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(120, 130, 150, 45))
        p.drawRoundedRect(0, 0, w, h, h / 2, h / 2)
        p.setClipRect(0, 0, w, h)
        from PyQt6.QtGui import QPainterPath
        clip = QPainterPath()
        clip.addRoundedRect(_QRectF(0, 0, w, h), h / 2, h / 2)
        p.setClipPath(clip)
        p.setBrush(QColor("#2E86C1"))
        p.drawRect(_QRectF(0, 0, w * self.used, h))
        p.setBrush(QColor("#A9CCE3"))
        p.drawRect(_QRectF(w * self.used, 0, w * self.cache, h))
        p.end()


def big_label(kind="blue") -> QLabel:
    lbl = QLabel()
    lbl.setTextFormat(Qt.TextFormat.RichText)
    f = lbl.font()
    f.setPixelSize(28)
    f.setBold(True)
    lbl.setFont(f)
    lbl.setProperty("big", kind)
    return lbl


class DayWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.d, self.today = None, False
        self.setMinimumSize(46, 118)

    def set(self, d, today):
        self.d, self.today = d, today
        self.setToolTip(d.get("desc", "") if d else "")
        self.update()

    def paintEvent(self, _e):
        if not self.d:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        if self.today:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 30 if is_dark() else 150))
            p.drawRoundedRect(_QRectF(2, 0, w - 4, self.height()), 10, 10)
        txt = self.palette().text().color()
        muted = self.palette().placeholderText().color()
        f = self.font()
        f.setPixelSize(13)
        f.setBold(True)
        p.setFont(f)
        p.setPen(txt)
        p.drawText(0, 4, w, 18, Qt.AlignmentFlag.AlignHCenter, self.d["name"])
        draw_weather(p, (w - 36) / 2, 24, 36, self.d["kind"])
        f.setBold(False)
        f.setPixelSize(12)
        p.setFont(f)
        if self.d.get("rain") is not None:
            p.setPen(QColor("#6CB8F0" if is_dark() else "#2471A3"))
            p.drawText(0, 62, w, 16, Qt.AlignmentFlag.AlignHCenter, f"{self.d['rain']}% eső")
        f.setBold(True)
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(txt)
        p.drawText(0, 80, w, 18, Qt.AlignmentFlag.AlignHCenter, fmt_temp(self.d.get("hi")))
        f.setBold(False)
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(muted)
        p.drawText(0, 98, w, 16, Qt.AlignmentFlag.AlignHCenter, fmt_temp(self.d.get("lo")))
        p.end()


class DeviceChip(QToolButton):
    """Egy közeli eszköz: kattintásra a Közeli eszközök oldal, ráhúzott fájlt azonnal küld."""
    def __init__(self, ctrl, dev, parent=None):
        super().__init__(parent)
        self.ctrl, self.dev = ctrl, dev
        self.setAcceptDrops(True)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.setIcon(mac_tile_icon("smartphone" if dev.type == "mobile" else "laptop",
                                   "#8B5CF6" if dev.type == "mobile" else "#475569"))
        self.setIconSize(QSize(40, 40))
        self.setText(dev.alias if len(dev.alias) <= 16 else dev.alias[:15] + "…")
        self.setToolTip(f"{dev.alias} – {dev.describe()}\nHúzz rá fájlt vagy mappát a küldéshez.\n"
                        "Jobb klikk: vágólap küldése")
        self.setAutoRaise(True)
        self.setFixedWidth(104)
        self.clicked.connect(lambda: ctrl.show_window(ctrl.window.nearby_index))
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)

    def _menu(self, pos):
        m = QMenu(self)
        m.addAction("Vágólap küldése", lambda: self.ctrl.send_clipboard(self.dev))
        m.addAction("Fájlok küldése…", self._pick_files)
        m.exec(self.mapToGlobal(pos))

    def _pick_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self.window(), f"Fájlok küldése: {self.dev.alias}",
                                                os.path.expanduser("~"))
        if paths:
            self.ctrl.send_nearby(self.dev, paths)

    def dragEnterEvent(self, e):
        if local_paths_from_mime(e.mimeData()):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        self.dragEnterEvent(e)

    def dropEvent(self, e):
        paths = local_paths_from_mime(e.mimeData())
        if paths:
            e.acceptProposedAction()
            self.ctrl.send_nearby(self.dev, paths)


HU_MONTHS_CAP = [m.capitalize() for m in HU_MONTHS]
HU_WD_SHORT = ("H", "K", "Sze", "Cs", "P", "Szo", "V")


class MonthView(QWidget):
    """Havi naptár: balra a hét száma, a mai nap kiemelve, eseményes napok alatt pötty."""
    day_selected = pyqtSignal(object)
    day_double = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        today = _dt_date.today()
        self.year, self.month, self.selected = today.year, today.month, today
        self.marks = {}                     # dátum -> (google?, saját?)
        self.setMinimumSize(270, 236)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)

    def set_marks(self, marks):
        self.marks = marks
        self.update()

    def shift(self, delta):
        m = self.month - 1 + delta
        self.year, self.month = self.year + m // 12, m % 12 + 1
        self.update()

    def go_today(self):
        t = _dt_date.today()
        self.year, self.month, self.selected = t.year, t.month, t
        self.update()
        self.day_selected.emit(t)

    def _grid(self):
        w, h = self.width(), self.height()
        head = 30
        cols, rows = 8, 7                   # hét-oszlop + 7 nap; fejléc + 6 sor
        cw = w / cols
        ch = (h - head) / rows
        return head, cw, ch

    def _first(self):
        first = _dt_date(self.year, self.month, 1)
        return first - _dt_td(days=first.weekday())

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        head, cw, ch = self._grid()
        pal = self.palette()
        txt, muted = pal.text().color(), pal.placeholderText().color()
        accent = QColor("#3D8BD9")
        sunday = QColor("#E06C75" if is_dark() else "#C0392B")
        f = self.font()
        f.setPixelSize(14)
        f.setBold(True)
        p.setFont(f)
        p.setPen(txt)
        p.drawText(_QRectF(0, 0, self.width(), head), Qt.AlignmentFlag.AlignCenter,
                   f"{self.year}. {HU_MONTHS[self.month - 1]}")
        for i, ic in ((0, "chevron-left"), (1, "chevron-right")):
            pm = lucide_pixmap(ic, 18, txt.name(), 2)
            if pm is not None:
                p.drawPixmap(int(6 if i == 0 else self.width() - 24), int(head / 2 - 9), pm)
        f.setPixelSize(11)
        p.setFont(f)
        p.setPen(muted)
        p.drawText(_QRectF(0, head, cw, ch), Qt.AlignmentFlag.AlignCenter, "hét")
        for i, n in enumerate(HU_WD_SHORT):
            p.setPen(sunday if i == 6 else muted)
            p.drawText(_QRectF((i + 1) * cw, head, cw, ch), Qt.AlignmentFlag.AlignCenter, n)
        today = _dt_date.today()
        d = self._first()
        for r in range(6):
            y = head + (r + 1) * ch
            f.setBold(False)
            f.setPixelSize(11)
            p.setFont(f)
            p.setPen(muted)
            p.drawText(_QRectF(0, y, cw, ch), Qt.AlignmentFlag.AlignCenter, str(d.isocalendar()[1]))
            for c in range(7):
                x = (c + 1) * cw
                cell = _QRectF(x, y, cw, ch)
                rad = min(cw, ch) * 0.42
                center = cell.center()
                other = d.month != self.month
                if d == today:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(accent)
                    p.drawEllipse(center, rad, rad)
                elif d == self.selected:
                    p.setPen(QPen(accent, 1.6))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawEllipse(center, rad, rad)
                f.setPixelSize(13)
                f.setBold(d == today)
                p.setFont(f)
                col = QColor("white") if d == today else (sunday if c == 6 else txt)
                if other and d != today:
                    col = QColor(col)
                    col.setAlpha(90)
                p.setPen(col)
                p.drawText(cell, Qt.AlignmentFlag.AlignCenter, str(d.day))
                mk = self.marks.get(d)
                if mk:
                    dots = [QColor("#3D8BD9") for _ in range(1 if mk[0] else 0)] + \
                           [QColor("#E67E22") for _ in range(1 if mk[1] else 0)]
                    if d == today:
                        dots = [QColor("white")] * len(dots)
                    for k, dc in enumerate(dots):
                        p.setPen(Qt.PenStyle.NoPen)
                        p.setBrush(dc)
                        dx = (k - (len(dots) - 1) / 2) * 6
                        p.drawEllipse(_QPointF(center.x() + dx, center.y() + rad * 0.72), 2.2, 2.2)
                d += _dt_td(days=1)
        p.end()

    def _date_at(self, pos):
        head, cw, ch = self._grid()
        if pos.y() < head:
            return "prev" if pos.x() < 40 else ("next" if pos.x() > self.width() - 40 else "today")
        r = int((pos.y() - head) // ch) - 1
        c = int(pos.x() // cw) - 1
        if r < 0 or not (0 <= c < 7) or r > 5:
            return None
        return self._first() + _dt_td(days=r * 7 + c)

    def mousePressEvent(self, e):
        d = self._date_at(e.position())
        if d == "prev":
            self.shift(-1)
        elif d == "next":
            self.shift(1)
        elif d == "today":
            self.go_today()
        elif d is not None:
            self.selected = d
            if d.month != self.month:
                self.year, self.month = d.year, d.month
            self.update()
            self.day_selected.emit(d)

    def mouseDoubleClickEvent(self, e):
        d = self._date_at(e.position())
        if isinstance(d, _dt_date):
            self.day_double.emit(d)

    def wheelEvent(self, e):
        self.shift(-1 if e.angleDelta().y() > 0 else 1)


class ReminderDialog(QDialog):
    """Új saját emlékeztető (csak a Kapocsban; a Google Naptárba nem kerül át)."""
    def __init__(self, day, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Új emlékeztető – {APP_NAME}")
        form = QFormLayout(self)
        self.title = QLineEdit()
        self.title.setPlaceholderText("pl. Gyógyszer kiváltása")
        form.addRow("Mi legyen?", self.title)
        self.date = QDateEdit(_QDate(day.year, day.month, day.day))
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("yyyy. MM. dd.")
        form.addRow("Nap:", self.date)
        self.allday = QCheckBox("Egész napos (nincs pontos idő)")
        form.addRow(self.allday)
        self.time = QTimeEdit(_QTime(9, 0))
        self.time.setDisplayFormat("HH:mm")
        form.addRow("Időpont:", self.time)
        self.allday.toggled.connect(lambda on: self.time.setEnabled(not on))
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Mentés")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Mégse")
        bb.accepted.connect(lambda: self.title.text().strip() and self.accept())
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def event_data(self):
        q = self.date.date()
        d = _dt_date(q.year(), q.month(), q.day())
        if self.allday.isChecked():
            start = d
        else:
            t = self.time.time()
            start = datetime(d.year, d.month, d.day, t.hour(), t.minute())
        return dict(start=start, allday=self.allday.isChecked(), title=self.title.text().strip(),
                    id=uuid.uuid4().hex[:12], src="local")


def day_label(d) -> str:
    today = _dt_date.today()
    if d == today:
        return "Ma"
    if d == today + _dt_td(days=1):
        return "Holnap"
    return f"{HU_DAYS[d.weekday()].capitalize()}, {HU_MONTHS[d.month - 1][:3]}. {d.day}."


class DiskCard(HCard):
    def __init__(self, page, drive, parent=None):
        super().__init__(parent=parent)
        self.page, self.drive = page, drive
        self.dev = drive_device(drive.path)
        row = QHBoxLayout()
        row.setSpacing(14)
        self.donut = Donut(drive_color(drive.key))
        row.addWidget(self.donut)
        col = QVBoxLayout()
        col.setSpacing(2)
        head = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(drive_icon_for(drive).pixmap(22, 22))
        head.addWidget(icon)
        self.name = QLabel(f"<b>{drive.label}</b>")
        head.addWidget(self.name, 1)
        self.removable = is_removable(drive.path, self.dev)
        if self.removable:
            b = QToolButton()
            b.setIcon(lucide_icon("eject", "#5D6166"))
            b.setToolTip("Biztonságos kiadás")
            b.setAutoRaise(True)
            b.clicked.connect(self.eject)
            head.addWidget(b)
        col.addLayout(head)
        self.model = QLabel(drive_model(self.dev) or drive.path)
        self.model.setProperty("muted", True)
        col.addWidget(self.model)
        self.free = QLabel()
        col.addWidget(self.free)
        self.temp = QLabel()
        self.temp.setProperty("muted", True)
        col.addWidget(self.temp)
        row.addLayout(col, 1)
        self.lay.addLayout(row)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(f"{drive.path}\nKattints a megnyitáshoz a fájlkezelőben.")

    def mousePressEvent(self, e):
        self.page.open_drive(self.drive)

    def refresh(self, temps):
        try:
            st = os.statvfs(self.drive.path)
        except OSError:
            return
        total, free = st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize
        used = max(0, total - free)
        pct = 100.0 * used / total if total else 0
        self.donut.set(pct, "#E67E22" if pct >= 90 else drive_color(self.drive.key))
        self.free.setText(f"{human_size(free)} szabad / {human_size(total)}")
        m = re.search(r"(nvme\d+)", self.dev or "")
        t = temps.get(m.group(1)) if m else None
        kind = "NVMe" if m else ("USB / külső" if self.removable else "")
        self.temp.setText(" · ".join(x for x in (kind, f"{t[0]:.0f} °C" if t else "") if x))
        self.pct, self.free_frac, self.temp_c = pct, (free / total if total else 1), (t[0] if t else None)

    def eject(self):
        if not self.dev:
            return
        err = eject(self.dev)
        if err:
            QMessageBox.warning(self.window(), APP_NAME, err)
        else:
            self.page.ctrl.notify("Kiadva", f"{self.drive.label} biztonságosan eltávolítható.")
            self.page.rebuild_disks(force=True)


class _UpdBridge(QObject):
    done = pyqtSignal(object, str)

    def emit(self, pkgs, err):
        try:
            self.done.emit(pkgs, err)
        except RuntimeError:
            pass


class HomePage(QWidget):
    def __init__(self, ctrl, parent=None):
        super().__init__(parent)
        self.ctrl = ctrl
        self.cpu, self.net, self.gpu = CpuMeter(), NetMeter(), GpuMeter()
        self.alerted = set()
        self.disk_sig = None
        self.dev_sig = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(26, 20, 26, 24)
        lay.setSpacing(16)

        # --- fejléc
        head = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        self.hello = QLabel()
        f = self.hello.font()
        f.setPixelSize(26)
        f.setBold(True)
        self.hello.setFont(f)
        col.addWidget(self.hello)
        drow = QHBoxLayout()
        drow.setSpacing(6)
        self.date = QLabel()
        self.date.setProperty("muted", True)
        drow.addWidget(self.date)
        self.upd = QPushButton("· frissítések ellenőrzése…")
        self.upd.setFlat(True)
        self.upd.setCursor(Qt.CursorShape.PointingHandCursor)
        self.upd.setObjectName("upd")
        self.upd.clicked.connect(self.show_updates)
        drow.addWidget(self.upd)
        drow.addStretch(1)
        col.addLayout(drow)
        head.addLayout(col, 1)
        # középen: a csatlakozott külső eszközök akkuja (egér, billentyűzet, fejhallgató…)
        self.periph_row = QHBoxLayout()
        self.periph_row.setSpacing(8)
        head.addLayout(self.periph_row)
        head.addStretch(1)
        self.periph_chips = {}
        self.periph_timer = QTimer(self)
        self.periph_timer.timeout.connect(self.refresh_periph)
        self.periph_timer.start(60000)
        QTimer.singleShot(1500, self.refresh_periph)
        # jobb felső sarok: zárolás / kijelentkezés / újraindítás / leállítás, alatta a felirat
        rcol = QVBoxLayout()
        rcol.setSpacing(6)
        prow = QHBoxLayout()
        prow.setSpacing(4)
        prow.addStretch(1)
        for icon, tip, action in (("lock", "Zárolás", "lock"), ("log-out", "Kijelentkezés", "logout"),
                                  ("rotate-cw", "Újraindítás", "reboot"), ("power", "Leállítás", "shutdown")):
            b = QToolButton()
            b.setIcon(lucide_icon(icon, "#50565E" if not is_dark() else "#C9D3DA", 40))
            b.setIconSize(QSize(18, 18))
            b.setFixedSize(32, 32)
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            hover = ("stop:0 #F2A7B4, stop:1 #E07088" if action == "shutdown"
                     else "stop:0 #EEB04A, stop:1 #E07D2C")
            b.setStyleSheet("QToolButton { border: 0; border-radius: 8px; background: transparent; }"
                            "QToolButton:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, "
                            + hover + "); }")
            b.clicked.connect(lambda _=False, a=action: self._power(a))
            prow.addWidget(b)
        rcol.addLayout(prow)
        rcol.addStretch(1)
        self.host = QLabel("Created by Pezo")
        self.host.setProperty("muted", True)
        self.host.setToolTip(f"Gép: {socket.gethostname().split('.')[0]}")
        rcol.addWidget(self.host, 0, Qt.AlignmentFlag.AlignRight)
        head.addLayout(rcol)
        lay.addLayout(head)

        # --- időjárás (bal fele) és naptár (jobb fele)
        self.weather = HCard()
        wtop = QHBoxLayout()
        wtop.setSpacing(16)
        self.w_icon = QLabel()
        self.w_icon.setFixedSize(76, 76)
        wtop.addWidget(self.w_icon)
        wcol = QVBoxLayout()
        wcol.setSpacing(0)
        self.w_place = QLabel()
        self.w_place.setProperty("muted", True)
        wcol.addWidget(self.w_place)
        self.w_temp = QLabel()
        f = self.w_temp.font()
        f.setPixelSize(40)
        f.setBold(True)
        self.w_temp.setFont(f)
        wcol.addWidget(self.w_temp)
        self.w_desc = QLabel()
        self.w_desc.setProperty("muted", True)
        self.w_desc.setWordWrap(True)
        wcol.addWidget(self.w_desc)
        wtop.addLayout(wcol, 1)
        self.weather.lay.addLayout(wtop)
        self.weather.lay.addSpacing(6)
        wrow = QHBoxLayout()
        wrow.setSpacing(2)
        self.days = [DayWidget() for _ in range(7)]
        for d in self.days:
            wrow.addWidget(d, 1)
        self.weather.lay.addLayout(wrow)
        self.weather.lay.addStretch(1)

        self.c_cal = HCard("Naptár", "calendar")
        crow = QHBoxLayout()
        crow.setSpacing(14)
        self.month = MonthView()
        self.month.day_selected.connect(lambda _d: self.refresh_calendar_list())
        self.month.day_double.connect(self.add_reminder)
        crow.addWidget(self.month, 5)
        rcol = QVBoxLayout()
        rcol.setSpacing(4)
        rh = QHBoxLayout()
        self.cal_head = QLabel("<b>Emlékeztetők</b>")
        rh.addWidget(self.cal_head, 1)
        addb = QToolButton()
        addb.setIcon(lucide_icon("plus", "#3D8BD9"))
        addb.setToolTip("Új emlékeztető (vagy dupla kattintás egy napra)")
        addb.setAutoRaise(True)
        addb.clicked.connect(lambda: self.add_reminder(self.month.selected))
        rh.addWidget(addb)
        rcol.addLayout(rh)
        self.cal_list = QListWidget()
        self.cal_list.setFrameShape(QFrame.Shape.NoFrame)
        self.cal_list.setStyleSheet("QListWidget { background: transparent; }")
        self.cal_list.setIconSize(QSize(14, 14))
        self.cal_list.setWordWrap(True)
        self.cal_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.cal_list.customContextMenuRequested.connect(self._cal_menu)
        rcol.addWidget(self.cal_list, 1)
        self.cal_status = self._muted("")
        self.cal_status.setWordWrap(True)
        rcol.addWidget(self.cal_status)
        crow.addLayout(rcol, 4)
        self.c_cal.lay.addLayout(crow, 1)

        self.top_grid = QGridLayout()
        self.top_grid.setSpacing(14)
        lay.addLayout(self.top_grid)
        self.cal_fetcher = CalendarFetcher(ctrl.settings, self)
        self.cal_fetcher.done.connect(self._cal_done)
        self.cal_events = self.cal_fetcher.cached()
        self.cal_err = ""
        self.cal_notified = set()

        # --- gép
        self.c_cpu = HCard("Processzor", "cpu")
        self.c_cpu.lay.addWidget(self._muted(cpu_model()))
        self.cpu_big = big_label()
        self.c_cpu.lay.addWidget(self.cpu_big)
        self.cpu_line = Sparkline("#2E86C1")
        self.cpu_line.floor = 20
        self.c_cpu.lay.addWidget(self.cpu_line)

        self.c_gpu = HCard("Videókártya", "gpu")
        self.gpu_name = self._muted(self.gpu.name or "Nem található")
        self.c_gpu.lay.addWidget(self.gpu_name)
        self.gpu_big = big_label("green")
        self.c_gpu.lay.addWidget(self.gpu_big)
        self.gpu_line = Sparkline("#27AE60")
        self.gpu_line.floor = 20
        self.c_gpu.lay.addWidget(self.gpu_line)

        self.c_mem = HCard("Memória", "memory-stick")
        self.mem_total = self._muted("")
        self.c_mem.lay.addWidget(self.mem_total)
        self.mem_big = big_label()
        self.c_mem.lay.addWidget(self.mem_big)
        self.c_mem.lay.addSpacing(10)
        self.mem_bar = MemBar()
        self.c_mem.lay.addWidget(self.mem_bar)
        legend = QLabel("<span style='color:#2E86C1'>■</span> használt &nbsp; "
                        "<span style='color:#7FB3D5'>■</span> gyorsítótár")
        legend.setProperty("muted", True)
        self.c_mem.lay.addWidget(legend)
        self.c_mem.lay.addStretch(1)

        self.c_net = HCard("Hálózat", "wifi")
        self.net_sub = self._muted("Le / fel")
        self.c_net.lay.addWidget(self.net_sub)
        self.net_big = big_label("pink")
        self.c_net.lay.addWidget(self.net_big)
        self.net_line = Sparkline("#C2448A")
        self.c_net.lay.addWidget(self.net_line)

        self.hw_cards = [self.c_cpu] + ([self.c_gpu] if self.gpu.vendor else []) + [self.c_mem, self.c_net]
        self.c_gpu.setVisible(bool(self.gpu.vendor))
        self.hw_grid = QGridLayout()
        self.hw_grid.setSpacing(14)
        lay.addLayout(self.hw_grid)

        # --- tárolók
        self.disk_grid = QGridLayout()
        self.disk_grid.setSpacing(14)
        lay.addLayout(self.disk_grid)
        self.disk_cards = []

        # --- alsó sor: előzmények, eszközök, Messenger
        self.c_hist = HCard("Legutóbbi átvitelek", "arrow-down")
        self.hist_list = QListWidget()
        self.hist_list.setFrameShape(QFrame.Shape.NoFrame)
        self.hist_list.setStyleSheet("QListWidget { background: transparent; }")
        self.hist_list.setIconSize(QSize(20, 20))
        self.hist_list.setMinimumHeight(150)
        self.hist_list.itemDoubleClicked.connect(self._open_hist)
        self.hist_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.hist_list.customContextMenuRequested.connect(self._hist_menu)
        self.c_hist.lay.addWidget(self.hist_list)
        self.hist_empty = self._muted("Még nem volt átvitel. A kapott és küldött fájlok itt jelennek meg.")
        self.hist_empty.setWordWrap(True)
        self.c_hist.lay.addWidget(self.hist_empty)

        # csatlakozott telefon/tablet (KDE Connect): a „Legutóbbi átvitelek” helyén jelenik meg
        self.c_phone = HCard("Telefonom", "smartphone")
        self.phone_status = PhoneStatus(
            ctrl.kdc, 3, notify=lambda t, b: ctrl._notify(t, b, ctrl.app_icon, 8000))
        self.c_phone.lay.addWidget(self.phone_status)
        self.c_phone.lay.addStretch(1)
        prow = QHBoxLayout()
        self.ring_btn = QPushButton("🔔 Csörgetés")
        self.ring_btn.setToolTip("Megcsörgeti a telefont – ha nem találod")
        self.ring_btn.clicked.connect(lambda: self.phone_id and ctrl.kdc.ring(self.phone_id))
        prow.addWidget(self.ring_btn)
        send_btn = QPushButton("Fájl küldése…")
        send_btn.clicked.connect(self._phone_send)
        prow.addWidget(send_btn)
        more = QPushButton("Részletek")
        more.clicked.connect(lambda: ctrl.show_window(ctrl.window.phone_index))
        prow.addWidget(more)
        prow.addStretch(1)
        self.c_phone.lay.addLayout(prow)
        self.c_phone.hide()
        self.phone_id = None
        self.kdc_tick = 0

        self.c_devs = HCard("Elérhető eszközök", "radio")
        hint = self._muted("Húzz egy fájlt az eszközre, és máris küldi. Jobb klikk: vágólap küldése.")
        hint.setWordWrap(True)
        self.c_devs.lay.addWidget(hint)
        self.dev_row = QHBoxLayout()
        self.dev_row.setSpacing(4)
        self.c_devs.lay.addLayout(self.dev_row)
        self.dev_empty = self._muted("Most nincs látható eszköz. Nyisd meg a LocalSendet a telefonon.")
        self.dev_empty.setWordWrap(True)
        self.c_devs.lay.addWidget(self.dev_empty)
        self.c_devs.lay.addStretch(1)

        # rendszerfrissítések kártya (a csomagok listájával)
        self.c_upd = HCard("Rendszerfrissítések", "download")
        self.upd_status = self._muted("Ellenőrzés…")
        self.upd_status.setWordWrap(True)
        self.c_upd.lay.addWidget(self.upd_status)
        self.upd_list = QListWidget()
        self.upd_list.setFrameShape(QFrame.Shape.NoFrame)
        self.upd_list.setStyleSheet("QListWidget { background: transparent; }")
        self.upd_list.setMinimumHeight(120)
        self.upd_list.setIconSize(QSize(16, 16))
        self.upd_list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.upd_list.hide()
        self.c_upd.lay.addWidget(self.upd_list, 1)
        brow = QHBoxLayout()
        self.upd_go = QPushButton("Frissítés terminálban")
        self.upd_go.clicked.connect(self.run_update)
        self.upd_go.hide()
        brow.addWidget(self.upd_go)
        again = QPushButton("Újraellenőrzés")
        again.clicked.connect(self._recheck)
        brow.addWidget(again)
        brow.addStretch(1)
        self.c_upd.lay.addLayout(brow)

        # tisztítás kártya (a mérést a főablak Cleaner-e adja: attach_cleaner)
        self.cleaner = None
        self.c_rgb = None                                # RGB világítás (a főablak adja, ha van OpenRGB)
        self.c_clean = HCard("Tisztítás", "trash-2")
        crow = QHBoxLayout()
        self.clean_big = big_label("green")
        self.clean_big.setText("…")
        crow.addWidget(self.clean_big)
        hint = self._muted("felszabadítható")
        crow.addWidget(hint, 0, Qt.AlignmentFlag.AlignBottom)
        crow.addStretch(1)
        self.c_clean.lay.addLayout(crow)
        self.clean_info = self._muted("Mérés…")
        self.clean_info.setWordWrap(True)
        self.c_clean.lay.addWidget(self.clean_info)
        self.c_clean.lay.addStretch(1)
        cb = QHBoxLayout()
        self.clean_go = QPushButton("Tisztítás…")
        self.clean_go.setToolTip("A Részletekben bejelölt (alapból javasolt) tételek törlése, kérdés után")
        self.clean_go.clicked.connect(self._quick_clean)
        cb.addWidget(self.clean_go)
        more = QPushButton("Részletek")
        more.clicked.connect(lambda: ctrl.show_window(ctrl.window.clean_index))
        cb.addWidget(more)
        cb.addStretch(1)
        self.c_clean.lay.addLayout(cb)

        self.low_grid = QGridLayout()
        self.low_grid.setSpacing(14)
        lay.addLayout(self.low_grid)
        lay.addStretch(1)

        self.setStyleSheet(home_style(ctrl.opt("glass", True)))

        # időzítők: gépadatok 2 mp-enként, de csak amíg a Kezdőlap látszik
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.alert_timer = QTimer(self)               # figyelmeztetések a háttérben is (1 perc)
        self.alert_timer.timeout.connect(self.check_alerts)
        self.alert_timer.start(60000)
        self.fetcher = WeatherFetcher(ctrl.settings, self)
        self.fetcher.done.connect(self._weather_done)
        self.w_timer = QTimer(self)
        self.w_timer.timeout.connect(self.refresh_weather)
        self.w_timer.start(30 * 60 * 1000)
        self.updates, self.upd_err, self.upd_busy = None, "", False
        self.upd_bridge = _UpdBridge()
        self.upd_bridge.done.connect(self._updates_done)
        self.u_timer = QTimer(self)
        self.u_timer.timeout.connect(self.check_updates)
        self.u_timer.start(2 * 60 * 60 * 1000)                # kétóránként
        QTimer.singleShot(8000, self.check_updates)           # induláskor kis késéssel
        history_bus().changed.connect(self.refresh_history)
        self.cal_timer = QTimer(self)
        self.cal_timer.timeout.connect(self.cal_fetcher.fetch)
        self.cal_timer.start(15 * 60 * 1000)                   # Google Naptár: 15 percenként
        self.alert_timer.timeout.connect(self.check_reminders)  # emlékeztetők: percenként
        QTimer.singleShot(3000, self.cal_fetcher.fetch)

        # régebbi verzióról jövőknek: ha még nincs elmentett város, a legutóbb mutatott marad
        st = ctrl.settings
        if not st.contains("weather/city") and self.fetcher.cached():
            st.setValue("weather/city", self.fetcher.cached().get("place", ""))
        cached = self.fetcher.cached()
        if not self.city():
            self.w_place.setText("Időjárás")
            self.w_desc.setText("Add meg a városodat: ⚙ Beállítások → Kezdőlap")
        elif cached:
            self._show_weather(cached)
        else:
            self.w_place.setText(self.city())
            self.w_desc.setText("Időjárás betöltése…")
        self.refresh_weather()
        self.refresh_history()
        self.refresh_calendar()
        self.rebuild_disks(force=True)
        self._reflow()
        self.tick()

    # --- segédek
    def _muted(self, text) -> QLabel:
        lbl = QLabel(text)
        lbl.setProperty("muted", True)
        return lbl

    def city(self) -> str:
        return str(self.ctrl.settings.value("weather/city", "") or "")

    def apply_style(self, glass: bool):
        self.setStyleSheet(home_style(glass))
        if hasattr(self, "days"):
            for d in self.days:
                d.update()

    def _set_upd_warn(self, on: bool):
        self.upd.setProperty("warn", on)
        self.upd.style().unpolish(self.upd)
        self.upd.style().polish(self.upd)

    def _place(self, grid, widgets, min_w):
        while grid.count():
            grid.takeAt(0)
        cols = max(1, min(len(widgets), (self.width() - 52 + 14) // (min_w + 14))) if widgets else 1
        for i, w in enumerate(widgets):
            grid.addWidget(w, i // cols, i % cols)
        for c in range(8):
            grid.setColumnStretch(c, 1 if c < cols else 0)

    def _reflow(self):
        n = len(getattr(self, "periph_last", []))
        compact = self.width() < 1100 or n > 3
        for d in getattr(self, "periph_last", []):
            if d["name"] in self.periph_chips:
                chip = self.periph_chips[d["name"]]
                chip.set(d, compact)
                chip.setVisible(self.width() > 640 + 110 * n)       # nagyon keskeny ablakban elrejti
        self._place(self.top_grid, [self.weather, self.c_cal], 520)
        self.weather.setMinimumHeight(300)
        self.c_cal.setMinimumHeight(300)
        self._place(self.hw_grid, self.hw_cards, 230)
        self._place(self.disk_grid, self.disk_cards, 280)
        first = self.c_phone if self.phone_id else self.c_hist
        (self.c_hist if self.phone_id else self.c_phone).hide()
        first.show()
        self._place(self.low_grid, [first, self.c_devs, self.c_upd, self.c_clean]
                    + ([self.c_rgb] if self.c_rgb is not None else []), 280)
        wide = self.weather.width() > 470
        for i, d in enumerate(self.days):
            d.setVisible(wide or i < 5)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._reflow()

    def showEvent(self, e):
        super().showEvent(e)
        self.tick()
        self.timer.start(2000)
        if not self.fetcher.cached() or time.time() - (self.fetcher.cached() or {}).get("fetched", 0) > 1800:
            self.refresh_weather()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.timer.stop()

    # --- frissítés
    def tick(self):
        now = datetime.now()
        name = str(self.ctrl.settings.value("home/name", "") or "") or user_first_name()
        self.hello.setText(f"{greeting(now.hour)}{', ' + name if name else ''}!")
        week = now.isocalendar()[1]
        self.date.setText(f"{HU_DAYS[now.weekday()].capitalize()}, {HU_MONTHS[now.month - 1]} "
                          f"{now.day}. · {week}. hét · {now:%H:%M}")

        c = self.cpu.sample()
        if c is not None:
            self.cpu_line.push(c)
            self.cpu_big.setText(f"{c:.0f}%")
        t = cpu_temp()
        self.c_cpu.side.setText(f"{t:.0f} °C" if t else "")

        if self.gpu.vendor:
            g = self.gpu.sample()
            if g["load"] is not None:
                self.gpu_line.push(g["load"])
                lbl = "" if self.gpu.load_label == "terhelés" else \
                    " <span style='font-size:14px;font-weight:400'>órajel</span>"
                self.gpu_big.setText(f"{g['load']:.0f}%{lbl}")
            else:
                self.gpu_big.setText("–")
            self.c_gpu.side.setText(f"{g['temp']:.0f} °C" if g["temp"] else "")
            if self.gpu.name and self.gpu_name.text() != self.gpu.name:
                self.gpu_name.setText(self.gpu.name)      # az nvidia-smi később adja meg a pontos nevet
            if g["vram_total"]:
                self.c_gpu.title.setToolTip(f"Videómemória: {human_size(g['vram_used'] or 0)} / "
                                            f"{human_size(g['vram_total'])}")

        total, used, cache = memory()
        if total:
            self.mem_total.setText(f"{human_size(total)} összesen")
            self.mem_big.setText(f"{human_size(used)}")
            rt = ram_temps()
            pct = f"{100 * used / total:.0f}%"
            self.c_mem.side.setText(f"{pct} · {max(rt):.0f} °C" if rt else pct)
            self.c_mem.side.setToolTip(
                "Modulonként: " + ", ".join(f"{t:.0f} °C" for t in rt) if rt else
                "A memória hőfoka nem olvasható. DDR5 esetén:  sudo modprobe spd5118")
            self.mem_bar.set(used / total, cache / total)

        n = self.net.sample()
        self.c_net.title.setText(f"<b>{iface_label(self.net.iface)}</b>")
        self.c_net.side.setText(iface_ipv4(self.net.iface) or "" if self.net.iface else "nincs kapcsolat")
        if n is not None:
            down, up = n
            self.net_line.push(down)
            self.net_big.setText(f"{human_rate(down)} <span style='font-size:14px;font-weight:400'>"
                                 f"↓ · {human_rate(up)} ↑</span>")

        self.rebuild_disks()
        temps = nvme_temps()
        for dc in self.disk_cards:
            dc.refresh(temps)
        self.refresh_devices()

    def rebuild_disks(self, force=False):
        drives = [d for d in mounted_drives() if d.key != HOME_KEY]
        sig = [(d.key, d.label) for d in drives]
        if sig == self.disk_sig and not force:
            return
        self.disk_sig = sig
        for dc in self.disk_cards:
            dc.deleteLater()
        self.disk_cards = [DiskCard(self, d) for d in drives]
        temps = nvme_temps()
        for dc in self.disk_cards:
            dc.refresh(temps)
        self._reflow()

    def open_drive(self, drive):
        w = self.ctrl.window
        for i, d in w.drive_ids.items():
            if d.key == drive.key:
                w.select(i)
                return
        w.files_page.open_drive(drive)          # nincs a sávban: akkor is megnyitja
        w.stack.setCurrentIndex(w.files_index)
        for b in w.group.buttons():
            b.setChecked(False)

    def refresh_phone(self):
        """Csatlakozott telefon (KDE Connect) – 10 mp-enként; ha van, a „Legutóbbi átvitelek” helyére kerül."""
        self.kdc_tick = (self.kdc_tick + 1) % 5
        if self.kdc_tick != 1:
            return
        devs = self.ctrl.kdc.devices()
        had = self.phone_id is not None
        if not devs:
            self.phone_id = None
            if had:
                self._reflow()
            return
        d = devs[0]
        self.phone_id = d["id"]
        self.c_phone.title.setText(f"<b>{d['name']}</b>")
        pm = lucide_pixmap("tablet" if d.get("type") == "tablet" else "smartphone", 18, "#5D6166", 2)
        if pm is not None and self.c_phone.lay.itemAt(0) and self.c_phone.lay.itemAt(0).layout():
            ic = self.c_phone.lay.itemAt(0).layout().itemAt(0).widget()
            if isinstance(ic, QLabel):
                ic.setPixmap(pm)
        self.phone_status.set(d)
        if not had:
            self._reflow()

    def _phone_send(self):
        if not self.phone_id:
            return
        paths, _ = QFileDialog.getOpenFileNames(self.window(), "Fájlok küldése a telefonra",
                                                os.path.expanduser("~"))
        if paths:
            self.ctrl.kdc.share(self.phone_id, paths)

    def refresh_devices(self):
        self.refresh_phone()
        core = self.ctrl.ls_core
        devs = sorted(core.devices.values(), key=lambda d: d.alias.lower()) if core else []
        sig = (core is not None, [(d.fingerprint, d.alias) for d in devs])
        if sig == self.dev_sig:
            return
        self.dev_sig = sig
        while self.dev_row.count():
            it = self.dev_row.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for d in devs[:6]:
            self.dev_row.addWidget(DeviceChip(self.ctrl, d))
        self.dev_row.addStretch(1)
        self.dev_empty.setVisible(not devs)
        self.dev_empty.setText("A Közeli eszközök ki van kapcsolva (Beállítások)." if core is None else
                               "Most nincs látható eszköz. Nyisd meg a LocalSendet a telefonon.")

    def refresh_history(self):
        self.hist_list.clear()
        items = load_history()[:6]
        for h in items:
            arrow = "download" if h.get("dir") == "in" else "upload"
            color = "#1E8449" if h.get("dir") == "in" else "#1D6FA5"
            when = datetime.fromtimestamp(h.get("t", 0))
            day = "ma" if when.date() == datetime.now().date() else f"{when:%m.%d.}"
            way = "←" if h.get("dir") == "in" else "→"
            it = QListWidgetItem(lucide_icon(arrow, color), f"{h.get('name')}   {way} {h.get('peer')} · {day} {when:%H:%M}")
            it.setData(Qt.ItemDataRole.UserRole, h.get("path", ""))
            it.setToolTip(h.get("path", ""))
            self.hist_list.addItem(it)
        self.hist_list.setVisible(bool(items))
        self.hist_empty.setVisible(not items)

    def _open_hist(self, item):
        path = item.data(Qt.ItemDataRole.UserRole)
        if path and os.path.exists(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        else:
            QMessageBox.information(self, APP_NAME, "Ez a fájl már nincs meg ezen a helyen.")

    def _hist_menu(self, pos):
        item = self.hist_list.itemAt(pos)
        if not item:
            return
        path = item.data(Qt.ItemDataRole.UserRole)
        m = QMenu(self)
        m.addAction("Megnyitás", lambda: self._open_hist(item))
        m.addAction("Mappa megnyitása",
                    lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path) or save_dir())))
        m.exec(self.hist_list.viewport().mapToGlobal(pos))

    # --- naptár
    def all_events(self):
        return sorted(self.cal_events + local_reminders(self.ctrl.settings), key=ev_sort_key)

    def refresh_calendar(self):
        marks = {}
        for e in self.all_events():
            g, l_ = marks.get(ev_date(e), (False, False))
            marks[ev_date(e)] = (g or e.get("src") != "local", l_ or e.get("src") == "local")
        self.month.set_marks(marks)
        self.refresh_calendar_list()

    def refresh_calendar_list(self):
        sel = self.month.selected
        today = _dt_date.today()
        start = sel if sel != today else today
        now = datetime.now()
        items = [e for e in self.all_events() if ev_date(e) >= start and not (
            ev_date(e) == today and not e.get("allday") and isinstance(e["start"], datetime)
            and e["start"] < now - _dt_td(hours=1))][:12]
        self.cal_head.setText("<b>Emlékeztetők</b>" if sel == today else f"<b>{day_label(sel)}-től</b>")
        self.cal_list.clear()
        last_day = None
        for e in items:
            d = ev_date(e)
            if d != last_day:
                hdr = QListWidgetItem(day_label(d))
                f = hdr.font()
                f.setBold(True)
                hdr.setFont(f)
                hdr.setFlags(Qt.ItemFlag.ItemIsEnabled)          # nem jelölhető ki, de nem is szürke
                self.cal_list.addItem(hdr)
                last_day = d
            when = "" if e.get("allday") else f"{e['start']:%H:%M}  "
            it = QListWidgetItem(lucide_icon("bell" if e.get("src") == "local" else "calendar",
                                             "#E67E22" if e.get("src") == "local" else "#3D8BD9"),
                                 f"{when}{e['title']}")
            it.setData(Qt.ItemDataRole.UserRole, e)
            if e.get("where"):
                it.setToolTip(e["where"])
            self.cal_list.addItem(it)
        if not items:
            it = QListWidgetItem("Nincs közelgő esemény.")
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.cal_list.addItem(it)
        if self.cal_err:
            self.cal_status.setText(f"⚠ Google Naptár: {self.cal_err}")
        elif not self.cal_fetcher.urls():
            self.cal_status.setText("Google Naptár: ⚙ Beállítások → Kezdőlap")
        else:
            self.cal_status.setText("")

    def _cal_done(self, events, err):
        if events is not None:
            self.cal_events = events
        self.cal_err = err if events is None else ""
        self.refresh_calendar()

    def add_reminder(self, day):
        dlg = ReminderDialog(day, self.window())
        if dlg.exec() == QDialog.DialogCode.Accepted:
            ev = local_reminders(self.ctrl.settings) + [dlg.event_data()]
            save_local_reminders(self.ctrl.settings, ev)
            self.refresh_calendar()

    def _cal_menu(self, pos):
        it = self.cal_list.itemAt(pos)
        e = it.data(Qt.ItemDataRole.UserRole) if it else None
        if not e:
            return
        m = QMenu(self)
        if e.get("src") == "local":
            m.addAction("Emlékeztető törlése", lambda: self._del_reminder(e))
        else:
            a = m.addAction("Google Naptár eseménye (itt csak olvasható)")
            a.setEnabled(False)
        m.exec(self.cal_list.viewport().mapToGlobal(pos))

    def _del_reminder(self, e):
        keep = [x for x in local_reminders(self.ctrl.settings) if x.get("id") != e.get("id")]
        save_local_reminders(self.ctrl.settings, keep)
        self.refresh_calendar()

    def check_reminders(self):
        """Értesítés N perccel az esemény előtt; egész napos eseményről reggel 7 után egyszer."""
        mins = int(self.ctrl.settings.value("cal/notify", 10) or 0)
        if not mins:
            return
        now = datetime.now()
        for e in self.all_events():
            key = f"{e.get('src')}|{e.get('uid') or e.get('id')}|{e['start']}"
            if key in self.cal_notified:
                continue
            if e.get("allday"):
                due = ev_date(e) == now.date() and now.hour >= 7
                body = "Ma"
            else:
                left = (e["start"] - now).total_seconds() / 60
                due = 0 <= left <= mins
                body = f"{e['start']:%H:%M}" + (f" · {e['where']}" if e.get("where") else "")
            if due:
                self.cal_notified.add(key)
                title = e["title"] if not self.ctrl.locked else "Esemény"
                self.ctrl._notify(f"🔔 {title}", body, self.ctrl.app_icon, 10000)
        self.refresh_calendar_list()

    # --- időjárás
    def refresh_weather(self):
        self.fetcher.fetch(self.city())

    def _weather_done(self, data, err):
        if data:
            self._show_weather(data)
        elif err and not self.fetcher.cached():
            self.w_place.setText(self.city())
            self.w_desc.setText(f"⚠ {err}")

    def _show_weather(self, data):
        self.w_icon.setPixmap(weather_pixmap(data.get("kind", "cloudy"), data.get("night"), 84))
        self.w_place.setText(data.get("place", ""))
        self.w_temp.setText(fmt_temp(data.get("temp")))
        self.w_desc.setText(f"{data.get('desc', '')} · szél {fmt_wind(data.get('wind'))}")
        for i, w in enumerate(self.days):
            days = data.get("days") or []
            w.set(days[i] if i < len(days) else None, i == 0)

    # --- külső eszközök akkuja
    def refresh_periph(self):
        try:
            devs = peripheral_batteries()
        except Exception:                                   # noqa: BLE001 – a Kezdőlap ettől ne álljon le
            devs = []
        self.periph_last = devs
        names = [d["name"] for d in devs]
        for n in list(self.periph_chips):
            if n not in names:
                self.periph_chips.pop(n).deleteLater()
        compact = self.width() < 1100 or len(devs) > 3
        for d in devs:
            chip = self.periph_chips.get(d["name"])
            if chip is None:
                chip = self.periph_chips[d["name"]] = PeriphChip()
                self.periph_row.addWidget(chip, 0, Qt.AlignmentFlag.AlignVCenter)
            chip.set(d, compact)
            chip.setVisible(self.width() > 640 + 110 * len(devs))
            # lemerülőben: egyszer szól (újra, ha közben fel lett töltve)
            key = "periph:" + d["name"]
            if d["pct"] <= 15 and not d.get("charging"):
                if key not in _LOW_WARNED:
                    _LOW_WARNED.add(key)
                    self.ctrl._notify(f"{d['name']}: {d['pct']}%", "Lemerülőben az akku – tedd töltőre!",
                                      self.ctrl.app_icon, 8000)
            elif d["pct"] > 20 or d.get("charging"):
                _LOW_WARNED.discard(key)

    # --- gép: zárolás, kijelentkezés, újraindítás, leállítás
    POWER_ASK = {
        "lock": "Tényleg zárolod a képernyőt?",
        "logout": "Tényleg kijelentkezel?\nA nem mentett munkák elveszhetnek.",
        "reboot": "Tényleg újraindítod a gépet?\nA nem mentett munkák elveszhetnek.",
        "shutdown": "Tényleg leállítod a gépet?\nA nem mentett munkák elveszhetnek.",
    }

    def _power(self, action):
        if not confirm(self.window(), self.POWER_ASK[action]):
            return
        if not power_action(action):
            QMessageBox.warning(self.window(), APP_NAME, "Ezt most nem sikerült végrehajtani.")

    # --- tisztítás kártya
    def attach_cleaner(self, cleaner):
        self.cleaner = cleaner
        cleaner.measured.connect(self._clean_measured)
        cleaner.cleaned.connect(lambda freed, err: self.clean_info.setText(
            f"✅ {human_size(freed)} szabadult fel." + (f" ⚠ {err}" if err and err != "nopkexec" else "")))

    def _clean_measured(self, items):
        page = getattr(self.ctrl.window, "clean_page", None)
        keys = page.keys() if page is not None and page.checks else {i["key"] for i in items if i["default"]}
        self.clean_big.setText(human_size(self.cleaner.total(keys)))
        top = sorted((i for i in items if i["key"] in keys and i["size"]), key=lambda i: -i["size"])[:3]
        self.clean_info.setText(" · ".join(f"{i['name']} {human_size(i['size'])}" for i in top)
                                or "Nincs mit takarítani. ✨")

    def _quick_clean(self):
        page = getattr(self.ctrl.window, "clean_page", None)
        if page is None or self.cleaner is None:
            return
        if not self.cleaner.items:
            self.cleaner.measure()
            return
        keys = page.keys() if page.checks else {i["key"] for i in self.cleaner.items if i["default"]}
        page.run(keys)

    # --- rendszerfrissítések
    def check_updates(self):
        if self.upd_busy or not self.ctrl.opt("check_updates", True):
            if not self.ctrl.opt("check_updates", True):
                self.upd.hide()
            return
        self.upd.show()
        self.upd_busy = True
        threading.Thread(target=lambda: self.upd_bridge.emit(*check_updates()), daemon=True).start()

    def _fill_update_card(self, pkgs, err):
        self.upd_list.clear()
        if err and not pkgs:
            self.c_upd.side.setText("")
            self.upd_status.setText(f"⚠ {err}")
        elif pkgs:
            self.c_upd.side.setText(f"{len(pkgs)} db")
            self.upd_status.setText("Ezekhez van újabb verzió:")
            for line in pkgs:
                if line.startswith("flatpak: "):
                    text, icon = line[9:] + "   (Flatpak)", "layout-grid"
                else:
                    parts = line.split()
                    text = (f"{parts[0]}   {parts[1]} → {parts[-1]}"
                            if len(parts) >= 4 and parts[2] == "->" else line)
                    icon = "download"
                self.upd_list.addItem(QListWidgetItem(lucide_icon(icon, "#C0571F", 32), text))
        else:
            self.c_upd.side.setText("")
            self.upd_status.setText("✓ A rendszer naprakész.")
        self.upd_list.setVisible(bool(pkgs))
        self.upd_go.setVisible(bool(pkgs))

    def _recheck(self):
        self.upd_status.setText("Ellenőrzés…")
        self.upd.setText("· frissítések ellenőrzése…")
        self.check_updates()

    def run_update(self):
        if open_terminal(update_command()):
            self.upd_status.setText("A frissítés a terminálban fut. Utána a lista magától frissül.")
            QTimer.singleShot(5 * 60 * 1000, self.check_updates)
        else:
            QMessageBox.warning(self.window(), APP_NAME,
                                f"Nem találtam terminált. Futtasd kézzel:\n{update_command()}")

    def _updates_done(self, pkgs, err):
        self.upd_busy = False
        self.updates, self.upd_err = pkgs, err
        self._fill_update_card(pkgs, err)
        if err and not pkgs:
            self._set_upd_warn(False)
            self.upd.setText("· frissítések: nem sikerült ellenőrizni")
            self.upd.setToolTip(err)
        elif pkgs:
            self.upd.setText(f"· {len(pkgs)} frissítés elérhető")
            self._set_upd_warn(True)
            self.upd.setToolTip("Kattints a részletekért")
        else:
            self._set_upd_warn(False)
            self.upd.setText("· a rendszer naprakész")
            self.upd.setToolTip("")

    def show_updates(self):
        """A dátum melletti feliratra kattintva: a Frissítések kártyára ugrik."""
        if self.updates is None:
            self._recheck()
        self.c_upd.setFocus()
        sa = self.findChild(QScrollArea)
        if sa is not None:
            sa.ensureWidgetVisible(self.c_upd)

    # --- figyelmeztetések (asztali értesítés)
    def check_alerts(self):
        if not self.ctrl.opt("alerts", True):
            return
        temps = nvme_temps()
        for d in mounted_drives():
            try:
                st = os.statvfs(d.path)
            except OSError:
                continue
            if not st.f_blocks:
                continue
            key = f"free:{d.key}"
            low = st.f_bavail / st.f_blocks < 0.10
            if low and key not in self.alerted:
                self.alerted.add(key)
                self.ctrl._notify("Kevés a szabad hely",
                                  f"{d.label}: már csak {human_size(st.f_bavail * st.f_frsize)} szabad.",
                                  self.ctrl.app_icon, 8000)
            elif not low:
                self.alerted.discard(key)
        for ctrl_name, (t, model) in temps.items():
            key = f"temp:{ctrl_name}"
            if t >= 70 and key not in self.alerted:
                self.alerted.add(key)
                self.ctrl._notify("Melegszik egy meghajtó", f"{model}: {t:.0f} °C", self.ctrl.app_icon, 8000)
            elif t < 65:
                self.alerted.discard(key)


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
