"""A KDE Plasma Wayland asztali rétege és a Kapocs kezdőlapjának asztali nézete."""

import ctypes
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import tempfile

AREAS = ("teljes", "bal", "jobb", "alul", "szabad")
DEFAULT_AREA = "szabad"

def add_pause_button(page, runtime, *, live_page=False):
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QToolButton
    from ..common import header_icon
    from ..kezdolap import _hdr_icon_color
    from .szunet import is_paused, set_paused

    power_row = page.header_right.itemAt(0).layout()
    power_button = power_row.itemAt(power_row.count() - 1).widget()
    button = QToolButton()
    button.setFixedSize(power_button.size())
    button.setIconSize(power_button.iconSize())
    button.setCursor(power_button.cursor())
    button.setStyleSheet(power_button.styleSheet())

    def update_button():
        paused = is_paused(runtime)
        label = "Háttér folytatása" if paused else "Háttér szüneteltetése"
        if live_page and page.isVisible():
            if paused:
                page.timer.stop()
            elif not page.timer.isActive():
                page.tick()
                page.timer.start(2000)
        button.setIcon(header_icon("play" if paused else "pause", _hdr_icon_color(), 40))   # mint a többi fejlécikon
        button.setToolTip(label)
        button.setAccessibleName(label)

    def toggle():
        set_paused(runtime, not is_paused(runtime))
        update_button()

    button.clicked.connect(toggle)
    power_row.insertWidget(max(1, power_row.count() - 5), button)
    timer = QTimer(button, interval=2000)
    timer.timeout.connect(update_button)
    timer.start()
    update_button()
    return button


def widen_messenger(page):
    from PyQt6.QtWebEngineCore import QWebEngineScript

    source = Path(__file__).with_name("messenger-layout.js").read_text(encoding="utf-8")
    script = QWebEngineScript()
    script.setName("Kapocs Messenger wide layout")
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
    script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
    script.setSourceCode(source)
    page.scripts().insert(script)
    if not page.url().isEmpty():
        page.runJavaScript(source, script.worldId())


def _layer_library(runtime):
    source = Path(__file__).with_name("plasma-layer.cpp")
    runtime.mkdir(mode=0o700, exist_ok=True)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()[:16]
    library_path = runtime / f"plasma-layer-{digest}.so"
    if not library_path.exists():
        flags = subprocess.check_output(["pkg-config", "--cflags", "--libs", "Qt6Gui"], text=True)
        with tempfile.TemporaryDirectory(dir=runtime) as build:
            library = Path(build) / library_path.name
            subprocess.run(
                ["g++", "-shared", "-fPIC", str(source), *shlex.split(flags),
                 "-lLayerShellQtInterface", "-o", str(library)], check=True,
            )
            library.replace(library_path)
    return ctypes.CDLL(str(library_path))


def build_desktop_layer(runtime):
    attach = _layer_library(runtime).kapocs_attach_to_desktop
    attach.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    attach.restype = ctypes.c_bool
    return attach


def cover_screen(runtime):
    """A képernyővédő ablakát minden más fölé teszi; csak Waylanden."""
    from PyQt6.QtGui import QGuiApplication

    if not QGuiApplication.platformName().startswith("wayland"):
        return None
    cover = _layer_library(runtime).kapocs_cover_screen
    cover.argtypes = [ctypes.c_void_p]
    cover.restype = ctypes.c_bool
    return cover


def float_window(runtime):
    """A kis mérők ablakát a képernyő adott pontjára és rétegére teszi; csak Waylanden."""
    from PyQt6.QtGui import QGuiApplication

    if not QGuiApplication.platformName().startswith("wayland"):
        return None
    place = _layer_library(runtime).kapocs_float_window
    place.argtypes = [ctypes.c_void_p] + [ctypes.c_int] * 5
    place.restype = ctypes.c_bool
    return place


def inset_desktop_content(window, screen, area="teljes"):
    full = screen.geometry()
    usable = screen.availableGeometry()
    top = 0 if area == "alul" else max(0, usable.top() - full.top())
    bottom = max(0, full.bottom() - usable.bottom())
    window.central.layout().setContentsMargins(0, top, 0, bottom)
    window.side.layout().setContentsMargins(0, top, 0, bottom)


def configure_desktop_cards(page, screen_width, area="teljes", screen_height=1080):
    from PyQt6.QtCore import QSettings
    from ..kezdolap_racs import load_layout, save_layout
    from .default_layout import apply_initial_layout
    from .szabad_racs import BASE_COLUMNS, fit_grid_to_width

    dash = page.dash
    columns = fit_grid_to_width(dash, screen_width)
    scale = min(1.0, 1920 / max(1, screen_width))
    settings_name = "kapocs-desktop-preview"
    if area != "teljes":
        settings_name += f"-{area}"
    settings = QSettings("kapocs", settings_name)
    has_saved_layout = settings.contains("home/layout")
    saved_columns = settings.value("home/layout_columns", BASE_COLUMNS, type=int)
    if has_saved_layout:
        layout = load_layout(settings, dash.defaults)
        raw_spans = {
            key: span * (columns / saved_columns if saved_columns > 0 else 1)
            for key, span in layout["span"].items()
        }
        # A mentésben még nem szereplő kártyák a normál, 12 oszlopos alapértékből indulnak.
        try:
            saved_spans = json.loads(settings.value("home/layout", "{}")).get("span", {})
        except (ValueError, AttributeError):
            saved_spans = {}
        layout["span"] = {
            key: max(1, min(columns, round(raw_spans[key] if key in saved_spans else span * scale * columns / BASE_COLUMNS)))
            for key, span in dash.defaults.items()
        }
        dash.layout_data = layout
    else:
        dash.layout_data["span"] = {
            key: max(1, round(span * scale * columns / BASE_COLUMNS))
            for key, span in dash.layout_data["span"].items()
        }
    dash.default_span_scale = scale * columns / BASE_COLUMNS
    dash.defaults.update({key: max(1, round(span * dash.default_span_scale)) for key, span in dash.defaults.items()})
    if has_saved_layout and saved_columns != columns:
        save_layout(settings, dash.layout_data)
    if area == "szabad":
        dash.initial = lambda: apply_initial_layout(dash, settings, columns, screen_width, screen_height)
        dash.initial()
    settings.setValue("home/layout_columns", columns)
    settings.sync()
    dash.settings = settings
    dash.scroll = page.home_scroll
    dash.load_positions()


SIDE_GLASS_INSET = 4        # a bal sáv üvege ennyivel a sáv széle előtt ér véget (DesktopSidebar)


def is_ultrawide(geometry):
    return geometry.width() >= 2 * geometry.height()


def configure_desktop_presentation(window, handle, area):
    from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
    from ..kezdolap_elemek import GlassFrame, home_style
    from PyQt6.QtCore import QPoint, QRect, QTimer
    from PyQt6.QtGui import QRegion
    from ..common import FRAME, GAP, crystal
    from .programablak import quick_width

    page = window.home_page
    central = window.central
    outer = central.layout()
    outer.removeWidget(window.stack)
    web_panel = getattr(window, "web_panel", None)
    if web_panel is not None:
        outer.removeWidget(web_panel)
    column = QVBoxLayout()
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(GAP)
    outer.addLayout(column, 1)
    header = page.header_glass
    # a bal sáv üvege 4 képponttal a sáv széle előtt ér véget: a rés mellette is GAP legyen, mint fent
    margins = page.home_body_layout.contentsMargins()
    margins.setLeft(max(0, GAP - SIDE_GLASS_INSET))
    margins.setRight(GAP)
    page.home_body_layout.setContentsMargins(margins)
    page.home_body_layout.setSpacing(GAP)
    page.home_body_layout.removeWidget(header)
    page.home_scroll.setViewportMargins(0, 0, 0, GAP)
    header_row = QHBoxLayout()
    header_row.setContentsMargins(margins.left(), GAP, margins.right(), 0)
    header_row.addWidget(header)
    column.addLayout(header_row)

    content_row = QHBoxLayout()
    content_row.setSpacing(0)
    right_space = QWidget(central)
    right_space.setFixedWidth(0)
    frame = GlassFrame(central)
    frame.setObjectName("desktopPageFrame")
    # Az oldal tartalma nem szélesítheti az ablakot: a jobb oldali hely az ablak szélességéből jön ki (update_input),
    # így egy túl széles sor negyedmásodpercenként tovább tolná jobbra a fejlécet.
    frame.setMinimumWidth(1)
    frame_layout = QVBoxLayout(frame)
    frame_layout.setContentsMargins(0, 0, 0, 0)
    frame_layout.addWidget(window.stack)
    content_row.addWidget(frame, 1)
    if web_panel is not None:
        content_row.addWidget(web_panel, 1)
    content_row.addWidget(right_space)
    window.desktop_content_row = content_row
    window.desktop_page_frame = frame
    if web_panel is not None:
        web_panel.apply_style(window.ctrl.opt("glass", True))
    column.addLayout(content_row, 1)
    window.side.raise_()
    current_mask = None
    current_frame_style = None
    current_sidebar_mask = None

    def shows_through():
        """Átlátszó üvegnél az oldal is látszik a nyitott sáv mögött; a webnézet nem, mert az a sáv fölé rajzolna."""
        from PyQt6.QtWebEngineWidgets import QWebEngineView
        glass, current = crystal(), window.stack.currentWidget()
        return (glass["strength"] > 0 and glass["fill"] is not None and current is not None
                and not isinstance(current, QWebEngineView)
                and not any(view.isVisibleTo(current) for view in current.findChildren(QWebEngineView)))

    def sync_sidebar_overlay():
        nonlocal current_sidebar_mask
        mask = QRegion()
        if window.stack.currentWidget() is not page and not window.ctrl.locked and not shows_through():
            # A webnézet a nyitott sáv alatt ne rajzoljon, de maradjon a helyén.
            # A sáv üvege 4 képponttal a széle előtt véget ér: az oldal addig látsszon, különben csík marad köztük.
            overlap = min(frame.width(), window.side.geometry().right() + 1 - SIDE_GLASS_INSET - frame.x())
            if 0 < overlap < frame.width():
                mask = QRegion(overlap, 0, frame.width() - overlap, frame.height())
        if current_sidebar_mask != mask:
            current_sidebar_mask = mask
            if mask.isEmpty():
                frame.clearMask()
            else:
                frame.setMask(mask)
        if not window.ctrl.locked:
            window.side.raise_()

    window.sync_desktop_sidebar_overlay = sync_sidebar_overlay

    def update_input():
        nonlocal current_mask, current_frame_style
        on_home = window.stack.currentWidget() is page
        screen = handle.screen().geometry()
        # az oldal a megnyitott programok mellett lévő részt kapja (alapból a képernyő felét)
        half = screen.width() - round(screen.width() * (quick_width(window) or 50) / 100)
        has_web = web_panel is not None and not web_panel.isHidden()
        limited = (not has_web and not on_home and not window.ctrl.locked and area in ("teljes", "szabad", "alul")
                   and is_ultrawide(screen) and central.width() > half)
        # a beállított háttér a teljes képernyőt kitölti; a jobb fele ettől még átkattintható az asztalra
        boundary = half if limited and not central.enabled else None
        transparent = area == "szabad" and not window.ctrl.locked and (on_home or central.enabled)
        header.setVisible(not window.ctrl.locked)
        framed = not on_home and not window.ctrl.locked
        # két lapnál a webkártya a teljes lapot kapja, a bal oldal addig nem látszik
        pager = getattr(getattr(window, "_quick_windows", None), "pager", None)
        frame.setVisible(not window.ctrl.locked and not (has_web and pager is not None and pager.active))
        glass = window.ctrl.opt("glass", True) if framed else False
        frame_style = home_style(True).replace("#hcard", "#desktopPageFrame") if glass else ""
        if current_frame_style != frame_style:
            current_frame_style = frame_style
            frame.setStyleSheet(frame_style)
            inset = FRAME if glass else 0
            frame_layout.setContentsMargins(inset, inset, inset, inset)
        left = 0 if on_home else margins.left()
        # fél képernyőnél a hézagot a jobb oldali programablak adja, különben kétszer lenne meg
        right = 0 if on_home or limited else margins.right()
        bottom = 0 if on_home else GAP
        if content_row.contentsMargins().left() != left or content_row.contentsMargins().bottom() != bottom:
            content_row.setContentsMargins(left, 0, right, bottom)
        right_width = min(central.width(), screen.width()) - half if limited else 0
        if right_space.width() != right_width:
            right_space.setFixedWidth(right_width)
        if has_web:
            web_panel.align()
        if central.transparent_home != transparent or central.page_boundary != boundary:
            central.transparent_home = transparent
            central.page_boundary = boundary
            central.update()

        def widget_region(widget):
            return QRect(widget.mapTo(window, QPoint()), widget.size())

        mask = QRegion()
        if limited:
            mask = QRegion(QRect(central.mapTo(window, QPoint()), central.size()))
            mask = mask.intersected(QRegion(0, 0, half, window.height()))
            mask = mask.united(QRegion(widget_region(header)))
        elif transparent and on_home and not page.dash.editing:
            header_rect = widget_region(header)
            mask = QRegion(header_rect).united(QRegion(widget_region(window.side)))
            viewport = widget_region(page.home_scroll.viewport())
            for cid in page.dash.visible_ids():
                card = page.dash.cards[cid][0]
                if card.isVisible():
                    mask = mask.united(QRegion(widget_region(card).intersected(viewport)))
            bar = page.home_scroll.verticalScrollBar()
            if bar.isVisible():
                mask = mask.united(QRegion(widget_region(bar)))
        split = getattr(getattr(window, "_quick_windows", None), "split", None)
        if not mask.isEmpty() and split is not None and split.isVisible():      # az osztóvonal is megfogható
            mask = mask.united(QRegion(widget_region(split)))
        sync_sidebar_overlay()
        if current_mask != mask:
            current_mask = mask
            handle.setMask(mask)

    # Görgetéskor a kattintható terület azonnal kövesse a kártyákat, és a mozgás végén
    # egy teljes újrafestés is fusson, ne csak a következő adatfrissítés.
    settle = QTimer(window, singleShot=True, interval=60)
    settle.timeout.connect(window.update)

    def scrolled(*_):
        update_input()
        central.update()
        settle.start()

    for scrollbar in (page.home_scroll.verticalScrollBar(), page.home_scroll.horizontalScrollBar()):
        scrollbar.valueChanged.connect(scrolled)
    window.stack.currentChanged.connect(update_input)
    if hasattr(page, "dash"):
        def even_out(*_):
            if window.stack.currentWidget() is page:
                QTimer.singleShot(1500, page.dash.even_out)

        window.stack.currentChanged.connect(even_out)
        even_out()
    timer = QTimer(window, interval=250)
    timer.timeout.connect(update_input)
    timer.start()
    update_input()
    return timer


def configure_desktop(controller, runtime, attach, area):
    from PyQt6 import sip
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QGuiApplication

    if not QGuiApplication.platformName().startswith("wayland"):
        raise RuntimeError("Az asztali réteghez Wayland munkamenet szükséges.")
    window = controller.window
    window.setWindowFlag(Qt.WindowType.FramelessWindowHint)
    window.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    window.winId()
    handle = window.windowHandle()
    screen = handle.screen()
    geometry = screen.geometry()
    side = {"bal": -1, "teljes": 0, "jobb": 1, "alul": 2, "szabad": 0}[area]
    width = geometry.width() // 2 if area in ("bal", "jobb") else geometry.width()
    extent = geometry.height() // 2 if area == "alul" else width
    if not attach(sip.unwrapinstance(handle), side, extent):
        raise RuntimeError("A Kapocs felületét nem sikerült a háttérréteghez csatlakoztatni.")
    inset_desktop_content(window, screen, area)
    configure_desktop_cards(window.home_page, width, area, geometry.height())
    screen.availableGeometryChanged.connect(lambda _: inset_desktop_content(window, screen, area))
    if area == "szabad":
        window.select(window.home_index)
    configure_desktop_presentation(window, handle, area)
    if area in ("szabad", "teljes"):
        from PyQt6.QtCore import QTimer
        from ..kezdolap_gyors import QUICK_ACTIONS_KEY
        from .programablak import _manager, discover_quick_windows

        _manager(window)                       # a webkártyák gombjai indított program nélkül is látszanak
        QTimer.singleShot(0, lambda: discover_quick_windows(
            window, controller.settings.value(QUICK_ACTIONS_KEY, [], type=list)))
    from .ebredes import DesktopResumeWatcher

    window.desktop_resume = DesktopResumeWatcher(window)
    add_pause_button(window.home_page, runtime, live_page=True)
    for service in controller.services:
        zoom = 1.0 if service.key in ("gmail", "messenger") else min(service.view.zoomFactor(), 0.8)
        service.view.setZoomFactor(zoom)
        if service.key == "messenger":
            widen_messenger(service.view.page())



def runtime_directory():
    from PyQt6.QtCore import QStandardPaths

    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.RuntimeLocation)) / "kapocs-wallpaper-probe"


def apply_desktop_widgets(area):
    from .. import ablak, kezdolap, kezdolap_hutes
    from .asztali_uveg import DesktopSidebar, TransparentDesktopCentral
    from .kompakt_kartyak import DesktopHomePage
    from .kompakt_vezerlok import DesktopCoolingController, DesktopOpenRGBCard
    from .szabad_racs import DesktopDashboard

    kezdolap.DashWidget = DesktopDashboard
    ablak.HomePage = DesktopHomePage
    kezdolap.OpenRGBCard = DesktopOpenRGBCard
    kezdolap_hutes._CoolerControlController = DesktopCoolingController
    ablak.GlassSidebar = DesktopSidebar
    ablak.GlassCentral = TransparentDesktopCentral


def desktop_arguments(argv):
    """Kiveszi az asztali kapcsolót úgy, hogy a fájlokat és a többi kapcsolót megőrzi."""
    area = None
    rest = []
    for arg in argv:
        if arg == "--desktop":
            area = DEFAULT_AREA
        elif arg.startswith("--desktop="):
            area = arg.split("=", 1)[1]
            if area not in AREAS:
                raise ValueError(f"Ismeretlen asztali terület: {area}. Választható: {', '.join(AREAS)}.")
        elif arg != "--window":
            rest.append(arg)
    return area, rest


RUN_MODE_KEY = "opt/run_mode"                # "" (mint eddig) | "desktop" | "window" – Beállítások → Általános


def choose_area(flag, force_window, mode, desktop_possible, command="show"):
    """(asztali terület vagy None, a parancssor kérte-e). A Beállításokban választott mód erősebb az indítóban lévő
    --desktop kapcsolónál, különben a menüből mindig a régi mód nyílna meg; a --window mindig érvényes."""
    if force_window or mode == "window":
        return None, False
    if mode == "desktop":
        return (flag or saved_desktop_area() or DEFAULT_AREA if desktop_possible else None), False
    if flag:
        return flag, True
    return (saved_desktop_area() if desktop_possible and command == "show" else None), False


def saved_desktop_area():
    """Az előző asztali próba elrendezése, a szabad nézetet előnyben részesítve."""
    from PyQt6.QtCore import QSettings

    for area in ("szabad", "teljes", "bal", "jobb", "alul"):
        profile = "kapocs-desktop-preview"
        if area != "teljes":
            profile += f"-{area}"
        settings = QSettings("kapocs", profile)
        for key in ("home/desktop_card_positions", "home/layout"):
            try:
                saved = json.loads(settings.value(key, "{}"))
            except (TypeError, ValueError):
                continue
            if isinstance(saved, dict) and saved:
                return area
    return None
