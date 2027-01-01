"""Beállítások kategóriákkal és keresővel."""
from types import SimpleNamespace

from PyQt6.QtWidgets import QKeySequenceEdit

from .frissites import *  # noqa: F401,F403
from .zar import *  # noqa: F401,F403
from .kezdolap_gyors import QuickActionsCard
from .desktop import RUN_MODE_KEY
from .letoltes_vezerlok import BY_TYPE_KEY, TYPE_FOLDERS
from .elo_beszelgetes import READ_MINUTES_KEY, read_minutes
from .naptar import HU_HOLIDAYS  # noqa: F401
from .naptar_iras import CalendarLinkDialog, linked
from .rendszer import board_fans, fan_choice, fmt_rpm  # noqa: F401
from PyQt6.QtWidgets import QComboBox, QSlider  # noqa: E402
from . import biztonsag as security
from . import fajlikonok as _art
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .messenger import *  # noqa: F401,F403
from .localsend import *  # noqa: F401,F403
from .tavoli import *  # noqa: F401,F403
from .kozeli import *  # noqa: F401,F403
from .fajlkezelo import *  # noqa: F401,F403
from PyQt6.QtWidgets import QGridLayout
from .csevego_uveg import clear_enabled, clear_key, ensure_style
from .nyelv import tr
from .uveglap import (CLEAR_DEFAULT, CLEAR_KEY, ICON_KEY, INK_DEFAULT, PAIRS, STRENGTH_DEFAULT, STRENGTH_KEY, TEXT_KEY, TINT_DEFAULT, TINT_KEY,
                      TINTS, glass_swatch, icon_ink, pane_clear, set_ink, set_pane_clear, set_tint, text_ink,
                      tint)
from PyQt6.QtWidgets import QDoubleSpinBox, QMenu, QToolButton, QWidgetAction  # noqa: E402
from .torrent import (torrent_available, torrent_install_hint, seed_settings, SEED_MODE_TEXT,  # noqa: E402
                      SEED_MODE_KEY, SEED_RATIO_KEY, SEED_MINUTES_KEY, UP_LIMIT_KEY, DOWN_LIMIT_KEY,
                      PORT_KEY, DHT_KEY, LISTEN_PORT, port_setting, dht_setting)

# A színpaletta: 8 oszlop; felül a semleges színek, alatta nyolc szín négy árnyalatban
PALETTE = [("Fehér", "#ffffff"), ("Törtfehér", "#fff8e7"), ("Világosszürke", "#dfe4ea"), ("Ezüst", "#b8c0ca"),
           ("Szürke", "#8a929c"), ("Palaszürke", "#56606c"), ("Sötétszürke", "#2c333b"), ("Fekete", "#000000")]
PALETTE += [(f"{tone} {name}", QColor.fromHsl(hue, sat, light).name())
            for tone, sat, light in (("Halvány", 235, 222), ("Világos", 225, 186), ("Élénk", 215, 135), ("Sötét", 190, 72))
            for name, hue in (("piros", 0), ("narancs", 28), ("sárga", 48), ("zöld", 125), ("türkiz", 178),
                              ("kék", 212), ("lila", 268), ("rózsa", 330))]

# ---------------------------------------------------------------- mentés / visszatöltés
_SKIP_KEYS = ("session/", "phone_sync/", "local_profiles/", "extra/", "vpn/", "tailscale/", "geometry", "last", "lock/", "weather/last", "weather/geo/", "files/last/", "files/last_sub/", "shelf/items",
              "app/last_version", "app/startup_pending", "update/", "history", "web/tabs/",
              # titkok és bizalmi adatok: ne kerüljenek a mentésbe, és idegen mentésből se jöjjenek be
              "security/", "opt/firefox_cookies", "opt/lock_hide", "web/pin", "web/sessions", "coolercontrol/", "ls/trusted", "ls/trusted_ips", "ls/list_peers",
              "router/trusted_certificates", "cal/cache")


def _skip(key: str) -> bool:
    return any(key == k or (k.endswith("/") and key.startswith(k)) for k in _SKIP_KEYS)


def export_settings(st, path: str, password=None):
    """Minden beállítás egy JSON fájlba – a jelszó-lenyomat, az ablakméret és a gyorsítótárak nélkül."""
    vals = {k: st.value(k) for k in st.allKeys() if not _skip(k)}
    vals = {k: v for k, v in vals.items() if isinstance(v, (str, int, float, bool, list)) or v is None}
    data = {"kapocs": APP_VERSION, "mentve": datetime.now().isoformat(timespec="seconds"), "values": vals}
    raw = json.dumps(data, ensure_ascii=False, indent=1).encode()
    security.atomic(path, security.backup_crypt(raw, password) if password is not None else raw)


def import_settings(st, path: str, password=None) -> int:
    with open(path, "rb") as f:
        raw = f.read(16 * 1024 * 1024 + 1)
    if len(raw) > 16 * 1024 * 1024:
        raise ValueError("Túl nagy beállításfájl")
    data = json.loads(security.backup_crypt(raw, password, True) if password is not None else raw)
    vals = data.get("values") if isinstance(data, dict) else None
    if not isinstance(vals, dict) or "kapocs" not in data:
        raise ValueError("ez nem Kapocs-beállításfájl")
    from .letoltes import safe_download_folder
    n = 0
    for k, v in vals.items():
        if isinstance(k, str) and not _skip(k):
            if (k == "save/dir" or k.startswith("save/type/")) and v and not safe_download_folder(os.path.expanduser(str(v))):
                continue                           # rejtett vagy rendszermappába ne kerüljenek a kapott fájlok
            st.setValue(k, v)
            n += 1
    st.sync()
    return n


# ================================================================ beállítások
class SettingsDialog(QDialog):
    own_frame = True                                       # a főablak oldalaként látszik, nem külön ablakban
    TABS = ("general", "home", "messaging", "send", "drives", "glass", "effects", "security", "extras", "components", "translation", "about", "downloads")
    TAB_ALIASES = {"forditas": "translation", "interpreter": "translation", "messenger": "messaging", "remote": "send", "nearby": "send",      # régi nevek
                   "vpn": "send", "network": "send", "performance": "general", "system": "general", "updates": "about", "download": "downloads"}                          # a Fájlküldés lap egyik része (show_tab odagörget)
    _vpn_pending = False                                   # lapnév nélkül is megnyitható (a tálca menüjéből)

    def __init__(self, ctrl, parent=None, tab: str = None):
        super().__init__(parent)
        self.ctrl = ctrl
        # bezáráskor a Qt törli, kiszámítható pillanatban – különben a Python szemétgyűjtője bontaná
        # le egy véletlen pillanatban (pl. egy témaváltás közepén), és az összeomláshoz vezethet
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setWindowTitle(f"Beállítások – {APP_NAME}")
        self.setWindowIcon(ctrl.app_icon)
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        has_tray = ctrl.tray is not None
        no_tray_tip = "A rendszeren nem érhető el tálca (óra melletti ikonok)."
        self.tabs = QTabWidget()
        self.tabs.tabBar().hide()
        self.tabs.setDocumentMode(True)

        self._pages, self._tab_icons = [], []

        def new_tab(icon, title):
            # görgethető: kis kijelzőn / nagy skálázásnál se csússzon le a Mentés gomb
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(12, 12, 12, 12)
            scroll.setWidget(w)
            self.tabs.addTab(scroll, styled_icon(icon), title)
            self._pages.append(w)
            self._tab_icons.append(icon)
            return v

        # ---------------------------------------------------- Általános
        t = new_tab(QIcon.fromTheme("configure", ctrl.gear_icon), "Általános")
        from . import profil
        system_group = QGroupBox("Rendszer és teljesítmény")
        t.addWidget(system_group)
        system_page = QVBoxLayout(system_group)
        profil.controls(self, system_page)
        from .firefox_ablak import launch
        box = QGroupBox("Webkártya")
        v = QVBoxLayout(box)
        self.browser_choice = QComboBox()
        self.browser_choice.addItem("Beépített böngésző", "internal")
        self.browser_choice.addItem("Mozilla Firefox – külön ablak", "firefox")
        self.browser_choice.setCurrentIndex(int(ctrl.settings.value("opt/web_browser") == "firefox"))
        v.addWidget(self.browser_choice)
        self.firefox_align = QCheckBox("Új Firefox-ablak igazítása a webkártyához (KDE)")
        self.firefox_align.setChecked(ctrl.opt("firefox_align", True))
        self.firefox_align.setEnabled(self.browser_choice.currentIndex() == 1)
        self.browser_choice.currentIndexChanged.connect(lambda i: self.firefox_align.setEnabled(i == 1))
        v.addWidget(self.firefox_align)
        self.firefox_downloads = QCheckBox("Letöltések fogadása a Firefoxból")
        self.firefox_downloads.setChecked(ctrl.opt("firefox_downloads", True))
        v.addWidget(self.firefox_downloads)
        self.firefox_cookies = QCheckBox("Engedélyezem a kézi, egyszeri sütiátadást HTTPS-linkekhez")
        self.firefox_cookies.setChecked(ctrl.opt("firefox_cookies", False))
        self.firefox_cookies.setEnabled(self.firefox_downloads.isChecked())
        self.firefox_downloads.toggled.connect(self.firefox_cookies.setEnabled)
        v.addWidget(self.firefox_cookies)
        from .letoltes import signed_extension
        install = QPushButton("Kapocs letöltő telepítése a Firefoxba…")
        if not signed_extension():
            install.setEnabled(False)
            install.setText("Az aláírt 1.2.0-s bővítmény még nem érhető el")
        install.clicked.connect(lambda: launch(self, "", install=True))
        v.addWidget(install)
        info = QLabel("A böngészőváltás újraindítás után érvényes. A letöltésekhez legalább az "
                      "1.2.0-s bővítmény kell. Privát ablakból nincs átadás. Sütit csak a külön "
                      "jobb kattintásos menüpont küld. A sütis vagy címparaméteres letöltést "
                      "újraindítás után új linkkel kell indítani.")
        info.setWordWrap(True)
        v.addWidget(info)
        browser_box = box
        box = QGroupBox("Indítás")
        v = QVBoxLayout(box)
        self.autostart = QCheckBox("Induljon el bejelentkezéskor")
        self.hidden = QCheckBox("Ilyenkor ablak nélkül, csak a tálcán induljon")
        self.autostart.setChecked(os.path.exists(AUTOSTART_FILE))
        self.hidden.setChecked(ctrl.opt("start_hidden", True))
        self.autostart.toggled.connect(lambda on: self.hidden.setEnabled(on and has_tray))
        self.hidden.setEnabled(self.autostart.isChecked() and has_tray)
        v.addWidget(self.autostart)
        v.addWidget(self.hidden)
        security_link = QPushButton("Jelszó, zárolás és biztonság…")
        security_link.clicked.connect(lambda: self.show_tab("security"))
        v.addWidget(security_link)
        t.addWidget(box)
        box = QGroupBox("Közös bevásárlólista")
        v = QVBoxLayout(box)
        self.shared_list = QCheckBox("Egy közös bevásárlólista a Wi-Fi-n összekapcsolt gépekkel")
        self.shared_list.setChecked(ctrl.opt("shared_list", True))
        v.addWidget(self.shared_list)
        info = QLabel("A gépeket a Fájlküldés wifin oldalon, a másik gép kártyáján lehet kipipálni, mindkét gépen. "
                      "Kikapcsolva semmi nem megy át, a listád megmarad.")
        info.setWordWrap(True)
        v.addWidget(info)
        t.addWidget(box)
        box = QGroupBox("Fordítás")
        v = QVBoxLayout(box)
        self.translate = QCheckBox("Kijelölt szöveg fordítása a webkártyákon")
        self.translate.setChecked(ctrl.opt("translate", True))
        v.addWidget(self.translate)
        info = QLabel("Jelöld ki a szöveget, majd jobb gomb → Kijelölt szöveg fordítása. A képernyőről felismert szöveg is "
                      "így fordítható. A szöveget a Google Fordító kapja meg, csak kattintásra. Jelszót, bizalmas adatot "
                      "ne fordíttass vele.")
        info.setWordWrap(True)
        v.addWidget(info)
        web_translation = box
        self.lock_box = box = QGroupBox("Jelszó és automatikus zárolás")
        v = QVBoxLayout(box)
        # jelszavas védelem
        has_pw = bool(ctrl.settings.value("lock/hash", ""))
        row = QHBoxLayout()
        self.lock_on = QCheckBox("Jelszavas védelem: indításkor és megnyitáskor jelszót kér")
        self.lock_on.setChecked(has_pw)
        self.lock_on.toggled.connect(self._lock_toggled)
        row.addWidget(self.lock_on, 1)
        self.pw_btn = QPushButton("Jelszó módosítása…")
        self.pw_btn.clicked.connect(lambda: PasswordDialog(ctrl, "change", self).exec())
        row.addWidget(self.pw_btn)
        v.addLayout(row)
        self.lock_hide = QCheckBox("   Zárolás, amikor az ablak a tálcára kerül")
        self.lock_hide.setChecked(ctrl.opt("lock_hide", True))
        v.addWidget(self.lock_hide)
        row = QHBoxLayout()
        row.addWidget(QLabel("   Zárolás ennyi perc tétlenség után:"))
        self.lock_idle = QSpinBox()
        self.lock_idle.setRange(0, 240)
        self.lock_idle.setSuffix(" perc")
        self.lock_idle.setSpecialValueText("soha")
        self.lock_idle.setValue(int(ctrl.settings.value("lock/idle", 10) or 0))
        row.addWidget(self.lock_idle)
        row.addStretch(1)
        v.addLayout(row)
        self._lock_widgets(has_pw)

        box = QGroupBox("Ablak")
        v = QVBoxLayout(box)
        row = QHBoxLayout()
        row.addWidget(QLabel("A Kapocs megjelenése:"))
        self.run_mode = QComboBox()
        self.run_mode.addItem("Háttérként, az asztal helyén", "desktop")
        self.run_mode.addItem("Saját ablakban", "window")
        self._saved_mode = "desktop" if getattr(ctrl, "desktop_area", None) else "window"
        self.run_mode.setCurrentIndex(self.run_mode.findData(self._saved_mode))
        possible = ctrl.desktop_possible()
        self.run_mode.setEnabled(possible)
        self.run_mode.setToolTip("A váltáshoz a Kapocs újraindul. A két mód Kezdőlapjának külön elrendezése van, "
                                 "egyik sem vész el." if possible else
                                 "A háttérként futó módhoz KDE Plasma Wayland munkamenet kell.")
        row.addWidget(self.run_mode)
        row.addStretch(1)
        v.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("A bal sáv nevei:"))
        self.side_names = QComboBox()
        self.side_names.addItem("A rámutatott ikon neve és halványan a szomszédai", "one")
        self.side_names.addItem("Kicsúszó sáv, minden ikon nevével", "all")
        self.side_names.addItem("Nincsenek nevek, csak ikonok", "none")
        self.side_names.setCurrentIndex(self.side_names.findData(ctrl.window.side_names()))
        row.addWidget(self.side_names)
        row.addStretch(1)
        v.addLayout(row)
        self.files_tree = QCheckBox("Kicsúszó mappafa a fájlkezelő szélén, egymás melletti paneleknél alul")
        self.files_tree.setChecked(ctrl.opt("files_tree", True))
        v.addWidget(self.files_tree)
        self.close_to_tray = QCheckBox("A bezárás gomb a tálcára tegye (ne lépjen ki)")
        self.close_to_tray.setChecked(ctrl.opt("close_to_tray", True))
        self.close_to_tray.setEnabled(has_tray)
        if not has_tray:
            self.close_to_tray.setToolTip(no_tray_tip)
        v.addWidget(self.close_to_tray)
        self.badge = QCheckBox("Olvasatlan üzenetek száma a tálcaikonon")
        self.badge.setChecked(ctrl.opt("badge", True))
        self.badge.setEnabled(has_tray)
        v.addWidget(self.badge)
        t.addWidget(box)
        from . import kepernyovedo
        t.addWidget(kepernyovedo.controls(self))

        self.look_box = QGroupBox("Megjelenés")                         # ez is az „Üveghatás” lapra kerül
        v = QVBoxLayout(self.look_box)
        row = QHBoxLayout()
        row.addWidget(QLabel("Téma:"))
        self.look = QComboBox()
        for label, key in (("Rendszer szerint (a KDE témáját követi)", "system"),
                           ("Világos", "light"), ("Sötét", "dark")):
            self.look.addItem(label, key)
        cur = str(ctrl.settings.value("look/mode", "system") or "system")
        self.look.setCurrentIndex(max(0, self.look.findData(cur)))
        row.addWidget(self.look, 1)
        self.icon_look = QComboBox()
        self.icon_look.setToolTip("A bal sáv ikonjain azonnal látszik, máshol a következő indításkor.\n"
                                  "Egyszínű üvegnél a Kezdőlap kártyáinak pereme is megcsillan.\n"
                                  "Egyszínű üvegnél a jelek színe az „Ikonok” gombbal választható.")
        self._saved_icon_look = icon_style()
        for key, label in ICON_STYLES:
            self.icon_look.addItem(label, key)
        self.icon_look.setCurrentIndex(max(0, self.icon_look.findData(self._saved_icon_look)))
        self.icon_look.currentIndexChanged.connect(lambda _i: self._shade_timer.start())
        v.addLayout(row)
        v.addLayout(self._folder_colors())
        look = v
        self.desktop_prism = QCheckBox("Prizma üveg a saját háttérkép fölött – a feliratok és a kártyák a témát követik")
        self.desktop_prism.setChecked(ctrl.settings.value("glass/desktop_prism", True, type=bool))
        self.desktop_prism.setToolTip("Az egyéni színek visszaállításához vedd ki a pipát. A háttérkép megmarad.")
        self.desktop_prism.setVisible(getattr(ctrl, "desktop_area", None) == "szabad")
        look.addWidget(self.desktop_prism)
        self.glass_pages = QGroupBox("Az oldalak üvege")                # az „Üveghatás” lapra kerül
        v = QVBoxLayout(self.glass_pages)
        self.glass = QCheckBox("Üveg hatás: színes háttér az oldalak mögött, áttetsző kártyákkal")
        self.glass.setChecked(ctrl.opt("glass", True))
        v.addWidget(self.glass)
        row = QHBoxLayout()
        row.addWidget(QLabel("Üveg árnyalata:"))
        row.addWidget(QLabel("világos"))
        self.glass_shade = QSlider(Qt.Orientation.Horizontal)
        self.glass_shade.setRange(0, 100)
        self.glass_shade.setPageStep(10)
        self.glass_shade.setAccessibleName("Az üveg árnyalata világostól sötétig")
        self.glass_shade.setToolTip("Húzás közben azonnal látszik. Középen az eredeti árnyalat van.")
        self._saved_shade = glass_shade()
        self.glass_shade.setValue(self._saved_shade)
        row.addWidget(self.glass_shade, 1)
        row.addWidget(QLabel("sötét"))
        middle = QPushButton("Alaphelyzet")
        middle.clicked.connect(lambda: self.glass_shade.setValue(GLASS_SHADE_DEFAULT))
        row.addWidget(middle)
        self.shade_row = QWidget()
        row.setContentsMargins(0, 0, 0, 0)
        self.shade_row.setLayout(row)
        self.shade_row.setEnabled(self.glass.isChecked())
        self.glass.toggled.connect(self.shade_row.setEnabled)
        v.addWidget(self.shade_row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Üveg átlátszósága:"))
        self.glass_clear = QSlider(Qt.Orientation.Horizontal)
        self.glass_clear.setRange(0, 100)
        self.glass_clear.setPageStep(10)
        self.glass_clear.setAccessibleName("Az üveg átlátszósága százalékban")
        self.glass_clear.setToolTip("Húzás közben azonnal látszik. 100%-nál csak a keret és a tartalom marad.\n"
                                    "A valódi háttérképed szabad asztali módban, a Kezdőlapon látszik át.")
        self._saved_clear = glass_clear()
        row.addWidget(self.glass_clear, 1)
        self.clear_label = QLabel()
        self.clear_label.setMinimumWidth(44)
        self.glass_clear.valueChanged.connect(lambda n: self.clear_label.setText(f"{n}%"))
        self.glass_clear.setValue(self._saved_clear)
        self.clear_label.setText(f"{self._saved_clear}%")
        row.addWidget(self.clear_label)
        self.clear_btn = QPushButton("Teljesen átlátszó")
        self.clear_btn.clicked.connect(lambda: self.glass_clear.setValue(100))
        row.addWidget(self.clear_btn)
        b = QPushButton("Alaphelyzet")
        b.clicked.connect(lambda: self.glass_clear.setValue(
            GLASS_CLEAR_DESKTOP if desktop_prism() else GLASS_CLEAR_DEFAULT))
        row.addWidget(b)
        self.clear_row = QWidget()
        row.setContentsMargins(0, 0, 0, 0)
        self.clear_row.setLayout(row)
        self.clear_row.setEnabled(self.glass.isChecked())
        self.glass.toggled.connect(self.clear_row.setEnabled)
        v.addWidget(self.clear_row)
        from . import felulet
        self.ui_sliders = felulet.controls(ctrl.settings, v)
        self._shade_timer = QTimer(self, singleShot=True, interval=60)
        self._shade_timer.timeout.connect(self._preview_sliders)
        self.finished.connect(self._shade_timer.stop)
        v.addWidget(self._page_colors())
        self.glass_shade.valueChanged.connect(lambda _v: self._shade_timer.start())
        self.glass_clear.valueChanged.connect(lambda _v: self._shade_timer.start())
        self.rejected.connect(self._restore_shade)
        self.intro = QCheckBox("Indítási animáció (kattintással átugorható)")
        self.intro.setChecked(ctrl.opt("intro", True))
        look.addWidget(self.intro)
        self.startup_guard = QCheckBox("Indításvédelem – sikertelen indulás után újrapróbálkozás")
        self.startup_guard.setChecked(ctrl.opt("startup_guard", True))
        self.startup_guard.setToolTip("Egyszer próbálkozik újra saját ablakban, indítási animáció nélkül. "
                                      "A mentett megjelenés változatlan marad.")
        look.addWidget(self.startup_guard)
        from .oldalvaltas import STYLES, slide_style
        self.slide_pages = QCheckBox("Animált lapváltás")
        self.slide_pages.setChecked(ctrl.settings.value("glass/slide_pages", True, type=bool))
        look.addWidget(self.slide_pages)
        row = QHBoxLayout()
        row.setContentsMargins(24, 0, 0, 0)
        row.addWidget(QLabel("A bal oldali lapok effektje:"))
        self.slide_style = QComboBox()
        for key, title in STYLES:
            self.slide_style.addItem(title, key)
        self.slide_style.setCurrentIndex(self.slide_style.findData(slide_style(ctrl.settings)))
        self.slide_style.setAccessibleName("A bal oldali lapok effektje")
        row.addWidget(self.slide_style)
        self.slide_try = QPushButton("Kipróbálás")
        self.slide_try.setToolTip("Mentés előtt is megmutatja: egy mintalapra vált, majd vissza a Beállításokra")
        self.slide_try.clicked.connect(self._try_slide)
        row.addWidget(self.slide_try)
        row.addStretch(1)
        look.addLayout(row)
        row = QHBoxLayout()
        row.setContentsMargins(24, 0, 0, 0)
        row.addWidget(QLabel("A lapváltás fényének színe:"))
        from .nyelv import tr
        from .oldalvaltas import COLOR_KEY, WEB_KEY, colors
        from .prizmavaltas import SPECTRAL, SPECTRUM
        self.slide_color = self._color_box(row, "A lapváltás fényének színe", COLOR_KEY, colors(), "#7fe6ff", "#7fe6ff")
        self.slide_color.setToolTip("A Kipróbálás gomb mentés előtt is ezzel a színnel mutatja")
        row.addStretch(1)
        look.addLayout(row)
        row = QHBoxLayout()
        row.setContentsMargins(24, 0, 0, 0)
        self.slide_web = QCheckBox("A jobb oldali webkártyák váltásánál is ez az effekt")
        self.slide_web.setChecked(ctrl.settings.value(WEB_KEY, True, type=bool))
        row.addWidget(self.slide_web)
        look.addLayout(row)
        from . import mappavaltas
        row = QHBoxLayout()
        row.addWidget(QLabel("Meghajtók és mappák effektje:"))
        self.files_style = QComboBox()
        for key, title in mappavaltas.CHOICES:
            self.files_style.addItem(title, key)
        self.files_style.setCurrentIndex(self.files_style.findData(mappavaltas.files_style(ctrl.settings)))
        self.files_style.setAccessibleName("Meghajtók és mappák effektje")
        self.files_style.setToolTip("Mappa megnyitásakor, visszalépéskor és meghajtóváltáskor látszik, a lapváltásnál gyorsabban")
        row.addWidget(self.files_style)
        self.files_try = QPushButton("Kipróbálás")
        self.files_try.setToolTip("Mentés előtt is megmutatja: egy mintalapra vált, majd vissza a Beállításokra")
        self.files_try.clicked.connect(self._try_files)
        row.addWidget(self.files_try)
        row.addStretch(1)
        look.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Meghajtók és mappák effektjének színe:"))
        self.files_color = self._color_box(row, "Meghajtók és mappák effektjének színe", mappavaltas.COLOR_KEY, colors(), "#7fe6ff", "#7fe6ff")
        self.files_color.setToolTip("A Kipróbálás gomb mentés előtt is ezzel a színnel mutatja")
        row.addStretch(1)
        look.addLayout(row)

        def first_shade(box, style):
            spectral = style in SPECTRAL                     # a színekre bontó effektek alapból a teljes színképet mutatják
            box.setItemText(0, tr("Szivárványos (alap)") if spectral else tr("Jégkék (alap)"))
            box.setItemIcon(0, self._shades_icon([tone.name() for tone in SPECTRUM] if spectral else ["#7fe6ff"]))

        def sync_files(*_):
            style = self.files_style.currentData()
            for one in (self.files_color, self.files_try):
                one.setEnabled(style != mappavaltas.NONE)
            first_shade(self.files_color, style)
        self.files_style.currentIndexChanged.connect(sync_files)
        sync_files()

        def sync_slide(*_):
            on = self.slide_pages.isChecked()
            for one in (self.slide_style, self.slide_color, self.slide_try):
                one.setEnabled(on)
            self.slide_web.setEnabled(on and self.slide_style.currentData() != "slide")
            first_shade(self.slide_color, self.slide_style.currentData())
        self.slide_pages.toggled.connect(sync_slide)
        self.slide_style.currentIndexChanged.connect(sync_slide)
        sync_slide()
        self.classic_intro = QCheckBox("Korábbi szétcsúszás használata az üvegeffekt helyett")
        self.classic_intro.setChecked(ctrl.settings.value("glass/classic_intro", False, type=bool))
        look.addWidget(self.classic_intro)
        self.intro_sound = QCheckBox("   Indítási hang (az üvegkártyáknál 1× sebességen, a két homokos effektnél széllel)")
        self.intro_sound.setChecked(ctrl.opt("intro_sound", True))
        def sync_intro():
            self.classic_intro.setEnabled(self.intro.isChecked())
            self.intro_sound.setEnabled(self.intro.isChecked())
        self.intro.toggled.connect(sync_intro)
        self.classic_intro.toggled.connect(sync_intro)
        sync_intro()
        look.addWidget(self.intro_sound)
        row = QHBoxLayout()
        row.addWidget(QLabel("Színválasztó"))
        self.bg_combo = QComboBox()
        self.bg_combo.setIconSize(QSize(60, 24))
        self.bg_combo.setToolTip("Ablakos módban ez látszik az oldalak mögött. Szabad asztali módban minden oldal\n"
                                 "mögött az asztal valódi háttérképe van, ugyanúgy, mint a Kezdőlap mögött.")
        for name in BG_THEMES:
            self.bg_combo.addItem(QIcon(theme_preview(name, 60, 24)), name, ("theme", name))
        self.bg_combo.addItem("Asztali háttérkép", ("wallpaper", ""))
        self.bg_combo.addItem("Saját kép…", ("image", ""))
        mode = str(ctrl.settings.value("glass/mode", "theme") or "theme")
        theme = str(ctrl.settings.value("glass/theme", DEFAULT_THEME) or DEFAULT_THEME)
        for i in range(self.bg_combo.count()):
            m, n = self.bg_combo.itemData(i)
            if m == mode and (m != "theme" or n == theme):
                self.bg_combo.setCurrentIndex(i)
        row.addWidget(self.bg_combo, 1)
        v.addLayout(row)
        row = QHBoxLayout()
        self.glass_image = QLineEdit(str(ctrl.settings.value("glass/image", "") or ""))
        self.glass_image.setPlaceholderText("válassz képet…")
        self.glass_image.setReadOnly(True)
        row.addWidget(self.glass_image, 1)
        self.img_btn = QPushButton("Tallózás…")
        self.img_btn.clicked.connect(self._browse_image)
        row.addWidget(self.img_btn)
        self.img_row = QWidget()
        self.img_row.setLayout(row)
        v.addWidget(self.img_row)
        self.bg_blur = QCheckBox("A háttérkép elmosása (kikapcsolva élesen látszik)")
        self.bg_blur.setChecked(ctrl.settings.value("glass/blur", mode != "image", type=bool))
        v.addWidget(self.bg_blur)

        def sync_blur():
            kind = self.bg_combo.currentData()[0]
            self.bg_blur.setVisible(kind != "theme")
            if not ctrl.settings.contains("glass/blur"):
                self.bg_blur.setChecked(kind != "image")      # amíg nincs mentve: a saját kép éles
        self.bg_combo.currentIndexChanged.connect(lambda _i: sync_blur())
        self.glass.toggled.connect(self.bg_blur.setEnabled)
        self.bg_blur.setEnabled(self.glass.isChecked())
        sync_blur()
        self.bg_preview = QLabel()
        row = QHBoxLayout()
        row.addWidget(self.bg_preview, 0, Qt.AlignmentFlag.AlignTop)
        row.addStretch(1)
        from .uvegminta import PageSample
        self.page_sample = PageSample(desktop=getattr(ctrl, "desktop_area", None) == "szabad")
        row.addWidget(self.page_sample, 3)
        v.addLayout(row)
        self.glass_image.textChanged.connect(self._bg_changed)
        self.glass.toggled.connect(lambda on: self.page_sample.refresh(on))
        self.bg_combo.currentIndexChanged.connect(self._bg_changed)
        self.glass.toggled.connect(lambda on: (self.bg_combo.setEnabled(on), self.img_row.setEnabled(on)))
        self._bg_changed()

        from .desktop.programablak import QUICK_SHORTCUTS, quick_width, split_label
        from .kezdolap_web import PANEL_PCT_PRESETS
        box = QGroupBox("Megnyitott programok (a bal sáv gyorsműveletei, asztali módban)")
        v = QVBoxLayout(box)
        row = QHBoxLayout()
        row.addWidget(QLabel("Képernyő leosztása:"))
        self.quick_width = QComboBox()
        self.quick_width.addItem("Automatikus (mint a webkártya, különben a képernyő fele)", 0)
        width = quick_width(SimpleNamespace(ctrl=ctrl))
        for pct in sorted({*PANEL_PCT_PRESETS, width} - {0}):
            self.quick_width.addItem(split_label(pct), pct)
        self.quick_width.setCurrentIndex(max(0, self.quick_width.findData(width)))
        row.addWidget(self.quick_width, 1)
        v.addLayout(row)
        self.quick_keys = {}
        for (setting, default, *_), label in zip(QUICK_SHORTCUTS, ("Váltás a következőre:", "Váltás az előzőre:")):
            row = QHBoxLayout()
            row.addWidget(QLabel(label))
            edit = QKeySequenceEdit(QKeySequence(str(ctrl.settings.value(setting, default) or "")))
            edit.setMaximumSequenceLength(1)
            edit.setClearButtonEnabled(True)
            edit.setAccessibleName(label)
            row.addWidget(edit, 1)
            back = QPushButton("Alaphelyzet")
            back.clicked.connect(lambda _=False, e=edit, d=default: e.setKeySequence(QKeySequence(d)))
            row.addWidget(back)
            v.addLayout(row)
            self.quick_keys[setting] = edit
        hint = QLabel("Kattints a mezőbe, és nyomd le a kívánt billentyűket; üresen kikapcsol. Bármelyik ablakból "
                      "működik. Ha nem vált, azt a kombinációt már más program használja: válassz másikat.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(hint)
        t.addWidget(box)

        box = QGroupBox(f"Frissítés – jelenlegi verzió: {APP_VERSION}")
        v = QVBoxLayout(box)
        self.auto_update = QCheckBox(tr("Kapocs-frissítések keresése indításkor"))
        self.auto_update.setChecked(ctrl.opt("auto_update", True))
        v.addWidget(self.auto_update)
        hint = QLabel(tr("A telepítéshez jóváhagyás kell. A kézi ellenőrzés mindig elérhető."))
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(hint)
        row = QHBoxLayout()
        b = QPushButton("Frissítés most")
        b.clicked.connect(ctrl.check_update_now)
        row.addWidget(b)
        prev = backup_version()
        b = QPushButton(f"Visszaállítás az előzőre ({prev})" if prev else "Visszaállítás az előzőre")
        b.setEnabled(bool(prev))
        b.clicked.connect(lambda: (self.reject(), ctrl.rollback_update()))
        row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        update_box = box

        self.backup_box = box = QGroupBox("Titkosított beállításmentés")
        v = QVBoxLayout(box)
        hint = QLabel("A GnuPG jelszóval titkosítja a beállításokat. A jelszót őrizd meg, "
                      "elvesztése esetén a mentés nem állítható vissza. Régi JSON is betölthető.")
        hint.setWordWrap(True)
        v.addWidget(hint)
        row = QHBoxLayout()
        b = QPushButton("Mentés fájlba…")
        b.setToolTip("A most beállítottakat el is menti (mint a Mentés gomb), és fájlba írja")
        b.clicked.connect(self._export)
        row.addWidget(b)
        b = QPushButton("Visszatöltés fájlból…")
        b.clicked.connect(self._import)
        row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)

        box = QGroupBox("Kapott fájlok helye")
        v = QVBoxLayout(box)
        note = QLabel("Ide kerül minden kapott fájl: fájlküldés wifin és neten, Messenger-letöltések.")
        note.setWordWrap(True)
        v.addWidget(note)
        row = QHBoxLayout()
        self.save_dir = QLineEdit(save_dir())
        self.save_dir.setReadOnly(True)
        row.addWidget(self.save_dir, 1)
        browse = QPushButton("Tallózás…")
        browse.clicked.connect(self._browse_dir)
        row.addWidget(browse)
        reset = QPushButton("Letöltések")
        reset.setToolTip("Vissza az alapértelmezett Letöltések mappára")
        reset.clicked.connect(lambda: self.save_dir.setText(downloads_dir()))
        row.addWidget(reset)
        v.addLayout(row)
        self.by_type = QCheckBox("A letöltések típus szerint külön mappába kerüljenek")
        self.by_type.setChecked(ctrl.settings.value(BY_TYPE_KEY, False, type=bool))
        v.addWidget(self.by_type)
        self.type_box = QWidget()
        grid = QGridLayout(self.type_box)
        grid.setContentsMargins(22, 0, 0, 0)
        self.type_dirs = {}
        for i, (kind, key) in enumerate(TYPE_FOLDERS):
            field = self.type_dirs[key] = QLineEdit(str(ctrl.settings.value(key, "") or ""))
            field.setReadOnly(True)
            field.setPlaceholderText("az általános mappába")
            field.setAccessibleName(f"{kind} mappája")
            grid.addWidget(QLabel(f"{kind}:"), i, 0)
            grid.addWidget(field, i, 1)
            pick = QPushButton("Tallózás…")
            pick.clicked.connect(lambda _=False, f=field, k=kind: self._browse_type_dir(f, k))
            grid.addWidget(pick, i, 2)
            back = QPushButton("Kiürítés")
            back.setToolTip("Ez a típus is az általános mappába kerüljön (a mappához nem nyúl)")
            back.clicked.connect(field.clear)
            grid.addWidget(back, i, 3)
        hint = QLabel("Az új letöltésekre vonatkozik. Ha egy letöltésnek külön helyet adsz, az marad. A torrent továbbra is "
                      "megkérdezi a helyet, de ezt ajánlja fel. Ha a mappa épp nem érhető el, az általánosba kerül.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(placeholder-text);")
        grid.addWidget(hint, len(TYPE_FOLDERS), 0, 1, 4)
        self.type_box.setVisible(self.by_type.isChecked())
        self.by_type.toggled.connect(self.type_box.setVisible)
        v.addWidget(self.type_box)
        paths = box
        t.addStretch(1)

        # ---------------------------------------------------- Kezdőlap
        t = new_tab(ctrl.home_icon, "Kezdőlap")
        box = QGroupBox("Kezdőlap")
        form = QFormLayout(box)
        self.start_home = QCheckBox("Indításkor a Kezdőlap nyíljon meg")
        self.start_home.setChecked(ctrl.opt("start_home", True))
        form.addRow(self.start_home)
        self.fancy_charts = QCheckBox("Élénk, térbeli grafikonok (meghajtók: gyűrű, gép: hullámos vonal buborékokkal)")
        self.fancy_charts.setChecked(ctrl.opt("fancy_charts", True))
        form.addRow(self.fancy_charts)
        self.home_name = QLineEdit(str(ctrl.settings.value("home/name", "") or ""))
        self.home_name.setPlaceholderText("üresen: a rendszerben megadott neved")
        self.show_vacuum = QCheckBox("Robotporszívó a Telefon oldal alján")
        self.show_vacuum.setChecked(ctrl.opt("show_vacuum", True))
        form.addRow(self.show_vacuum)
        form.addRow("Megszólítás:", self.home_name)
        self.city = QLineEdit(str(ctrl.settings.value("weather/city", "") or ""))
        self.city.setPlaceholderText("pl. Budapest")
        form.addRow("Város az időjáráshoz:", self.city)
        t.addWidget(box)
        box = QGroupBox("Naptár (Google Naptár vagy más iCal-naptár)")
        v = QVBoxLayout(box)
        how = QLabel("A Google Naptárban: ⚙ Beállítások → bal oldalt a naptárad neve → „Naptár integrálása” → "
                     "<b>„Titkos cím iCal formátumban”</b> – másold ki, és illeszd be ide. Több naptár is "
                     "lehet, soronként egy. Ez a cím csak olvasásra jó.<br>"
                     "<span style='color:#C0571F'>A titkos címet kezeld jelszóként: aki ismeri, látja a "
                     "naptáradat.</span>")
        how.setWordWrap(True)
        how.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(how)
        from PyQt6.QtWidgets import QPlainTextEdit
        self.ics = QPlainTextEdit()
        urls = [u for u in str(ctrl.settings.value("cal/ics", "") or "").splitlines() if u.strip()]
        self.ics.setPlainText("\n".join(u for u in urls if u != HU_HOLIDAYS))
        self.ics.setPlaceholderText("https://calendar.google.com/calendar/ical/…/private-…/basic.ics")
        self.ics.setFixedHeight(64)
        v.addWidget(self.ics)
        self.holidays = QCheckBox("Magyar ünnepnapok megjelenítése")
        self.holidays.setChecked(HU_HOLIDAYS in urls)
        v.addWidget(self.holidays)
        row = QHBoxLayout()
        self.cal_link = QPushButton("Írás a Google Naptárba…")
        self.cal_link.setToolTip("Események felvétele, módosítása és törlése a Kapocsból")
        self.cal_link.clicked.connect(self._link_calendar)
        row.addWidget(self.cal_link)
        self.cal_link_state = QLabel()
        row.addWidget(self.cal_link_state)
        row.addStretch(1)
        v.addLayout(row)
        self._show_cal_link()
        row = QHBoxLayout()
        row.addWidget(QLabel("Értesítés az esemény előtt:"))
        self.cal_notify = QSpinBox()
        self.cal_notify.setRange(0, 240)
        self.cal_notify.setSuffix(" perc")
        self.cal_notify.setSpecialValueText("nincs értesítés")
        self.cal_notify.setValue(int(ctrl.settings.value("cal/notify", 10) or 0))
        row.addWidget(self.cal_notify)
        row.addStretch(1)
        v.addLayout(row)
        t.addWidget(box)

        from .kezdolap_web import WEB_OPTIONS
        box = QGroupBox("Webkártyák")
        v = QVBoxLayout(box)
        self.web_checks = {}
        for key, label in WEB_OPTIONS:
            check = QCheckBox(label)
            check.setChecked(ctrl.settings.value("web/" + key, True, type=bool))
            self.web_checks[key] = check
            v.addWidget(check)
        note = QLabel("A ▶ jel videót jelez. A letöltőgomb az oldal címét adja át a yt-dlp-nek. "
                      "A felismerés nem indít letöltést. Ezek a beállítások a normál webkártyákra vonatkoznak.")
        note.setWordWrap(True)
        v.addWidget(note)
        t.addWidget(box)

        self.quick_actions = QuickActionsCard(ctrl.settings, ctrl.window.home_page.c_rgb,
                                              on_changed=ctrl.window.rebuild_quick_actions,
                                              window=ctrl.window, on_split=self._show_quick_width)
        t.addWidget(self.quick_actions)

        box = QGroupBox("Ellenőrzések és figyelmeztetések")
        v = QVBoxLayout(box)
        self.check_updates = QCheckBox("Rendszerfrissítések ellenőrzése (kétóránként, a dátum mellett látszik)")
        self.check_updates.setChecked(ctrl.opt("check_updates", True))
        v.addWidget(self.check_updates)
        self.alerts = QCheckBox("Értesítés, ha egy meghajtón 10% alá csökken a szabad hely, egy NVMe 70 °C\n"
                                "fölé melegszik, egy lemez romlik, vagy egy program percekig sok processzort használ")
        self.alerts.setChecked(ctrl.opt("alerts", True))
        v.addWidget(self.alerts)
        system_page.addWidget(box)

        self._home_controls(t, ctrl)

        t.addStretch(1)

        # ---------------------------------------------------- Üzenetküldés
        t = new_tab(mac_tile_icon("message-circle", "#0a7cff"), "Üzenetküldés")
        live_box = QGroupBox("Élő beszélgetés")
        live_row = QHBoxLayout(live_box)
        live_row.addWidget(QLabel("Olvasási idő"))
        read_time = QSpinBox()
        read_time.setRange(5, 60)
        read_time.setSuffix(" perc")
        read_time.setValue(read_minutes(ctrl.settings.value(READ_MINUTES_KEY, 5)))
        read_time.setToolTip("Az üzenet az első megtekintés után ennyi ideig marad a beszélgetésben.")
        read_time.valueChanged.connect(lambda value: ctrl.settings.setValue(READ_MINUTES_KEY, value))
        live_row.addWidget(read_time)
        live_row.addStretch(1)
        t.addWidget(live_box)
        box = QGroupBox("Csevegők a bal oldali sávban")
        v = QVBoxLayout(box)
        tip = QLabel("Amelyiket bekapcsolod, saját ikont kap a bal sávban, és a Kapocs ablakában fut, "
                     "saját (megmaradó) bejelentkezéssel. A változás a Kapocs újraindítása után látszik.")
        tip.setWordWrap(True)
        tip.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(tip)
        on = set(enabled_service_keys(ctrl.settings))
        clear_tip = QLabel("Átlátszó: a beszélgetések mögött az asztal háttérképe látszik (szabad asztali módban). "
                           "Stílus: saját CSS az oldalhoz, mentés után azonnal érvényes.")
        clear_tip.setWordWrap(True)
        clear_tip.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(clear_tip)
        self.svc_checks = {}
        self.svc_clear = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(2)
        for i, d in enumerate(SERVICE_CATALOG):
            cb = QCheckBox(d["name"])
            cb.setIcon(mac_tile_icon(d.get("glyph") or "message-circle", d["color"]) if not d.get("letter")
                       else mac_tile_icon(None, d["color"], letter=d["letter"]))
            cb.setChecked(d["key"] in on)
            cb.setToolTip(d.get("desc", ""))
            self.svc_checks[d["key"]] = cb
            desc = QLabel(d.get("desc", ""))
            desc.setWordWrap(True)
            desc.setStyleSheet("color: palette(placeholder-text);")
            grid.addWidget(cb, i, 0)
            grid.addWidget(desc, i, 1)
            clear = QCheckBox("Átlátszó")
            clear.setChecked(clear_enabled(ctrl.settings, d["key"]))
            clear.setToolTip("Ha az oldal rosszul néz ki vele, kapcsold ki: visszaáll az eredeti.")
            self.svc_clear[d["key"]] = clear
            grid.addWidget(clear, i, 2)
            style = QPushButton("Stílus…")
            style.setToolTip(f"{d['name']}: a saját CSS megnyitása szerkesztésre")
            style.clicked.connect(lambda _=False, k=d["key"], n=d["name"]: self._edit_style(k, n))
            grid.addWidget(style, i, 3)
            for extra in (clear, style):
                extra.setEnabled(cb.isChecked())
                cb.toggled.connect(extra.setEnabled)
        grid.setColumnStretch(1, 1)
        v.addLayout(grid)
        # Viber: csak asztali program van, ezért külön
        self.viber = QCheckBox("Viber")
        self.viber.setIcon(mac_tile_icon(None, VIBER_COLOR, letter="V"))
        self.viber.setChecked(ctrl.opt("viber", False))
        vrow = QHBoxLayout()
        vrow.addWidget(self.viber)
        vinfo = QLabel(("✓ telepítve – a bal sáv ikonja elindítja" if viber_command() else
                        "nincs webes változata: a gépre telepített Vibert indítja (még nincs telepítve)"))
        vinfo.setWordWrap(True)
        vinfo.setStyleSheet("color: palette(placeholder-text);")
        vrow.addWidget(vinfo, 1)
        if not viber_command():
            how = QPushButton("Hogyan telepítsem?")
            how.clicked.connect(lambda: QMessageBox.information(self, "Viber", viber_install_hint()))
            vrow.addWidget(how)
        v.addLayout(vrow)
        t.addWidget(box)

        box = QGroupBox("Értesítések")
        v = QVBoxLayout(box)
        self.notify = QCheckBox("Asztali értesítés új üzenetnél")
        self.preview = QCheckBox("Látszódjon a feladó és az üzenet szövege")
        self.notify.setChecked(ctrl.opt("notifications", True))
        self.preview.setChecked(ctrl.opt("notif_preview", True))
        self.notify.toggled.connect(self.preview.setEnabled)
        self.preview.setEnabled(self.notify.isChecked())
        v.addWidget(self.notify)
        v.addWidget(self.preview)
        t.addWidget(box)
        box = QGroupBox("Megjelenés")
        v = QVBoxLayout(box)
        row = QHBoxLayout()
        row.addWidget(QLabel("Alapértelmezett nagyítás:"))
        self.zoom = QSpinBox()
        self.zoom.setRange(30, 300)
        self.zoom.setSingleStep(10)
        self.zoom.setSuffix(" %")
        self.zoom.setValue(round(ctrl.default_zoom() * 100))
        row.addWidget(self.zoom)
        row.addStretch(1)
        v.addLayout(row)
        tip = QLabel("Menet közben: Ctrl + / Ctrl − / Ctrl 0")
        tip.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(tip)
        t.addWidget(box)
        t.addStretch(1)

        # ---------------------------------------------------- Fájlküldés (neten + wifin)
        t = new_tab(ctrl.remote_icon, "Fájlküldés")
        box = QGroupBox("Fájlküldés neten (Magic Wormhole)")
        v = QVBoxLayout(box)
        self.show_remote = QCheckBox("Internetes küldés a Fájlküldés oldalon")
        self.show_remote.setChecked(ctrl.opt("show_remote", True))
        v.addWidget(self.show_remote)
        info = QLabel("Fájl vagy mappa bárhová, interneten keresztül, kóddal. "
                      "A másik gépen is Kapocs (vagy más Wormhole program) kell.")
        info.setWordWrap(True)
        info.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(info)
        if not find_wormhole():
            w = QLabel("⚠ hiányzik a magic-wormhole csomag: " + wormhole_install_hint())
            w.setWordWrap(True)
            w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            v.addWidget(w)
        t.addWidget(box)

        box = QGroupBox("Letöltések (Firefox-bővítmény)")
        v = QVBoxLayout(box)
        self.show_downloads = QCheckBox("⬇ Letöltések ikon a bal oldali sávban")
        self.show_downloads.setChecked(ctrl.opt("show_downloads", True))
        v.addWidget(self.show_downloads)
        info = QLabel("A Kapocs letöltő Firefox-bővítménnyel a letöltések a Kapocsba kerülnek; "
                      "megszakadás vagy újraindítás után ott folytatódnak, ahol abbamaradtak. "
                      "A bővítmény a Firefox eszköztárán egy kattintással ki-be kapcsolható.")
        info.setWordWrap(True)
        info.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(info)
        download_box = box

        box = QGroupBox("Torrent")
        g = QGridLayout(box)
        cfg = seed_settings(ctrl.settings)
        g.addWidget(QLabel("Letöltés után:"), 0, 0)
        self.seed_mode = QComboBox()
        for key, text in SEED_MODE_TEXT:
            self.seed_mode.addItem(text, key)
        self.seed_mode.setCurrentIndex(max(0, self.seed_mode.findData(cfg["mode"])))
        g.addWidget(self.seed_mode, 0, 1, 1, 3)
        g.addWidget(QLabel("Feltöltési arány:"), 1, 0)
        self.seed_ratio = QDoubleSpinBox()
        self.seed_ratio.setRange(0.0, 10.0)
        self.seed_ratio.setSpecialValueText("korlátlan")
        self.seed_ratio.setSingleStep(0.1)
        self.seed_ratio.setDecimals(1)
        self.seed_ratio.setValue(cfg["ratio"])
        self.seed_ratio.setToolTip("1,0: annyit tölt fel, amennyit letöltött. A 0,1 alatt: korlátlan, ilyenkor csak az idő számít.\n"
                                   "Ha időkorlát sincs, addig tölt fel, amíg a Kapocs fut.")
        g.addWidget(self.seed_ratio, 1, 1)
        g.addWidget(QLabel("de legfeljebb:"), 1, 2)
        self.seed_minutes = QSpinBox()
        self.seed_minutes.setRange(0, 7 * 24 * 60)
        self.seed_minutes.setSuffix(" perc")
        self.seed_minutes.setSpecialValueText("nincs időkorlát")
        self.seed_minutes.setValue(cfg["minutes"])
        g.addWidget(self.seed_minutes, 1, 3)

        def limit_box(key):
            sb = QSpinBox()
            sb.setRange(0, 1000000)
            sb.setSingleStep(100)
            sb.setSuffix(" KB/s")
            sb.setSpecialValueText("korlátlan")
            try:
                sb.setValue(int(ctrl.settings.value(key, 0)))
            except (TypeError, ValueError):
                sb.setValue(0)
            return sb
        g.addWidget(QLabel("Feltöltés legfeljebb:"), 2, 0)
        self.up_limit = limit_box(UP_LIMIT_KEY)
        g.addWidget(self.up_limit, 2, 1)
        g.addWidget(QLabel("Letöltés legfeljebb:"), 2, 2)
        self.down_limit = limit_box(DOWN_LIMIT_KEY)
        g.addWidget(self.down_limit, 2, 3)
        g.addWidget(QLabel("Bejövő kapcsolatok portja:"), 3, 0)
        self.torrent_port = QSpinBox()
        self.torrent_port.setRange(1024, 65535)
        self.torrent_port.setValue(port_setting(ctrl.settings) or LISTEN_PORT)
        self.torrent_port.setToolTip("Ugyanezt a portot kell megnyitni a tűzfalon és a routeren is (TCP és UDP).")
        g.addWidget(self.torrent_port, 3, 1)
        self.torrent_dht = QCheckBox("DHT-hálózat használata")
        self.torrent_dht.setChecked(dht_setting(ctrl.settings))
        self.torrent_dht.setToolTip("Partnerkeresés tracker nélkül. Ha a torrentoldal kéri, kapcsold ki.\n"
                                    "Kikapcsolva a tracker nélküli magnet linkek nem indulnak el.")
        g.addWidget(self.torrent_dht, 3, 2, 1, 2)
        self.seed_mode.currentIndexChanged.connect(
            lambda *_: [w.setEnabled(self.seed_mode.currentData() == "ratio")
                        for w in (self.seed_ratio, self.seed_minutes)])
        for w in (self.seed_ratio, self.seed_minutes):
            w.setEnabled(cfg["mode"] == "ratio")
        info = QLabel("A torrent letöltés közben és utána is feltölt másoknak – így működik a hálózat. "
                      "A magnet linket a Letöltések oldalon illeszd be, vagy nyiss meg egy .torrent fájlt; "
                      "a Kapocs előbb megkérdezi, hova kerüljön.")
        info.setWordWrap(True)
        info.setStyleSheet("color: palette(placeholder-text);")
        g.addWidget(info, 4, 0, 1, 4)
        if not torrent_available():
            w = QLabel("⚠ hiányzik a libtorrent csomag: " + torrent_install_hint())
            w.setWordWrap(True)
            w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            g.addWidget(w, 5, 0, 1, 4)
        torrent_box = box

        from .vpn import settings_section
        self.vpn_box = QGroupBox("VPN a Kapocs böngészőjéhez")
        self.vpn_path = settings_section(QVBoxLayout(self.vpn_box), ctrl.settings)
        t.addWidget(self.vpn_box)
        from .halozat_meres import SpeedTest
        network_test = QGroupBox(tr("Internetkapcsolat"))
        network_layout = QVBoxLayout(network_test)
        self.speed_enabled = QCheckBox(tr("Internetsebesség-mérés engedélyezése"))
        self.speed_enabled.setChecked(ctrl.opt("speed_enabled", True))
        network_layout.addWidget(self.speed_enabled)
        speed = SpeedTest()
        self.speed_enabled.toggled.connect(speed.setVisible)
        speed.setVisible(self.speed_enabled.isChecked())
        network_layout.addWidget(speed)
        t.addWidget(network_test)

        box = QGroupBox("Fájlküldés wifin (LocalSend-kompatibilis)")
        v = QVBoxLayout(box)
        self.show_nearby = QCheckBox("Wi-Fi-s küldés a Fájlküldés oldalon\n"
                                     "    – ha be van kapcsolva, a háttérben fogadja is a küldéseket")
        self.show_nearby.setChecked(ctrl.opt("show_nearby", True))
        v.addWidget(self.show_nearby)
        self.clip_auto = QCheckBox("A megbízható eszközeimtől érkező szöveg egyenesen a vágólapra kerüljön")
        self.clip_auto.setChecked(ctrl.opt("clip_auto", True))
        v.addWidget(self.clip_auto)
        form = QFormLayout()
        self.alias = QLineEdit(ctrl.ls_alias())
        self.alias.setMaxLength(40)
        for dependent in (self.clip_auto, self.alias):
            dependent.setEnabled(self.show_nearby.isChecked())
            self.show_nearby.toggled.connect(dependent.setEnabled)
        form.addRow("Ez a gép ezen a néven látszik:", self.alias)
        v.addLayout(form)
        t.addWidget(box)

        box = QGroupBox("Megbízható eszközök – fogadási engedélyek")
        v = QVBoxLayout(box)
        self.trusted = dict(ctrl.trusted_devices())
        self.trusted_list = QListWidget()
        self.trusted_list.setMinimumHeight(80)
        self.device_modes = {}
        modes = security.device_policy(ctrl.settings)
        for fp, name in self.trusted.items():
            it = QListWidgetItem(name)
            it.setData(Qt.ItemDataRole.UserRole, fp)
            it.setToolTip("Ujjlenyomat: " + fp)
            self.trusted_list.addItem(it)
            mode = QComboBox()
            for title, value in [("Automatikus", "auto"), ("Mindig kérdezzen", "ask"), ("Tiltva", "deny")]:
                mode.addItem(title, value)
            mode.setCurrentIndex(mode.findData(modes.get(fp, "auto")))
            self.device_modes[fp] = mode
            wrapper = QWidget()
            line = QHBoxLayout(wrapper)
            line.setContentsMargins(2, 1, 2, 1)
            label = QLabel()
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setText(name)
            line.addWidget(label, 1)
            line.addWidget(mode)
            it.setSizeHint(wrapper.sizeHint())
            it.setText("")
            self.trusted_list.setItemWidget(it, wrapper)
        v.addWidget(self.trusted_list)
        row = QHBoxLayout()
        hint = QLabel("Új eszközt a fájlfogadáskor jelölhetsz meg („mindig fogadd el”).")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(placeholder-text);")
        row.addWidget(hint, 1)
        self.untrust_btn = QPushButton("Eltávolítás")
        self.untrust_btn.clicked.connect(self._untrust)
        self.untrust_btn.setEnabled(False)
        self.trusted_list.itemSelectionChanged.connect(
            lambda: self.untrust_btn.setEnabled(self.trusted_list.currentItem() is not None))
        row.addWidget(self.untrust_btn)
        v.addLayout(row)
        t.addWidget(box, 1)

        # ---------------------------------------------------- Meghajtók
        t = new_tab(mac_tile_icon("hard-drive", "#2563EB", fallback=lambda: draw_drive_icon("S", "#2563EB")), "Meghajtók")
        box = QGroupBox("Meghajtók a bal sávban")
        v = QVBoxLayout(box)
        self.drive_icons = QCheckBox("A meghajtók külön ikonja is látszik a bal sávban")
        self.drive_icons.setChecked(ctrl.opt("drive_icons", False))
        v.addWidget(self.drive_icons)
        self.hide_drives_btn = QCheckBox("Ilyenkor a Meghajtók gomb ne látszódjon")
        self.hide_drives_btn.setChecked(ctrl.opt("hide_drives_btn", False))
        self.hide_drives_btn.setToolTip("Ha egyetlen külön ikon sincs a sávban, a Meghajtók gomb akkor is megjelenik. "
                                        "Az összes meghajtó listája a fájlkezelő házikó gombjával is megnyitható.")
        self.hide_drives_btn.setEnabled(self.drive_icons.isChecked())
        self.drive_icons.toggled.connect(self.hide_drives_btn.setEnabled)
        v.addWidget(self.hide_drives_btn)
        self.drive_list = QListWidget()
        self.drive_list.setIconSize(QSize(28, 28))
        chosen = ctrl.selected_drive_keys()
        drives = mounted_drives()
        known = {d.key for d in drives}
        drives += [Drive(k, k, os.path.basename(k.rstrip("/")) or k, False)
                   for k in chosen if k not in known]
        for d in drives:
            it = QListWidgetItem(drive_icon_for(d), d.describe())
            it.setData(Qt.ItemDataRole.UserRole, d.key)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if d.key in chosen else Qt.CheckState.Unchecked)
            self.drive_list.addItem(it)
        self.drive_list.itemChanged.connect(                 # akit most kipipálnak, annak az ikonját látni is szeretnék
            lambda item: self.drive_icons.setChecked(True) if item.checkState() == Qt.CheckState.Checked else None)
        v.addWidget(self.drive_list)
        self.letters = dict(drive_letters())
        lrow = QHBoxLayout()
        lrow.addWidget(QLabel("A kijelölt meghajtó saját betűje:"))
        self.letter_edit = QLineEdit()
        self.letter_edit.setMaxLength(2)
        self.letter_edit.setFixedWidth(50)
        self.letter_edit.setPlaceholderText("auto")
        self.letter_edit.setEnabled(False)
        lrow.addWidget(self.letter_edit)
        lrow.addWidget(QLabel("(üresen: a név első betűje)"))
        lrow.addStretch(1)
        v.addLayout(lrow)
        self.drive_list.currentItemChanged.connect(self._letter_item)
        self.letter_edit.textEdited.connect(self._letter_set)
        hint = QLabel("A bal sáv Meghajtók gombja minden meghajtót egy helyen mutat. Bekapcsolva alatta a pipált "
                      "és a külső meghajtók saját ikont is kapnak, amíg csatlakoztatva vannak. Az ikonra vagy a "
                      "kártyára húzott fájlokat a Kapocs oda másolja.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(hint)
        t.addWidget(box, 1)
        box = QGroupBox("Google Drive")
        v = QVBoxLayout(box)
        self.gdrive = QCheckBox("Google Drive megjelenítése a Meghajtók között")
        self.gdrive.setChecked(ctrl.opt("gdrive", False))
        v.addWidget(self.gdrive)
        ghint = QLabel(tr("A Rendszerbeállítások → Online fiókok alatt hozzáadott Google-fiók Drive-ja "
                       "saját G ikont kap, és a fájlkezelőben böngészhető (ehhez a kio-gdrive és a "
                       "kio-fuse csomag kell). Az rclone-nal csatolt mappát (pl. ~/GoogleDrive) is "
                       "felismeri.") + ("" if kio_fuse_installed() else
                       tr("<br><b>A kio-fuse nincs telepítve:</b> <code>sudo pacman -S kio-fuse</code>")))
        ghint.setTextFormat(Qt.TextFormat.RichText)
        ghint.setWordWrap(True)
        ghint.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(ghint)
        t.addWidget(box)
        box = QGroupBox("Kuka a fájlkezelőben")
        v = QVBoxLayout(box)
        self.files_bin = QCheckBox("A Kuka megjelenítése a fájlok fölött")
        self.files_bin.setChecked(ctrl.opt("trash_preview", True))
        v.addWidget(self.files_bin)
        row = QHBoxLayout()
        bin_hint = QLabel("Ha zavar, ahol van, a fájlkezelőben egérrel máshová húzhatod. A helyét megjegyzi.")
        bin_hint.setWordWrap(True)
        bin_hint.setStyleSheet("color: palette(placeholder-text);")
        row.addWidget(bin_hint, 1)
        self.bin_home = QPushButton("Vissza az alaphelyére")
        self.bin_home.clicked.connect(lambda: ctrl.window.files_page.bin.reset_place())
        row.addWidget(self.bin_home)
        v.addLayout(row)
        t.addWidget(box)
        box = QGroupBox("Kapocs polc")
        v = QVBoxLayout(box)
        self.shelf = QCheckBox("Kapocs polc: fájlok gyűjtése több mappából")
        self.shelf.setChecked(ctrl.opt("shelf", True))
        v.addWidget(self.shelf)
        self.shelf_tab = QCheckBox("Kis fül a képernyő szélén, minden ablak fölött")
        self.shelf_tab.setChecked(ctrl.opt("shelf_tab", True))
        self.shelf_tab.setEnabled(self.shelf.isChecked())
        self.shelf.toggled.connect(self.shelf_tab.setEnabled)
        v.addWidget(self.shelf_tab)
        shelf_hint = QLabel("A polc csak megjegyzi, hol vannak a fájlok: helyet nem foglal, az eredetik a helyükön maradnak. "
                            "A bal sávból, a fülről vagy a Ctrl+Alt+Shift+P billentyűkkel nyílik meg. A fül helye a jobb "
                            "gombos menüjében választható. Rendszerszintű gyorsbillentyűhöz: kapocs --polc")
        shelf_hint.setWordWrap(True)
        shelf_hint.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(shelf_hint)
        t.addWidget(box)
        box = QGroupBox("Törlés a fájlkezelőben")
        v = QVBoxLayout(box)
        self.files_trash = QCheckBox("A Del gomb a kukába tegye (kikapcsolva: végleges törlés, rákérdezéssel)")
        self.files_trash.setChecked(ctrl.opt("files_trash", False))
        v.addWidget(self.files_trash)
        self.files_thumbs = QCheckBox("Előképek a fájlkezelőben: képeknél a kép, videóknál egy kocka a filmből")
        self.files_thumbs.setChecked(ctrl.opt("files_thumbs", True))
        v.addWidget(self.files_thumbs)
        if video_tool_missing():
            w = QLabel("A videók előképéhez kell az ffmpegthumbnailer: sudo pacman -S ffmpegthumbnailer")
            w.setWordWrap(True)
            w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            w.setStyleSheet("color: palette(placeholder-text);")
            v.addWidget(w)
        t.addWidget(box)

        box = QGroupBox("Nagyított előnézet, tárhely és polc")
        v = QVBoxLayout(box)
        self.file_options = {}
        for key, title in (
            ("fan_tint", "A kép színei tükröződjenek az előnézet üvegkeretén"),
            ("fan_turn", "Térbeli lapozás a nagyított előnézetben"),
            ("fan_video", "Néma videóelőnézet rámutatáskor a nagyított nézetben"),
            ("space_strip", "Tárhelyjelző csík a szabad hely előtt"),
            ("shelf_groups", "Intelligens polc – csoportosítás fájltípus szerint"),
        ):
            option = QCheckBox(title)
            option.setChecked(ctrl.opt(key, True))
            self.file_options[key] = option
            v.addWidget(option)
        t.addWidget(box)

        # ---------------------------------------------------- Üveghatás
        t = new_tab(QIcon(glass_swatch(TINT_DEFAULT, 64, 64)), "Üveghatás")
        from . import kenyelem
        from .prizma import EffectPanel
        self.effects = EffectPanel(ctrl.settings, bool(getattr(ctrl, "desktop_area", None)))
        t.addWidget(self.effects)
        t.addWidget(kenyelem.controls(self))
        t.addWidget(self.look_box)
        t.addWidget(kenyelem.profiles(self))

        def preview_theme():
            mode = self.look.currentData()
            dark = getattr(ctrl, "_sys_dark", is_dark()) if mode == "system" else mode == "dark"
            self.effects.set_dark(dark)
            self._bg_changed()
        self.look.currentIndexChanged.connect(preview_theme)
        preview_theme()
        t.addWidget(self.glass_pages)
        box = QGroupBox("Fájlátvitel és törlés üvege")
        v = QVBoxLayout(box)
        hint = QLabel("Itt választhatsz közös effektet a másoláshoz, áthelyezéshez és a letöltésekhez. "
                      "A lenti pipával a Kezdőlap és a többi oldal is ugyanebből az üvegből lesz.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(hint)
        self.page_pane = QCheckBox("Ugyanez az üveg és ezek a színek a Kezdőlapon és a többi oldalon is")
        self.page_pane.setToolTip("Az oldalak átlátszóságát és árnyalatát fent, „Az oldalak üvege” részben állíthatod.")
        self._saved_pane = page_pane()
        self.page_pane.setChecked(bool(self._saved_pane))
        v.addWidget(self.page_pane)
        v.addLayout(self._ink_rows())
        self.page_pane.toggled.connect(lambda _on: (self._show_page(), self._shade_timer.start()))
        self._show_page()
        row = QHBoxLayout()
        self.glass_break = QCheckBox("Végleges törléskor a fájl, lejáratkor az üzenet porrá válik, és elfújja a szél")
        self.glass_break.setChecked(ctrl.opt("glass_break", True))
        row.addWidget(self.glass_break)
        row.addStretch(1)
        row.addWidget(QLabel("Kipróbálás:"))
        self.copy_try, self.move_try = QPushButton("Másolás"), QPushButton("Áthelyezés")
        for b, move in ((self.copy_try, False), (self.move_try, True)):
            b.setToolTip("A porhatás egy mintaképen, fájlhoz nem nyúl")
            b.clicked.connect(lambda _=False, how="move" if move else "copy": self._try_dust(how))
            row.addWidget(b)
        self.pack_try = QPushButton("Csomagolás")
        self.pack_try.setToolTip("A be- és a kicsomagolás porhatása egy mintaképen, fájlhoz nem nyúl")
        self.pack_try.clicked.connect(lambda: self._try_dust("pack"))
        row.addWidget(self.pack_try)
        self.break_try = QPushButton("Törlés")
        self.break_try.setToolTip("Egy mintaképen mutatja meg, semmit nem töröl")
        self.break_try.clicked.connect(self._try_glass_break)
        row.addWidget(self.break_try)
        self._demo_saved, self._demo_effect = None, None
        self.rejected.connect(self._end_demo)
        v.addLayout(row)
        self.move_dust = QCheckBox("Másoláskor, áthelyezéskor, be- és kicsomagoláskor a fájl porból áll össze")
        self.move_dust.setChecked(ctrl.opt("move_dust", True))
        v.addWidget(self.move_dust)
        v.addLayout(self._dust_styles())
        v.addLayout(self._dust_colors())
        from .atviteli_uveg import OPTIONS, TransferBar, values
        self.transfer_glass = QCheckBox("Üveggé alakuló effekt a letöltéseknél és a fájlátvitelnél")
        self.transfer_glass.setChecked(ctrl.opt("transfer_glass", True))
        v.addWidget(self.transfer_glass)
        self.transfer_controls = QWidget()
        controls = QVBoxLayout(self.transfer_controls)
        controls.setContentsMargins(24, 0, 0, 0)
        sample = TransferBar(ctrl)
        sample.setAccessibleName("Fájlátviteli effekt előnézete")
        sample.setFixedHeight(42)
        sample.setValue(52)
        controls.addWidget(sample)
        self.flow_sliders = {}
        for (key, title, _, low, high), initial in zip(OPTIONS, values(ctrl.settings)):
            line = QHBoxLayout()
            line.addWidget(QLabel(title))
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setAccessibleName(title)
            slider.setRange(low, high)
            slider.setValue(initial)
            line.addWidget(slider, 1)
            label = QLabel(f"{initial}%")
            label.setMinimumWidth(label.fontMetrics().horizontalAdvance("200%"))
            slider.valueChanged.connect(lambda n, target=label: target.setText(f"{n}%"))
            slider.valueChanged.connect(lambda _: sample.update())
            line.addWidget(label)
            controls.addLayout(line)
            self.flow_sliders[key] = slider
        sample.flow.preview = lambda: (self.dust_style.currentData(), self._dust_tones(),
                                       [s.value() for s in self.flow_sliders.values()])
        self.dust_style.currentIndexChanged.connect(lambda _: sample.update())
        for colors in self.dust_boxes.values():
            colors.currentIndexChanged.connect(lambda _: sample.update())
        v.addWidget(self.transfer_controls)
        self.transfer_controls.setVisible(self.transfer_glass.isChecked())
        self.transfer_glass.toggled.connect(self.transfer_controls.setVisible)
        self.glass_break_sound = QCheckBox("   Szél hangja hozzá")
        self.glass_break_sound.setChecked(ctrl.opt("glass_break_sound", True))

        from .porszallas import WHIRLS, color_key

        def sound_on(_on=False):
            self.glass_break_sound.setEnabled(self.glass_break.isChecked() or self.move_dust.isChecked())
            style = self.dust_style.currentData()                                       # a WHIRLS a törlésre is érvényes
            wanted = (self.move_dust.isChecked() or self.transfer_glass.isChecked()
                      or style in WHIRLS and self.glass_break.isChecked())
            self.dust_style.setEnabled(wanted)
            own = color_key(style)                                                      # a villámnak, a parázsnak és a fényeknek saját színe van
            for key, colors in self.dust_boxes.items():
                colors.setVisible(key == own)
                colors.setEnabled(wanted and key == own)
        for check in (self.glass_break, self.move_dust, self.transfer_glass):
            check.toggled.connect(sound_on)
        self.dust_style.currentIndexChanged.connect(sound_on)
        sound_on()
        v.addWidget(self.glass_break_sound)
        advanced_look = box
        t.addStretch(1)

        # ---------------------------------------------------- Névjegy
        from .extra_uveg import GlassLab
        t = new_tab(mac_tile_icon("sparkles", "#14B8A6"), "Üvegeffektek")
        t.setContentsMargins(2, 2, 2, 2)
        self.glass_lab = GlassLab(ctrl.settings)
        self.glass_lab.add_icon_picker(self.icon_look)
        t.addWidget(self.glass_lab, 1)
        security.security_tab(self, new_tab(QIcon.fromTheme("security-high", ctrl.gear_icon), "Biztonság"))
        from .extrak import settings_tab
        settings_tab(self, new_tab(ctrl.gear_icon, "Extrák"))
        from .osszetevok import Manager
        self.components = Manager()
        new_tab(QIcon.fromTheme("package-x-generic", ctrl.gear_icon), "Összetevők").addWidget(self.components)
        from .forditas_beallitasok import TranslationSettings
        self.translation = TranslationSettings(self, new_tab(QIcon.fromTheme("audio-headphones", ctrl.gear_icon), "Fordítás"))
        t = new_tab(ctrl.app_icon, "Névjegy")
        row = QHBoxLayout()
        from .onellenorzes import check_logo
        row.addWidget(check_logo(self, ctrl.app_icon), 0, Qt.AlignmentFlag.AlignTop)
        info = QLabel(about_html())
        info.setTextFormat(Qt.TextFormat.RichText)
        info.setWordWrap(True)
        info.setOpenExternalLinks(True)
        info.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        row.addWidget(info, 1)
        t.addLayout(row)
        t.addWidget(update_box)
        brow = QHBoxLayout()
        b = QPushButton("Megnyitás a GitHubon")
        b.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(f"https://github.com/{UPDATE_REPO}")))
        brow.addWidget(b)
        brow.addStretch(1)
        t.addLayout(brow)
        t.addStretch(1)

        downloads = new_tab(QIcon.fromTheme("folder-download", ctrl.gear_icon), "Letöltések")
        downloads.addWidget(download_box)
        downloads.addWidget(paths)
        self._pages[self.TABS.index("translation")].layout().insertWidget(0, web_translation)
        self._pages[self.TABS.index("home")].layout().insertWidget(1, browser_box)
        from .beallitas_menu import Menu, advanced
        advanced(downloads, torrent_box)
        downloads.addStretch(1)
        advanced(self._pages[self.TABS.index("glass")].layout(), advanced_look)
        self.menu = Menu(self)
        lay.addWidget(self.menu, 1)
        self._link_side_icons()
        self.show_tab(tab)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Apply
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Mentés")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Mégse")
        apply_button = buttons.button(QDialogButtonBox.StandardButton.Apply)
        apply_button.setText(tr("Alkalmaz"))
        apply_button.clicked.connect(self.apply_changes)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.settings_footer = QFrame()
        self.settings_footer.setObjectName("settingsFooter")
        footer = QHBoxLayout(self.settings_footer)
        footer.setContentsMargins(10, 7, 10, 7)
        footer.addWidget(self.menu.reset)
        footer.addWidget(self.menu.search, 1)
        footer.addWidget(buttons)
        lay.addWidget(self.settings_footer)
        self.glass.toggled.connect(self.menu.restyle)
        self.performance.currentIndexChanged.connect(self.menu.restyle)
        self.menu.restyle()
        self._fit_to_screen()

    def show_tab(self, tab):
        """Lap megnyitása név szerint; a „vpn” a Fájlküldés lapon a VPN részhez görget."""
        name = self.TAB_ALIASES.get(tab, tab)
        if name not in self.TABS:
            return
        self.menu.search.clear()
        self.tabs.setCurrentIndex(self.TABS.index(name))
        if tab in ("system", "performance", "updates"):
            self.tabs.currentWidget().verticalScrollBar().setValue(0)
        self._vpn_pending = tab == "vpn"
        if self.isVisible():
            self._scroll_to_vpn()

    def showEvent(self, event):
        super().showEvent(event)
        self._scroll_to_vpn()

    def _scroll_to_vpn(self):
        if not self._vpn_pending:
            return
        self._vpn_pending = False
        scroll = self.tabs.widget(self.TABS.index("send"))
        scroll.widget().layout().activate()
        scroll.verticalScrollBar().setValue(self.vpn_box.y() - 8)

    def _home_controls(self, t, ctrl):
        row = QHBoxLayout()
        box = QGroupBox("Ventilátorok (RPM)")
        v = QVBoxLayout(box)
        self.fans = board_fans()
        cpu_key, case_keys = fan_choice(ctrl.settings, self.fans)
        v.addWidget(QLabel("Processzor ventilátora:"))
        self.fan_cpu = QComboBox()
        self.fan_cpu.addItem("ne írja ki", "-")
        for f in self.fans:
            self.fan_cpu.addItem(f"{f['label']} – most {fmt_rpm(f['rpm'])} RPM  ({f['chip']})", f["key"])
        i = self.fan_cpu.findData(cpu_key)
        self.fan_cpu.setCurrentIndex(i if i >= 0 else 0)
        self.fan_cpu.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.fan_cpu.setMinimumContentsLength(12)
        v.addWidget(self.fan_cpu)
        v.addWidget(QLabel("A ház ventilátorai (a Memória kártyán):"))
        self.fan_case = QListWidget()
        self.fan_case.setMaximumHeight(130)
        for f in self.fans:
            it = QListWidgetItem(f"{f['label']} – most {fmt_rpm(f['rpm'])} RPM  ({f['chip']})")
            it.setData(Qt.ItemDataRole.UserRole, f["key"])
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if f["key"] in case_keys else Qt.CheckState.Unchecked)
            self.fan_case.addItem(it)
        v.addWidget(self.fan_case)
        hint = QLabel("A Linux a csatlakozókat csak sorszámmal ismeri (fan1, fan2…): a mostani fordulatszámból "
                      "látszik, melyik melyik (a 0 RPM-es csatlakozón nincs ventilátor). A videókártyáét "
                      "a Kapocs magától olvassa." if self.fans else
                      "Nem látok alaplapi ventilátort. Lehet, hogy a szenzorchip meghajtója nincs betöltve "
                      "(pl. it87 / nct6775).")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(hint)
        row.addWidget(box, 1)
        icons = QGroupBox("Bal oldali menü")
        layout = QVBoxLayout(icons)
        self.side_icons = {}
        for key, label in (("side_send", "Fájlküldés"), ("show_downloads", "Letöltések"),
                           ("side_ftp", "FTP / NAS"), ("side_shelf", "Kapocs polc"),
                           ("side_notes", "Jegyzetek"), ("side_interpreter", "Élő tolmács")):
            check = QCheckBox(label)
            check.setChecked(ctrl.opt(key, True))
            self.side_icons[key] = check
            layout.addWidget(check)
        layout.addStretch(1)
        note = QLabel("Az ikon elrejtése nem kapcsolja ki a funkciót. A szürke sorokhoz előbb engedélyezd a funkciót a saját beállításainál.")
        note.setWordWrap(True)
        note.setStyleSheet("color: palette(placeholder-text);")
        layout.addWidget(note)
        row.addWidget(icons, 1)
        t.addLayout(row)

    def _link_side_icons(self):
        downloads = self.side_icons["show_downloads"]
        downloads.toggled.connect(self.show_downloads.setChecked)
        self.show_downloads.toggled.connect(downloads.setChecked)
        for key, switch in (("side_shelf", self.shelf), ("side_notes", self.notes_check),
                            ("side_interpreter", self.interpreter)):
            self.side_icons[key].setEnabled(switch.isChecked())
            switch.toggled.connect(self.side_icons[key].setEnabled)

        def refresh_send():
            self.side_icons["side_send"].setEnabled(self.show_remote.isChecked() or self.show_nearby.isChecked())

        self.show_remote.toggled.connect(refresh_send)
        self.show_nearby.toggled.connect(refresh_send)
        refresh_send()

    def _fit_to_screen(self):
        """A görgethető fülek miatt a magasságot nekünk kell megadni: a legmagasabb fül, de
        legfeljebb a képernyő (a tálca nélkül)."""
        need = max((w.sizeHint().height() for w in self._pages), default=400)
        need += 155
        scr = (self.parent().screen() if self.parent() is not None else None) or QApplication.primaryScreen()
        avail = scr.availableGeometry().height() - 40 if scr is not None else need
        wide = max(980, min(1200, self.sizeHint().width()))
        if scr is not None:                                            # minden fül látsszon, ha elfér
            wide = max(self.minimumWidth(), min(wide, scr.availableGeometry().width() - 40))
        self.resize(wide, max(360, min(need, avail)))

    def _show_cal_link(self):
        self.cal_link_state.setText("✓ összekötve" if linked() else "nincs beállítva")

    def _link_calendar(self):
        CalendarLinkDialog(self).exec()
        self._show_cal_link()
        home = getattr(getattr(self.ctrl, "window", None), "home_page", None)
        if home is not None:
            home.calendar_source_changed()

    def apply_changes(self):
        if not self._save_checked():
            return
        self._saved_shade, self._saved_clear = glass_shade(), glass_clear()
        self._saved_page, self._saved_icon_look, self._saved_pane = page_look(), icon_style(), page_pane()
        self.ctrl.refresh_counts()
        self.menu.restyle()
        self.menu.saved()

    def accept(self):
        if self._save_checked():
            super().accept()

    def _save_checked(self):
        """Mentés: az ablak maga menti a beállításokat (a hívónak nem kell külön)."""
        try:
            self.save()
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"Nem sikerült menteni az automatikus indítást:\n{e}")
            return False
        return True

    def _browse_type_dir(self, field, kind):
        from .letoltes import safe_download_folder
        d = QFileDialog.getExistingDirectory(self, tr(f"Hova kerüljön: {kind}"), field.text() or self.save_dir.text())
        if d and not safe_download_folder(d):
            QMessageBox.warning(self, APP_NAME, "Ebbe a mappába nem lehet letölteni.")
        elif d:
            field.setText(d)

    def _browse_dir(self):
        d = QFileDialog.getExistingDirectory(self, tr("Hova kerüljenek a kapott fájlok?"),
                                             self.save_dir.text() or downloads_dir())
        if d:
            self.save_dir.setText(d)

    def _lock_widgets(self, on):
        for w in (self.pw_btn, self.lock_hide, self.lock_idle):
            w.setEnabled(on)

    def _lock_toggled(self, on):
        has_pw = bool(self.ctrl.settings.value("lock/hash", ""))
        if on and not has_pw:
            ok = PasswordDialog(self.ctrl, "set", self).exec() == QDialog.DialogCode.Accepted
        elif not on and has_pw:
            ok = PasswordDialog(self.ctrl, "remove", self).exec() == QDialog.DialogCode.Accepted
        else:
            ok = True
        if not ok:                                   # mégse: a pipa visszaáll
            self.lock_on.blockSignals(True)
            self.lock_on.setChecked(not on)
            self.lock_on.blockSignals(False)
        self._lock_widgets(bool(self.ctrl.settings.value("lock/hash", "")))

    def _export(self):
        """A most beállítottak is belekerülnek – ezért ez egyben Mentés is (az ablak bezárul),
        nem marad félig élesített állapot, amit a Mégse már nem vonna vissza."""
        name = f"kapocs-beallitasok-{datetime.now():%Y-%m-%d}.json.gpg"
        path, _ = QFileDialog.getSaveFileName(self, tr("Beállítások mentése és fájlba írása"),
                                              os.path.join(os.path.expanduser("~"), name), tr("Titkosított mentés (*.gpg)"))
        if not path:
            return
        password, ok = QInputDialog.getText(self, APP_NAME, "Mentési jelszó (legalább 12 karakter)", QLineEdit.EchoMode.Password)
        if not ok:
            return
        again, ok = QInputDialog.getText(self, APP_NAME, "Jelszó még egyszer", QLineEdit.EchoMode.Password)
        if not ok:
            return
        if password != again or len(password) < 12:
            QMessageBox.warning(self, APP_NAME, "A jelszavak eltérnek vagy túl rövidek.")
            return
        parent = self.parentWidget()
        self.accept()                                      # mentés + bezárás
        try:
            export_settings(self.ctrl.settings, path, password)
            security.event("Titkosított beállításmentés elkészült")
            QMessageBox.information(parent, APP_NAME, f"Elmentve:\n{path}")
        except (OSError, ValueError) as e:
            QMessageBox.warning(parent, APP_NAME, f"Nem sikerült menteni:\n{e}")

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Beállítások visszatöltése"), os.path.expanduser("~"),
                                              tr("Kapocs mentés (*.gpg *.json)"))
        if not path:
            return
        if not confirm(self, "A fájlban lévő beállítások felülírják a mostaniakat, és a Kapocs "
                             "újraindul. Folytatod?"):
            return
        try:
            with open(path, "rb") as f:
                encrypted = not f.read(256).lstrip().startswith(b"{")
            password = None
            if encrypted:
                password, ok = QInputDialog.getText(self, APP_NAME, "Mentési jelszó", QLineEdit.EchoMode.Password)
                if not ok:
                    return
            import_settings(self.ctrl.settings, path, password)
            security.event("Beállításmentés visszatöltve")
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, APP_NAME, f"Nem sikerült visszatölteni:\n{e}")
            return
        self.reject()                                      # a régi ablak ne mentsen rá
        restart_app()
        self.ctrl.quitting = True
        self.ctrl.app.quit()

    def _bg_changed(self, *_):
        m, n = self.bg_combo.currentData()
        self.img_row.setVisible(m == "image")
        if m == "theme":
            dark = self.effects.preview.dark if hasattr(self, "effects") else is_dark()
            self.bg_preview.setPixmap(theme_preview(n, 320, 90, dark))
            self.bg_preview.show()
        else:
            self.bg_preview.hide()
        self.page_sample.set_background(m, n, self.glass_image.text())
        self.page_sample.refresh(self.glass.isChecked())

    def _ink_rows(self):
        """Az üvegablakok (másolás, áthelyezés, törlés) üvegének, szövegének és ikonjainak színe."""
        self.ink = {"text": text_ink(), "icon": icon_ink()}
        side = QVBoxLayout()
        row = QHBoxLayout()
        row.addWidget(QLabel("Üveg:"))
        self.tint_combo = QComboBox()
        self.tint_combo.setAccessibleName("Az üveg színe")
        for name in TINTS:
            self.tint_combo.addItem(QIcon(glass_swatch(name, 44, 24)), name, name)
        self.tint_combo.addItem("Saját szín…", "")
        self.tint_combo.setIconSize(QSize(44, 24))
        row.addWidget(self.tint_combo, 1)
        row.addSpacing(8)
        row.addWidget(QLabel("Színerősség:"))
        self.tint_strength = QSlider(Qt.Orientation.Horizontal)
        self.tint_strength.setRange(0, 100)
        self.tint_strength.setPageStep(10)
        self.tint_strength.setAccessibleName("Az üveg színének erőssége")
        self.tint_strength.setToolTip("Bal szélén füstös, középen halvány, jobbra egyre élénkebb")
        row.addWidget(self.tint_strength, 1)
        side.addLayout(row)
        self.own_tint, strength = tint()
        self.tint_strength.setValue(strength)
        self._show_tint()
        self.tint_combo.activated.connect(self._pick_tint)
        self.tint_strength.valueChanged.connect(lambda _v: self._set_ink(**self.ink))
        row = QHBoxLayout()
        row.addWidget(QLabel("Átlátszóság:"))
        self.pane_clear = QSlider(Qt.Orientation.Horizontal)
        self.pane_clear.setRange(0, 100)
        self.pane_clear.setPageStep(10)
        self.pane_clear.setValue(pane_clear())
        self.pane_clear.setAccessibleName("A másolás, az áthelyezés és a törlés üvegének átlátszósága százalékban")
        self.pane_clear.setToolTip("Mentés után a másolás ablakán és a törlés kérdésén látszik")
        row.addWidget(self.pane_clear, 1)
        percent = QLabel(f"{self.pane_clear.value()}%")
        percent.setMinimumWidth(44)
        self.pane_clear.valueChanged.connect(lambda n: (percent.setText(f"{n}%"), self._set_ink(**self.ink)))
        row.addWidget(percent)
        b = QPushButton("Teljesen átlátszó")
        b.clicked.connect(lambda: self.pane_clear.setValue(100))
        row.addWidget(b)
        side.addLayout(row)
        row = QHBoxLayout()
        self.ink_buttons = {}
        for key, label in (("text", "Szöveg"), ("icon", "Ikonok")):
            b = QPushButton(label)
            b.setToolTip(f"{label} színe az üvegen: kattints, és válassz a palettáról")
            self._color_menu(b, "Szöveg színe" if key == "text" else "Ikonok színe",
                             lambda color, k=key: self._set_ink(**{**self.ink, k: color}), lambda k=key: self.ink[k])
            self.ink_buttons[key] = b
            row.addWidget(b)
        row.addStretch(1)
        side.addLayout(row)
        row = QHBoxLayout()
        self.ink_pairs = QComboBox()
        self.ink_pairs.setAccessibleName("Kész színpárok az üveghez")
        self.ink_pairs.addItem("Kész színpárok…")
        self.ink_pairs.setIconSize(QSize(44, 22))
        for name, text, icon in PAIRS:
            self.ink_pairs.addItem(QIcon(self._swatch(text, icon, 44, 22)), name, (text, icon))
        self.ink_pairs.activated.connect(self._ink_pair)
        row.addWidget(self.ink_pairs, 1)
        b = QPushButton("Alaphelyzet")
        b.clicked.connect(self._reset_ink)
        row.addWidget(b)
        side.addLayout(row)
        self._set_ink(**self.ink)
        return side

    @staticmethod
    def _swatch(left, right, size=20, height=0):
        height = height or size
        pix = QPixmap(size, height)
        pix.fill(QColor(left))
        p = QPainter(pix)
        p.fillRect(size // 2, 0, size - size // 2, height, QColor(right))
        p.setPen(QColor(90, 110, 122))
        p.drawRect(0, 0, size - 1, height - 1)
        p.end()
        return pix

    def _set_ink(self, text, icon):
        """Az üvegablakokra csak a Mentés viszi át."""
        self.ink = {"text": text, "icon": icon}
        if self.page_pane.isChecked():                   # az oldalakon is azonnal látszik
            self._show_page()
            self._shade_timer.start()
        for key, color in self.ink.items():
            self.ink_buttons[key].setIcon(QIcon(self._swatch(color, color)))

    def _show_tint(self):
        """A lenyíló a választott színre áll; saját színnél az utolsó sorra."""
        index = self.tint_combo.findData(self.own_tint)
        last = self.tint_combo.count() - 1
        self.tint_combo.setItemIcon(last, QIcon() if index >= 0 else
                                    QIcon(self._swatch(self.own_tint, self.own_tint)))
        self.tint_combo.setCurrentIndex(index if index >= 0 else last)

    def _pick_tint(self, index):
        name = self.tint_combo.itemData(index)
        if not name:
            start = self.own_tint if self.own_tint.startswith("#") else "#8fa1aa"
            name = self._ask_color(start, "Az üveg színe") or self.own_tint
        self.own_tint = name
        self._show_tint()
        self._set_ink(**self.ink)

    def _reset_ink(self):
        self.own_tint = TINT_DEFAULT
        self.tint_strength.setValue(STRENGTH_DEFAULT)
        self.pane_clear.setValue(CLEAR_DEFAULT)
        self._show_tint()
        self._set_ink(INK_DEFAULT, INK_DEFAULT)

    def _folder_colors(self):
        row = QHBoxLayout()
        row.addWidget(QLabel("Mappák színe"))
        folder_box = self.folder_color_box = QComboBox()
        folder_box.setIconSize(QSize(30, 26))
        for label, color in _art.COLORS:
            folder_box.addItem(_art.folder_icon(color), label, color)
        row.addWidget(folder_box, 1)
        custom = QPushButton("Egyéni szín…")
        row.addWidget(custom)
        folder_sample = QLabel()
        row.addWidget(folder_sample)

        def select_color(color):
            if not color:
                return
            if folder_box.findData(color) < 0:
                folder_box.addItem(_art.folder_icon(color), tr("Egyéni · ") + color, color)
            folder_box.setCurrentIndex(folder_box.findData(color))
            folder_sample.setPixmap(_art.folder_icon(color).pixmap(46, 40))

        self.pick_folder_color = select_color
        select_color(_art.folder_color())
        folder_box.currentIndexChanged.connect(lambda _: select_color(folder_box.currentData()))
        custom.clicked.connect(lambda: select_color(self._ask_color(folder_box.currentData(), "Mappák színe")))
        return row

    def _ask_color(self, start, title) -> str:
        """Színválasztó: színmező, csúszka, pipetta, és beírható RGB-, HSV- és #-érték. "": mégse."""
        from PyQt6.QtWidgets import QColorDialog
        color = QColorDialog.getColor(QColor(start), self, title, QColorDialog.ColorDialogOption.DontUseNativeDialog)
        return color.name() if color.isValid() else ""

    def _color_menu(self, button, title, apply, current, theme=False):
        """Színpaletta egy gombhoz: kattintásra kinyílik, a színre kattintva azonnal az lesz. apply(szín).
        theme: legyen „A téma színe” is (üres szín)."""
        menu = QMenu(button)
        panel = QWidget()
        grid = QGridLayout(panel)
        grid.setContentsMargins(8, 8, 8, 4)
        grid.setSpacing(4)

        def pick(color):
            menu.close()
            apply(color)
        for i, (name, color) in enumerate(PALETTE):
            swatch = QToolButton()
            swatch.setProperty("keepColor", True)
            swatch.setFixedSize(28, 28)
            swatch.setToolTip(name)
            swatch.setAccessibleName(name)
            swatch.setStyleSheet(f"QToolButton {{ background: {color}; border: 1px solid rgba(127,127,127,170);"
                                 " border-radius: 6px; } QToolButton:hover, QToolButton:focus"
                                 " { border: 3px solid #F0A030; }")
            swatch.clicked.connect(lambda _=False, c=color: pick(c))
            grid.addWidget(swatch, i // 8, i % 8)
        action = QWidgetAction(menu)
        action.setDefaultWidget(panel)
        menu.addAction(action)
        menu.addSeparator()
        if theme:
            menu.addAction("A téma színe", lambda: apply(""))

        def more():
            color = self._ask_color(current() or ("#ffffff" if is_dark() else "#1f2933"), title)
            if color:
                apply(color)
        menu.addAction("Több szín…", more)
        button.setMenu(menu)

    def _ink_pair(self, index):
        pair = self.ink_pairs.itemData(index)
        if pair:
            self._set_ink(*pair)
        self.ink_pairs.setCurrentIndex(0)

    # --- kipróbálás: közben a még el nem mentett színek érvényesek
    def _start_demo(self):
        self._end_demo()
        self._demo_saved = (text_ink(), icon_ink(), *tint(), pane_clear())
        set_ink(self.ink["text"], self.ink["icon"])
        set_tint(self.own_tint, self.tint_strength.value())
        set_pane_clear(self.pane_clear.value())
        for b in (self.copy_try, self.move_try, self.pack_try, self.break_try):
            b.setEnabled(False)

    def _end_demo(self):
        """A próba vége, vagy a Beállítások bezárása közben: a mentett színek vissza."""
        saved, self._demo_saved = self._demo_saved, None
        if saved is None:
            return
        effect, self._demo_effect = self._demo_effect, None
        if effect is not None:
            effect.stop()
        set_ink(*saved[:2])
        set_tint(*saved[2:4])
        set_pane_clear(saved[4])
        for b in (self.copy_try, self.move_try, self.pack_try, self.break_try):
            b.setEnabled(True)

    def _dust_styles(self):
        """Milyen úton megy a homok a két fájl között."""
        from .porszallas import STYLES, dust_style
        row = QHBoxLayout()
        row.setContentsMargins(24, 0, 0, 0)
        row.addWidget(QLabel("A homok útja:"))
        box = self.dust_style = QComboBox()
        box.setAccessibleName("A homok útja")
        box.setToolTip("A Kipróbálás gombjai mentés előtt is ezt mutatják")
        for key, label in STYLES:
            box.addItem(label, key)
        box.setCurrentIndex(box.findData(dust_style(self.ctrl)))
        row.addWidget(box)
        row.addStretch(1)
        return row

    def _dust_colors(self):
        """A homok és a saját színű utak színe; a Kipróbálás mentés előtt is ezt mutatja. Az él, amelyik a választott úthoz tartozik."""
        from .porszallas import (AURORA_COLORS, AURORA_KEY, BOLT_COLORS, BOLT_KEY, COLOR_KEY, COLORS, EMBER_COLORS, EMBER_KEY, MESH_COLORS, MESH_KEY, SAND,
                                 STRAND_COLORS, STRAND_KEY, STREAM_COLORS, STREAM_KEY)
        rows, self.dust_boxes = QHBoxLayout(), {}
        rows.addWidget(QLabel("Szín:"))
        rows.setContentsMargins(24, 0, 0, 0)
        kinds = (("dust_color", "A homok színe", COLOR_KEY, COLORS, SAND.name(), "#ffb64c"), ("bolt_color", "A villám színe", BOLT_KEY, BOLT_COLORS, "#5fd0ff", "#5fd0ff"),
                 ("ember_color", "A parázs színe", EMBER_KEY, EMBER_COLORS, "#ff8a1f", "#ff8a1f"), ("strand_color", "A fénycsövek színe", STRAND_KEY, STRAND_COLORS, "#2f9bff", "#2f9bff"),
                 ("stream_color", "A fénysodrás színe", STREAM_KEY, STREAM_COLORS, ("#22b4ff", "#ffb020"), "#22b4ff"), ("aurora_color", "Az auróra színe", AURORA_KEY, AURORA_COLORS, ("#2ee66a", "#2f9bff", "#9a40ff", "#ff40c0"), "#2ee6a0"),
                 ("mesh_color", "A fényfüggöny színe", MESH_KEY, MESH_COLORS, ("#2fd0c0", "#8a40ff"), "#2fd0c0"))
        for name, label, key, colors, start, ask in kinds:
            box = self._color_box(rows, label, key, colors, start, ask)
            setattr(self, name, box)
            self.dust_boxes[key] = box
        width = max(box.sizeHint().width() for box in self.dust_boxes.values())
        for box in self.dust_boxes.values():
            box.setFixedWidth(width)
        rows.addStretch(1)
        return rows

    @staticmethod
    def _shades_icon(shades) -> QIcon:
        """Színminta: az árnyalatok egymás mellett."""
        pix = QPixmap(96, 32)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        for n, shade in enumerate(shades):
            left = 96 * n // len(shades)
            p.fillRect(left, 0, 96 * (n + 1) // len(shades) - left, 32, QColor(shade))
        p.end()
        return QIcon(pix)

    def _color_box(self, row, title, key, colors, plain, first):
        """Színválasztó egyéni színnel. plain: az árnyalat nélküli alap mintája (egy vagy több szín), first: innen indul az egyéni szín."""
        from .porszallas import tones
        box = QComboBox()
        box.setAccessibleName(title)
        box.setToolTip("A Kipróbálás gombjai mentés előtt is ezzel a színnel mutatják")
        box.setIconSize(QSize(48, 16))
        for name, label, shades in colors:
            box.addItem(self._shades_icon(shades or ((plain,) if isinstance(plain, str) else plain)), label, name)
        saved = str(self.ctrl.settings.value(key, "") or colors[0][0])
        custom = box.count()
        box.addItem("Egyéni szín…", None)

        def set_custom(value):
            pix = QPixmap(48, 16)
            pix.fill(QColor(value))
            box.setItemIcon(custom, QIcon(pix))
            box.setItemData(custom, value)

        if saved.startswith("#") and tones(saved):
            set_custom(saved)
        box.setCurrentIndex(max(0, box.findData(saved)))
        previous = box.currentIndex()

        def select(index):
            nonlocal previous
            if index == custom:
                value = self._ask_color(box.itemData(custom) or first, title)
                if not value:
                    box.setCurrentIndex(previous)
                    return
                set_custom(value)
            previous = index

        box.activated.connect(select)
        row.addWidget(box)
        return box

    def _dust_tones(self):
        """A választott úthoz tartozó szín árnyalatai, mentés előtt is."""
        from .porszallas import color_key, tones
        return tones(self.dust_boxes[color_key(self.dust_style.currentData())].currentData())

    def _try_slide(self):
        from .oldalvaltas import try_effect
        from .porszallas import tones
        try_effect(self.ctrl.window, self.slide_style.currentData(), tones(self.slide_color.currentData()))

    def _try_files(self):
        from .mappavaltas import PACE
        from .oldalvaltas import try_effect
        from .porszallas import tones
        try_effect(self.ctrl.window, self.files_style.currentData(), tones(self.files_color.currentData()), PACE)

    def _try_dust(self, how):
        from .porszallas import Proba, whirl_of
        window = self.window()
        self._start_demo()
        style = self.dust_style.currentData()
        whirl = whirl_of(style)
        self._demo_effect = (whirl.PROBA if whirl is not None else Proba).play(
            window, self.mapTo(window, self.rect().center()), how, self.glass_break_sound.isChecked(),
            self._dust_tones(), style != "wind")
        self._demo_effect.finished.connect(self._end_demo)

    def _try_glass_break(self):
        from .szelfujas import Kep, play_break
        window = self.window()
        self._start_demo()
        self._demo_effect = play_break(self.ctrl, window, [Kep.sample(window, self.mapTo(window, self.rect().center()))],
                                       self.glass_break_sound.isChecked(),
                                       look=(self.dust_style.currentData(), self._dust_tones()))
        if self._demo_effect is None:
            self._end_demo()
        else:
            self._demo_effect.finished.connect(self._end_demo)

    def _page_colors(self):
        """Az oldalak betűinek, ikonjainak és üvegének színe. Azonnal látszik, a Mégse visszaállítja."""
        self._saved_page = page_look()
        self.page_colors = page_look()
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        self.page_buttons = {}
        for key, label in (("text", "Szöveg"), ("icon", "Ikonok")):
            b = QPushButton(label)
            b.setAccessibleName("Az oldalak betűinek színe" if key == "text" else "Az oldalak ikonjainak színe")
            b.setToolTip("A szöveg vagy az ikonok színe a Kezdőlapon és a többi oldalon. A színes ikonok és a felugró ablakok nem változnak.")
            self._color_menu(b, "Az oldalak betűinek színe" if key == "text" else "Az oldalak ikonjainak színe",
                             lambda color, k=key: self._set_page(**{k: color}), lambda k=key: self.page_colors[k],
                             theme=True)
            self.page_buttons[key] = b
            row.addWidget(b)
        row.addSpacing(8)
        row.addWidget(QLabel("Üveg színe:"))
        self.page_tint = QComboBox()
        self.page_tint.setAccessibleName("Az oldalak üvegének színe")
        self.page_tint.setIconSize(QSize(20, 20))
        self.page_tint.addItem("Eredeti", "")
        for name, look in TINTS.items():
            if look is not None and name != TINT_DEFAULT:
                color = QColor.fromHsl(look[0], 150, 130).name()
                self.page_tint.addItem(QIcon(self._swatch(color, color)), name, color)
        self.page_tint.addItem("Saját szín…", None)
        self.page_tint.activated.connect(self._pick_page_tint)
        row.addWidget(self.page_tint, 1)
        row.addWidget(QLabel("Színerősség:"))
        self.page_strength = QSlider(Qt.Orientation.Horizontal)
        self.page_strength.setRange(0, 100)
        self.page_strength.setPageStep(10)
        self.page_strength.setAccessibleName("Az oldalak üvegének színerőssége")
        self.page_strength.setValue(self.page_colors["strength"])
        self.page_strength.valueChanged.connect(lambda value: self._set_page(strength=value))
        row.addWidget(self.page_strength, 1)
        self.page_reset = QPushButton("Alaphelyzet")
        self.page_reset.setToolTip("Vissza a téma saját színeire")
        self.page_reset.clicked.connect(self._reset_page)
        row.addWidget(self.page_reset)
        box.setEnabled(self.glass.isChecked())
        self.glass.toggled.connect(box.setEnabled)
        self._show_page()
        return box

    def _show_page(self):
        shared = getattr(self, "ink", {}) if hasattr(self, "page_pane") and self.page_pane.isChecked() else {}
        theme = {"text": self.palette().text().color().name(), "icon": "#C9D3DA" if is_dark() else "#5D6166"}
        for key, b in self.page_buttons.items():             # választás nélkül is a most látható szín van rajta
            color = self.page_colors[key] or shared.get(key) or theme[key]
            b.setIcon(QIcon(self._swatch(color, color)))
        tint_color = self.page_colors["tint"]
        index = self.page_tint.findData(tint_color)
        last = self.page_tint.count() - 1
        self.page_tint.setItemIcon(last, QIcon() if index >= 0 else QIcon(self._swatch(tint_color, tint_color)))
        self.page_tint.setCurrentIndex(index if index >= 0 else last)
        own = not (hasattr(self, "page_pane") and self.page_pane.isChecked())     # különben a másolás üvege az oldalaké is
        self.page_tint.setEnabled(own)
        self.page_strength.setEnabled(bool(tint_color) and own)

    def _set_page(self, **changes):
        self.page_colors.update(changes)
        self._show_page()
        self._shade_timer.start()

    def _pick_page_tint(self, index):
        name = self.page_tint.itemData(index)
        if name is None:
            name = (self._ask_color(self.page_colors["tint"] or "#3d8bd9", "Az oldalak üvegének színe")
                    or self.page_colors["tint"])
        self._set_page(tint=name)

    def _reset_page(self):
        self.page_strength.setValue(PAGE_DEFAULTS["strength"])
        self._set_page(**PAGE_DEFAULTS)

    def _pane_look(self):
        if not self.page_pane.isChecked():
            return {}
        return dict(name=self.own_tint, strength=self.tint_strength.value(), **self.ink)

    def _preview_sliders(self):
        if not getattr(self.ctrl, "closing", False):         # kilépéskor a főablak már törlődhetett
            self._preview_glass(self.glass_shade.value(), self.glass_clear.value())

    def _preview_glass(self, shade, clear, page=None, icons=None, pane=None):
        set_page_pane(self._pane_look() if pane is None else pane)
        set_page_look(**(page or self.page_colors))
        previous_style = icon_style()
        set_icon_style(icons or self.icon_look.currentData())
        self.glass_lab.refresh_icons()
        if previous_style != icon_style():
            from .elemek import button_qss
            QApplication.instance().setStyleSheet(button_qss(is_dark()))
        for i, icon in enumerate(self._tab_icons):
            self.tabs.setTabIcon(i, styled_icon(icon))
        set_glass_shade(shade)
        set_glass_clear(clear)
        self.ctrl.window.apply_glass()
        self.page_sample.refresh(self.glass.isChecked())
        if hasattr(self, "menu"):
            self.menu.restyle()

    def _restore_shade(self):
        self._shade_timer.stop()
        saved = (self._saved_shade, self._saved_clear, self._saved_page, self._saved_icon_look, self._saved_pane)
        if (glass_shade(), glass_clear(), page_look(), icon_style(), page_pane()) != saved:
            self._preview_glass(*saved)

    def _show_quick_width(self, pct):
        index = self.quick_width.findData(pct)
        if index < 0:
            from .desktop.programablak import split_label
            self.quick_width.addItem(split_label(pct), pct)
            index = self.quick_width.count() - 1
        self.quick_width.setCurrentIndex(index)

    def _edit_style(self, key, name):
        try:
            path = ensure_style(key, name)
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"A stílusfájl nem hozható létre: {e}")
            return
        for svc in self.ctrl.services:
            if svc.key == key and svc.glass is not None:
                svc.glass.refresh()                       # mostantól a fájl mentését is figyeli
        for editor in ("kate", "kwrite", "gnome-text-editor", "gedit", "xed"):
            if shutil.which(editor) and QProcess.startDetached(editor, [path])[0]:
                return
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _browse_image(self):
        f, _ = QFileDialog.getOpenFileName(self, tr("Háttérkép az üveg hatáshoz"),
                                           os.path.expanduser("~/Képek") if os.path.isdir(
                                               os.path.expanduser("~/Képek")) else os.path.expanduser("~"),
                                           tr("Képek (*.jpg *.jpeg *.png *.webp)"))
        if f:
            self.glass_image.setText(f)

    def _letter_item(self, cur, _prev=None):
        self.letter_edit.setEnabled(cur is not None)
        if cur is not None:
            self.letter_edit.setText(self.letters.get(cur.data(Qt.ItemDataRole.UserRole), ""))

    def _letter_set(self, text):
        it = self.drive_list.currentItem()
        if it is None:
            return
        key = it.data(Qt.ItemDataRole.UserRole)
        text = text.strip().upper()
        if text:
            self.letters[key] = text
        else:
            self.letters.pop(key, None)

    def _untrust(self):
        it = self.trusted_list.currentItem()
        if it is not None:
            self.trusted.pop(it.data(Qt.ItemDataRole.UserRole), None)
            self.trusted_list.takeItem(self.trusted_list.row(it))

    def save(self):
        from .vpn import PROFILE_KEY
        self._end_demo()
        st = self.ctrl.settings
        from . import extrak
        if self.extra_checks["history"].isChecked():
            extrak.data.remember(st, "history")
        for key, check in self.web_checks.items():
            st.setValue("web/" + key, check.isChecked())
        home = getattr(getattr(self.ctrl, "window", None), "home_page", None)
        for card in getattr(home, "web_cards", {}).values():
            card.apply_web_options()
        if self.vpn_path.text():
            st.setValue(PROFILE_KEY, self.vpn_path.text())
        else:
            st.remove(PROFILE_KEY)
        d = os.path.normpath(self.save_dir.text().strip() or downloads_dir())
        st.setValue(BY_TYPE_KEY, self.by_type.isChecked())
        for key, field in self.type_dirs.items():
            st.setValue(key, field.text())
        st.setValue("save/dir", "" if d == os.path.normpath(downloads_dir()) else d)
        self.menu.save()
        self.ctrl.save_dir_changed()
        security.save_security(self)
        self.ctrl.set_trusted_devices(self.trusted)
        keys = [self.drive_list.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(self.drive_list.count())
                if self.drive_list.item(i).checkState() == Qt.CheckState.Checked]
        st.setValue("files/drives", json.dumps(keys, ensure_ascii=False))
        st.setValue("opt/drive_icons", self.drive_icons.isChecked())
        st.setValue("opt/hide_drives_btn", self.hide_drives_btn.isChecked())
        st.setValue("opt/files_trash", self.files_trash.isChecked())
        st.setValue("opt/translate", self.translate.isChecked())
        st.setValue("opt/interpreter", self.interpreter.isChecked())
        self.translation.save()
        st.setValue("opt/shelf", self.shelf.isChecked())
        st.setValue("opt/shelf_tab", self.shelf_tab.isChecked())
        for key, option in self.file_options.items():
            st.setValue("opt/" + key, option.isChecked())
        st.setValue("opt/files_thumbs", self.files_thumbs.isChecked())
        st.setValue("opt/gdrive", self.gdrive.isChecked())
        gdrive_reset()
        st.setValue("files/letters", json.dumps(self.letters, ensure_ascii=False))
        st.setValue("glass/desktop_prism", self.desktop_prism.isChecked())
        st.setValue("opt/glass", self.glass.isChecked())
        st.setValue(GLASS_SHADE_KEY, self.glass_shade.value())
        st.setValue(GLASS_CLEAR_KEY, self.glass_clear.value())
        for key, name in PAGE_KEYS.items():
            st.setValue(name, self.page_colors[key])
        st.setValue(_art.FOLDER_KEY, self.folder_color_box.currentData())
        st.setValue(PAGE_PANE_KEY, self.page_pane.isChecked())
        st.setValue("opt/show_vacuum", self.show_vacuum.isChecked())
        for setting, edit in self.quick_keys.items():
            st.setValue(setting, edit.keySequence().toString(QKeySequence.SequenceFormat.PortableText))
        window = getattr(self.ctrl, "window", None)
        if window is not None:
            from .desktop.programablak import quick_width, set_quick_width
            if self.quick_width.currentData() != quick_width(window):
                set_quick_width(window, self.quick_width.currentData())
            manager = getattr(window, "_quick_windows", None)
            if manager is not None:
                manager.bind_shortcuts()
        for key, slider in self.ui_sliders.items():
            st.setValue("ui/" + key, slider.value())
        self.effects.save(st)
        st.setValue("glass/slide_pages", self.slide_pages.isChecked())
        from .oldalvaltas import COLOR_KEY, WEB_KEY
        from .oldalvaltas import STYLE_KEY as SLIDE_KEY
        st.setValue(SLIDE_KEY, self.slide_style.currentData())
        st.setValue(COLOR_KEY, self.slide_color.currentData())
        st.setValue(WEB_KEY, self.slide_web.isChecked())
        from . import mappavaltas
        st.setValue(mappavaltas.STYLE_KEY, self.files_style.currentData())
        st.setValue(mappavaltas.COLOR_KEY, self.files_color.currentData())
        st.setValue("glass/classic_intro", self.classic_intro.isChecked())
        st.setValue("opt/intro", self.intro.isChecked())
        st.setValue("opt/intro_sound", self.intro_sound.isChecked())
        st.setValue("opt/trash_preview", self.files_bin.isChecked())
        from . import kenyelem
        kenyelem.save_options(self, st)
        from . import kepernyovedo
        kepernyovedo.save(self, st)
        st.setValue("opt/glass_break", self.glass_break.isChecked())
        st.setValue("opt/move_dust", self.move_dust.isChecked())
        st.setValue("opt/transfer_glass", self.transfer_glass.isChecked())
        for key, slider in self.flow_sliders.items():
            st.setValue("transfer/" + key, slider.value())
        from .porszallas import STYLE_KEY
        for key, colors in self.dust_boxes.items():
            st.setValue(key, colors.currentData())
        st.setValue(STYLE_KEY, self.dust_style.currentData())
        st.setValue("opt/glass_break_sound", self.glass_break_sound.isChecked())
        st.setValue(TEXT_KEY, self.ink["text"])
        st.setValue(ICON_KEY, self.ink["icon"])
        set_ink(**self.ink)
        st.setValue(TINT_KEY, self.own_tint)
        st.setValue(STRENGTH_KEY, self.tint_strength.value())
        set_tint(self.own_tint, self.tint_strength.value())
        st.setValue(CLEAR_KEY, self.pane_clear.value())
        set_pane_clear(self.pane_clear.value())
        st.setValue("look/mode", self.look.currentData())
        st.setValue("opt/lock_hide", self.lock_hide.isChecked())
        st.setValue("lock/idle", self.lock_idle.value())
        m, n = self.bg_combo.currentData()
        if m == "image" and not self.glass_image.text().strip():
            m, n = "theme", DEFAULT_THEME                 # kép nélkül marad a téma
        st.setValue("glass/mode", m)
        if m != "theme":
            st.setValue("glass/blur", self.bg_blur.isChecked())
        if m == "theme":
            st.setValue("glass/theme", n)
        st.setValue("glass/image", self.glass_image.text().strip())
        st.setValue("opt/start_home", self.start_home.isChecked())
        st.setValue("opt/fancy_charts", self.fancy_charts.isChecked())
        win = getattr(self.ctrl, "window", None)
        if win is not None and hasattr(win, "home_page"):
            win.home_page.apply_chart_style(self.fancy_charts.isChecked())
        st.setValue("home/name", self.home_name.text().strip())
        st.setValue("opt/speed_enabled", self.speed_enabled.isChecked())
        st.setValue("opt/auto_update", self.auto_update.isChecked())
        st.setValue("opt/check_updates", self.check_updates.isChecked())
        st.setValue("fans/cpu", self.fan_cpu.currentData() or "-")
        st.setValue("fans/case", json.dumps([self.fan_case.item(i).data(Qt.ItemDataRole.UserRole)
                                             for i in range(self.fan_case.count())
                                             if self.fan_case.item(i).checkState() == Qt.CheckState.Checked]))
        st.setValue("opt/alerts", self.alerts.isChecked())
        urls = [u.strip() for u in self.ics.toPlainText().splitlines() if u.strip()]
        if self.holidays.isChecked():
            urls.append(HU_HOLIDAYS)
        new_ics = "\n".join(urls)
        cal_changed = new_ics != str(st.value("cal/ics", "") or "")
        st.setValue("cal/ics", new_ics)
        st.setValue("cal/notify", self.cal_notify.value())
        city = self.city.text().strip()
        city_changed = city != str(st.value("weather/city", "") or "")
        st.setValue("weather/city", city)
        st.setValue("opt/start_hidden", self.hidden.isChecked())
        st.setValue("opt/startup_guard", self.startup_guard.isChecked())
        if not self.startup_guard.isChecked():
            st.remove("app/startup_pending")
            protection = getattr(self.ctrl, "startup_guard", None)
            if protection is not None:
                protection.finish()
        st.setValue("opt/close_to_tray", self.close_to_tray.isChecked())
        st.setValue("opt/side_names", self.side_names.currentData())
        st.setValue("opt/files_tree", self.files_tree.isChecked())
        st.setValue("opt/notifications", self.notify.isChecked())
        st.setValue("opt/notif_preview", self.preview.isChecked())
        st.setValue("opt/badge", self.badge.isChecked())
        keys = [k for k, cb in self.svc_checks.items() if cb.isChecked()]
        svc_changed = keys != enabled_service_keys(st)
        st.setValue("services/enabled", ",".join(keys))
        for key, box in self.svc_clear.items():
            st.setValue(clear_key(key), box.isChecked())
        st.setValue("opt/viber", self.viber.isChecked())
        st.setValue("opt/show_remote", self.show_remote.isChecked())
        st.setValue("opt/show_nearby", self.show_nearby.isChecked())
        st.setValue("opt/web_browser", self.browser_choice.currentData())
        st.setValue("opt/firefox_align", self.firefox_align.isChecked())
        st.setValue("opt/firefox_cookies", self.firefox_cookies.isChecked() and self.firefox_downloads.isChecked())
        st.setValue("opt/firefox_downloads", self.firefox_downloads.isChecked())
        for key, check in self.side_icons.items():
            st.setValue("opt/" + key, check.isChecked())
        st.setValue(SEED_MODE_KEY, self.seed_mode.currentData())
        st.setValue(SEED_RATIO_KEY, round(self.seed_ratio.value(), 1))
        st.setValue(SEED_MINUTES_KEY, self.seed_minutes.value())
        st.setValue(UP_LIMIT_KEY, self.up_limit.value())
        st.setValue(DOWN_LIMIT_KEY, self.down_limit.value())
        st.setValue(PORT_KEY, self.torrent_port.value())
        st.setValue(DHT_KEY, self.torrent_dht.isChecked())
        dl = getattr(self.ctrl, "downloads", None)
        if dl is not None and dl._torrents is not None:
            dl._torrents.apply_limits(st)
            dl._torrents.apply_network(st)
        st.setValue("opt/clip_auto", self.clip_auto.isChecked())
        self.ctrl.shared_list.switch(self.shared_list.isChecked())
        alias = self.alias.text().strip()
        if alias and alias != self.ctrl.ls_alias():
            st.setValue("ls/alias", alias)
            self.ctrl.alias_changed(alias)
        if self.show_nearby.isChecked():
            self.ctrl.start_nearby()
        else:
            self.ctrl.stop_nearby()
        extrak.save_options(self)
        from . import profil
        profil.save(self)
        self.ctrl.window.update_sidebar()
        self.ctrl.apply_look()                     # téma + üveg egyszerre
        page = getattr(self.ctrl.window, "files_page", None)
        if page is not None:
            page._set_icon_size(page.icons.iconSize().width())
            for view in (page.icons, page.tree, page.results.icons, page.results.tree, page.ftree.tree):
                view.viewport().update()
        home = self.ctrl.window.home_page
        home.rebuild_disks(force=True)
        if city_changed:
            st.remove("weather/last")
            home.refresh_weather()
        home.check_updates()
        if cal_changed:
            if not urls and not linked():
                st.remove("cal/cache")
                home.cal_events = []
            home.cal_err = ""
            home.refresh_calendar()
            home.cal_fetcher.fetch()
        old_zoom = self.ctrl.default_zoom()
        new_zoom = self.zoom.value() / 100
        st.setValue("opt/default_zoom", new_zoom)
        if abs(new_zoom - old_zoom) > 0.001:
            for svc in self.ctrl.services:
                svc.view.setZoomFactor(new_zoom)
                st.setValue(f"zoom/{svc.key}", new_zoom)
        mode_changed = self.run_mode.currentData() != self._saved_mode
        if mode_changed:
            st.setValue(RUN_MODE_KEY, self.run_mode.currentData())
            st.sync()
            self.ctrl.mode_changed = True
        self.ctrl.set_autostart(self.autostart.isChecked(), self.hidden.isChecked())
        if mode_changed:
            self._saved_mode = self.run_mode.currentData()
            if confirm(self, ("A Kapocs az újraindítása után háttérként fut." if self._saved_mode == "desktop"
                              else "A Kapocs az újraindítása után saját ablakban fut.") + "\nÚjraindítod most?"):
                QTimer.singleShot(200, self.ctrl.restart_after_settings)
            return
        if svc_changed:
            # a csevegők listája induláskor épül fel: újraindítás kell hozzá
            if confirm(self, "A bal sáv csevegői a Kapocs újraindítása után változnak.\n"
                             "Újraindítod most?"):
                restart_app()
                QTimer.singleShot(200, self.ctrl.quit)


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
