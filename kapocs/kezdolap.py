"""Kezdőlap: köszönés és dátum, időjárás, gépterhelés (CPU, GPU, memória, hálózat),
tárolók (pendrive is, kiadás gombbal), legutóbbi átvitelek, elérhető eszközök, Messenger."""
from .idojaras import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403

import pwd as _pwd
from PyQt6.QtCore import QRectF as _QRectF
from PyQt6.QtWidgets import QGridLayout, QSizePolicy

HU_DAYS = ("hétfő", "kedd", "szerda", "csütörtök", "péntek", "szombat", "vasárnap")
HU_MONTHS = ("január", "február", "március", "április", "május", "június", "július",
             "augusztus", "szeptember", "október", "november", "december")
HISTORY_LEN = 60                     # ennyi mérés látszik a grafikonokon (2 mp-enként = 2 perc)
MUTED = "color: #50565E;"          # üveg háttéren is jól olvasható szürke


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


def home_style(glass: bool) -> str:
    bg = "rgba(255,255,255,150)" if glass else "palette(base)"
    border = "rgba(255,255,255,200)" if glass else "rgba(0,0,0,30)"
    return (f"QFrame#hcard {{ background: {bg}; border: 1px solid {border}; border-radius: 14px; }}"
            "QFrame#hcard QLabel { background: transparent; }")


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
            self.side.setStyleSheet(MUTED)
            head.addWidget(self.side)
            self.lay.addLayout(head)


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


def big_label(color="#1D6FA5") -> QLabel:
    lbl = QLabel()
    lbl.setTextFormat(Qt.TextFormat.RichText)
    f = lbl.font()
    f.setPixelSize(28)
    f.setBold(True)
    lbl.setFont(f)
    lbl.setStyleSheet(f"color: {color};")
    return lbl


class DayWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.d, self.today = None, False
        self.setMinimumSize(58, 118)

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
            p.setBrush(QColor(255, 255, 255, 150))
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
            p.setPen(QColor("#2471A3"))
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
        self.setToolTip(f"{dev.alias} – {dev.describe()}\nHúzz rá fájlt vagy mappát a küldéshez.")
        self.setAutoRaise(True)
        self.setFixedWidth(104)
        self.clicked.connect(lambda: ctrl.show_window(ctrl.window.nearby_index))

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
        self.model.setStyleSheet(MUTED)
        col.addWidget(self.model)
        self.free = QLabel()
        col.addWidget(self.free)
        self.temp = QLabel()
        self.temp.setStyleSheet(MUTED)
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
        self.date.setStyleSheet(MUTED)
        drow.addWidget(self.date)
        self.upd = QPushButton("· frissítések ellenőrzése…")
        self.upd.setFlat(True)
        self.upd.setCursor(Qt.CursorShape.PointingHandCursor)
        self.upd.setStyleSheet("QPushButton { border: 0; padding: 0; text-align: left; "
                               "color: palette(placeholder-text); } QPushButton:hover { text-decoration: underline; }")
        self.upd.clicked.connect(self.show_updates)
        drow.addWidget(self.upd)
        drow.addStretch(1)
        col.addLayout(drow)
        head.addLayout(col, 1)
        self.host = QLabel("Created by Pezo")
        self.host.setStyleSheet(MUTED)
        self.host.setToolTip(f"Gép: {socket.gethostname().split('.')[0]}")
        head.addWidget(self.host, 0, Qt.AlignmentFlag.AlignBottom)
        lay.addLayout(head)

        # --- időjárás
        self.weather = HCard()
        wrow = QHBoxLayout()
        wrow.setSpacing(20)
        self.w_icon = QLabel()
        self.w_icon.setFixedSize(84, 84)
        wrow.addWidget(self.w_icon)
        wcol = QVBoxLayout()
        wcol.setSpacing(0)
        self.w_place = QLabel()
        self.w_place.setStyleSheet(MUTED)
        wcol.addWidget(self.w_place)
        self.w_temp = QLabel()
        f = self.w_temp.font()
        f.setPixelSize(42)
        f.setBold(True)
        self.w_temp.setFont(f)
        wcol.addWidget(self.w_temp)
        self.w_desc = QLabel()
        self.w_desc.setStyleSheet(MUTED)
        wcol.addWidget(self.w_desc)
        wrow.addLayout(wcol)
        wrow.addSpacing(10)
        self.days = [DayWidget() for _ in range(7)]
        for d in self.days:
            wrow.addWidget(d, 1)
        self.weather.lay.addLayout(wrow)
        lay.addWidget(self.weather)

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
        self.gpu_big = big_label("#1E8449")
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
        legend.setStyleSheet(MUTED)
        self.c_mem.lay.addWidget(legend)
        self.c_mem.lay.addStretch(1)

        self.c_net = HCard("Hálózat", "wifi")
        self.net_sub = self._muted("Le / fel")
        self.c_net.lay.addWidget(self.net_sub)
        self.net_big = big_label("#B03A7A")
        self.c_net.lay.addWidget(self.net_big)
        self.net_line = Sparkline("#C2448A")
        self.c_net.lay.addWidget(self.net_line)

        self.hw_cards = [self.c_cpu] + ([self.c_gpu] if self.gpu.vendor else []) + [self.c_mem, self.c_net]
        self.c_gpu.setVisible(bool(self.gpu.vendor))
        self.hw_grid = QGridLayout()
        self.hw_grid.setSpacing(14)
        lay.addLayout(self.hw_grid)

        # --- tárolók
        t = QLabel("<b>Tárolók</b>")
        lay.addWidget(t)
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

        self.c_devs = HCard("Elérhető eszközök", "radio")
        hint = self._muted("Húzz egy fájlt az eszközre, és máris küldi.")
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
        self.rebuild_disks(force=True)
        self._reflow()
        self.tick()

    # --- segédek
    def _muted(self, text) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(MUTED)
        return lbl

    def city(self) -> str:
        return str(self.ctrl.settings.value("weather/city", "") or "")

    def apply_style(self, glass: bool):
        self.setStyleSheet(home_style(glass))

    def _place(self, grid, widgets, min_w):
        while grid.count():
            grid.takeAt(0)
        cols = max(1, min(len(widgets), (self.width() - 52 + 14) // (min_w + 14))) if widgets else 1
        for i, w in enumerate(widgets):
            grid.addWidget(w, i // cols, i % cols)
        for c in range(8):
            grid.setColumnStretch(c, 1 if c < cols else 0)

    def _reflow(self):
        self._place(self.hw_grid, self.hw_cards, 230)
        self._place(self.disk_grid, self.disk_cards, 280)
        self._place(self.low_grid, [self.c_hist, self.c_devs, self.c_upd], 280)
        compact = self.width() < 900
        for i, d in enumerate(self.days):
            d.setVisible(not compact or i < 4)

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

    def refresh_devices(self):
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
            self.upd.setText("· frissítések: nem sikerült ellenőrizni")
            self.upd.setToolTip(err)
        elif pkgs:
            self.upd.setText(f"· {len(pkgs)} frissítés elérhető")
            self.upd.setStyleSheet(self.upd.styleSheet().replace("color: palette(placeholder-text)", "color: #C0571F"))
            self.upd.setToolTip("Kattints a részletekért")
        else:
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
