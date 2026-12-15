"""Programok: válogatott programok kategóriákba rendezve, egy kattintásos telepítéssel és eltávolítással.

Csak a rendszer hivatalos tárolójából telepít (CachyOS/Arch: pacman, Ubuntu/Debian: apt), a szokásos
grafikus jelszókéréssel (pkexec). Fent választható, melyik rendszer kínálatát mutassa (CachyOS vagy
Ubuntu), de telepíteni és eltávolítani csak a gépen épp futó rendszerre lehet. A kártyán látszik,
ha egy program már fel van telepítve.
"""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403

from PyQt6.QtWidgets import QGridLayout  # noqa: E402

FAMILIES = ("arch", "ubuntu")
FAMILY_LABEL = {"arch": "CachyOS", "ubuntu": "Ubuntu"}
FAMILY_PILL = {"arch": ("#D5F2EC", "#0F6E56"), "ubuntu": ("#FAE3D9", "#993C1D")}
VIEW_KEY = "programs/view"


class App:
    """Egy program a listán. pkg: {"arch": csomagnév, "ubuntu": csomagnév} – ami hiányzik, az
    abban a rendszerben nincs a hivatalos tárolóban."""

    def __init__(self, key, name, desc, icon, pkg, binary=None):
        self.key, self.name, self.desc, self.icon, self.pkg = key, name, desc, icon, pkg
        self.binary = binary or key

    def package(self, family: str) -> str:
        return self.pkg.get(family, "")


STORE_COMMAND = "cachyos-pi"
STORE_DESKTOP = "/usr/share/applications/cachyos-pi.desktop"
STORE_APP = App("cachyos-pi", "CachyOS csomagtelepítő", "", "cachyos-pi", {"arch": "cachyos-packageinstaller"})


def _both(name):
    return {"arch": name, "ubuntu": name}


CATALOG = [
    ("Média", "headphones", [
        App("mpv", "MPV", "Gyors, egyszerű videólejátszó", "mpv", _both("mpv")),
        App("vlc", "VLC", "Szinte mindent lejátszik, DVD-t is", "vlc", _both("vlc")),
        App("kdenlive", "Kdenlive", "Videóvágó", "kdenlive", _both("kdenlive")),
        App("obs", "OBS Studio", "Képernyőfelvétel és élő közvetítés", "com.obsproject.Studio",
            _both("obs-studio"), binary="obs"),
        App("audacity", "Audacity", "Hangszerkesztő, hangfelvétel", "audacity", _both("audacity")),
        App("handbrake", "HandBrake", "Videók átalakítása, tömörítése", "fr.handbrake.ghb",
            _both("handbrake"), binary="ghb"),
    ]),
    ("Internet", "globe", [
        App("firefox", "Firefox", "Böngésző", "firefox", _both("firefox")),
        App("chromium", "Chromium", "Böngésző (a Chrome nyílt forrású alapja)", "chromium",
            {"arch": "chromium", "ubuntu": "chromium-browser"}),
        App("thunderbird", "Thunderbird", "Levelezőprogram", "thunderbird", _both("thunderbird")),
        App("telegram", "Telegram", "Csevegő asztali program", "org.telegram.desktop",
            _both("telegram-desktop"), binary="telegram-desktop"),
        App("discord", "Discord", "Csevegés, hanghívás közösségeknek", "discord", {"arch": "discord"}),
        App("qbittorrent", "qBittorrent", "Torrent kliens", "qbittorrent", _both("qbittorrent")),
        App("filezilla", "FileZilla", "FTP / SFTP fájlátvitel", "filezilla", _both("filezilla")),
    ]),
    ("Iroda", "list", [
        App("libreoffice", "LibreOffice", "Szövegszerkesztő, táblázatkezelő, bemutató", "libreoffice-startcenter",
            {"arch": "libreoffice-fresh", "ubuntu": "libreoffice"}, binary="libreoffice"),
        App("kate", "Kate", "Szövegszerkesztő programozáshoz is", "kate", _both("kate")),
        App("okular", "Okular", "PDF- és dokumentumnéző", "okular", _both("okular")),
        App("keepassxc", "KeePassXC", "Jelszókezelő", "keepassxc", _both("keepassxc")),
    ]),
    ("Grafika", "eye", [
        App("gimp", "GIMP", "Képszerkesztő", "gimp", _both("gimp")),
        App("krita", "Krita", "Digitális festés, rajzolás", "krita", _both("krita")),
        App("inkscape", "Inkscape", "Vektorgrafika (logók, plakátok)", "org.inkscape.Inkscape",
            _both("inkscape"), binary="inkscape"),
        App("darktable", "darktable", "RAW fotók előhívása", "darktable", _both("darktable")),
        App("blender", "Blender", "3D modellezés és animáció", "blender", _both("blender")),
    ]),
    ("Rendszer és fejlesztés", "settings", [
        App("code", "Code – OSS", "Programkód-szerkesztő (VS Code nyílt változata)", "com.visualstudio.code.oss",
            {"arch": "code"}),
        App("doublecmd", "Double Commander", "Kétpaneles fájlkezelő (Total Commander-szerű)", "doublecmd",
            {"arch": "doublecmd-qt6", "ubuntu": "doublecmd-qt"}),
        App("gparted", "GParted", "Partíciók kezelése", "gparted", _both("gparted")),
        App("partitionmanager", "KDE Partíciókezelő", "Lemezek és partíciók kezelése (KDE)", "partitionmanager",
            _both("partitionmanager")),
        App("missioncenter", "Küldetésközpont", "Processzor, memória, lemez, hálózat és GPU figyelése",
            "io.missioncenter.MissionCenter", {"arch": "mission-center"}, binary="missioncenter"),
        App("coolercontrol", "CoolerControl", "Ventilátorok és hűtés figyelése, vezérlése",
            "org.coolercontrol.CoolerControl", {"arch": "coolercontrol"}),
        App("openrgb", "OpenRGB", "RGB-világítás vezérlése gyártói program nélkül", "org.openrgb.OpenRGB",
            {"arch": "openrgb"}),
        App("hardinfo2", "Hardinfo2", "Rendszerinformáció és teljesítményteszt, összevetés más gépekkel",
            "hardinfo2", _both("hardinfo2")),
        App("cpu-x", "CPU-X", "Processzor, alaplap, memória és videokártya adatai (CPU-Z-szerű)",
            "io.github.thetumultuousunicornofdarkness.cpu-x", _both("cpu-x")),
        App("s-tui", "s-tui", "Terhelésteszt és hőmérséklet-figyelés a terminálban", "s-tui", _both("s-tui")),
        App("htop", "htop", "Folyamatok figyelése a terminálban", "htop", _both("htop")),
        App("neovim", "Neovim", "Szövegszerkesztő a terminálban", "nvim", _both("neovim"), binary="nvim"),
    ]),
    ("Játék", "gamepad-2", [
        App("supertuxkart", "SuperTuxKart", "Gokartverseny", "supertuxkart", _both("supertuxkart")),
        App("0ad", "0 A.D.", "Stratégiai játék", "0ad", _both("0ad")),
    ]),
]


# ---------------------------------------------------------------- rendszer
def read_os_release(path: str = "/etc/os-release") -> dict:
    out = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if "=" in line and not line.startswith("#"):
                    k, v = line.rstrip("\n").split("=", 1)
                    out[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def system_family(osr: dict) -> str:
    """'arch' (CachyOS, Arch, Manjaro, EndeavourOS), 'ubuntu' (Ubuntu, Mint, Debian, Pop!_OS), vagy ''."""
    ids = (osr.get("ID", "") + " " + osr.get("ID_LIKE", "")).lower().split()
    if "arch" in ids or "cachyos" in ids or "manjaro" in ids:
        return "arch"
    if "ubuntu" in ids or "debian" in ids:
        return "ubuntu"
    return ""


def family_label(family: str, osr: dict = None) -> str:
    """A választó felirata; a gépen futó Arch-alapú rendszernél a valódi neve (pl. CachyOS)."""
    if osr and system_family(osr) == family and family == "arch":
        name = osr.get("NAME", "")
        if name and "cachy" not in name.lower():
            return name.replace(" Linux", "")
    return FAMILY_LABEL.get(family, family)


def installed_query(family: str, pkgs: list) -> list:
    if family == "arch":
        return ["pacman", "-Q", *pkgs]
    if family == "ubuntu":
        return ["dpkg-query", "-W", "-f=${Package}\t${db:Status-Abbrev}\n", *pkgs]
    return []


def parse_installed(family: str, stdout: str) -> set:
    """A lekérdezés kimenetéből a telepített csomagok nevei."""
    out = set()
    for line in (stdout or "").splitlines():
        parts = line.split()
        if family == "arch" and len(parts) >= 2:
            out.add(parts[0])
        elif family == "ubuntu" and len(parts) >= 2 and parts[1].startswith("ii"):
            out.add(parts[0].split(":")[0])
    return out


def installed_packages(family: str, pkgs: list) -> set:
    cmd = installed_query(family, [p for p in pkgs if p])
    if not cmd or not shutil.which(cmd[0]):
        return set()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return set()
    return parse_installed(family, r.stdout)


def package_command(family: str, action: str, pkg: str) -> list:
    """A telepítés / eltávolítás parancsa (pkexec-kel, rootként). [] ha nem értelmezhető."""
    if not re.fullmatch(r"[A-Za-z0-9@._+-]+", pkg or ""):
        return []
    if family == "arch":
        args = ["pacman", "-S", "--noconfirm", "--needed", pkg] if action == "install" \
            else ["pacman", "-Rs", "--noconfirm", pkg]
    elif family == "ubuntu":
        args = ["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-y",
                "install" if action == "install" else "remove", pkg]
    else:
        return []
    return ["pkexec", *args]


def app_icon(app: App) -> QIcon:
    ic = QIcon.fromTheme(app.icon)
    if ic.isNull():
        ic = QIcon.fromTheme(app.binary)
    return ic if not ic.isNull() else lucide_icon("layout-grid", "#1E9BA8", 48)


# ---------------------------------------------------------------- indítás
DESKTOP_DIRS = ("~/.local/share/applications", "~/.local/share/flatpak/exports/share/applications",
                "/var/lib/flatpak/exports/share/applications", "/usr/local/share/applications",
                "/usr/share/applications")


def _desktop_exec(path: str) -> str:
    """A .desktop fájl Exec sorának első szava (a program neve), a [Desktop Entry] részből."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            entry = False
            for ln in f:
                ln = ln.strip()
                if ln.startswith("["):
                    entry = ln == "[Desktop Entry]"
                elif entry and ln.startswith("Exec="):
                    parts = ln[5:].split()
                    while parts and (parts[0] == "env" or "=" in parts[0]):
                        parts.pop(0)                      # env VALTOZO=… program
                    return os.path.basename(parts[0].strip('"')) if parts else ""
    except OSError:
        pass
    return ""


def find_desktop(app: App, dirs=DESKTOP_DIRS) -> str:
    """A program menübejegyzése (.desktop fájl), vagy ""."""
    names = [app.icon, "org.kde." + app.key, app.key, app.binary]
    folders = [os.path.expanduser(d) for d in dirs if os.path.isdir(os.path.expanduser(d))]
    for folder in folders:
        for n in names:
            p = os.path.join(folder, n + ".desktop")
            if os.path.isfile(p):
                return p
    for folder in folders:                                 # név szerint nincs: az Exec sor alapján
        try:
            files = sorted(os.listdir(folder))
        except OSError:
            continue
        for fn in files:
            if fn.endswith(".desktop") and _desktop_exec(os.path.join(folder, fn)) == app.binary:
                return os.path.join(folder, fn)
    return ""


def launch_command(app: App, desktop: str = None, which=shutil.which) -> list:
    """Az indító parancs: a menübejegyzésen át (így a terminálos programok terminálban nyílnak),
    vagy ha az nincs, maga a program. [] ha nem található."""
    desktop = find_desktop(app) if desktop is None else desktop
    if desktop:
        if which("gio"):
            return ["gio", "launch", desktop]
        if which("kioclient"):
            return ["kioclient", "exec", desktop]
        if which("kioclient5"):
            return ["kioclient5", "exec", desktop]
        if which("gtk-launch"):
            return ["gtk-launch", os.path.basename(desktop)[:-len(".desktop")]]
    exe = which(app.binary)
    return [exe] if exe else []


def launch_app(app: App) -> bool:
    cmd = launch_command(app)
    if not cmd:
        return False
    r = QProcess.startDetached(cmd[0], cmd[1:])
    return bool(r[0] if isinstance(r, tuple) else r)


# ---------------------------------------------------------------- felület
def pill(text: str, family: str) -> QLabel:
    bg, fg = FAMILY_PILL.get(family, ("#E8E8E8", "#333333"))
    lab = QLabel(text)
    lab.setStyleSheet(f"background: {bg}; color: {fg}; border-radius: 9px; padding: 1px 9px; font-size: 11px;")
    return lab


class AppCard(QFrame):
    def __init__(self, page, app: App):
        super().__init__()
        card_frame(self)
        self.page, self.app = page, app
        lay = QVBoxLayout(self)
        lay.setSpacing(6)
        head = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(app_icon(app).pixmap(32, 32))
        head.addWidget(ic)
        self.name = QLabel(f"<b>{app.name}</b>")
        self.name.setTextFormat(Qt.TextFormat.RichText)
        self.name.linkActivated.connect(lambda _l: self.open_app())
        head.addWidget(self.name, 1)
        self.pills = {}
        for fam in FAMILIES:
            if app.package(fam):
                p = pill(FAMILY_LABEL[fam], fam)
                p.setToolTip(f"{FAMILY_LABEL[fam]}: {app.package(fam)} csomag")
                self.pills[fam] = p
                head.addWidget(p)
        lay.addLayout(head)
        desc = QLabel(app.desc)
        desc.setWordWrap(True)
        desc.setStyleSheet("color: palette(placeholder-text);")
        lay.addWidget(desc)
        row = QHBoxLayout()
        self.status = QLabel()
        self.status.setWordWrap(True)
        row.addWidget(self.status, 1)
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setFixedHeight(6)
        self.busy.setTextVisible(False)
        self.busy.setFixedWidth(80)
        row.addWidget(self.busy)
        self.open_btn = QPushButton("Megnyitás")
        self.open_btn.setToolTip(f"{app.name} indítása")
        self.open_btn.clicked.connect(self.open_app)
        row.addWidget(self.open_btn)
        self.btn = QPushButton()
        self.btn.clicked.connect(lambda: self.page.toggle(self.app))
        row.addWidget(self.btn)
        lay.addLayout(row)
        self.refresh()

    def refresh(self):
        pg, app = self.page, self.app
        fam = pg.view
        pkg = app.package(fam)
        running = fam == pg.family
        installed = running and pkg in pg.installed
        busy = pg.busy_key == app.key
        self.busy.setVisible(busy)
        if busy:
            self.status.setText(pg.busy_text)
            self.status.setStyleSheet("color: palette(placeholder-text);")
        elif not pkg:
            self.status.setText(f"{FAMILY_LABEL.get(fam, fam)} alatt nincs a hivatalos tárolóban")
            self.status.setStyleSheet("color: palette(placeholder-text);")
        elif installed:
            self.status.setText("✓ Telepítve")
            self.status.setStyleSheet("color: #1E8449; font-weight: 600;")
        else:
            self.status.setText("" if running else f"csomag: {pkg}")
            self.status.setStyleSheet("color: palette(placeholder-text);")
        self.btn.setVisible(bool(pkg) and not busy)
        self.btn.setText("Eltávolítás" if installed else "Telepítés")
        self.open_btn.setVisible(installed and not busy)
        if installed:                                     # a nevére kattintva is elindul
            self.name.setText(f'<a href="#" style="color: palette(text); text-decoration: none;">'
                              f'<b>{self.app.name}</b></a>')
            self.name.setToolTip(f"{self.app.name} indítása")
            self.name.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.name.setText(f"<b>{self.app.name}</b>")
            self.name.setToolTip("")
            self.name.unsetCursor()
        allowed = running and pg.busy_key is None
        self.btn.setEnabled(allowed)
        if not running:
            self.btn.setToolTip(f"Csak a gépen futó rendszerre telepíthetsz "
                                f"({family_label(pg.family, pg.osr) if pg.family else 'ismeretlen rendszer'}).")
        elif pg.busy_key is not None:
            self.btn.setToolTip("Előbb a folyamatban lévő telepítés fejeződjön be.")
        else:
            self.btn.setToolTip(f"{'Eltávolítás' if installed else 'Telepítés'}: {pkg} (jelszót kér)")
        self.btn.setStyleSheet("QPushButton { background: transparent; color: #DC2626; "
                               "border: 1px solid #F09595; }" if installed else "")

    def open_app(self):
        if not launch_app(self.app):
            QMessageBox.information(self, APP_NAME, f"A(z) {self.app.name} nem indítható: nem találom a "
                                    "programot. Lehet, hogy a telepítés még nem fejeződött be.")

    def matches(self, text: str, only_installed: bool) -> bool:
        t = text.strip().lower()
        if t and t not in (self.app.name + " " + self.app.desc + " " + self.app.key).lower():
            return False
        if only_installed and self.app.package(self.page.view) not in self.page.installed:
            return False
        return True


class ProgramsPage(QWidget):
    _checked = pyqtSignal(object)                    # háttérszálból: a telepített csomagok halmaza

    def __init__(self, ctrl, parent=None, osr: dict = None):
        super().__init__(parent)
        self.ctrl = ctrl
        self.osr = osr if osr is not None else read_os_release()
        self.family = system_family(self.osr)
        st = QSettings(APP_ID, APP_ID)
        saved = str(st.value(VIEW_KEY, "") or "")
        self.view = saved if saved in FAMILIES else (self.family or "arch")
        self.installed = set()
        self.busy_key, self.busy_text, self.proc = None, "", None
        self.cards, self.sections = [], []
        self._checked.connect(self._on_checked)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(26, 20, 26, 24)
        self.lay.setSpacing(12)

        top = QHBoxLayout()
        title = QLabel("Programok")
        f = title.font()
        f.setPixelSize(26)
        f.setBold(True)
        title.setFont(f)
        top.addWidget(title)
        top.addStretch(1)
        mine = QLabel("A géped:")
        mine.setStyleSheet("color: palette(placeholder-text);")
        top.addWidget(mine)
        top.addWidget(pill(family_label(self.family, self.osr), self.family) if self.family
                      else QLabel("ismeretlen rendszer"))
        top.addSpacing(16)
        top.addWidget(QLabel("Kínálat:"))
        self.view_btns = {}
        for fam in FAMILIES:
            b = QPushButton(FAMILY_LABEL[fam])
            b.setCheckable(True)
            b.setToolTip(f"A {FAMILY_LABEL[fam]} hivatalos tárolójában lévő programok"
                         + ("" if fam == self.family else " (itt csak megnézheted, telepíteni nem lehet)"))
            b.clicked.connect(lambda _=False, fam=fam: self.set_view(fam))
            self.view_btns[fam] = b
            top.addWidget(b)
        self.lay.addLayout(top)

        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color: palette(placeholder-text);")
        self.lay.addWidget(self.note)

        # a CachyOS saját csomagtelepítője: teljes kínálat, ajánlások, frissítések, AUR
        self.store_panel = QFrame()
        card_frame(self.store_panel)
        store = QHBoxLayout(self.store_panel)
        store.setContentsMargins(14, 10, 14, 10)
        store_icon = QLabel()
        store_icon.setPixmap(mac_tile_icon("package", "#0F8F7C").pixmap(36, 36))
        store.addWidget(store_icon)
        self.store_text = QLabel()
        self.store_text.setWordWrap(True)
        store.addWidget(self.store_text, 1)
        self.store_btn = QPushButton()
        self.store_btn.clicked.connect(self.open_store)
        store.addWidget(self.store_btn)
        self.store_panel.setVisible(self.family == "arch")
        self.lay.addWidget(self.store_panel)
        self._sync_store()

        tools = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Keresés a programok között")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda *_: self._filter())
        tools.addWidget(self.search, 1)
        self.only_installed = QCheckBox("Csak a telepítettek")
        self.only_installed.toggled.connect(lambda *_: self._filter())
        tools.addWidget(self.only_installed)
        self.lay.addLayout(tools)

        for cat, icon, apps in CATALOG:
            head = QHBoxLayout()
            ic = QLabel()
            pm = lucide_pixmap(icon, 18, "#5D6166", 2)
            if pm is not None:
                ic.setPixmap(pm)
            head.addWidget(ic)
            lab = QLabel(f"<b>{cat}</b>")
            head.addWidget(lab, 1)
            hw = QWidget()
            hw.setLayout(head)
            grid_w = QWidget()
            grid = QGridLayout(grid_w)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(10)
            cards = [AppCard(self, a) for a in apps]
            self.cards += cards
            self.sections.append((hw, grid_w, grid, cards))
            self.lay.addWidget(hw)
            self.lay.addWidget(grid_w)
        self.lay.addStretch(1)
        self.set_view(self.view, save=False)
        QTimer.singleShot(0, self.check_installed)

    # --- a CachyOS csomagtelepítője
    def _sync_store(self):
        here = bool(shutil.which(STORE_COMMAND))
        self.store_text.setText(
            "<b>CachyOS csomagtelepítő</b><br>A teljes kínálat a CachyOS ajánlásaival, frissítésekkel és AUR-ral. "
            + ("Külön ablakban nyílik. A program nyelvei között még nincs magyar."
               if here else "Még nincs telepítve. A telepítés jelszót kér."))
        self.store_btn.setText("Megnyitás" if here else "Telepítés")

    def open_store(self):
        if not shutil.which(STORE_COMMAND):
            self.toggle(STORE_APP)
            return
        window = getattr(self.ctrl, "window", None)
        entry = STORE_DESKTOP
        if os.path.isfile(entry) and window is not None:
            from .kezdolap_gyors import launch_quick_action
            launch_quick_action(dict(kind="app", label="CachyOS csomagtelepítő", target=entry), None, window,
                                lambda text: QMessageBox.warning(self, APP_NAME, text),
                                place_window=self.ctrl.desktop_area in ("szabad", "teljes"))
        elif not QProcess.startDetached(STORE_COMMAND, [])[0]:
            QMessageBox.warning(self, APP_NAME, "A csomagtelepítő indítása sikertelen.")

    # --- nézet
    def set_view(self, fam: str, save=True):
        self.view = fam
        for f, b in self.view_btns.items():
            b.setChecked(f == fam)
        if save:
            QSettings(APP_ID, APP_ID).setValue(VIEW_KEY, fam)
        if not self.family:
            self.note.setText("Ezen a rendszeren a Kapocs nem tud programot telepíteni "
                              "(csak CachyOS/Arch és Ubuntu/Debian alatt); a kínálatot megnézheted.")
        elif fam != self.family:
            self.note.setText(f"A {FAMILY_LABEL[fam]} kínálatát nézed. A gépeden "
                              f"{family_label(self.family, self.osr)} fut, ezért innen nem lehet telepíteni.")
        else:
            self.note.setText("A programok a rendszer hivatalos tárolójából települnek; "
                              "telepítéskor és eltávolításkor a rendszer jelszót kér.")
        self._refresh_cards()
        self._filter()

    def _refresh_cards(self):
        for c in self.cards:
            c.refresh()

    def _filter(self):
        text, only = self.search.text(), self.only_installed.isChecked()
        for hw, grid_w, grid, cards in self.sections:
            shown = [c for c in cards if c.matches(text, only)]
            for c in cards:
                c.setVisible(c in shown)
            self._place(grid, shown)
            hw.setVisible(bool(shown))
            grid_w.setVisible(bool(shown))

    def _place(self, grid, cards):
        while grid.count():
            grid.takeAt(0)
        cols = max(1, min(3, (self.width() - 52) // 300))
        for i, c in enumerate(cards):
            grid.addWidget(c, i // cols, i % cols)
        for c in range(4):
            grid.setColumnStretch(c, 1 if c < cols else 0)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._filter()

    def showEvent(self, e):
        super().showEvent(e)
        if self.busy_key is None:
            self.check_installed()

    # --- telepítve?
    def check_installed(self):
        if not self.family:
            return
        pkgs = sorted({a.package(self.family) for _c, _i, apps in CATALOG for a in apps} - {""})
        fam = self.family

        def work():
            res = installed_packages(fam, pkgs)
            try:
                self._checked.emit(res)
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _on_checked(self, installed):
        self.installed = set(installed)
        self._refresh_cards()
        self._filter()

    # --- telepítés / eltávolítás
    def toggle(self, app: App):
        if self.busy_key is not None or self.view != self.family:
            return
        pkg = app.package(self.family)
        remove = pkg in self.installed
        if remove and not confirm(self, f"Eltávolítod: {app.name}?\n\n"
                                        f"A {pkg} csomag (és amit csak ő használt) lekerül a gépről. "
                                        "A beállításaid a saját mappádban maradnak."):
            return
        cmd = package_command(self.family, "remove" if remove else "install", pkg)
        if not cmd:
            return
        if not shutil.which("pkexec"):
            QMessageBox.information(self, APP_NAME, "Nem találom a pkexec-et. Terminálban:\n\n"
                                    + " ".join(cmd[1:]))
            return
        self.busy_key = app.key
        self.busy_text = "Eltávolítás…" if remove else "Telepítés…"
        self._last_line = ""
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyRead.connect(self._read)
        self.proc.finished.connect(lambda code, _st, app=app, remove=remove: self._done(app, remove, code))
        self.proc.start(cmd[0], cmd[1:])
        self._refresh_cards()

    def _read(self):
        if self.proc is None:
            return
        text = bytes(self.proc.readAll()).decode("utf-8", "replace")
        lines = [ln.strip() for ln in re.split(r"[\r\n]+", text) if ln.strip()]
        if lines:
            self._last_line = lines[-1][:200]

    def _done(self, app, remove, code):
        self.busy_key, self.proc = None, None
        if code in (126, 127):
            msg = "A jelszókérést megszakítottad."
        elif code != 0:
            msg = f"Nem sikerült: {self._last_line or 'ismeretlen hiba'}"
        else:
            msg = ""
        if msg:
            QMessageBox.information(self, APP_NAME, f"{app.name}: {msg}")
        elif self.ctrl is not None and hasattr(self.ctrl, "notify"):
            self.ctrl.notify("Program eltávolítva" if remove else "Program telepítve", app.name)
        self.check_installed()
        self._refresh_cards()
        self._sync_store()


__all__ = [n for n in list(globals()) if not n.startswith("__")]
