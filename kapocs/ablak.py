"""A főablak: bal oldali sáv és az oldalak."""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .messenger import *  # noqa: F401,F403
from .localsend import *  # noqa: F401,F403
from .tavoli import *  # noqa: F401,F403
from .kozeli import *  # noqa: F401,F403
from .fajlkezelo import *  # noqa: F401,F403
from .beallitasok import *  # noqa: F401,F403
from .rendszer import *  # noqa: F401,F403
from .idojaras import *  # noqa: F401,F403
from .kezdolap import *  # noqa: F401,F403
from .kezdolap_elemek import GlassFrame, home_style
from .csevego_uveg import ChatGlass
from .atvitel_stilus import _GLASS, restyle, send_style, themed, translate
from .kulso_meghajtok import DiskEvents, ExternalVolumes, sidebar_drives
from .lathatosag import Lathatosag
from .meghajtovalaszto import DrivesButton
from .kezdolap_web import WebCard
from .utkozes import transfer
from .atvitel import TransferTab
from .kezdolap_gyors import QUICK_ACTIONS_KEY, launch_quick_action, quick_action_icon, web_action
from .zar import *  # noqa: F401,F403
from .telefon import *  # noqa: F401,F403
from .tisztitas import *  # noqa: F401,F403
from .letoltes import *  # noqa: F401,F403
from .programok import *  # noqa: F401,F403
from .ftp_oldal import FtpPage, ftp_drives, FTP_COLOR  # noqa: F401
from .router import RouterPage, ROUTER_COLOR  # noqa: F401
from .porszivo_oldal import VacuumPage
from .ebresztes import mac_for  # noqa: F401

from . import felulet
from PyQt6.QtGui import QLinearGradient, QRadialGradient as _QRadialGradient
from PyQt6.QtCore import QPointF as _QPointF
from PyQt6.QtCore import QVariantAnimation, QEasingCurve, QEvent
from PyQt6.QtGui import QImageReader, QPalette
from weakref import WeakSet

from . import csillogas, elokeszites, webikonok
from .memoria import Tidy
from .nyelv import tr

from PyQt6 import sip

SIDE_NARROW = 58        # a bal sáv szélessége (csak ikonok)
SIDE_WIDE = 230         # kicsúszva (ikon + név)


# ================================================================ üveg háttér
def _resolve_image(path):
    if path.startswith("file://"):
        path = QUrl(path).toLocalFile()
    if os.path.isfile(path):
        return path
    if os.path.isdir(path):                          # KDE háttérkép-csomag: a legnagyobb kép
        imgs = sorted(glob_images(os.path.join(path, "contents", "images")),
                      key=lambda p: os.path.getsize(p), reverse=True)
        if imgs:
            return imgs[0]
    return None


def kde_wallpaper():
    """Az asztalon ÉPPEN látható háttérkép. Először magától a Plasmától kérdezi meg
    (qdbus), különben a beállításfájlból az első képernyő asztalát keresi meg."""
    script = ('var d=desktops();for(var i=0;i<d.length;i++){if(d[i].screen==0){'
              'd[i].currentConfigGroup=["Wallpaper","org.kde.image","General"];'
              'print(d[i].readConfig("Image"));break;}}')
    for q in ("qdbus6", "qdbus", "qdbus-qt6"):
        if shutil.which(q):
            try:
                out = subprocess.run([q, "org.kde.plasmashell", "/PlasmaShell",
                                      "org.kde.PlasmaShell.evaluateScript", script],
                                     capture_output=True, text=True, timeout=4).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                out = ""
            found = _resolve_image(out.splitlines()[-1].strip()) if out else None
            if found:
                return found
            break
    cfg = csillogas.plasma_config()
    try:
        with open(cfg, encoding="utf-8", errors="ignore") as f:
            text = f.read()
    except OSError:
        return None
    # szakaszok: [Containments][N] … lastScreen=0, és [Containments][N][Wallpaper][org.kde.image][General] Image=
    screen_of, image_of = {}, {}
    for m in re.finditer(r"^\[Containments\]\[(\d+)\]([^\n]*)\n(.*?)(?=^\[|\Z)", text, re.M | re.S):
        cid, rest, body = m.group(1), m.group(2), m.group(3)
        if rest == "":
            sm = re.search(r"^lastScreen=(\d+)", body, re.M)
            if sm and "plugin=org.kde.plasma.folder" in body or sm and "plugin=org.kde.desktopcontainment" in body:
                screen_of[cid] = int(sm.group(1))
        elif rest == "[Wallpaper][org.kde.image][General]":
            im = re.search(r"^Image=(.+)$", body, re.M)
            if im:
                image_of[cid] = im.group(1).strip()
    for cid in sorted(image_of, key=lambda c: (screen_of.get(c, 99), -int(c))):
        found = _resolve_image(image_of[cid])
        if found:
            return found
    return None


def glob_images(folder):
    try:
        return [os.path.join(folder, n) for n in os.listdir(folder)
                if n.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))]
    except OSError:
        return []


def background_blur(settings, mode: str) -> bool:
    """Elmosva látszik-e a háttérkép. Amíg nincs beállítva: a saját kép éles, az asztali elmosott."""
    return settings.value("glass/blur", mode != "image", type=bool)


class GlassCentral(QWidget):
    """A főablak háttere üveg módban: a háttérkép élesen vagy erősen elmosva, vékony fátyollal.
    Kép nélkül lágy színfoltok. Kikapcsolva a rendszer szokásos háttere látszik."""
    KEEP = 15000                             # ezredmásodperc: az utolsó használat után ennyi ideig marad bent az eredeti

    def __init__(self, parent=None):
        super().__init__(parent)
        self.enabled = False
        self.path, self._source = "", None
        self.blur = True
        self.cache = None
        self.drop = QTimer(self, singleShot=True, interval=self.KEEP)
        self.drop.timeout.connect(self._drop_source)

    @property
    def source(self):
        """Az eredeti kép; None, ha nincs. Csak újrarajzoláskor kell, ezért használat után elengedi, és ha megint
        szükség van rá, újra beolvassa: egy képernyőnyi kép kb. 20 MB."""
        if self._source is None and self.path:
            reader = QImageReader(self.path)
            reader.setAutoTransform(True)                    # a telefonos fotó ne feküdjön az oldalán
            picture = QPixmap.fromImage(reader.read())
            if picture.isNull():
                self.path = ""
            else:
                self._source = picture
        if self._source is not None:
            self.drop.start()
        return self._source

    def _drop_source(self):
        self._source = None
        if not self._shows_background():
            self.cache = None

    def _shows_background(self) -> bool:
        """Látszik-e a kész háttér. Átlátszó asztali Kezdőlapon nem (asztali_uveg.py)."""
        return self.enabled

    def configure(self, enabled: bool, mode: str = "theme", theme: str = DEFAULT_THEME, image: str = "",
                  blur: bool = True):
        self.enabled = enabled
        self.blur = blur
        self.path, self._source = "", None
        self.theme = theme if theme in BG_THEMES else DEFAULT_THEME
        if enabled and mode in ("wallpaper", "image"):
            path = image if mode == "image" else elokeszites.take("hatterkep", kde_wallpaper)
            if path and os.path.isfile(path):
                self.path = path
        self.cache = None
        self.update()

    def background(self):
        """A kész háttér. Csak méret-, nagyítás- vagy beállításváltozáskor rajzolja újra."""
        key = (self.width(), self.height(), self.devicePixelRatioF())
        if self.cache is None or self.cache_key != key:
            self.cache, self.cache_key = self._render(), key
        return self.cache

    def _render_sharp(self):
        """A kép élesen, arányosan kitöltve, a képernyő valódi felbontásában; a széle középről vágva."""
        ratio = self.devicePixelRatioF()
        w, h = max(1, round(self.width() * ratio)), max(1, round(self.height() * ratio))
        big = self.source.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                 Qt.TransformationMode.SmoothTransformation)
        out = big.copy((big.width() - w) // 2, (big.height() - h) // 2, w, h)
        p = QPainter(out)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
        p.fillRect(0, 0, w, h, QColor(12, 15, 19, 40) if is_dark() else QColor(255, 255, 255, 40))
        p.end()
        out.setDevicePixelRatio(ratio)
        return out

    def _render(self):
        if self.source is not None and not self.blur:
            return self._render_sharp()
        w, h = max(1, self.width()), max(1, self.height())
        out = QPixmap(w, h)
        out.fill(QColor("#ECEAF3"))
        p = QPainter(out)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.source is not None:
            # elmosás: erős kicsinyítés, majd sima nagyítás (kétszer) – gyors és lágy
            small = self.source.scaled(48, 48, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                       Qt.TransformationMode.SmoothTransformation)
            mid = small.scaled(w // 6 + 1, h // 6 + 1, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                               Qt.TransformationMode.SmoothTransformation)
            big = mid.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                             Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap((w - big.width()) // 2, (h - big.height()) // 2, big)
            p.fillRect(0, 0, w, h, QColor(12, 15, 19, 120) if is_dark() else QColor(255, 255, 255, 115))
        else:
            paint_theme(p, w, h, getattr(self, "theme", DEFAULT_THEME))
        p.end()
        return out

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.cache = None
        for ch in self.children():
            if isinstance(ch, LockScreen) and not ch.isHidden():
                ch.setGeometry(self.rect())

    def paintEvent(self, e):
        if not self.enabled:
            return
        pm = self.background()
        p = QPainter(self)
        p.drawPixmap(0, 0, pm)
        p.end()


class GlassSidebar(QWidget):
    """Egybefüggő, lekerekített üvegkeret a navigáció körül."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.glass = False
        self.setAutoFillBackground(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def set_glass(self, enabled):
        self.glass = enabled
        self.setAutoFillBackground(not enabled)
        inset = 6 if enabled else 0
        self.layout().setContentsMargins(0, inset, 0, inset)
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.glass:
            return

        rect = QRectF(self.rect()).adjusted(4.5, 8.5, -4.5, -8.5)
        if rect.isEmpty():
            return
        gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
        dark = on_dark()
        # Az ikonok és feliratok külön rajzolódnak, csak az üveglap áttetsző.
        glass = crystal()
        if desktop_prism():
            gradient.setStops(prism_stops())
        elif glass["strength"] > 0 and glass["fill"] is not None:
            gradient.setStops([(0, QColor(glass["fill"])), (1, QColor(glass["fill"]))])
        else:
            colors = ((56, 70, 99, 112), (16, 29, 48, 96)) if dark else (
                (244, 253, 255, 104), (226, 242, 255, 80))
            for pos, (r, g, b, alpha) in enumerate(colors):
                color = glass_color(r, g, b, alpha, solid=True)
                color.setAlpha(round(alpha * (100 - glass_clear()) / 100))
                gradient.setColorAt(pos, color)
        border = QColor(230, 240, 255, 110 if dark else 210)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for offset in (3, 2, 1):
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(0, 12, 27, 10 * (4 - offset)), 1.5))
            painter.drawRoundedRect(rect.adjusted(-offset, -offset + 2, offset, offset + 2), 14 + offset, 14 + offset)
        for pos, color in gradient.stops():
            color.setAlpha(felulet.alpha("bars", color.alpha()))
            gradient.setColorAt(pos, color)
        painter.setBrush(gradient)
        painter.setPen(Qt.PenStyle.NoPen if crystal()["strength"] > 0 else QPen(border, 1.4))
        painter.drawRoundedRect(rect, 14, 14)
        painter.end()
        outer = rect.adjusted(-0.5, -0.5, 0.5, 0.5)
        paint_crystal(self, outer)
        if uses_glass_tiles():
            paint_bar_rim(self, outer)


def glass_qss(dark: bool) -> str:
    # vékony, áttetsző görgetősáv a lista- és fájlnézetekben (az üveghatáshoz illik)
    handle = "rgba(255,255,255,70)" if dark else "rgba(0,0,0,55)"
    scrollbars = ("QAbstractItemView QScrollBar:vertical, QAbstractItemView QScrollBar:horizontal,"
             " QScrollArea QScrollBar:vertical { background: transparent; border: 0;"
             " width: 10px; height: 10px; margin: 2px; }"
             "QAbstractItemView QScrollBar::handle, QScrollArea QScrollBar::handle"
             " { background: %s; border-radius: 4px; min-height: 28px; min-width: 28px; }"
             "QAbstractItemView QScrollBar::add-line, QAbstractItemView QScrollBar::sub-line,"
             " QScrollArea QScrollBar::add-line, QScrollArea QScrollBar::sub-line { width: 0; height: 0; }"
             "QAbstractItemView QScrollBar::add-page, QAbstractItemView QScrollBar::sub-page,"
             " QScrollArea QScrollBar::add-page, QScrollArea QScrollBar::sub-page"
             " { background: transparent; }" % handle)
    # a Beállítások lapjai és csoportjai is üvegek, ne a rendszer tömör felületei
    tone, line, text = (((24, 28, 34), "rgba(255,255,255,70)", "#F1F5F9") if dark
                        else ((255, 255, 255), "rgba(0,0,0,45)", "#1F2933"))
    text = page_text(text)
    pane = ("transparent" if desktop_prism() else glass_css(*tone, 150, dark, LIST_COVER))
    scrollbars += (
        f"QWidget#settingsPage QTabWidget::pane {{ background: {pane}; border: 1px solid {line}; border-radius: 8px; }}"
        f"QWidget#settingsPage QTabBar::tab {{ color: {text}; background: transparent; padding: 7px 12px;"
        " border: 1px solid transparent; border-radius: 7px; margin: 2px; }"
        f"QWidget#settingsPage QTabBar::tab:selected {{ background: {pane}; border-color: {line}; }}"
        f"QWidget#settingsPage QTabBar::tab:hover {{ border-color: {line}; }}"
        f"QWidget#settingsPage QGroupBox {{ background: transparent; border: 1px solid {line}; border-radius: 8px;"
        " margin-top: 0; padding-top: 24px; }"
        "QWidget#settingsPage QGroupBox::title { subcontrol-origin: border; subcontrol-position: top center;"
        " padding-top: 6px; }")
    if dark:
        return (scrollbars +
                "QListWidget, QTreeView, QListView { background: " + glass_css(24, 28, 34, 190, True, LIST_COVER) + "; border-radius: 8px; }"
                "QFrame#card { background: " + glass_css(24, 28, 34, 150, True) + "; border: 1px solid rgba(255,255,255,80); border-radius: 10px; }")
    return (scrollbars +
            "QListWidget, QTreeView, QListView { background: " + glass_css(255, 255, 255, 170, False, LIST_COVER) + "; border-radius: 8px; }"
            "QFrame#card { background: " + glass_css(255, 255, 255, 120, False)
            + "; border: 1px solid rgba(255,255,255,210); border-radius: 10px; }")


BAR_GROUND = "/* görgetősáv */"


def keep_bar_ground(view):
    """A Breeze a lista alapszínével festi ki a görgetősáv helyét, kivéve, ha a listának saját stíluslapja van.
    Az áttetsző üvegtől ez a szín üres, és a sáv fekete lenne: ilyenkor a lista egy hatástalan stíluslapot kap."""
    port = view.viewport()
    empty = port.palette().brush(port.backgroundRole()).style() == Qt.BrushStyle.NoBrush
    if empty and not view.styleSheet():
        view.setStyleSheet(BAR_GROUND)
    elif not empty and view.styleSheet() == BAR_GROUND:
        view.setStyleSheet("")


# ================================================================ főablak
class PageStack(QStackedWidget):
    """Osztott nézetben a látható oldal helyigénye számít."""
    split = False

    def __init__(self, parent=None):
        super().__init__(parent)
        self._later = {}                         # oldalszám -> az oldal elkészítője

    def add_later(self, make) -> int:
        """Egy oldal helye. Maga az oldal az első megnyitáskor készül el, ugyanezen a számon."""
        index = self.addWidget(QWidget())
        self._later[index] = make
        return index

    def build(self, index):
        make = self._later.pop(index, None)
        if make is None:
            return
        try:
            page = make()
        except BaseException:
            self._later[index] = make            # a következő megnyitás újra megpróbálja
            raise
        holder = super().widget(index)
        self.insertWidget(index, page)           # a helytartó elé, majd az kikerül: a többi szám marad
        self.removeWidget(holder)
        holder.deleteLater()

    def widget(self, index):
        self.build(index)
        return super().widget(index)

    def setCurrentIndex(self, index):
        self.build(index)
        super().setCurrentIndex(index)

    def minimumSizeHint(self):
        size = super().minimumSizeHint()
        if self.split and self.currentWidget() is not None:
            current = self.currentWidget()
            size.setWidth(max(420, current.minimumWidth(), current.minimumSizeHint().width()))
        return size


def _on_demand(name):
    """Egy ritkábban használt oldal: az első hozzáféréskor készül el (MainWindow._make_…)."""
    def get(self):
        if name not in self._pages:
            self.stack.build(self._page_index[name])
        return self._pages[name]
    return property(get)


def _restore_window_geometry(window, saved):
    try:
        restored = saved is not None and window.restoreGeometry(saved)
    except (TypeError, ValueError):
        restored = False
    area = window.screen().availableGeometry()
    if not area.isValid():
        if not restored:
            window.resize(1150, 780)
        return
    # A Qt a csíknyira összenyomott ablakot is sikeresen visszaállíthatja.
    visible = window.geometry().intersected(area)
    if (restored and visible.width() >= min(420, area.width() // 2)
            and visible.height() >= min(240, area.height() // 2)):
        return
    window.resize(min(1150, int(area.width() * 0.95)), min(780, int(area.height() * 0.95)))
    window.move(area.center() - window.rect().center())


class MainWindow(QMainWindow):
    # Ezek nem induláskor, hanem az első megnyitáskor készülnek el. Ami csak a már kész oldallal
    # foglalkozna (stílus, frissítés, leállítás), az a built() függvénnyel kérje el, különben elkészítené.
    phone_page, vacuum_page = _on_demand("phone_page"), _on_demand("vacuum_page")
    programs_page, clean_page = _on_demand("programs_page"), _on_demand("clean_page")
    ftp_page, ftp_transfer_tab = _on_demand("ftp_page"), _on_demand("ftp_transfer_tab")

    def __init__(self, ctrl):
        super().__init__()
        self.ctrl = ctrl
        self._pages, self._page_index = {}, {}
        desktop = bool(getattr(ctrl, "desktop_area", None))
        if desktop:                              # még üresen: később az egész ablakot újra kellene stílusozni
            self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.settings = QSettings(APP_ID, APP_ID)
        self._backdrop = None                    # az asztal háttérképének színei (csillogó üveghez)
        self._theme_palette = None
        self._theme_windows = WeakSet()          # a téma színeit megtartó felugró ablakok (_keep_theme_colors)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(ctrl.app_icon)

        central = GlassCentral(self)
        self.central = central
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        side = GlassSidebar(central)
        side.setObjectName("side")
        # A sáv nincs az elrendezésben: a tartalom fölött lebeg, így kicsúszáskor
        # nem tolja el az oldalt. A helyét egy ugyanilyen széles üres elem tartja.
        side.resize(SIDE_NARROW, 600)
        side_space = QWidget(central)
        side_space.setFixedWidth(SIDE_NARROW)
        # sok ikonnál (csevegők, meghajtók) a sáv görgethető – rejtett görgetősávval, egérgörgővel;
        # a Beállítások (fogaskerék) mindig alul marad
        side_outer = QVBoxLayout(side)
        side_outer.setContentsMargins(0, 0, 0, 0)
        side_outer.setSpacing(0)
        self.side_scroll = QScrollArea(side)
        self.side_scroll.setWidgetResizable(True)
        self.side_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.side_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.side_scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        side_inner = QWidget()
        col = QVBoxLayout(side_inner)
        col.setContentsMargins(7, 10, 7, 4)
        col.setSpacing(8)
        self.side_scroll.setWidget(side_inner)
        self.side_scroll.verticalScrollBar().valueChanged.connect(SideButton.drop_name)
        self.side_scroll.viewport().setAutoFillBackground(False)
        side_inner.setAutoFillBackground(False)
        side_outer.addWidget(self.side_scroll, 1)

        self.page_host = None                    # asztali módban az oldalak eleve az üvegkeretükben készülnek
        if desktop:
            self.page_host = GlassFrame(central)
            self.page_host.setObjectName("desktopPageFrame")
            host_layout = QVBoxLayout(self.page_host)
            host_layout.setContentsMargins(0, 0, 0, 0)
        self.stack = PageStack(self.page_host or central)
        if desktop:
            host_layout.addWidget(self.stack)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.home_btn = SideButton(ctrl.home_icon, "Kezdőlap  (Alt+Home)", parent=side)
        col.addWidget(self.home_btn)
        self.sep0 = QFrame(side)
        self.sep0.setFrameShape(QFrame.Shape.HLine)
        self.sep0.setFrameShadow(QFrame.Shadow.Sunken)
        col.addWidget(self.sep0)

        n = len(ctrl.services)
        for i, svc in enumerate(ctrl.services):
            btn = SideButton(svc.icon, f"{svc.name}  (Ctrl+{i + 1})", parent=side)
            self.group.addButton(btn, i)
            col.addWidget(btn)
            svc.button = btn

            view = QWebEngineView(self.stack)
            page = Page(svc, ctrl, view)
            view.setPage(page)
            page.titleChanged.connect(lambda t, s=svc: ctrl.on_title(s, t))
            view.setZoomFactor(float(self.settings.value(f"zoom/{svc.key}", ctrl.default_zoom())))
            view.load(QUrl(svc.url))
            svc.view = view
            svc.glass = ChatGlass(view, svc.key, self.settings, kde_wallpaper)
            self.stack.addWidget(view)

        # Viber: nincs webes változata, a gombja a telepített programot indítja
        self.viber_btn = SideButton(mac_tile_icon(None, VIBER_COLOR, letter="V"),
                                    "Viber – elindítja a gépre telepített Vibert", parent=side)
        self.viber_btn.setCheckable(False)
        self.viber_btn.clicked.connect(lambda: launch_viber(self))
        self.viber_btn.setVisible(ctrl.opt("viber", False))
        col.addWidget(self.viber_btn)

        sep = QFrame(side)
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setFrameShadow(QFrame.Shadow.Sunken)
        col.addWidget(sep)
        self.sep = sep

        self.send_scroll = QScrollArea()
        self.send_scroll.setWidgetResizable(True)
        self.send_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.send_scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        self.remote_index = self.stack.addWidget(self.send_scroll)
        # A Wi-Fi közvetlen hivatkozásai és a régi mentett oldalszámok megmaradnak.
        self.nearby_index = self.stack.addWidget(QWidget())
        send_body = QWidget()
        self.send_scroll.setWidget(send_body)
        send_layout = QVBoxLayout(send_body)
        send_layout.setContentsMargins(8, 0, 8, 16)
        send_layout.setSpacing(9)
        send_body.setObjectName("sendBody")
        themed(send_body, lambda: "" if _GLASS["on"] else translate("QWidget#sendBody {background:#f2f7fc;}"))
        title = QLabel("⇄  Fájlküldés")
        themed(title, "font-size:21px; font-weight:700; color:#172034;")
        title.setContentsMargins(16, 8, 16, 0)
        heading = QHBoxLayout()
        heading.addWidget(title, 1)
        subtitle = QLabel("Helyi és internetes átvitel")
        themed(subtitle, "color:#37627b;background:#deeffa;padding:3px 7px;border-radius:5px;")
        heading.addWidget(subtitle)
        send_layout.addLayout(heading)
        self.nearby_page = NearbyPage(ctrl)
        self.remote_page = RemotePage(ctrl)
        for section in (self.nearby_page, self.remote_page):
            section.cards.setMinimumHeight(140)
            send_layout.addWidget(section, int(section is self.remote_page))
        from .nyelv import tr as ui_text
        self.send_btn = SideButton(
            ctrl.remote_icon, "Fájlküldés – interneten vagy Wi-Fi-n",
            on_drop=self.remote_page._dropped, parent=side, label=ui_text("Fájlküldés"))
        self.group.addButton(self.send_btn, self.remote_index)
        col.addWidget(self.send_btn)

        # letöltések (Firefox-bővítmény, vagy bemásolt link)
        self.downloads_page = DownloadsPage(ctrl, ctrl.downloads)
        self.downloads_index = self.stack.addWidget(self.downloads_page)
        self.downloads_btn = SideButton(
            ctrl.downloads_icon, "Letöltések – a Firefoxból vagy bemásolt linkről; "
            "megszakadás után folytatja  (Ctrl+Shift+D)", parent=side)
        self.group.addButton(self.downloads_btn, self.downloads_index)
        col.addWidget(self.downloads_btn)

        # FTP / NAS: kétpaneles nézet (bal: a gép, jobb: a szerver); az oldala a lista végére kerül
        # (lent), hogy a korábbi oldalak sorszáma – amit a Kapocs megjegyez – ne változzon
        self.ftp_btn = SideButton(mac_tile_icon("server", FTP_COLOR),
                                  "FTP / NAS – kétpaneles nézet: a gép és a szerver (SFTP, FTP, FTPS, SMB – pl. a router USB-s meghajtója), "
                                  "vagy két meghajtó", parent=side)
        col.addWidget(self.ftp_btn)

        # Kapocs polc: ideiglenes fájlgyűjtő a képernyő szélén (polc.py); nincs saját oldala
        self.shelf_btn = SideButton(mac_tile_icon("package", "#0E9AA7"),
                                    "Kapocs polc – fájlok gyűjtése több mappából  (Ctrl+Alt+Shift+P)",
                                    on_drop=lambda paths: ctrl.shelf.add(paths, show=True), parent=side)
        self.shelf_btn.setCheckable(False)
        self.shelf_btn.clicked.connect(lambda: ctrl.shelf.toggle())
        self.shelf_btn.setVisible(ctrl.opt("shelf", True))
        col.addWidget(self.shelf_btn)

        # Lebegő jegyzetek az asztalon (jegyzetek.py); ennek sincs saját oldala, a gomb menüt nyit
        self.notes_btn = SideButton(mac_tile_icon("notebook-pen", "#D97706"),
                                    "Jegyzetek – lebegő jegyzetek, tennivalók, bevásárlólista  (új: Ctrl+Alt+Shift+N)",
                                    on_drop=lambda paths: ctrl.notes.new(paths=paths), parent=side)
        self.notes_btn.setCheckable(False)
        self.notes_btn.clicked.connect(lambda: ctrl.notes.popup(self.notes_btn))
        self.notes_btn.setVisible(ctrl.opt("notes", True))
        col.addWidget(self.notes_btn)

        # Élő tolmács (tolmacs/): külön ablakban nyílik, a hozzá való modul csak kattintásra töltődik be
        self.interpreter_btn = SideButton(mac_tile_icon("headphones", "#E0527A"), "Élő tolmács – idegen nyelvű videók magyar hanggal és felirattal",
                                          on_drop=lambda paths: ctrl.open_interpreter(paths[0]), parent=side)
        self.interpreter_btn.setCheckable(False)
        self.interpreter_btn.clicked.connect(lambda: ctrl.open_interpreter())
        self.interpreter_btn.setVisible(ctrl.opt("interpreter", True))
        col.addWidget(self.interpreter_btn)

        # Meghajtók: egy gomb az összesnek; a külön, betűs ikonok a Beállítások → Meghajtók fülön kapcsolhatók be
        self.files_page = FilesPage(ctrl)
        self.files_index = self.stack.addWidget(self.files_page)
        self.files_page.pane_changed.connect(self._mark_pane_drive)
        self.sep2 = QFrame(side)
        self.sep2.setFrameShape(QFrame.Shape.HLine)
        self.sep2.setFrameShadow(QFrame.Shadow.Sunken)
        col.addWidget(self.sep2)
        self.drive_box = QWidget(side)
        self.drive_col = QVBoxLayout(self.drive_box)
        self.drive_col.setContentsMargins(0, 0, 0, 0)
        self.drive_col.setSpacing(8)
        col.addWidget(self.drive_box)
        self.drives_btn = DrivesButton(mac_tile_icon("hard-drive", "#2563EB"),
                                       "Meghajtók – minden csatlakoztatott meghajtó és pendrive", self.show_drives, side)
        self.group.addButton(self.drives_btn, self.files_index)
        self.drive_col.addWidget(self.drives_btn)
        self.drive_ids = {}             # gombazonosító -> Drive; kikapcsolt ikonoknál is él, csak a gomb rejtett
        self.drive_sig = None
        self.external_volumes = ExternalVolumes(self)
        self.external_volumes.changed.connect(self.rebuild_drives)
        self.picker_mounts = set()                  # a küldés fájlválasztójából csatolt meghajtók
        self.external_volumes.completed.connect(self._volume_completed)
        self.external_volumes.stopped.connect(self._disk_stopped)
        self.external_volumes.ready.connect(self._offer_scan)
        self.external_volumes.appeared.connect(lambda names: self.ctrl.notify(
            "Meghajtó csatlakozott", f"{', '.join(names)}: a Meghajtók között nyithatod meg."))
        self.external_volumes.stopping.connect(lambda label: self.ctrl.notify(
            "Leállítás folyamatban", f"{label}: a hátralévő adatok kiírása még tart. Még ne húzd ki."))

        # telefon / tablet (KDE Connect + webes társoldal)
        self.phone_index = self._add_later(self._make_phone, "phone_page", "vacuum_page")
        self.phone_btn = SideButton(ctrl.phone_icon, "Telefon és tablet – KDE Connect, Kapocs a böngészőben",
                                    on_drop=self._drop_on_phone, parent=side)
        self.group.addButton(self.phone_btn, self.phone_index)
        self.drive_col.addWidget(self.phone_btn)

        # programok (telepítés / eltávolítás kategóriánként)
        self.programs_index = self._add_later(self._make_programs, "programs_page")
        self.programs_btn = SideButton(mac_tile_icon("layout-grid", "#3B82F6"),
                                       "Programok – telepítés és eltávolítás kategóriánként", parent=side)
        self.group.addButton(self.programs_btn, self.programs_index)
        self.drive_col.addWidget(self.programs_btn)

        # tisztítás (saját mappa + rendszer)
        self.cleaner = Cleaner(self)
        self.clean_index = self._add_later(self._make_clean, "clean_page")
        self.clean_btn = SideButton(mac_tile_icon("trash-2", "#14B8A6"),
                                    "Tisztítás – gyorsítótár, Kuka és régi csomagok", parent=side)
        self.group.addButton(self.clean_btn, self.clean_index)
        self.drive_col.addWidget(self.clean_btn)
        self.sep3 = QFrame(side)                # a felvett programok, mappák külön csoportban
        self.sep3.setFrameShape(QFrame.Shape.HLine)
        self.sep3.setFrameShadow(QFrame.Shadow.Sunken)
        col.addWidget(self.sep3)
        self.quick_targets = None
        self.quick_actions_col = QVBoxLayout()
        self.quick_actions_col.setSpacing(col.spacing())
        col.addLayout(self.quick_actions_col)
        # az ikonok a vonalakkal elválasztott csoportjukon belül húzással átrendezhetők
        self.chat_order = self._side_order(col, "chat")
        for svc in ctrl.services:
            self.chat_order.add(svc.button, svc.key)
        self.chat_order.add(self.viber_btn, "viber")
        self.tool_order = self._side_order(col, "tools")
        for key, button in (("send", self.send_btn), ("downloads", self.downloads_btn), ("ftp", self.ftp_btn),
                            ("shelf", self.shelf_btn), ("notes", self.notes_btn), ("interpreter", self.interpreter_btn)):
            self.tool_order.add(button, key)
        self.place_order = self._side_order(self.drive_col, "places")
        for key, button in (("drives", self.drives_btn), ("phone", self.phone_btn), ("programs", self.programs_btn), ("clean", self.clean_btn)):
            self.place_order.add(button, "oldal:" + key)
        self.quick_order = SideOrder(self.quick_actions_col, on_saved=self._quick_order_saved)
        for order in (self.chat_order, self.tool_order):
            order.apply([button.order_key for button in order.buttons()])
        col.addStretch(1)

        self.home_page = HomePage(ctrl, self.stack, styled=False)      # a stílusát lent, az apply_glass adja
        self.home_index = self.stack.addWidget(self.home_page)
        self.home_page.attach_cleaner(self.cleaner)
        # a másolás / áthelyezés füle a fejlécben, a programok és a webkártyák fülei mellett
        self.transfer_tab = TransferTab(self.files_page.transfer)
        head = self.home_page.header_layout
        head.insertWidget(head.count() - 1, self.transfer_tab)
        self.ftp_index = self._add_later(self._make_ftp, "ftp_page", "ftp_transfer_tab")
        self.group.addButton(self.ftp_btn, self.ftp_index)
        QTimer.singleShot(15000, self.cleaner.measure)          # induláskor (kicsit később) mér
        self.clean_timer = QTimer(self)
        self.clean_timer.timeout.connect(self.cleaner.measure)
        self.clean_timer.start(3 * 3600 * 1000)                  # és 3 óránként újra
        self.group.addButton(self.home_btn, self.home_index)

        # A régi Porszívó-oldalszám most a Telefon oldal megfelelő szakaszára mutat.
        self.vacuum_index = self.stack.addWidget(QWidget())

        # A routernek nincs gombja a sávban; az oldal száma a mentett helyek miatt megmarad. Induláskor készül:
        # gyors, és amíg van webnézet az ablakban, egy később megnyitott weblaptól nem villan az egész ablak.
        self.router_page = RouterPage(ctrl)
        self.router_index = self.stack.addWidget(self.router_page)

        self.gear_btn = SideButton(ctrl.gear_icon, "Beállítások  (Ctrl+,)", parent=side)
        self.settings_page = QWidget()
        self.settings_page.setObjectName("settingsPage")
        self.settings_index = self.stack.addWidget(self.settings_page)
        self.settings_layout = QVBoxLayout(self.settings_page)
        self.settings_layout.addWidget(QLabel("<h1>Beállítások</h1>"))
        self.settings_form = None
        self.stack.currentChanged.connect(self._place_chat)
        self.tidy = Tidy(self)
        self.stack.currentChanged.connect(self.tidy.later)
        self.home_page.dash.changed.connect(self._place_chat)
        self._place_chat()
        self.gear_btn.setIconSize(QSize(26, 26))
        self.gear_btn.clicked.connect(lambda: ctrl.show_settings(self.current_tab()))
        gear_box = QVBoxLayout()
        gear_box.setContentsMargins(7, 4, 7, 10)
        gear_box.addWidget(self.gear_btn)
        side_outer.addLayout(gear_box)

        line = QFrame(central)
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)

        self.side, self.side_line, self.side_space = side, line, side_space
        row.addWidget(side_space)
        row.addWidget(line)
        row.addWidget(self.page_host or self.stack, 1)
        from .webpanel import WebPanel
        self.web_panel = WebPanel(self)
        self.home_page.dash.changed.connect(self._sync_web_actions)
        self.home_page.web_title_changed.connect(self._sync_web_actions)
        webikonok.bus().changed.connect(self._web_action_icon)
        row.addWidget(self.web_panel, 1)
        self.setCentralWidget(central)
        side.raise_()

        # kicsúszó sáv: egérrávitelre kinyílik (kis késéssel), elhagyva visszacsúszik
        self.side_anim = QVariantAnimation(self)
        self.side_anim.setDuration(190)
        self.side_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.side_anim.valueChanged.connect(lambda v: self._set_side_width(int(v)))
        self.side_anim.finished.connect(self._side_settled)
        self.side_layer = None                   # asztali módban kinyitva a programok fölé kerül (desktop/nyitott_sav.py)
        self.side_open_timer = QTimer(self, singleShot=True, interval=260)
        self.side_open_timer.timeout.connect(lambda: self._slide_side(True))
        self.side_close_timer = QTimer(self, singleShot=True, interval=140)
        self.side_close_timer.timeout.connect(lambda: self._slide_side(False))
        side.installEventFilter(self)

        self.lock_screen = LockScreen(ctrl, central)
        self.lock_screen.hide()
        self.lock_screen.unlocked.connect(ctrl.unlock)

        from .oldalvaltas import select_side
        self.group.idClicked.connect(lambda index: select_side(self, index))
        self.apply_glass()
        self.update_sidebar()
        last = int(self.settings.value("last", 0))
        if ctrl.opt("start_home", True):
            last = self.home_index                 # indításkor a Kezdőlap
        if last == self.files_index:
            key = self.settings.value("files/last_drive", "")
            last = next((i for i, d in self.drive_ids.items() if d.key == key), None)
            if last is None:                       # nincs saját ikonja: a listából nyílik, ha az ablak már kész
                last = self.home_index
                QTimer.singleShot(0, lambda: self._reopen_drive(key))
        self.select(last, self._restored_folder(self.drive_ids[last]) if last in self.drive_ids else "")
        # pendrive be/ki, csatolás: a rendszer jelzésére azonnal; a NAS-ok elérhetősége csak lekérdezéssel derül ki
        self.disk_events = DiskEvents(self)
        self.disk_events.changed.connect(self.external_volumes.refresh)
        self.disk_events.changed.connect(self.rebuild_drives)
        self.drive_timer = QTimer(self)
        self.drive_timer.timeout.connect(self._poll_drives)
        self.external_volumes.refresh()
        self.drive_timer.start(3000)
        self.seen = Lathatosag(self)
        for slot in (self.home_page.screen_changed, self.downloads_page.pace, self._drive_pace,
                     self.files_page.screen_changed):
            self.seen.changed.connect(slot)

        if desktop:
            self.resize(1150, 780)
        else:
            _restore_window_geometry(self, self.settings.value("geometry"))

        def sc(keys, fn):
            for k in keys:
                QShortcut(QKeySequence(k), self, activated=fn)
        sc(["Ctrl+R", "F5"], self.reload)
        sc(["Ctrl+Q"], ctrl.quit)
        sc(["F1"], ctrl.show_about)
        sc(["Ctrl+,"], lambda: ctrl.show_settings(self.current_tab()))
        sc(["Alt+Home"], lambda: select_side(self, self.home_index))
        sc(["Ctrl++", "Ctrl+="], lambda: self.zoom(0.1))
        sc(["Ctrl+-"], lambda: self.zoom(-0.1))
        sc(["Ctrl+0"], lambda: self.zoom(None))
        sc(["Ctrl+Shift+K"], lambda: ctrl.send_path())
        sc(["Ctrl+Shift+F"], ctrl.show_remote_receive)
        sc(["Ctrl+Shift+L"], lambda: ctrl.show_window(self.nearby_index))
        sc(["Ctrl+Shift+D"], lambda: ctrl.show_window(self.downloads_index))
        sc(["Ctrl+Alt+Shift+P"], lambda: ctrl.shelf.toggle())
        sc(["Ctrl+Alt+Shift+N"], lambda: ctrl.notes.new())
        for i in range(n):
            sc([f"Ctrl+{i + 1}"], lambda i=i: self.select(i))

        self._init_mouse_nav()

    # --- az első megnyitáskor elkészülő oldalak
    def _add_later(self, make, *names):
        index = self.stack.add_later(make)
        self._page_index.update(dict.fromkeys(names, index))
        return index

    def built(self, name):
        """Az oldal, ha már elkészült; különben None. Nem készíti el."""
        return self._pages.get(name)

    def _make_phone(self):
        page = self._pages["phone_page"] = PhonePage(self.ctrl)
        vacuum = self._pages["vacuum_page"] = VacuumPage(self.ctrl)
        page.lay.insertWidget(page.lay.count() - 1, vacuum)
        vacuum.setVisible(self.ctrl.opt("show_vacuum", True))
        return page

    def _make_programs(self):
        page = self._pages["programs_page"] = ProgramsPage(self.ctrl)
        return page

    def _make_clean(self):
        page = self._pages["clean_page"] = CleanPage(self.ctrl, self.cleaner)
        if self.cleaner.items:                             # az induláskori mérés már megvan
            page.fill(self.cleaner.items)
        return page

    def _make_ftp(self):
        page = self._pages["ftp_page"] = FtpPage(self.ctrl)
        tab = self._pages["ftp_transfer_tab"] = TransferTab(page.transfer_panel)
        head = self.home_page.header_layout
        head.insertWidget(head.indexOf(self.transfer_tab) + 1, tab)
        manager = getattr(self, "_quick_windows", None)
        if manager is not None:                            # asztali módban ugyanakkora, mint a többi fül
            manager.add_transfer_tab(tab)
        page.changed.connect(lambda: self.rebuild_drives(force=True))
        self.external_volumes.changed.connect(page.drives_changed)
        return page

    def _side_order(self, layout, name):
        key = "side/order_" + name

        def saved():
            try:
                value = json.loads(str(self.settings.value(key, "[]") or "[]"))
            except ValueError:
                return []
            return [str(k) for k in value] if isinstance(value, list) else []

        def store(buttons):                                # a most nem látható (pl. kihúzott) meghajtó helye is marad
            self.settings.setValue(key, json.dumps(merge_order([b.order_key for b in buttons], saved())))

        return SideOrder(layout, saved, store)

    def _quick_order_saved(self, buttons):
        entries = [button.order_key for button in buttons]
        self.settings.setValue(QUICK_ACTIONS_KEY, entries)
        card = getattr(self.settings_form, "quick_actions", None)
        if card is not None:                               # a nyitott Beállítások listája is kövesse
            card.favorites.entries = list(entries)
            card.favorites._refresh()

    def _side_moving(self) -> bool:
        return any(button.moving for button in self.side.findChildren(SideButton))

    def _init_mouse_nav(self):
        self._nav_history = []
        self._nav_future = []
        self._nav_restoring = False
        self._nav_current = self.stack.currentIndex()
        self.stack.currentChanged.connect(self._on_nav_changed)
        self.stack.currentChanged.connect(self.first_page)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    def _place_chat(self, *_):
        home = self.home_page
        chat = self.remote_page.chat
        in_card = self.stack.currentWidget() is home and "messages" in home.dash.visible_ids()
        parent = home.c_messages if in_card else self.remote_page
        if chat.parentWidget() is not parent:
            parent.layout().addWidget(chat, 2)
            chat.show()

    def open_settings(self, tab=None):
        if self.stack.currentIndex() == self.settings_index:
            return
        self.settings_return = self.stack.currentIndex()
        if self.settings_form is None:
            form = SettingsDialog(self.ctrl, self.settings_page, tab)
            form.setWindowFlags(Qt.WindowType.Widget)
            form.setMinimumWidth(0)
            self.settings_layout.addWidget(form, 1)
            form.finished.connect(self._finish_settings)
            self.settings_form = form
        if tab == "vpn":
            self.settings_form.show_tab(tab)
        self.stack.setCurrentIndex(self.settings_index)
        self.gear_btn.setChecked(True)

    def _finish_settings(self, result):
        form, self.settings_form = self.settings_form, None
        form.vpn_path.probe.cancel()
        self.settings_layout.removeWidget(form)
        form.deleteLater()
        if result == QDialog.DialogCode.Accepted:
            self.ctrl.refresh_counts()
        if self.stack.currentIndex() == self.settings_index:
            self._restore_nav_index(self.settings_return)

    def _on_nav_changed(self, idx: int):
        if getattr(self.stack, "slide", None):
            self.stack.slide.stop()
        self.gear_btn.setChecked(idx == self.settings_index)
        if getattr(self, "_nav_restoring", False):
            self._nav_current = idx
            return
        prev = getattr(self, "_nav_current", None)
        if prev is not None and idx != prev:
            self._nav_history.append(prev)
            self._nav_future.clear()
        self._nav_current = idx

    def _mark_pane_drive(self):
        """A bal sávban az aktív panel meghajtójának ikonja van kijelölve; ha nincs neki, a Meghajtók gomb."""
        if self.stack.currentIndex() != self.files_index:
            return
        drive, button = self.files_page.pane().drive, None
        if drive is not None and self.drive_icons() and not self.files_page.drive_picker.is_open():
            button = next((self.group.button(i) for i, d in self.drive_ids.items() if d.key == drive.key), None)
        (button or self.drives_btn).setChecked(True)

    def _restore_nav_index(self, target: int):
        if target == self.files_index:
            self.stack.setCurrentIndex(self.files_index)
            self._mark_pane_drive()
            self.settings.setValue("last", self.files_index)
        else:
            self.select(self.first_send_index() if target == self.remote_index else target)

    def _nav_back(self) -> bool:
        if not getattr(self, "_nav_history", None):
            return False
        cur = self.stack.currentIndex()
        target = self._nav_history.pop()
        self._nav_future.append(cur)
        self._nav_restoring = True
        try:
            self._restore_nav_index(target)
        finally:
            self._nav_restoring = False
        return True

    def _nav_forward(self) -> bool:
        if not getattr(self, "_nav_future", None):
            return False
        cur = self.stack.currentIndex()
        target = self._nav_future.pop()
        self._nav_history.append(cur)
        self._nav_restoring = True
        try:
            self._restore_nav_index(target)
        finally:
            self._nav_restoring = False
        return True

    def _mouse_target(self, obj, event):
        """A valódi egéresemény előbb az ablakhoz (QWindow) érkezik: megkeresi alatta a felületelemet."""
        if isinstance(obj, QWidget):
            return obj
        # A bal sáv első kinyitása után a tartalomnak saját ablaka van a főablakon belül: a gombnyomás oda érkezik.
        at, pos, main = obj, event.position(), self.windowHandle()
        while at is not None and at is not main:
            pos, at = pos + _QPointF(at.position()), at.parent()
        return obj if at is None else self.childAt(pos.toPoint()) or self

    @staticmethod
    def _mouse_window(obj):
        """Az az ablak, amelyiké a gombnyomás. Nyitott menünél a menüé, a mögötte lévő oldal ne lépjen."""
        if isinstance(obj, QWidget):
            return obj.window()
        return QApplication.activePopupWidget() or QApplication.activeWindow()

    def _handle_mouse_nav(self, obj, button) -> bool:
        forward = button == Qt.MouseButton.ForwardButton
        win = self._mouse_window(obj)
        if win is not None and win is not self:
            view = getattr(win, "view", None)
            if view is not None and hasattr(view, "history"):
                if forward and view.history().canGoForward():
                    view.forward()
                elif not forward and view.history().canGoBack():
                    view.back()
                return True
            return False
        if win is not self or self.ctrl.locked:
            return False
        card = obj if isinstance(obj, QWidget) else None
        while card is not None and not isinstance(card, WebCard):
            card = card.parentWidget()
        if card is not None:                        # a webkártyán csak a saját előzményeiben lép
            view = card.view
            if view is not None:
                view.forward() if forward else view.back()
            return True
        if isinstance(obj, QWidget) and self.web_panel.isAncestorOf(obj):
            return True
        cur = self.stack.currentWidget()
        if cur is self.files_page:
            if forward:
                if not self.files_page.pane().mouse_forward():
                    self._nav_forward()
            elif not self.files_page.pane().mouse_back():      # a meghajtók listájáról: az előző oldal
                self._nav_back()
            return True
        if cur is not None and cur is self.built("ftp_page"):
            panel = self.ftp_page.panel_at(obj)
            if panel is not None:
                if panel is not self.ftp_page.active:
                    self.ftp_page.set_active(panel)
                if forward:
                    if panel.future:
                        panel.forward()
                    else:
                        self._nav_forward()
                elif not panel.mouse_back():
                    self._nav_back()
                return True
        svc = self.current_service()
        if svc is not None and hasattr(svc, "view"):
            if forward:
                if svc.view.history().canGoForward():
                    svc.view.forward()
                else:
                    self._nav_forward()
            else:
                if svc.view.history().canGoBack():
                    svc.view.back()
                else:
                    self._nav_back()
            return True
        if forward:
            self._nav_forward()
        else:
            self._nav_back()
        return True

    def update_sidebar(self):
        want_remote = self.ctrl.opt("show_remote", True)
        want_nearby = self.ctrl.opt("show_nearby", True)
        want_dl = self.ctrl.opt("show_downloads", True)
        self.remote_page.setVisible(want_remote)
        self.nearby_page.setVisible(want_nearby)
        self.send_btn.setVisible((want_remote or want_nearby) and self.ctrl.opt("side_send", True))
        self.ftp_btn.setVisible(self.ctrl.opt("side_ftp", True))
        self.send_btn.setAcceptDrops(want_remote)
        self.downloads_btn.setVisible(want_dl)
        self.shelf_btn.setVisible(self.ctrl.opt("shelf", True) and self.ctrl.opt("side_shelf", True))
        if getattr(self.ctrl, "shelf", None) is not None:
            self.ctrl.shelf.apply()
        self.notes_btn.setVisible(self.ctrl.opt("notes", True) and self.ctrl.opt("side_notes", True))
        if getattr(self.ctrl, "notes", None) is not None:
            self.ctrl.notes.apply()
        self.interpreter_btn.setVisible(self.ctrl.opt("interpreter", True) and self.ctrl.opt("side_interpreter", True))
        self.viber_btn.setVisible(self.ctrl.opt("viber", False))
        if self.built("vacuum_page") is not None:
            self.vacuum_page.setVisible(self.ctrl.opt("show_vacuum", True))
        SideButton.drop_name()
        SideButton.names_alone = self.side_names() == "one"
        # A sáv mindig látszik: alul ott a fogaskerék (beállítások).
        buttons = (self.send_btn, self.downloads_btn, self.ftp_btn, self.shelf_btn, self.notes_btn, self.interpreter_btn)
        self.sep.setVisible(any(not button.isHidden() for button in buttons))
        self.rebuild_drives(force=True)
        self.rebuild_quick_actions()
        self.files_page.apply_tree_opt()
        self.files_page.apply_thumbs_opt()
        self.files_page.light.refresh()                      # Üvegeffektek: derengés és vízfény
        self.files_page.fx.recheck()
        self.files_page.traces.tidy(self.files_page.ctrl.settings)
        self.files_page.sync.refresh()
        for page in self.files_page.panes():
            page.layers.changed()
        idx = self.stack.currentIndex()
        if ((idx == self.remote_index and not (want_remote or want_nearby))
                or (idx == self.downloads_index and not want_dl)):
            self.select(self.home_index)

    def first_send_index(self):
        return self.nearby_index if self.ctrl.opt("show_nearby", True) else self.remote_index

    def _scroll_to_section(self, scroll, section):
        def place_section():
            if scroll.isVisible() and not section.isHidden():
                scroll.verticalScrollBar().setValue(section.y())

        place_section()
        QTimer.singleShot(0, place_section)

    def current_tab(self) -> str:
        """Melyik beállításfül illik az éppen nyitott oldalhoz."""
        i = self.stack.currentIndex()
        return {self.remote_index: "send", self.nearby_index: "send",
                self.files_index: "drives", self.home_index: "home", self.clean_index: "general",
                self.phone_index: "send", self.downloads_index: "send",
                self.programs_index: "general", self.ftp_index: "drives",
                self.router_index: "general", self.vacuum_index: "general"}.get(i, "messaging")

    def _sync_palette(self, bright: bool, page: str):
        """bright: átlátszó, sötét üvegen a halvány feliratok (éjszakai hőmérséklet, hetek száma…) világosabbak.
        page: az oldalak választott betűszíne. A felugró ablakok és a menük a téma színeit tartják meg
        (_keep_theme_colors), a beviteli mezők is (_field_text), mert azok háttere nem üveg."""
        app = QApplication.instance()
        self._field_text = getattr(self, "_field_text", "")
        if not bright and not page and not getattr(self, "_own_palette", False):
            return
        state = (bright, page, is_dark(), bool(getattr(self.ctrl, "_forced", False)))
        if state == getattr(self, "_palette_state", None) and app.palette() == self._palette_now:
            return
        from .main import dark_palette
        for window in list(self._theme_windows):         # a korábban visszaszínezett felugró ablakok
            if not sip.isdeleted(window):
                for w in (window, *window.findChildren(QWidget)):
                    w.setPalette(QPalette())
        if getattr(self.ctrl, "_forced", False):         # a Kapocs saját palettája van érvényben
            pal = dark_palette() if is_dark() else app.style().standardPalette()
        else:
            pal = QPalette()                             # a többi szín a rendszeré marad
        if bright:
            pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#CBD5DD"))
        app.setPalette(pal)
        self._own_palette = bool(bright or page)
        self._theme_palette, self._field_text = None, ""
        if page:
            theme, self._theme_palette = app.palette(), QPalette()
            for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive, QPalette.ColorGroup.Disabled):
                for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.PlaceholderText):
                    self._theme_palette.setColor(group, role, theme.color(group, role))
            normal = theme.color(QPalette.ColorRole.Text).name()
            self._field_text = ("QLineEdit, QComboBox, QAbstractSpinBox, QTextEdit, QPlainTextEdit"
                                f" {{ color: {normal}; }}")
            color, soft, off = QColor(page), QColor(page), QColor(page)
            soft.setAlpha(190)
            off.setAlpha(120)
            for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text):
                pal.setColor(role, color)
                pal.setColor(QPalette.ColorGroup.Disabled, role, off)
            pal.setColor(QPalette.ColorRole.PlaceholderText, soft)
            app.setPalette(pal)
        self._palette_state, self._palette_now = state, app.palette()

    def _keep_theme_colors(self, window):
        """Egy most megnyíló párbeszédablak, menü vagy lenyíló lista a téma eredeti színeivel."""
        if hasattr(window, "apply_ink") or window.property("kapocsUveg"):      # az üvegablakok maguk színeznek
            return
        self._theme_windows.add(window)
        for w in (window, *window.findChildren(QWidget)):
            w.setPalette(self._theme_palette)

    def on_home(self) -> bool:
        return self.stack.currentIndex() == self.home_index

    def _desktop_background(self):
        if self._backdrop is None:
            self._backdrop = csillogas.Backdrop(lambda: elokeszites.take("hatterkep", kde_wallpaper), self)
            self._backdrop.changed.connect(self.apply_glass)
        self._backdrop.get()
        return self._backdrop

    def _sync_crystal(self, on, mode, desktop_behind):
        """Az átlátszó üveg pereme csillog; világos témában a betű színe a mögötte lévő képhez igazodik
        (csillogas.py). Sötét témában a kártyák színe marad, a fill csak a kinyitott bal sávé."""
        set_prism_ink()
        if desktop_prism():
            if self.settings.value("extra/dynamic", True, type=bool):
                samples = self._desktop_background().samples
                if samples:
                    from .extrak import light_ink
                    fill = QColor(prism_stops()[1][1])
                    fill.setAlpha(felulet.alpha("cards", fill.alpha()))
                    set_prism_ink(light_ink(samples, fill))
            set_crystal(.26, False, prism_stops()[1][1], framed=self.page_host is not None)
            return
        if not on or page_pane() or not glass_clear():
            set_crystal()
            return
        if desktop_behind:
            samples = self._desktop_background().samples
        elif self.central.source is not None:
            image = self.central.source.scaled(192, 108).toImage()
            samples = csillogas.samples_of(image, 115 if self.central.blur else 40)
        else:
            samples = []                                 # a Kapocs saját, világos háttere
        light, fill = csillogas.choose(samples, glass_clear(), own_ink() or (csillogas.LIGHT_INK if is_dark() else ""),
                                       LIGHT_GLASS_MIN)
        set_crystal(glass_clear() / 100, light and not is_dark(), fill, framed=self.page_host is not None)

    def apply_glass(self):
        from .profil import active
        on = self.ctrl.opt("glass", True) and active(self.settings) != "eco"
        st = self.settings
        mode = str(st.value("glass/mode", "theme") or "theme")
        desktop_behind = getattr(self.ctrl, "desktop_area", None) == "szabad"
        set_desktop_prism(on and desktop_behind and st.value("glass/desktop_prism", True, type=bool))
        set_any_backdrop(on and (desktop_behind or mode != "theme"))
        follow = on and mode == "wallpaper"
        if self._backdrop is not None and not (follow or on and desktop_behind):
            self._backdrop.deleteLater()
            self._backdrop = None
        if follow:
            backdrop = self._desktop_background()
            backdrop.require_path = True
            image = backdrop.path
        else:
            image = st.value("glass/image", "")
        self.central.configure(on, "image" if follow else mode, str(st.value("glass/theme", DEFAULT_THEME) or DEFAULT_THEME),
                               str(image or ""), background_blur(st, mode))
        self._sync_crystal(on, mode, desktop_behind)
        self._sync_palette(on and is_dark() and glass_clear() > 30, page_ink() if on else "")
        # a világos téma fehér betűs üvegén a gombok is a sötét változatukat kapják, csak tömörebben
        buttons = button_qss(True, solid=True) if on and on_dark() and not is_dark() else ""
        self.setStyleSheet((glass_qss(on_dark()) if on else "") + buttons + self._field_text)
        if self._theme_palette is not None:              # a stíluslap a most nyitva lévő ablakokat is átszínezte
            for window in list(self._theme_windows):
                if not sip.isdeleted(window) and window.isVisible():
                    self._keep_theme_colors(window)
        self.side.set_glass(on)
        set_glass_rim(on and bool(page_pane()) or on and icon_style() == "glass"
                      and (is_dark() or QColor(page_text("#000000")).lightness() > 128))
        if icon_style() != getattr(self, "_icon_style", "color"):
            self._icon_style = icon_style()
            if getattr(self.ctrl, "window", None) is self:       # induláskor az ablak még épül
                self.ctrl.refresh_counts()               # a számjelvényes ikonok is az új stílussal
            for button in self.side.findChildren(SideButton):
                button.update()
        self.lock_screen.apply_look()
        self.side.update()
        self.home_page.apply_style(on)
        from .extrak import text_shadows
        text_shadows(self.home_page, desktop_prism() and st.value("extra/dynamic", True, type=bool), on_dark())
        self.web_panel.apply_style(on)
        if getattr(self, "_quick_windows", None) is not None:
            self._quick_windows.show_frame()
        self.files_page.restyle()
        for name in ("phone_page", "clean_page", "ftp_page"):      # a még el nem készült oldal már a mostani stílussal indul
            page = self.built(name)
            if page is not None:
                page.apply_style(on)
        transfer_style = home_style(on, theme=str(st.value("glass/theme", DEFAULT_THEME) or DEFAULT_THEME),
                                    inner=True)
        restyle(on)
        self.nearby_page.setStyleSheet(transfer_style + send_style())
        self.remote_page.setStyleSheet(transfer_style + send_style())
        # csak szabad asztali módban: a többi oldal mögött is ott látszik az asztal
        free = on and getattr(self.ctrl, "desktop_area", None) == "szabad"
        for svc in self.ctrl.services:
            if getattr(svc, "glass", None) is not None:
                svc.glass.apply(free)
        self.side_line.setVisible(not on)
        for card in self.home_page.web_cards.values():       # a lapok mögötti kép a téma után
            card.glass.settle.start()
        for view in self.findChildren(QAbstractItemView):    # az üveg ki- és bekapcsolásakor a látható listák is
            keep_bar_ground(view)

    def drive_list(self, everything=False) -> list:
        """A bal sávba választott meghajtók és minden külső; everything: a nem kiválasztott belsők is."""
        wanted, volumes = self.ctrl.selected_drive_keys(), self.external_volumes.volumes
        mounted = mounted_drives() if everything or wanted or volumes else []
        if everything:
            wanted = {d.key for d in mounted}
        drives = sidebar_drives(mounted, wanted, volumes)
        keys = {d.key for d in drives}
        drives += [c for c in cloud_drives() if c.key not in keys]   # Google Drive, ha be van kapcsolva
        try:
            drives += ftp_drives()                                     # a csatlakoztatott FTP / SFTP szerverek
        except Exception:                                              # noqa: BLE001
            pass
        return drives

    def drive_icons(self) -> bool:
        """A meghajtók külön ikonja is látszik-e a bal sávban (Beállítások → Meghajtók)."""
        return self.ctrl.opt("drive_icons", False)

    def _show_drives_btn(self):
        """A Meghajtók gomb a külön ikonok mellett elrejthető; ha egyetlen ikon sincs, mindig látszik."""
        self.drives_btn.setHidden(self.drive_icons() and bool(self.drive_ids) and self.ctrl.opt("hide_drives_btn", False))

    def show_drives(self):
        """A Meghajtók lap: minden meghajtó egy helyen."""
        if self.ctrl.locked:
            return
        files = self.files_page
        if files.pane().drive is None:                      # a lista bezárása után is legyen mögötte mappa
            self._open_any(files.pane())
        here = self.stack.currentIndex() == self.files_index
        self.stack.setCurrentIndex(self.files_index)
        files.drive_picker.open(effect=here)
        self._mark_pane_drive()
        self.settings.setValue("last", self.files_index)

    def _open_any(self, page):
        drive = next((d for d in self.drive_list(everything=True) if d.usable), None)
        if drive is not None:
            page.open_drive(drive)

    def _reopen_drive(self, key):
        """Indításkor: a legutóbb megnyitott meghajtó, ha megvan még; különben a Meghajtók lap."""
        drive = next((d for d in self.drive_list(everything=True) if d.key == key and d.usable), None)
        if drive is not None:
            self.open_any_drive(drive, self._restored_folder(drive))
        else:
            self.show_drives()

    def _restored_folder(self, drive) -> str:
        """Indításkor ott folytatja, ahol a kilépéskor volt; a kattintás viszont mindig a főoldalt nyitja."""
        return str(self.settings.value(f"files/last/{drive.key}", "") or "") if self.ctrl.opt("restore_session", True) else ""

    def last_folder(self, drive) -> str:
        """A meghajtón utoljára nézett almappa a jobb gombos menühöz; üres, ha nincs vagy már nem létezik."""
        if not drive.usable:
            return ""
        root = os.path.normpath(drive.path)
        for key in ("files/last_sub/", "files/last/"):       # a második: a 3.4.12 előtt megjegyzett hely
            path = str(self.settings.value(key + drive.key, "") or "")
            if path and os.path.normpath(path) != root and os.path.isdir(path):
                return path
        return ""

    def add_last_folder(self, menu, drive):
        """Az „Utolsó mappa megnyitása” menüpont, mellette a mappa neve; szürke, ha nincs hová visszamenni."""
        folder = self.last_folder(drive)
        name = menu.fontMetrics().elidedText(os.path.basename(folder), Qt.TextElideMode.ElideMiddle, 220)
        action = menu.addAction(lucide_icon("folder-open", "#5D6166"),
                                tr("Utolsó mappa megnyitása") + (f"\t{name}" if name else ""))
        action.setEnabled(bool(folder))
        action.setData(folder)
        return action

    def _open_in_pane(self, d, folder=""):
        fp = self.files_page.pane()
        if self.stack.currentIndex() == self.files_index and fp.drive and fp.drive.key == d.key:
            fp.go(folder or d.path)
        else:
            fp.open_drive(d, folder)
        self.stack.setCurrentIndex(self.files_index)
        self._mark_pane_drive()
        self.settings.setValue("last", self.files_index)
        self.settings.setValue("files/last_drive", d.key)

    def open_any_drive(self, drive, folder=""):
        """A meghajtó főoldala vagy a megadott mappája; olyan meghajtó is lehet, amelyik nincs a bal sávban."""
        if self.ctrl.locked:
            return
        index = next((i for i, d in self.drive_ids.items() if d.key == drive.key), None)
        if index is not None:                                # csatol, újracsatol vagy megnyit
            self.select(index, folder)
        elif drive.external and not drive.usable:
            self.external_volumes.operate(drive)
        elif not drive.usable:
            self.reconnect_drive(drive)
        else:
            self._open_in_pane(drive, folder)

    def _poll_drives(self):
        """Jelzések nélkül mindent sűrűn; jelzésekkel a külső programot csak percenként, biztonságból."""
        self.rebuild_drives()
        if not self.disk_events.works or time.monotonic() - self.external_volumes.asked > 60:
            self.external_volumes.refresh()

    def _drive_pace(self, seen):
        """Rejtett ablaknál a jelzések elegek; a lekérdezés csak ritkán néz körül."""
        if seen:
            self._poll_drives()
        self.drive_timer.start(3000 if seen or not self.disk_events.works else 30000)

    def rebuild_drives(self, force=False):
        """A kiválasztott és éppen csatolt meghajtók gombjai a sávban."""
        if self._side_moving() and not force:
            return                                         # húzás közben ne cserélje ki a gombokat
        drives = self.drive_list()
        sig = [(d.key, d.label, d.usable, d.device, d.external, d.total if d.network else 0, d.free if d.network else 0) for d in drives]
        if sig == self.drive_sig and not force:
            return
        self.drive_sig = sig
        open_drive, icons = self.files_page.drive, self.drive_icons()
        shown = self.stack.currentIndex() == self.files_index
        cur_key = open_drive.key if shown and open_drive else None
        before = list(self.drive_ids.values())
        gone = {d.key for d in before} - {d.key for d in drives}
        for i in list(self.drive_ids):
            btn = self.group.button(i)
            if btn is not None:
                self.group.removeButton(btn)
                self.drive_col.removeWidget(btn)
                btn.hide()
                btn.deleteLater()
        self.drive_ids.clear()
        for n, d in enumerate(drives):
            btn = SideButton(drive_icon_for(d), d.describe(), on_drop=lambda paths, d=d: self._drop_on_drive(d, paths),
                             parent=self.drive_box, label=d.label)
            if d.external or d.usable:
                btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                btn.customContextMenuRequested.connect(
                    lambda pos, b=btn, drive=d: self._volume_menu(b, drive, pos))
            if d.external:
                if d.mounted:
                    btn.setToolTip(d.describe() + "\nJobb kattintás – Leválasztás, leállítás")
                else:
                    btn.setAcceptDrops(False)
                    btn.setToolTip(d.describe() + tr("\nKattintás – Csatolás és megnyitás\nJobb kattintás – Leállítás"))
            btn.setFixedWidth(self.side.width() - 14)
            self.group.addButton(btn, 1000 + n)
            self.drive_col.addWidget(btn)
            self.place_order.add(btn, d.key)
            self.drive_ids[1000 + n] = d
            btn.setVisible(icons)
        self._show_drives_btn()
        self.files_page.drives_changed(drives)
        for key in gone:                                     # a második panelben megnyitott meghajtót kihúzták
            self.files_page.drive_removed(key)
        self.place_order.apply(["oldal:drives"] + [d.key for d in drives]
                               + ["oldal:phone", "oldal:programs", "oldal:clean"])
        self._mark_pane_drive()
        if cur_key is not None and self._drive_lost(open_drive, before, drives):
            if self.files_page.drive_picker.is_open():       # a listáról választották le: a lista marad
                self._open_any(self.files_page)
                self.files_page.drive_picker.open()
            else:
                self.select(self.home_index)                 # a megnyitott meghajtót kihúzták

    def _drive_lost(self, shown, before, now) -> bool:
        """Eltűnt-e a megnyitott meghajtó. A mappaként megnyitott hely (gyorsművelet, telefon) nincs a meghajtók közt:
        az csak azzal a meghajtóval együtt tűnik el, amelyiken van. A lemezhez nem nyúl, mert egy halott NAS megakasztaná."""
        if any(d.key == shown.key for d in now):
            return False
        drives = self.drive_list(everything=True)
        if not shown.folder:
            return not any(d.key == shown.key for d in drives)
        there, path = {d.path for d in drives if d.usable}, os.path.normpath(shown.path)
        return any(d.usable and d.path not in there
                   and (path + os.sep).startswith(os.path.normpath(d.path).rstrip(os.sep) + os.sep) for d in before)

    def _volume_menu(self, button, drive, pos):
        if self.ctrl.locked:
            return
        menu = QMenu(self)
        from .virusvizsgalat import start, stop_on
        action = stop = None
        if drive.external:
            action = menu.addAction(lucide_icon("eject", "#5D6166"), "Leválasztás" if drive.mounted else "Csatolás")
            stop = menu.addAction(lucide_icon("power", "#5D6166"),
                                  "Leválasztás és leállítás" if drive.mounted else "Leállítás (kihúzás előtt)")
            for a in (action, stop):
                a.setEnabled(drive.device not in self.external_volumes.jobs)
        last = self.add_last_folder(menu, drive) if drive.usable else None
        scan = menu.addAction(liquid_icon(QIcon.fromTheme("security-high")), "Meghajtó vírusvizsgálata") if drive.usable else None
        chosen = menu.exec(button.mapToGlobal(pos))
        menu.deleteLater()
        if chosen is None or chosen not in (action, stop, scan, last) or self.ctrl.locked or not self._still_there(drive):
            return
        if chosen is last:
            self.open_any_drive(drive, last.data())
        elif chosen is scan:
            start(self.ctrl, [drive.path])
        elif chosen is stop:
            stop_on(self.ctrl, drive.path)                          # a futó keresés foglalná a meghajtót
            self.external_volumes.stop(drive.device, drive.label)
        else:
            self.eject_drive(drive)

    def _still_there(self, drive) -> bool:
        """Megvan-e még ez a meghajtó, és közben nem cserélték-e ki alatta."""
        if not any(d.key == drive.key for d in self.drive_list(everything=True)):
            return False
        if drive.external and drive.mounted:
            current = drive_device(drive.path)
            return bool(current) and os.path.realpath(current) == drive.device
        return True

    def eject_drive(self, drive):
        """Leválasztás, a még nem csatoltnál csatolás."""
        if self.ctrl.locked or drive.device in self.external_volumes.jobs or not self._still_there(drive):
            return
        if drive.mounted:
            from .virusvizsgalat import stop_on
            stop_on(self.ctrl, drive.path)                          # a futó keresés foglalná a meghajtót
        self.external_volumes.operate(drive)

    def _offer_scan(self, path):
        """Most bedugott és csatolt meghajtó: megkérdezi, induljon-e víruskeresés (Beállítások → Biztonság)."""
        from .virusvizsgalat import ask_start
        ask_start(self.ctrl, path)

    def _disk_stopped(self, label, state, reason):
        """Csak akkor írja, hogy kihúzható, ha a lemez tényleg eltűnt a rendszerből."""
        if state == "off":
            self.ctrl.notify("Kihúzható", f"{label}: leválasztva és leállítva, biztonságosan kihúzhatod.")
        elif state == "unmounted":
            self.ctrl.notify("Leválasztva, de nem állt le",
                             f"{label}: az adatok kiíródtak, de a lemez áram alatt maradt. {reason}".strip())
        else:
            self.ctrl.notify("Ne húzd ki", f"{label}: nem sikerült leválasztani, lehet, hogy még használja valami.")
            QMessageBox.warning(self, APP_NAME, f"Nem sikerült leválasztani: {label}\n"
                                                f"Lehet, hogy egy program még használja.\n\n{reason}")
        self.rebuild_drives(force=True)
        self.home_page.rebuild_disks(force=True)

    def _volume_completed(self, dev, action, error):
        ftp = self.built("ftp_page")
        if error:
            self.picker_mounts.discard(dev)
            if ftp is not None:
                ftp.drive_mounted(dev, ok=False)
            title = "Nem sikerült leválasztani" if action == "unmount" else "Nem sikerült csatolni"
            QMessageBox.warning(self, APP_NAME, f"{title} ({dev}).\n{error[-400:]}")
            return
        self.rebuild_drives(force=True)
        self.home_page.rebuild_disks(force=True)
        if ftp is not None:
            ftp.drives_changed()
        if action == "mount" and ftp is not None and ftp.drive_mounted(dev):
            return                                  # a NAS oldalon kérték: ott nyílt meg
        if action == "mount" and dev in self.picker_mounts:
            self.picker_mounts.discard(dev)
            return                                  # a küldés fájlválasztójából kérték: ott nyílt meg
        if action == "mount":
            for index, drive in self.drive_ids.items():
                if drive.device == dev and drive.usable:
                    self.select(index)
                    break
        else:
            self.ctrl.notify("Leválasztva", dev)

    def rebuild_quick_actions(self):
        col = self.quick_actions_col
        while col.count():
            button = col.takeAt(0).widget()
            button.hide()
            button.deleteLater()
        entries = self.settings.value(QUICK_ACTIONS_KEY, [], type=list)
        self.sep3.setVisible(bool(entries))
        targets = {item["target"] for item in entries}
        if self.quick_targets is not None and self.ctrl.desktop_area in ("szabad", "teljes"):
            # a most felvett, már futó program is kapjon fület a felső sávban
            fresh = [item for item in entries if item["target"] not in self.quick_targets]
            if fresh and hasattr(self, "desktop_content_row"):
                from .desktop.programablak import discover_quick_windows
                discover_quick_windows(self, fresh)
        self.quick_targets = targets
        for item in entries:
            card = self.home_page.web_cards.get(item["target"]) if item["kind"] == "web" else None
            url = card.data["url"] if card is not None else ""
            button = SideButton(quick_action_icon(item, url), url or item["target"], label=item["label"],
                                parent=self.side)
            button.setAccessibleName(item["label"])
            button.setCheckable(False)
            button.setFixedWidth(self.side.width() - 14)
            button.clicked.connect(lambda _checked=False, entry=item: self._launch_quick_action(entry))
            button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            button.customContextMenuRequested.connect(
                lambda pos, b=button, entry=item: self._quick_action_menu(b, pos, entry))
            col.addWidget(button)
            self.quick_order.add(button, item)

    def _quick_action_menu(self, button, pos, item):
        from .desktop.programablak import fill_width_menu
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.addAction("Megnyitás", lambda: self._launch_quick_action(item))
        if item["kind"] == "app" and hasattr(self, "desktop_content_row"):
            fill_width_menu(menu.addMenu("Képernyő leosztása"), self)
        menu.addSeparator()
        # a menü bezárulása után: a gomb, amelyikhez tartozik, ekkor tűnik el
        menu.addAction(lucide_icon("trash-2", "#D9453A"), "Eltávolítás a bal sávból",
                       lambda: QTimer.singleShot(0, lambda: self.remove_quick_action(item)))
        menu.popup(button.mapToGlobal(pos))

    # --- webkártyák a bal sávban
    def web_in_side(self, cid):
        """A webkártya bejegyzése a bal sávban, vagy None."""
        return next((e for e in self.settings.value(QUICK_ACTIONS_KEY, [], type=list)
                     if e["kind"] == "web" and e["target"] == cid), None)

    def fill_web_side_menu(self, menu, cid):
        card = self.home_page.web_cards.get(cid)
        if card is None:
            return
        # a menü bezárulása után: ekkor épül újra a sáv
        if self.web_in_side(cid) is None:
            menu.addAction("Hozzáadás a bal sávhoz", lambda: QTimer.singleShot(0, lambda: self.add_web_action(cid)))
        else:
            menu.addAction("Eltávolítás a bal sávból",
                           lambda: QTimer.singleShot(0, lambda: self.remove_quick_action(self.web_in_side(cid))))

    def add_web_action(self, cid):
        card = self.home_page.web_cards.get(cid)
        if card is not None and self.web_in_side(cid) is None:
            self._save_quick_actions(self.settings.value(QUICK_ACTIONS_KEY, [], type=list)
                                     + [web_action(cid, card.data["title"])])

    def open_webcard(self, cid) -> bool:
        """Egy webkártya előhozása a bal sávból, ugyanúgy, mint egy programé; az elrejtettet is visszahozza."""
        home = self.home_page
        if self.ctrl.locked or cid not in home.web_cards:
            return False
        if cid not in home.dash.visible_ids():
            home.dash.show_card(cid)
        manager = getattr(self, "_quick_windows", None)
        if manager is not None:
            manager.sync_web()
            manager.show_web(cid)
            return True
        self.web_panel.selected = cid
        self.web_panel.sync()
        if self.stack.currentWidget() is home:
            home.home_scroll.ensureWidgetVisible(home.web_cards[cid], 0, 0)
        return True

    def _sync_web_actions(self, *_):
        """Az átnevezett webkártya neve a sávban is változik, a törölté lekerül róla."""
        cards = self.home_page.web_cards
        old = self.settings.value(QUICK_ACTIONS_KEY, [], type=list)
        new = [e if e["kind"] != "web" else web_action(e["target"], cards[e["target"]].data["title"])
               for e in old if e["kind"] != "web" or e["target"] in cards]
        if new != old:
            self._save_quick_actions(new)

    def _web_action_icon(self, name):
        for button in self.quick_order.buttons():
            item = button.order_key
            card = self.home_page.web_cards.get(item["target"]) if item["kind"] == "web" else None
            if card is not None and webikonok.host(card.data["url"]) == name:
                button.setIcon(quick_action_icon(item, card.data["url"]))

    def remove_quick_action(self, item):
        """Egy felvett program, mappa vagy profil levétele a bal sávról. Maga a program vagy a mappa megmarad."""
        entries = self.settings.value(QUICK_ACTIONS_KEY, [], type=list)
        left = [e for e in entries if e != item]
        if len(left) == len(entries):
            return
        self._save_quick_actions(left)

    def _save_quick_actions(self, entries):
        self.settings.setValue(QUICK_ACTIONS_KEY, entries)
        card = getattr(self.settings_form, "quick_actions", None)
        if card is not None:                             # a nyitott Beállítások listája is kövesse
            card.favorites.entries = list(entries)
            card.favorites._refresh()
        self.rebuild_quick_actions()

    def _launch_quick_action(self, item):
        if self.ctrl.locked:
            return
        if item["kind"] == "web":
            if not self.open_webcard(item["target"]):
                self.ctrl._notify("Gyorsműveletek", "A mentett cél nem található.", self.ctrl.app_icon, 6000)
        elif item["kind"] == "folder" and os.path.isdir(item["target"]):
            self.open_folder(item["target"], item["label"])
        else:
            launch_quick_action(item, self.home_page.c_rgb, self,
                                lambda message: self.ctrl._notify("Gyorsműveletek", message, self.ctrl.app_icon, 6000),
                                place_window=self.ctrl.desktop_area in ("szabad", "teljes"))

    def open_folder(self, path: str, label: str = "", root: str = "", key: str = "", reveal: str = ""):
        """Egy mappa a Kapocs fájlkezelőjében, ami nem a bal sáv egyik meghajtója (pl. a telefon
        csatolt tárhelye): saját „meghajtóként” nyílik meg, root a gyökere. Meghajtón lévő fájlhoz
        a show_in_files() való."""
        if self.ctrl.locked:
            return
        fp = self.files_page.pane()
        fp.open_drive(Drive(key or f"mappa:{root or path}", root or path,
                            label or os.path.basename(path) or path), path)
        self.group.setExclusive(False)
        for b in self.group.buttons():
            b.setChecked(False)
        self.group.setExclusive(True)
        self.stack.setCurrentIndex(self.files_index)
        if reveal:
            fp.reveal(reveal)

    def reconnect_drive(self, d):
        """Nem elérhető hálózati meghajtó (NAS): újracsatolás kérdés és jelszó után."""
        if getattr(self, "_reconnecting", False):
            return
        why = ("nem válaszol – lehet, hogy ki van kapcsolva, vagy nincs hálózat" if not d.online
               else "nincs csatolva")
        wake = False
        if not d.online and mac_for(d.network):          # ismerjük a MAC-et: fel is tudjuk ébreszteni
            box = QMessageBox(QMessageBox.Icon.Question, APP_NAME,
                              f"{d.label} ({d.network}) {why}.\n\nFelébresszem (Wake-on-LAN), és utána "
                              "újracsatoljam? Az indulás egy-két percig is eltarthat.", parent=self)
            b_wake = box.addButton("Ébresztés és csatolás", QMessageBox.ButtonRole.AcceptRole)
            b_mount = box.addButton("Csak újracsatolás", QMessageBox.ButtonRole.ActionRole)
            box.addButton("Mégse", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(b_wake)
            box.exec()
            if box.clickedButton() not in (b_wake, b_mount):
                return
            wake = box.clickedButton() is b_wake
        elif not confirm(self, f"{d.label} ({d.network}) {why}.\n\nMegpróbáljam újracsatolni? "
                               "A rendszer kéri a jelszavad."):
            return
        self._reconnecting = True
        if wake:
            self.ctrl.notify("Ébresztés", f"{d.label}: ébresztő csomag elküldve, várom, hogy elinduljon…")
        job = ReconnectJob(self)
        job.done.connect(lambda err, d=d, job=job: self._reconnected(d, err, job))
        job.start(d, wake=wake)

    def _reconnected(self, d, err, job):
        self._reconnecting = False
        job.deleteLater()
        if err:
            QMessageBox.warning(self, APP_NAME, f"{d.label}: nem sikerült csatolni.\n\n{err}\n\n"
                                "Nézd meg, be van-e kapcsolva a NAS, és ugyanazon a hálózaton van-e a gép.")
        self.rebuild_drives(force=True)
        self.home_page.rebuild_disks(force=True)
        if not err:
            for i, dd in self.drive_ids.items():
                if dd.key == d.key and dd.usable:
                    self.select(i)
                    break

    def _drop_on_phone(self, paths):
        """A Telefon ikonra húzott fájlok: KDE Connecttel a telefonra (ha egy van, egyből)."""
        devs = self.ctrl.kdc.devices()
        if not devs:
            QMessageBox.information(self, APP_NAME, "Nincs csatlakozott telefon (KDE Connect).")
            return
        d = devs[0]
        if len(devs) > 1:
            names = [x["name"] for x in devs]
            choice, ok = QInputDialog.getItem(self, APP_NAME, "Melyik eszközre?", names, 0, False)
            if not ok:
                return
            d = devs[names.index(choice)]
        self.ctrl.kdc.share(d["id"], paths)

    def _drop_on_drive(self, drive, paths):
        """Meghajtó-ikonra húzott fájlok: másolás a meghajtó gyökerébe (kérdés után)."""
        if not confirm(self, tr(f"Átmásolod ide: {drive.label} ({drive.path})?\n")
                             + "\n".join("• " + os.path.basename(p) for p in paths[:8])):
            return
        transfer(self.files_page.ops, self, paths, drive.path, False)

    def current_service(self):
        i = self.stack.currentIndex()
        return self.ctrl.services[i] if 0 <= i < len(self.ctrl.services) else None

    # --- zárolás
    # --- kicsúszó bal sáv
    def eventFilter(self, obj, event):
        t = event.type()
        if (t == QEvent.Type.Show and self._theme_palette is not None and isinstance(obj, QWidget)
                and obj.isWindow() and obj is not self
                and (isinstance(obj, QDialog) or obj.windowType() == Qt.WindowType.Popup)):
            self._keep_theme_colors(obj)
        if t == QEvent.Type.Show and isinstance(obj, QAbstractItemView):
            keep_bar_ground(obj)
        if t in (QEvent.Type.MouseButtonPress, QEvent.Type.FocusIn) and isinstance(obj, QWidget):
            self.web_panel.remember(obj)
        if t in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
            btn = event.button()
            if btn in (Qt.MouseButton.BackButton, Qt.MouseButton.ForwardButton):
                if t == QEvent.Type.MouseButtonPress:
                    if self._handle_mouse_nav(self._mouse_target(obj, event), btn):
                        return True
                else:
                    win = self._mouse_window(obj)
                    if win is self or (win is not None and hasattr(win, "view")):
                        return True
        if obj is self.side and t in (QEvent.Type.Enter, QEvent.Type.Leave):
            if t == QEvent.Type.Enter and self.side_names() == "all":
                self.side_close_timer.stop()
                if self.side.width() < SIDE_WIDE:
                    self.side_open_timer.start()
            elif t == QEvent.Type.Leave:
                self.side_open_timer.stop()
                if self.side.width() > SIDE_NARROW:
                    self.side_close_timer.start()
        return super().eventFilter(obj, event)

    def side_names(self) -> str:
        """A bal sáv nevei: "one" – csak a rámutatott ikoné, "all" – kicsúszó sáv, "none" – csak ikonok."""
        chosen = str(self.ctrl.settings.value("opt/side_names", "") or "")
        if chosen in ("one", "all", "none"):
            return chosen
        return "one" if self.ctrl.opt("side_expand", True) else "none"      # a 3.5.4 előtti ki-be kapcsoló

    def _slide_side(self, wide: bool):
        if wide and not self.side.underMouse():
            return                                   # közben már elment az egér
        layer = self.side_layer
        if not wide and (QApplication.mouseButtons() != Qt.MouseButton.NoButton or layer is not None and layer.holds()):
            self.side_close_timer.start()            # húzás közben (fájl egy ikonra) ne csukódjon be
            return
        if wide and layer is not None:
            layer.open()
        self.side_anim.stop()
        self.side_anim.setStartValue(self.side.width())
        self.side_anim.setEndValue(SIDE_WIDE if wide else SIDE_NARROW)
        self.side_anim.setDuration(felulet.duration(190))
        self.side_anim.start()

    def _side_settled(self):
        if self.side_layer is not None and self.side.width() <= SIDE_NARROW:
            self.side_layer.home()

    def _set_side_width(self, w: int):
        self.side.resize(w, self.central.height())
        for b in self.side.findChildren(SideButton):
            b.setFixedWidth(w - 14)

        sync_sidebar = getattr(self, "sync_desktop_sidebar_overlay", None)
        if sync_sidebar is not None:
            sync_sidebar()

    def set_locked(self, locked: bool):
        if locked and getattr(self.stack, "slide", None):
            self.stack.slide.stop()
        if locked:
            self.side_anim.stop()
            self._set_side_width(SIDE_NARROW)
            self._side_settled()
        for w in (self.side, self.side_space, self.stack):
            w.setVisible(not locked)
        self.side_line.setVisible(not locked and not self.ctrl.opt("glass", True))
        self.web_panel.setVisible(not locked and self.web_panel.card is not None)
        if getattr(self, "_quick_windows", None) is not None:
            self._quick_windows.show_frame()
        if locked:
            self.lock_screen.setGeometry(self.central.rect())
            manager = getattr(self, "_quick_windows", None)
            if manager is not None:
                manager.preview.clear()
            self.lock_screen.show()
            self.lock_screen.raise_()
        else:
            self.lock_screen.hide()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.side.resize(self.side.width(), self.central.height())
        self._fit_lock()

    def showEvent(self, e):
        super().showEvent(e)
        self.side.resize(self.side.width(), self.central.height())
        self._fit_lock()

    def _fit_lock(self):
        if not self.lock_screen.isHidden():          # (rejtett ablaknál is: isHidden, nem isVisible)
            self.lock_screen.setGeometry(self.central.rect())
            self.lock_screen.raise_()

    def show_in_files(self, path: str) -> bool:
        """Megnyitja a fájl mappáját a Kapocs fájlkezelőjében, és kijelöli a fájlt.
        False, ha egyik meghajtón sincs (akkor a hívó a rendszer fájlkezelőjét nyitja)."""
        if self.ctrl.locked or not path or not os.path.exists(path):
            return False
        path = os.path.realpath(path)
        folder = path if os.path.isdir(path) else os.path.dirname(path)

        def holds(d):
            root = os.path.normpath(d.path)
            return root == "/" or folder == root or folder.startswith(root + os.sep)
        candidates = list(mounted_drives())
        for more in (cloud_drives, ftp_drives):     # Google Drive, FTP / SFTP: ott is helyben jelöli ki
            try:
                candidates += more()
            except Exception:                        # noqa: BLE001 – egy hibás forrás ne vigye el a többit
                pass
        drives = [d for d in candidates if getattr(d, "usable", True) and holds(d)]
        if not drives:
            return False
        drive = max(drives, key=lambda d: len(os.path.normpath(d.path)))
        page = self.files_page.pane()
        page.open_drive(drive, folder)
        self.stack.setCurrentIndex(self.files_index)
        idx = next((i for i, d in self.drive_ids.items() if d.key == drive.key), None)
        if idx is not None:
            self.group.button(idx).setChecked(True)
        else:
            self.group.setExclusive(False)
            for b in self.group.buttons():
                b.setChecked(False)
            self.group.setExclusive(True)
        if path != folder:
            page.reveal(path)
        self.ctrl.show_window()
        return True

    def first_page(self, *_):
        """Két lapnál (nem széles képernyőn) a Kapocs lapjára vált, ha épp egy program takarja."""
        manager = getattr(self, "_quick_windows", None)
        if manager is not None:
            manager.pager.left()

    def select(self, index: int, folder=""):
        if self.ctrl.locked:
            return
        self.first_page()
        if index == self.settings_index:
            self.open_settings(self.current_tab())
            return
        if index in self.drive_ids:
            d = self.drive_ids[index]
            if not d.usable:                 # kikapcsolt / elérhetetlen NAS: újracsatolás
                btn = self.group.button(index)
                if btn is not None:
                    self.group.setExclusive(False)
                    btn.setChecked(False)
                    self.group.setExclusive(True)
                if d.external:
                    self.external_volumes.operate(d)
                else:
                    self.reconnect_drive(d)
                return
            self._open_in_pane(d, folder)
            return
        if index == self.files_index:
            self.show_drives()
            return
        valid = list(range(len(self.ctrl.services))) + [self.home_index, self.phone_index, self.clean_index,
                                                         self.programs_index, self.ftp_index, self.router_index,
                                                         self.vacuum_index]
        if self.ctrl.opt("show_remote", True):
            valid.append(self.remote_index)
        if self.ctrl.opt("show_nearby", True):
            valid.append(self.nearby_index)
        if self.ctrl.opt("show_downloads", True):
            valid.append(self.downloads_index)
        if index not in valid:
            index = self.home_index
        if index in (self.remote_index, self.nearby_index):
            self.stack.setCurrentWidget(self.send_scroll)
            if index == self.remote_index and self.ctrl.opt("show_nearby", True):
                self._scroll_to_section(self.send_scroll, self.remote_page)
            else:
                self.send_scroll.verticalScrollBar().setValue(0)
            btn = self.send_btn
        elif index in (self.phone_index, self.vacuum_index):
            self.stack.setCurrentWidget(self.phone_page)
            if index == self.vacuum_index:
                self._scroll_to_section(self.phone_page.scroll, self.vacuum_page)
            else:
                self.phone_page.scroll.verticalScrollBar().setValue(0)
            btn = self.phone_btn
        else:
            self.stack.setCurrentIndex(index)
            btn = self.group.button(index)
        if btn is not None:
            btn.setChecked(True)
        svc = self.current_service()
        if svc is not None:
            svc.view.setFocus()
        self.settings.setValue("last", index)

    def reload(self):
        if self.stack.currentIndex() == self.files_index:
            self.files_page.pane().refresh()
            return
        svc = self.current_service()
        if svc is not None:
            svc.view.reload()

    def zoom(self, delta):
        svc = self.current_service()
        if svc is None:
            return
        z = (self.ctrl.default_zoom() if delta is None
             else min(3.0, max(0.3, svc.view.zoomFactor() + delta)))
        svc.view.setZoomFactor(z)
        self.settings.setValue(f"zoom/{svc.key}", z)

    def closeEvent(self, event):
        if not getattr(self.ctrl, "desktop_area", None):
            self.settings.setValue("geometry", self.saveGeometry())
        resume = getattr(self, "desktop_resume", None)
        if resume is not None and not self.ctrl.quitting:
            # A háttérréteget nem a felhasználó zárta be, hanem a rendszer: elaludt vagy kikapcsolt a monitor.
            event.ignore()
            self.hide()
            if self.ctrl.lock_enabled() and self.ctrl.opt("lock_hide", True):
                self.ctrl.lock()
            resume.dismissed()
            return
        if (self.ctrl.tray is not None and not self.ctrl.quitting
                and self.ctrl.opt("close_to_tray", True)):
            event.ignore()
            self.hide()
            if self.ctrl.lock_enabled() and self.ctrl.opt("lock_hide", True):
                self.ctrl.lock()
        else:
            self.ctrl.quit()
            if self.ctrl.quitting:
                event.accept()
            else:                       # a kilépést visszavonta (futó átvitel miatt)
                event.ignore()


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
