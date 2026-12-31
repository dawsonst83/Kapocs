"""Energiaprofilok. A kézi beállítások megmaradnak a profil alatt."""
from pathlib import Path
from PyQt6.QtCore import QTimer

from .nyelv import tr

PROFILES = {"legacy": "Saját beállítások", "eco": "Eco · 5 mp", "normal": "Normál · 2 mp",
            "ultra": "Ultra · 1 mp", "auto": "Automatikus · akkumulátoron Eco, hálózaton Normál"}


def battery(root=Path("/sys/class/power_supply")):
    for status in root.glob("*/status"):
        try:
            if (status.parent / "type").read_text().strip() == "Battery" and status.read_text().strip() == "Discharging":
                return True
        except OSError:
            continue
    return False


def active(st):
    mode = st.value("performance/mode", "legacy")
    if mode == "auto":
        return "eco" if _on_battery else "normal"
    return mode if mode in PROFILES else "legacy"


_on_battery = False


def eco(st):
    mode = active(st)
    return st.value("extra/eco", False, type=bool) if mode == "legacy" else mode == "eco"


def pace(st):
    return {"eco": 5000, "normal": 2000, "ultra": 1000}.get(active(st), 10000 if eco(st) else 2000)


def file_limits(st):
    """Előnézeti gyorsítótár (MiB), videó képkocka/s, tárhelyfrissítések összevonása (ms)."""
    mode = active(st)
    if mode == "ultra":
        return 64, 0, 20
    if eco(st):
        return 0, 15, 240
    return (24, 30, 80) if mode == "normal" else (0, 0, 60)


def controls(form, layout):
    from PyQt6.QtWidgets import QGroupBox, QVBoxLayout, QComboBox, QCheckBox, QLabel
    group = QGroupBox("Teljesítmény és helyreállítás")
    v = QVBoxLayout(group)
    st = form.ctrl.settings
    combo = form.performance = QComboBox()
    for key, title in PROFILES.items():
        combo.addItem(tr(title), key)
    combo.setCurrentIndex(max(0, combo.findData(st.value("performance/mode", "legacy"))))
    v.addWidget(combo)
    info = QLabel("Az idő a gépadatok frissítési üteme. Eco módban kevesebb az animáció és nincs ablaküveg. "
                  "Ultra módban a rejtett webkártyák is aktívak. A Saját beállítások az Extrák energiatakarékos kapcsolóját követi.")
    info.setText(info.text() + tr(" A Fordítás fülön az Élő tolmácsot is ehhez a profilhoz kapcsolhatod."))
    info.setText(info.text() + tr(" Videóelőnézet és képgyorsítótár: Eco – 15 kép/mp, külön tároló nélkül. "
                                 "Normál – 30 kép/mp, 24 MiB. Ultra – eredeti képütem, 64 MiB. "
                                 "A gyorsítótár csak az előnézet bezárásáig él."))
    info.setWordWrap(True)
    v.addWidget(info)
    from .profil_meres import ProfileTest
    form.test_enabled = QCheckBox(tr("Teljesítménymérés engedélyezése"))
    form.test_enabled.setChecked(form.ctrl.opt("test_enabled", True))
    v.addWidget(form.test_enabled)
    test = ProfileTest(combo)
    test.setVisible(form.test_enabled.isChecked())
    form.test_enabled.toggled.connect(test.setVisible)
    v.addWidget(test)
    from .gepadatok import open_configuration
    from PyQt6.QtWidgets import QPushButton
    configuration = QPushButton("A gép részletes konfigurációja")
    configuration.setAutoDefault(False)
    configuration.clicked.connect(lambda: open_configuration(group))
    v.addWidget(configuration)
    form.recovery = QCheckBox("Munkamenet mentése 30 másodpercenként összeomlás esetére")
    form.recovery.setChecked(st.value("performance/recover", False, type=bool))
    v.addWidget(form.recovery)
    layout.addWidget(group)


def save(form):
    c = form.ctrl
    st = c.settings
    previous = active(st)
    st.setValue("opt/test_enabled", form.test_enabled.isChecked())
    st.setValue("performance/mode", form.performance.currentData())
    st.setValue("performance/recover", form.recovery.isChecked())
    if not form.recovery.isChecked() or not c.opt("restore_session", True):
        st.remove("session/checkpoint")
    refresh(c, previous != active(st))


def refresh(c, force=False):
    global _on_battery
    if c.settings.value("performance/mode") == "auto":
        _on_battery = battery()
    mode = active(c.settings)
    if not force and mode == getattr(c, "last_profile", None):
        return
    c.last_profile = mode
    from PyQt6.QtGui import QPixmapCache
    if not hasattr(c, "normal_cache_limit"):
        c.normal_cache_limit = QPixmapCache.cacheLimit()
    QPixmapCache.setCacheLimit(min(5120, c.normal_cache_limit) if mode == "eco" else c.normal_cache_limit)
    from . import felulet
    from .kezdolap_web import WebCardPage
    felulet.load(c.settings)
    c.window.apply_glass()
    c.extras.refresh()
    for page in c.window.findChildren(WebCardPage):
        background(page, page.recommendedState(), mode)


def background(page, state, mode):
    states = page.LifecycleState
    if state == states.Active or mode == "ultra":
        if page.lifecycleState() != states.Active:
            page.setLifecycleState(states.Active)
    elif not page.isVisible() and page.lifecycleState() == states.Active and not page.recentlyAudible():
        page.setLifecycleState(states.Frozen)


def start(c):
    st = c.settings
    c.last_profile = active(st)
    def tick():
        if c.closing:
            return
        refresh(c)
        if not c.locked and st.value("performance/recover", False, type=bool) and c.opt("restore_session", True):
            c.comfort.remember("session/checkpoint")
    c.profile_timer = QTimer(c.window, interval=30000)
    c.profile_timer.timeout.connect(tick)
    c.profile_timer.start()
    if st.value("performance/mode") in ("auto", "eco"):
        refresh(c, True)
