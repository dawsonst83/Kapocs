"""Az Élő tolmács ablaka, és a tolmács egészének gazdája (ctrl.interpreter): ablak, mini vezérlő, lebegő felirat, letöltések."""
import os
import threading
from pathlib import Path

from PyQt6.QtCore import QObject, QPoint, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSlider,
                             QVBoxLayout)

from ..common import human_size
from ..elemek import center_over, confirm
from ..nyelv import Own, tr
from ..uveglap import text_ink
from ..uvegkerdes import MARGINS, GlassDialog
from . import diagnosztika, felirat_olvaso, hangforras, modellek, pipewire
from .beallitasok import BACKS, COLORS, DEVICES, LANGUAGES, MODES, SIZES
from .felirat import Subtitle, default_place, saved_place
from .lejatszo import VIDEO, has_player
from .mini_ablak import Mini
from .modell_kezelo import Downloads, Manager, ask_for
from .vezerlo import LOADING, OFF, PAUSED, RUNNING, Vezerlo

STATES = {OFF: "Kikapcsolva", LOADING: "Modellek betöltése…", RUNNING: "Figyel", PAUSED: "Szünet"}
OPTION = "interpreter"


def enabled(settings) -> bool:
    return settings.value("opt/" + OPTION, True, type=bool)


def control_style() -> str:
    """A legördülők, csúszkák, kapcsolók és az üzemmód gombjai az üvegen."""
    text = QColor(text_ink())
    ink, light = f"rgb({text.red()},{text.green()},{text.blue()})", text.lightness() > 120
    field = "rgba(12,20,30,95)" if light else "rgba(255,255,255,120)"
    arrow = (Path(__file__).parent.parent / f"uveg_{'dark' if light else 'light'}_down.svg").as_posix()
    tick = (Path(__file__).parent.parent / "uveg_pipa.svg").as_posix()
    d = "QDialog#glassDialog "
    return f"""
        {d}QComboBox {{color:{ink}; background:{field}; border:1px solid rgba(255,255,255,90); border-radius:12px; padding:3px 24px 3px 10px;
            min-height:20px;}}
        {d}QComboBox:focus {{border:1px solid {ink};}}
        {d}QComboBox::drop-down {{border:0; width:22px;}}
        {d}QComboBox::down-arrow {{image:url("{arrow}"); width:10px; height:10px;}}
        {d}QComboBox QAbstractItemView {{color:{ink}; background:{"#1c3242" if light else "#eef6fa"}; border:1px solid rgba(255,255,255,90);
            selection-background-color:#1E9BA8; selection-color:white; outline:0;}}
        {d}QCheckBox {{color:{ink}; background:transparent; spacing:7px;}}
        {d}QCheckBox::indicator {{width:15px; height:15px; border:1px solid rgba(255,255,255,150); border-radius:5px; background:{field};}}
        {d}QCheckBox::indicator:checked {{background:#1E9BA8; image:url("{tick}");}}
        {d}QCheckBox::indicator:focus {{border:1px solid {ink};}}
        {d}QSlider::groove:horizontal {{height:4px; border-radius:2px; background:rgba(255,255,255,80);}}
        {d}QSlider::sub-page:horizontal {{height:4px; border-radius:2px; background:#3FC1B0;}}
        {d}QSlider::handle:horizontal {{width:16px; height:16px; margin:-6px 0; border-radius:8px; background:white; border:1px solid rgba(0,0,0,60);}}
        {d}QSlider::handle:horizontal:focus {{border:2px solid #1E9BA8;}}
        {d}QPushButton:checked {{background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #3FC1B0,stop:1 #1E9BA8); color:white;}}
        {d}QPushButton:disabled {{color:rgba({text.red()},{text.green()},{text.blue()},110); background:rgba(255,255,255,18);}}
        {d}QComboBox:disabled {{color:rgba({text.red()},{text.green()},{text.blue()},120);}}
    """


class Panel(GlassDialog):
    """Üvegablak a tolmács vezérlőihez."""

    def apply_ink(self):
        super().apply_ink()
        self.setStyleSheet(self.styleSheet() + control_style())

    @staticmethod
    def button(text, action, tip=""):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.setToolTip(tip)
        button.clicked.connect(lambda: action())
        GlassDialog.own_look(button)
        return button

    @staticmethod
    def combo(rows, value):
        box = QComboBox()
        for code, name in rows:
            box.addItem(tr(name), code)
        box.setCurrentIndex(max(0, box.findData(value)))
        return box


class Look(Panel):
    """A lebegő felirat kinézete, élő mintával."""

    def __init__(self, owner, parent):
        super().__init__(parent, bare=True)
        self.owner = owner
        o = owner.options
        self.setWindowTitle(tr("A felirat kinézete"))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(*MARGINS)
        lay.setSpacing(12)
        title = QLabel("A felirat kinézete")
        title.setObjectName("glassTitle")
        lay.addWidget(title)
        grid = QGridLayout()
        labels = [title]
        for n, (name, key, rows) in enumerate((("Betűméret", "betu", [(s[0], s[1]) for s in SIZES]), ("Betűszín", "szin", COLORS),
                                               ("Háttér", "hatter", BACKS))):
            box = self.combo(rows, o[key])
            box.activated.connect(lambda _=0, b=box, k=key: owner.set_look(k, b.currentData()))
            label = QLabel(name)
            label.setBuddy(box)
            labels.append(label)
            grid.addWidget(label, n, 0)
            grid.addWidget(box, n, 1)
        self.cover = QSlider(Qt.Orientation.Horizontal)
        self.cover.setRange(0, 100)
        self.cover.setValue(o["fedes"])
        self.cover.valueChanged.connect(lambda v: owner.set_look("fedes", v))
        label = QLabel("Háttér fedése")
        label.setBuddy(self.cover)
        labels.append(label)
        grid.addWidget(label, 3, 0)
        grid.addWidget(self.cover, 3, 1)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        for key, text in (("eredeti_szoveg", "Az eredeti szöveg is látszik"), ("atkattinthato", "Az egér átmegy rajta (így nem húzható)")):
            tick = QCheckBox(text)
            tick.setChecked(o[key])
            tick.toggled.connect(lambda on, k=key: owner.set_look(k, on))
            lay.addWidget(tick)
        hint = QLabel("A felirat egérrel bárhová húzható.")
        labels.append(hint)
        lay.addWidget(hint)
        row = QHBoxLayout()
        row.addWidget(self.button("Vissza az alsó szélre", lambda: owner.set_look("felirat_hely", "")))
        row.addStretch(1)
        row.addWidget(self.button("Kész", self.accept))
        lay.addLayout(row)
        self.shade(*labels)
        self.setMinimumWidth(430)

    def done(self, result):
        super().done(result)
        self.owner.preview_over()


class FilmSources(list):
    audio = ()


class FilmQuestion(Panel):
    """Egy videó megnyitása előtt: a meglévő feliratból vagy a hangból dolgozzon."""

    def __init__(self, parent, path, found):
        super().__init__(parent, bare=True)
        self.setWindowTitle(tr("Videó magyarul"))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(*MARGINS)
        lay.setSpacing(12)
        title = QLabel("Videó magyarul")
        title.setObjectName("glassTitle")
        name = QLabel(Own(os.path.basename(path)))
        name.setTextFormat(Qt.TextFormat.PlainText)
        name.setWordWrap(True)
        about = QLabel("Miből készüljön a fordítás? A meglévő felirat pontosabb és gyorsabb.")
        about.setWordWrap(True)
        self.box = QComboBox()
        self.box.own_text = True
        for text, data in found:
            self.box.addItem(text, data)
        self.box.addItem(tr("Beszédfelismerés a hangból"), None)
        for part in (title, name, about, self.box):
            lay.addWidget(part)
        self.audio = QComboBox(self)
        self.audio.own_text = True
        self.audio.addItems(getattr(found, "audio", ()))
        self.audio.setVisible(self.audio.count() > 1)
        if self.audio.count() > 1:
            lay.addWidget(QLabel(tr("Hangsáv:")))
            lay.addWidget(self.audio)
        row = QHBoxLayout()
        self.dubbing = False
        lay.addWidget(self.button("Magyar szinkron szerkesztése és WAV-export…", self._dub))
        row.addWidget(self.button("Más feliratfájl…", self._other))
        row.addStretch(1)
        go = self.button("Indítás", self.accept)
        go.setDefault(True)
        row.addWidget(go)
        row.addWidget(self.button("Mégse", self.reject))
        lay.addLayout(row)
        self.shade(title, name, about)
        self.setFixedWidth(480)
        self.folder = os.path.dirname(path)

    def _dub(self):
        self.dubbing = True
        self.accept()

    def _other(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Feliratfájl"), self.folder, tr("Feliratok") + " (*.srt *.vtt *.ass *.ssa)")
        if path:
            self.box.insertItem(0, os.path.basename(path), {"fajl": path})
            self.box.setCurrentIndex(0)


class Window(Panel):
    _listed = pyqtSignal(object)

    def __init__(self, owner, parent):
        super().__init__(parent, bare=True)
        self.owner, self.engine, self.options = owner, owner.engine, owner.options
        o = self.options
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setAcceptDrops(True)
        self.setWindowTitle(tr("Élő tolmács"))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(*MARGINS)
        lay.setSpacing(9)
        head = QHBoxLayout()
        self.title = QLabel("Élő tolmács")
        self.title.setObjectName("glassTitle")
        self.state = QLabel()
        self.state.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        head.addWidget(self.title)
        head.addWidget(self.state, 1)
        head.addWidget(self.button("Bezárás", self.close, "Az ablak bezárása; a tolmács a mini vezérlőből tovább kezelhető"))
        lay.addLayout(head)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(7)
        labels = [self.title, self.state]

        def line(row, text, widget, *more):
            label = QLabel(text)
            label.setBuddy(widget)
            labels.append(label)
            grid.addWidget(label, row, 0)
            grid.addWidget(widget, row, 1, 1, 1 if more else 2)
            for n, one in enumerate(more):
                grid.addWidget(one, row, 2 + n)
        self.source = QComboBox()
        self.source.own_text = True                       # a programok és a videók neve nem felirat
        self.source.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.source.setMinimumContentsLength(30)
        self.source.activated.connect(self._source_chosen)
        line(0, "Hangforrás", self.source, self.button("Frissítés", self.refresh_sources, "A most szóló programok újraolvasása"))
        self.language = self.combo(LANGUAGES, o["nyelv"])
        self.language.activated.connect(lambda: self._keep("nyelv", self.language))
        line(1, "Forrásnyelv", self.language)
        target = QLabel("Magyar")
        self.glossary = self.button("Szójegyzék…", self._glossary)
        line(2, "Célnyelv", target, self.glossary)
        labels.append(target)
        modes, self.modes = QHBoxLayout(), QButtonGroup(self)
        modes.setSpacing(6)
        for n, (key, name) in enumerate(MODES):
            button = self.button(name, lambda k=key: self._mode(k))
            button.setCheckable(True)
            button.setChecked(o["mod"] == key)
            self.modes.addButton(button, n)
            modes.addWidget(button, 1)
        label = QLabel("Üzemmód")
        labels.append(label)
        grid.addWidget(label, 3, 0)
        grid.addLayout(modes, 3, 1, 1, 2)
        self.whisper = QComboBox()
        self.whisper.activated.connect(self._whisper_chosen)
        self.test = self.button("Sebességpróba", self._measure, "Megméri a gépet, és a hozzá illő felismerőt ajánlja")
        line(4, "Felismerés", self.whisper, self.test)
        self.pairs = self.combo(((False, "OPUS-MT"), (True, "Qwen3 4B")), o["kontextus"])
        self.pairs.activated.connect(lambda: self._keep("kontextus", self.pairs))
        line(5, "Fordítás", self.pairs, self.button("AI-modellek…", self.owner.open_models, "Letöltés, frissítés, eltávolítás"))
        self.voice = QComboBox()
        self.voice.activated.connect(self._voice_chosen)
        self.play = self.button("Hangpróba", lambda: self.engine.sample(self.voice.currentData()))
        line(6, "Magyar hang", self.voice, self.play)
        self.device = self.combo(DEVICES, o["eszkoz"])
        self.device.activated.connect(lambda: self._keep("eszkoz", self.device))
        line(7, "Feldolgozás", self.device)
        self.sliders = {}
        for n, (key, text, low, high) in enumerate((("eredeti", "Eredeti hang", 0, 100), ("magyar", "Magyar hang", 10, 100), ("sebesseg", "Sebesség", 70, 140))):
            slider, value = QSlider(Qt.Orientation.Horizontal), QLabel()
            slider.setRange(low, high)
            slider.setValue(o[key])
            slider.setAccessibleName(tr(text))
            value.setMinimumWidth(48)
            slider.valueChanged.connect(lambda v, k=key: self._slid(k, v))
            self.sliders[key] = slider, value
            line(8 + n, text, slider, value)
            labels.append(value)
            self._shown(key)
        self.sliders["eredeti"][0].setToolTip("Ennyire halkul az eredeti hang, amíg a magyar beszél")
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)

        ticks = QGridLayout()
        for n, (key, text) in enumerate((("halkitas", "Automatikus halkítás"), ("lebego", "Lebegő felirat"), ("magyar_kihagyas", "Magyar beszéd kihagyása"),
                                         ("elozmeny", "Fordítási előzmények mentése"))):
            tick = QCheckBox(text)
            tick.setChecked(o[key])
            tick.toggled.connect(lambda on, k=key: self._ticked(k, on))
            ticks.addWidget(tick, n // 2, n % 2)
            setattr(self, "tick_" + key, tick)
        self.tick_elozmeny.setToolTip("Szövegfájlba, a tolmács mappájába. A hang soha nem kerül fájlba.")
        lay.addLayout(ticks)

        self.text = QPlainTextEdit()
        self.text.own_text = True
        self.text.setReadOnly(True)
        self.text.setProperty("keepColor", True)
        self.text.setMaximumBlockCount(240)
        self.text.setTabChangesFocus(True)
        self.text.setPlaceholderText(tr("Itt jelenik meg az elhangzott és a lefordított szöveg."))
        self.text.setMinimumHeight(110)
        lay.addWidget(self.text, 1)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        lay.addWidget(self.note)
        row = QHBoxLayout()
        row.setSpacing(7)
        self.go = self.button("Indítás", self._start)
        self.hold = self.button("Szünet", self.engine.pause)
        self.stop = self.button("Leállítás", self.engine.stop)
        self.sync = self.button("Újraszinkron", self.engine.resync, "A várakozó régi mondatok eldobása")
        self.film = self.button("Videófájl…", self.owner.choose_film, "Helyi videó lejátszása előre elkészített magyar hanggal és felirattal")
        self.look = self.button("Felirat…", self.owner.open_look, "A lebegő felirat kinézete")
        for button in (self.go, self.hold, self.stop, self.sync):
            row.addWidget(button)
        row.addStretch(1)
        row.addWidget(self.film)
        row.addWidget(self.look)
        lay.addLayout(row)
        self.foot = QLabel()
        self.foot.setToolTip("A hang és a szöveg nem hagyja el a gépet.")
        lay.addWidget(self.foot)
        self.shade(self.note, self.foot, *labels)

        self.sources, self.reading = [], False
        self.meter = QTimer(self, interval=2000)
        self.meter.timeout.connect(self._tick)
        self._listed.connect(self._fill_sources)
        self.engine.changed.connect(self.refresh)
        self.engine.line.connect(self._line)
        self.engine.measured.connect(self._measured)
        self.owner.downloads.finished.connect(lambda *_: self.refresh_models())
        self.refresh_models()
        self.refresh()
        self.resize(640, 760)

    # --- hangforrások
    def refresh_sources(self):
        """A lista olvasása háttérszálon: egy elakadt hangrendszer se fagyassza le a Kapocsot."""
        if self.reading:
            return
        self.reading = True

        def work():
            found = hangforras.programs(pipewire.nodes())
            try:
                self._listed.emit(found)
            except RuntimeError:                         # közben bezárták
                pass
        threading.Thread(target=work, name="kapocs-tolmacs-forrasok", daemon=True).start()

    def _fill_sources(self, found):
        self.reading = False
        if self.source.view().isVisible():               # nyitott listát ne cseréljen ki
            return
        wanted, name = self.options["forras"], self.options["forrasnev"]
        rows = [(f"{s.title} – {s.detail}" if s.detail else s.title, s.key) for s in found]
        fixed = [(tr("Teljes rendszerhang"), hangforras.ALL),
                 (tr("Mikrofon") if self.options["mikrofon"] else tr("Mikrofon (kikapcsolva)"), hangforras.MIC)]
        if not wanted and found:                         # első alkalommal: ami épp szól
            wanted = found[0].key
        if wanted and wanted not in [k for _, k in rows + fixed]:
            rows.insert(0, (f"{name or wanted.split(':')[-1]} – {tr('most nem szól')}", wanted))
        rows += fixed
        if rows != self.sources:
            self.sources = rows
            self.source.clear()
            for text, key in rows:
                self.source.addItem(text[:110], key)
        self.source.setCurrentIndex(max(0, self.source.findData(wanted)))

    def _source_chosen(self):
        key = self.source.currentData()
        if key == hangforras.MIC and not self.options["mikrofon"]:
            if not confirm(self, "A mikrofon alapból ki van kapcsolva. Engedélyezed, hogy az Élő tolmács a mikrofonod hangját is feldolgozza? "
                           "Csak indítás után figyel, és a hang nem hagyja el a gépet.", center=None):
                self._fill_sources_again()
                return
            self.options["mikrofon"] = True
        self.options["forras"], self.options["forrasnev"] = key, self.source.currentText().split(" – ")[0]
        self._fill_sources_again()

    def _fill_sources_again(self):
        self.sources = []
        self.refresh_sources()

    # --- beállítások
    def _glossary(self):
        from PyQt6.QtWidgets import QInputDialog
        text, ok = QInputDialog.getMultiLineText(
            self, tr("Szójegyzék…"), tr("Soronként egy kifejezés, például trunks = ormány"), self.options["szotar"])
        if ok:
            self.options["szotar"] = text.strip()
            self._restart_note()

    def _keep(self, key, box):
        self.options[key] = box.currentData()
        self.refresh_models()
        self._restart_note()

    def _say(self, text):
        self.note.setText(tr(text))
        self.note.setVisible(bool(text))

    def _restart_note(self):
        if self.engine.running:
            self._say("Ez a következő indításkor lép életbe.")

    def _mode(self, key):
        self.options["mod"] = key
        self.engine.apply()
        if self.engine.running and self.options.speaks and not modellek.usable(self.options["hang"]):
            self.owner.prepare()

    def _slid(self, key, value):
        self.options[key] = value
        self._shown(key)
        self.engine.apply()

    def _shown(self, key):
        value = self.options[key]
        self.sliders[key][1].setText(f"{value / 100:.1f}×".replace(".", ",") if key == "sebesseg" else f"{value}%")

    def _ticked(self, key, on):
        self.options[key] = on
        self.engine.apply()
        if key == "elozmeny":
            self._restart_note()

    def reload_options(self):
        for box, key in ((self.language, "nyelv"), (self.device, "eszkoz"), (self.pairs, "kontextus")):
            box.setCurrentIndex(box.findData(self.options[key]))
        for key, (slider, _) in self.sliders.items():
            slider.blockSignals(True)
            slider.setValue(self.options[key])
            slider.blockSignals(False)
            self._shown(key)
        for key in ("halkitas", "lebego", "magyar_kihagyas", "elozmeny"):
            box = getattr(self, "tick_" + key)
            box.blockSignals(True)
            box.setChecked(self.options[key])
            box.blockSignals(False)
        self.refresh_models()
        self.refresh_sources()
        self.refresh()
        self._restart_note()

    def refresh_models(self):
        o = self.options
        for box, group, key in ((self.whisper, "felismeres", "whisper"), (self.voice, "hang", "hang")):
            box.clear()
            for m in modellek.MODELS:
                if m.group == group:
                    text = f"{tr(m.title)} – {tr(m.note)}" if m.note else tr(modellek.display_name(m))
                    box.addItem(text if modellek.usable(m.key) else f"{text} ({tr('letöltendő')})", m.key)
            box.setCurrentIndex(max(0, box.findData(o[key])))
        self.play.setEnabled(modellek.usable("motor") and modellek.usable(self.voice.currentData()))
        self.test.setEnabled(bool(modellek.usable("motor") and modellek.installed("felismeres") and modellek.installed("hang")))
        names = dict(LANGUAGES)
        pairs = modellek.translators()                    # az olasz és a spanyol felirat az angolon át jut el a magyarig
        ready = [tr(names[p[:2]]) for p in pairs if p.endswith("-hu") or p.endswith("-en") and "en-hu" in pairs]
        self.glossary.setEnabled(o["kontextus"])
        self.pairs.setToolTip(", ".join(ready) + " → " + tr("Magyar") if ready else tr("Még nincs letöltve"))

    def _model_chosen(self, box, key):
        chosen = box.currentData()
        if modellek.usable(chosen):
            self.options[key] = chosen
        elif ask_for(self, [chosen] if modellek.usable("motor") else ["motor", chosen]):
            self.options[key] = chosen
            self.owner.downloads.add([chosen] if modellek.usable("motor") else ["motor", chosen])
            self.owner.open_models()
        self.refresh_models()

    def _whisper_chosen(self):
        self._model_chosen(self.whisper, "whisper")
        self._restart_note()

    def _voice_chosen(self):
        self._model_chosen(self.voice, "hang")
        self.engine.apply()

    def _measure(self):
        ready = modellek.installed("felismeres")
        self.testing = "whisper-small" if "whisper-small" in ready else ready[0]
        self.test.setEnabled(False)
        self._say("Sebességpróba… (hang nélkül)")
        self.engine.measure(self.testing, modellek.installed("hang")[0])

    def _measured(self, m):
        if not getattr(self, "testing", ""):
            return
        tested, self.testing = self.testing.removeprefix("whisper-"), ""
        self.engine.release()
        self.refresh_models()
        if not m:
            self._say(self.engine.problem or "A sebességpróba nem sikerült.")
            return
        best = "whisper-" + diagnosztika.recommended(tested, m["arany"], diagnosztika.free_memory_mb())
        self._say(tr("Ajánlott felismerő: {név}. A gép egy másodperc beszédet {mp} mp alatt dolgoz fel a mostanival.").format(
            név=modellek.BY_KEY[best].title, mp=f"{m['arany']:.2f}".replace(".", ",")))

    # --- futás
    def _start(self):
        self.owner.start(self.source.currentData() or "")

    def _line(self, m):
        spoken = m["nyelv"].upper()
        self.text.appendPlainText(f"{spoken}  {m['eredeti']}" + (f"\nHU  {m['magyar']}" if m["magyar"] else "") + "\n")

    def refresh(self):
        state, engine = self.engine.state, self.engine
        color = {RUNNING: "#FF5A5A", OFF: "#9FB4C0"}.get(state, "#FFC24B")
        self.state.setText(f"<span style='color:{color}'>●</span> {tr(STATES[state])}")
        running = engine.running
        self.go.setEnabled(not running)
        self.film.setEnabled(not running)
        self.stop.setEnabled(running)
        self.hold.setEnabled(state in (RUNNING, PAUSED))
        self.sync.setEnabled(state in (RUNNING, PAUSED))
        self.hold.setText(tr("Folytatás") if state == PAUSED else tr("Szünet"))
        self.source.setEnabled(not running)
        self._say(engine.problem or engine.notice)
        for n, (key, _) in enumerate(MODES):
            self.modes.button(n).setChecked(self.options["mod"] == key)
        if self.tick_lebego.isChecked() != self.options["lebego"]:
            self.tick_lebego.setChecked(self.options["lebego"])
        self._foot()

    def _foot(self):
        parts, use = ["Offline"], self.engine.usage()
        if use is not None:
            if self.engine.device not in ("", "CPU"):    # a processzor terhelése úgyis ott van mellette
                parts.append(self.engine.device)
            if use[0] is not None:
                parts.append(f"CPU {use[0]:.0f}%")
            parts.append(f"RAM {human_size(use[1])}")
        if self.engine.running and self.engine.delay is not None:
            parts.append(f"{tr('késés')} {self.engine.delay:.1f} {tr('mp')}".replace(".", ","))
        self.foot.setText(" · ".join(parts))

    def _tick(self):
        if self.engine.running:
            self._foot()
        else:
            self.refresh_sources()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_models()
        self.refresh_sources()
        self.meter.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.meter.stop()

    def forget(self):
        self.text.clear()

    # --- videó behúzása
    @staticmethod
    def _dropped(event):
        urls = event.mimeData().urls()
        path = urls[0].toLocalFile() if len(urls) == 1 else ""
        return path if path.lower().endswith(VIDEO) else ""

    def dragEnterEvent(self, event):
        if self._dropped(event) and not self.engine.running:
            event.acceptProposedAction()

    def dropEvent(self, event):
        path = self._dropped(event)
        event.acceptProposedAction()
        QTimer.singleShot(0, lambda: self.owner.open_film(path))


class Tolmacs(QObject):
    """ctrl.interpreter: az első használatkor jön létre, addig semmi nem fut belőle."""
    _subtitles = pyqtSignal(str, object)

    def __init__(self, ctrl):
        super().__init__(ctrl.window)
        self.ctrl = ctrl
        self.studio = None
        self.engine = Vezerlo(ctrl)
        self.options = self.engine.options
        self.downloads = Downloads(self)
        self.window = self.models = self.mini = self.subtitle = self.look = None
        self.hidden, self.floater, self.asked = False, None, False
        self.engine.changed.connect(self._changed)
        self.engine.subtitle.connect(self._show_subtitle)
        self.engine.sampled.connect(self._sampled)
        self.downloads.finished.connect(self._downloaded)
        self._subtitles.connect(self._ask_film)
        app = QGuiApplication.instance()
        app.screenRemoved.connect(lambda *_: self._rebuild())
        app.screenAdded.connect(lambda *_: self._rebuild())

    # --- ablakok
    def show(self):
        if self.ctrl.locked:
            return
        if self.window is None:
            self.window = Window(self, None)
        if not self.window.isVisible():
            center_over(self.window, self.ctrl.window)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def _parent(self):
        return self.window if self.window is not None and self.window.isVisible() else None

    def open_models(self):
        if self.ctrl.locked:
            return
        if self.models is None:
            self.models = Manager(self, None)
        if not self.models.isVisible():
            center_over(self.models, self.ctrl.window)
        self.models.show()
        self.models.raise_()
        self.models.activateWindow()

    def open_look(self):
        if self.look is None:
            self.look = Look(self, self._parent())
            self.look.show()
            self._preview()

    def _preview(self):
        """Amíg a kinézetét állítják, egy minta mutatja."""
        if self.look is not None and not self.engine.running:
            self._show_subtitle("This is what the subtitle looks like.", tr("Így néz ki a felirat."), 3600.0, sample=True)

    def preview_over(self):
        if self.look is not None:
            self.look.deleteLater()
            self.look = None
        if not self.engine.running:
            self._close("subtitle")

    # --- indítás
    def prepare(self, subtitle=False) -> bool:
        """Megvan-e minden; ha nem, felajánlja a letöltést."""
        if not enabled(self.options.settings):
            return False
        missing = self.engine.missing(subtitle)
        if not missing:
            return True
        waiting = [k for k in missing if k == self.downloads.busy or k in self.downloads.queue]
        if len(waiting) == len(missing) or ask_for(self._parent(), missing):
            self.downloads.add(missing)
            self.open_models()
        return False

    def start(self, source):
        if self.ctrl.locked or not source:
            return
        from ..osszetevok import ensure
        if not ensure(self._parent(), ("pipewire-audio", "wireplumber"), pipewire.available):
            return
        if source == hangforras.MIC and not self.options["mikrofon"] or not self.prepare():
            return
        self.options["forras"] = source
        self._begin()
        self.engine.start(source=source)

    def _begin(self):
        self.hidden = False
        if self.window is not None:
            self.window.forget()

    def choose_film(self):
        path, _ = QFileDialog.getOpenFileName(self._parent(), tr("Videó megnyitása"), self.options["mappa"],
                                              tr("Videók") + " (" + " ".join("*" + e for e in VIDEO) + ")")
        if path:
            self.open_film(path)

    def open_film(self, path):
        """A feliratok keresése háttérszálon: egy hálózati meghajtó se fagyassza le a Kapocsot."""
        if self.ctrl.locked or self.engine.running:
            return
        if not path.lower().endswith(VIDEO):
            if self.window is not None:
                self.window._say("Ez nem videófájl.")
            return
        from ..osszetevok import ensure
        if not ensure(self._parent(), ("mpv", "ffmpeg"), has_player):
            return
        self.options["mappa"] = os.path.dirname(path)

        def work():
            stem, found = os.path.splitext(path)[0].lower(), FilmSources()
            try:
                for name in sorted(os.listdir(os.path.dirname(path) or ".")):
                    whole = os.path.join(os.path.dirname(path), name)
                    if name.lower().endswith(felirat_olvaso.SUBTITLES) and whole.lower().startswith(stem):
                        found.append((name, {"fajl": whole}))
            except OSError:
                pass
            for n, language, title in felirat_olvaso.tracks(path):
                found.append((" – ".join(x for x in (tr("Beágyazott felirat"), language, title) if x), {"fajl": path, "sav": n}))
            found.audio = felirat_olvaso.audio_tracks(path)
            self._subtitles.emit(path, found)
        threading.Thread(target=work, name="kapocs-tolmacs-felirat", daemon=True).start()

    def _ask_film(self, path, found):
        if self.ctrl.locked or self.engine.running or not enabled(self.options.settings):
            return
        dialog = FilmQuestion(self._parent(), path, found)
        try:
            if dialog.exec() != FilmQuestion.DialogCode.Accepted:
                return
            dubbing = dialog.dubbing
            subtitle = dialog.box.currentData()
            audio = max(0, dialog.audio.currentIndex())
        finally:
            dialog.deleteLater()
        if self.ctrl.locked:
            return
        if dubbing and not modellek.installed("hang"):
            self.open_models()
            return
        if self.prepare(subtitle=subtitle is not None):
            if dubbing:
                from .szinkron_ablak import Studio
                self.studio = Studio(self._parent(), self.options, path, subtitle, audio)
                try:
                    self.studio.exec()
                finally:
                    self.studio.deleteLater()
                    self.studio = None
                return
            self._begin()
            self.engine.start(video=path, subtitle=subtitle, audio=audio)

    # --- lebegő ablakok
    def _floater(self):
        if not self.asked:
            self.asked = True
            from ..desktop import float_window, runtime_directory
            try:
                self.floater = float_window(runtime_directory())
            except Exception:                            # noqa: BLE001 – nincs fordító vagy layer-shell: sima ablak
                self.floater = None
        return self.floater

    def _screen(self, key):
        """(képernyő, mentett hely vagy None)"""
        place = saved_place(self.options[key], QGuiApplication.screens())
        if place is not None:
            return place[0], QPoint(place[1], place[2])
        return self.ctrl.window.screen() or QGuiApplication.primaryScreen(), None

    def subtitle_place(self, screen):
        """A felirat alsó szélének közepe ezen a képernyőn."""
        place = saved_place(self.options["felirat_hely"], QGuiApplication.screens())
        return (place[1], place[2]) if place is not None and place[0] is screen else default_place(screen)

    def _show_subtitle(self, original, text, seconds, sample=False):
        if text and (sample or self.options.shows):
            if self.subtitle is None:
                self.subtitle = Subtitle(self, self._screen("felirat_hely")[0], self._floater())
            self.subtitle.show_text(original, text, seconds)
        elif self.subtitle is not None:
            self.subtitle.show_text("", "", 0)

    def set_look(self, key, value):
        self.options[key] = value
        shown = self.subtitle is not None and self.subtitle.isVisible()
        if key in ("felirat_hely", "atkattinthato"):
            words = (self.subtitle.original, self.subtitle.text) if shown else None
            self._close("subtitle")
            if words is not None and self.engine.running:
                self._show_subtitle(*words, 6.0)
        elif key == "lebego":
            self.engine.apply()
            if not value:
                self._close("subtitle")
        elif shown:
            self.subtitle.arrange()
        self._preview()

    def _changed(self):
        running = self.engine.running
        if running and not self.hidden:
            if self.mini is None:
                screen, spot = self._screen("mini_hely")
                self.mini = Mini(self, screen, self._floater())
                self.mini.put(self.mini.inside(spot) if spot is not None else Mini.default_spot(screen, self.mini.width()))
                self.mini.show()
            self.mini.update()
        elif self.mini is not None:
            self._close("mini")
        if not running:
            if self.look is None:
                self._close("subtitle")
            if self.engine.problem and self._parent() is None:
                self.ctrl.notify(tr("Élő tolmács"), tr(self.engine.problem))
        self.ctrl.interpreter_changed()

    def mini_action(self, key):
        if key == "szunet":
            self.engine.pause()
        elif key == "allj":
            self.engine.stop()
        elif key == "ablak":
            self.show()
        else:                                            # elrejtve is látszik a tálcán, hogy figyel
            self.hidden = True
            self._changed()

    def _close(self, name):
        window = getattr(self, name)
        if window is not None:
            setattr(self, name, None)
            window.hide()
            window.deleteLater()

    def _rebuild(self):
        """Képernyő ki- és bedugásakor a lebegő ablakok új helyre kerülnek."""
        self._close("mini")
        self._close("subtitle")
        if self.engine.running:
            self._changed()

    def _sampled(self):
        """A hangpróba után a háttérfolyamat is álljon le."""
        if not self.engine.running:
            self.engine.release()

    def _downloaded(self, key, problem):
        title = tr(modellek.BY_KEY[key].title)
        if not self.downloads.busy and not self.downloads.queue and (self.models is None or not self.models.isVisible()):
            self.ctrl.notify(tr("Élő tolmács"), f"{title}: {tr(problem) if problem else tr('kész')}")

    # --- zárolás és kilépés
    def lock(self):
        """Az ablakok bezárulnak, a szövegek törlődnek. A film vagy a program tolmácsolása a mini vezérlővel tovább megy
        (az automatikus zárolás film közben is lefut), a mikrofoné nem."""
        if self.studio is not None:
            self.studio.reject()
        if self.engine.follower is not None and self.engine.follower.key == hangforras.MIC or not self.engine.running:
            self.engine.stop()
            self.engine.release()
        if self.look is not None:
            self.look.reject()
        if self.window is not None:
            self.window.forget()
            self.window.hide()
        if self.models is not None:
            self.models.hide()

    def shutdown(self):
        if self.studio is not None:
            self.studio.reject()
        self.downloads.shutdown()
        self.engine.shutdown()
        for name in ("mini", "subtitle", "look", "models", "window"):
            self._close(name)
