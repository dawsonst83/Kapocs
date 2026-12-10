"""Kezdőlap – építőelemek: stílus, kártyakeret, grafikonok, akkujelzők, eszközgombok."""
from .idojaras import *  # noqa: F401,F403
from .naptar import *  # noqa: F401,F403
from .kdeconnect import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .lemezallapot import nvme_health, detail_text, GOOD, WARN, BAD  # noqa: F401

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


WIFI_COLOR = "#8E44AD"               # wifin (telefonnal, közeli géppel) zajló átvitelek ikonja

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
    """Egy közeli eszköz: kattintásra a Fájlküldés wifin oldal, ráhúzott fájlt azonnal küld."""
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


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
