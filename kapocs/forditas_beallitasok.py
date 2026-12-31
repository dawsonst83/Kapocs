"""A Fordítás lap a tolmács beállításait szerkeszti a Mentés gombbal."""
import threading
from html import escape

from PyQt6.QtCore import QObject, QTimer, QSize, Qt, pyqtSignal
from PyQt6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QGroupBox, QLabel, QPlainTextEdit, QPushButton, QSpinBox, QHBoxLayout, QTextBrowser, QVBoxLayout
from PyQt6.QtGui import QColor

from .nyelv import tr
from .elemek import center_over
from .uvegkerdes import MARGINS, GlassDialog
from .uveglap import text_ink
from .tolmacs import diagnosztika, gyorsitotar, hangforras, modellek, pipewire
from .tolmacs.beallitasok import PROFILES, BACKS, COLORS, DEVICES, LANGUAGES, MODES, RANGES, SIZES, Options


class TranslationGuide(GlassDialog):
    def __init__(self, parent):
        super().__init__(parent, bare=True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(tr("Élő tolmács – részletes leírás"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*MARGINS)
        title = QLabel(self.windowTitle())
        title.setObjectName("glassTitle")
        layout.addWidget(title)
        self.shade(title)
        browser = QTextBrowser()
        browser.setProperty("keepColor", True)
        browser.setOpenLinks(False)
        browser.setAccessibleName(self.windowTitle())
        sections = [
            (tr("Profil és gépteszt"),
             tr("Az Általános profil követésekor az Eco a Gyenge, a Normál a Közepes, az Ultra az Erős szintet választja. Automatikus módban akkumulátoron Eco, hálózaton Normál érvényes. A Saját beállítások az egyéni modelleket használja. A modellváltás a következő tolmácsolás indításakor lép életbe. A gépteszt helyi mintát használ, mikrofon nélkül. A többi modell sebessége becslés. Az ajánlás átvétele önálló fordítási profilt választ.")),
            (tr("Első indítás"),
             tr("Kapcsold be a Fordítás engedélyezése kapcsolót, majd kattints a Mentés gombra. A fejhallgató ikonnal nyisd meg az Élő tolmácsot. Az első használatkor hagyd jóvá a hiányzó modellek letöltését. A letöltés után külön indítsd el a fordítást.")),
            (tr("YouTube és más programok"),
             tr("Indítsd el a videót, majd a Hangforrás listában válaszd ki a böngészőt. Ha hiányzik, frissítsd a listát. Kattints az Indítás gombra. A teljes rendszerhang más programokat is tartalmazhat. A mikrofon külön engedélyezhető, fejhallgatóval érdemes használni.")),
            (tr("Helyi videók és feliratok"),
             tr("A Videófájl… gombbal válaszd ki a filmet, majd a hangsávot vagy a meglévő szöveges feliratot. A felirat használatával kimarad a beszédfelismerés. Választhatsz magyar hangot, lebegő feliratot vagy mindkettőt.")),
            (tr("Nyelv és teljesítmény"),
             tr("Ha az automatikus felismerés téved, állítsd be kézzel a forrásnyelvet. A célnyelv magyar. Futtasd a Sebességpróbát. Ha késik a fordítás, próbáld ki a Whisper Base vagy Tiny modellt az OPUS-MT fordítóval. A Qwen3 több memóriát igényel, és a szójegyzéket is használja.")),
            (tr("Hang és időzítés"),
             tr("Anna és Berta női hang, Imre férfihang. A Hangpróba gombbal meghallgathatod a telepített hangot. Az automatikus beszédsebesség segít tartani a videó tempóját. A halkítás a felolvasás idejére csökkenti az eredeti hangerőt. Ha a zajszűrés rontja az érthetőséget, kapcsold ki és indítsd újra a tolmácsolást.")),
            (tr("Mentés és adatvédelem"),
             tr("A hang feldolgozása helyben történik. Az előzmények és a helyi videók gyorsítótára külön kapcsolható. A gyorsítótár az eredeti és a magyar szöveget időzítéssel menti, így újranézéskor csak a hangot kell előállítani. A mentett szöveget a Fordítási gyorsítótár törlése gombbal távolíthatod el.")),
        ]
        browser.setHtml("".join(f'<h3>{escape(name)}</h3><p style="line-height:135%">{escape(body)}</p>' for name, body in sections))
        layout.addWidget(browser, 1)
        close = QPushButton(tr("Bezárás"))
        self.own_look(close)
        close.clicked.connect(self.accept)
        layout.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)

    def sizeHint(self):
        area = self.parentWidget().screen().availableGeometry()
        return QSize(min(680, int(area.width() * .9)), min(620, int(area.height() * .85)))

    def apply_ink(self):
        super().apply_ink()
        ink = QColor(text_ink())
        field = "rgba(10,22,32,145)" if ink.lightness() > 120 else "rgba(255,255,255,170)"
        self.setStyleSheet(self.styleSheet() + f"""
            QDialog#glassDialog QTextBrowser {{ color:{ink.name()}; background:{field};
                border:1px solid rgba(255,255,255,100); border-radius:12px; padding:12px; }}
        """)


class TranslationSettings(QObject):
    listed = pyqtSignal(list)

    def __init__(self, dialog, layout):
        super().__init__(dialog)
        self.dialog = dialog
        self.options = o = Options(dialog.ctrl.settings)
        self.fields, self.initial = {}, {}

        dialog.interpreter = QCheckBox(tr("Fordítás engedélyezése"))
        dialog.interpreter.setChecked(dialog.ctrl.opt("interpreter", True))
        row = QHBoxLayout()
        row.addWidget(dialog.interpreter)
        self.profile = QComboBox()
        for key, name in (("linked", "Általános profil követése"), ("eco", "Gyenge"), ("normal", "Közepes"),
                          ("ultra", "Erős"), ("custom", "Egyéni")):
            self.profile.addItem(tr(name), key)
        self.profile.setCurrentIndex(self.profile.findData(o["profil"]))
        row.addWidget(self.profile)
        self.benchmark = QPushButton(tr("Gépteszt"))
        self.benchmark.setAutoDefault(False)
        row.addWidget(self.benchmark)
        row.addStretch()
        self.guide = QPushButton(tr("Részletes leírás"))
        self.guide.setAutoDefault(False)
        self.guide.clicked.connect(self.show_guide)
        row.addWidget(self.guide)
        layout.addLayout(row)
        self.summary = QLabel()
        self.result = QLabel()
        self.result.setTextFormat(Qt.TextFormat.PlainText)
        self.accept_profile = QPushButton(tr("Ajánlás alkalmazása"))
        self.accept_profile.setAutoDefault(False)
        for label in (self.summary, self.result):
            label.setWordWrap(True)
            layout.addWidget(label)
        from .merokartya import Meter
        self.meter = Meter("translation")
        layout.addWidget(self.meter)
        layout.addWidget(self.accept_profile, 0, Qt.AlignmentFlag.AlignLeft)
        self.accept_profile.hide()
        self.result.hide()
        self.timer = QTimer(self, singleShot=True, interval=120000)
        self.timer.timeout.connect(lambda: self._measured({}))
        self.probe = None
        self.benchmark.clicked.connect(self._test)
        self.accept_profile.clicked.connect(self._accept)
        dialog.finished.connect(self._cancel)
        for widget in (self.profile, self.benchmark, self.accept_profile):
            widget.setEnabled(dialog.interpreter.isChecked())
            dialog.interpreter.toggled.connect(widget.setEnabled)
        dialog.interpreter.toggled.connect(lambda on: None if on else self._cancel())
        hint = QLabel(tr("Kikapcsoláskor a Mentés leállítja a fordítást. Bekapcsolás után az Élő tolmácsban indíthatod el."))
        hint.setWordWrap(True)
        layout.addWidget(hint)

        def section(name):
            box = QGroupBox(tr(name))
            layout.addWidget(box)
            box.setEnabled(dialog.interpreter.isChecked())
            dialog.interpreter.toggled.connect(box.setEnabled)
            form = QFormLayout(box)
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
            return form

        def add(key, widget, label=""):
            self.fields[key] = widget
            if label:
                form.addRow(tr(label), widget)
            else:
                form.addRow(widget)
            return widget

        def choice(key, label, rows):
            box = QComboBox()
            for value, name in rows:
                box.addItem(tr(name), value)
            box.setCurrentIndex(max(0, box.findData(o[key])))
            return add(key, box, label)

        def tick(key, label):
            box = QCheckBox(tr(label))
            box.setChecked(o[key])
            return add(key, box)

        def percent(key, label):
            spin = QSpinBox()
            spin.setRange(*RANGES[key])
            spin.setValue(o[key])
            spin.setSuffix(" %")
            add(key, spin, label)

        def note(text):
            label = QLabel(tr(text))
            label.setWordWrap(True)
            form.addRow(label)

        form = section("Élő tolmács")
        dialog.interpreter_mic = tick("mikrofon", "A mikrofon is választható hangforrás")
        self.source = choice("forras", "Hangforrás", [("", "Automatikus"), (hangforras.ALL, "Teljes rendszerhang")])
        self.source.own_text = True
        if o["forras"].startswith("program:"):
            self.source.addItem(o["forrasnev"] or o["forras"], o["forras"])
        self.mic(dialog.interpreter_mic.isChecked())
        self.source.setCurrentIndex(max(0, self.source.findData(o["forras"])))
        dialog.interpreter_mic.toggled.connect(self.mic)
        self.listed.connect(self.sources)
        dialog.interpreter.toggled.connect(self.scan)
        refresh = QPushButton(tr("Hangforrások frissítése"))
        refresh.clicked.connect(self.scan)
        form.addRow(refresh)
        choice("nyelv", "Forrásnyelv", LANGUAGES)
        choice("mod", "Üzemmód", MODES)
        note("A célnyelv magyar. Csak az Indítás után figyel, a hang nem kerül fájlba.")

        form = section("Felismerés és fordítás")
        def models(group):
            for m in modellek.MODELS:
                if m.group == group:
                    label = modellek.display_name(m)
                    yield m.key, label if modellek.usable(m.key) else f"{label} ({tr('letöltendő')})"

        choice("whisper", "Felismerés", models("felismeres"))
        choice("eszkoz", "Feldolgozás", DEVICES)
        tick("felzarkozas", "Automatikus felzárkózás élő beszédnél, automatikus feldolgozás esetén")
        tick("zajszures", "Háttérzaj és zene csökkentése")
        tick("magyar_kihagyas", "Magyar beszéd kihagyása")
        translator = choice("kontextus", "Fordítás", [(False, "OPUS-MT"), (True, "Qwen3 4B")])
        glossary = add("szotar", QPlainTextEdit(), "Szójegyzék")
        glossary.own_text = True
        glossary.setPlainText(o["szotar"])
        glossary.setPlaceholderText(tr("Soronként egy kifejezés, például trunk = ormány"))
        glossary.setFixedHeight(82)
        glossary.setEnabled(bool(translator.currentData()))
        translator.currentIndexChanged.connect(lambda: glossary.setEnabled(bool(translator.currentData())))
        note("A hiányzó modellek letöltését a tolmács indításakor hagyhatod jóvá.")

        form = section("Magyar hang")
        choice("hang", "Magyar hang", models("hang"))
        tick("auto_tempo", "Automatikus beszédsebesség")
        percent("sebesseg", "Sebesség")
        percent("magyar", "Magyar hang")
        duck = tick("halkitas", "Automatikus halkítás")
        percent("eredeti", "Eredeti hang")
        self.fields["eredeti"].setEnabled(duck.isChecked())
        duck.toggled.connect(self.fields["eredeti"].setEnabled)

        form = section("Lebegő felirat")
        tick("lebego", "Lebegő felirat")
        tick("eredeti_szoveg", "Eredeti szöveg megjelenítése")
        tick("atkattinthato", "Átkattintható felirat")
        choice("betu", "Betűméret", [(k, name) for k, name, _ in SIZES])
        choice("szin", "Szövegszín", COLORS)
        choice("hatter", "Háttér", BACKS)
        percent("fedes", "Háttér fedettsége")

        form = section("Adatvédelem")
        tick("elozmeny", "Fordítási előzmények mentése")
        tick("gyorsitotar", "Helyi videók fordításának gyorsítótárazása")
        note("A gyorsítótár az eredeti és a magyar szöveget időzítéssel menti a gépre. Újranézéskor a hangot újra előállítja.")
        self.clear = QPushButton(tr("Fordítási gyorsítótár törlése"))
        self.clear.clicked.connect(self.remove_cache)
        form.addRow(self.clear)
        note("A hangforrás, a modellek, a szűrés és a mentés módosításai a következő indításkor lépnek életbe.")
        layout.addStretch()
        self.manual = {k: o.manual(k) for k in PROFILES["normal"]}
        self.previous_profile = None
        self.fields["profil"] = self.profile
        self.profile.currentIndexChanged.connect(self._preview)
        dialog.performance.currentIndexChanged.connect(self._preview)
        self._preview()
        self.initial = self.values()
        dialog.tabs.currentChanged.connect(self.opened)

    def _preview(self):
        from . import profil
        selected = self.profile.currentData()
        if self.previous_profile == "custom":
            self.manual = {k: self.fields[k].currentData() for k in self.manual}
        self.previous_profile = selected
        mode = selected
        if mode == "linked":
            mode = self.dialog.performance.currentData()
            if mode == "auto":
                mode = "eco" if profil.battery() else "normal"
        preset = PROFILES.get(mode)
        for key in PROFILES["normal"]:
            field = self.fields[key]
            if preset:
                field.setCurrentIndex(field.findData(preset[key]))
            else:
                field.setCurrentIndex(max(0, field.findData(self.manual[key])))
            field.setEnabled(selected == "custom")
        name = self.profile.itemText(self.profile.findData(mode if preset else "custom"))
        self.summary.setText(f"{name} · {self.fields['whisper'].currentText()} · {self.fields['kontextus'].currentText()}")

    def _cancel(self):
        self.timer.stop()
        if self.probe is not None:
            process = self.probe.process
            if process is not None and process.state() != process.ProcessState.NotRunning:
                process.finished.connect(self.probe.deleteLater)
            else:
                self.probe.deleteLater()
            self.probe.release()
            self.probe = None
            self.benchmark.setText(tr("Gépteszt"))
            self.result.hide()

    def _test(self):
        self.meter.clear()
        if self.probe is not None:
            self._cancel()
            return
        self.accept_profile.hide()
        self.result.show()
        owner = getattr(self.dialog.ctrl, "interpreter", None)
        if owner and owner.engine.running:
            self.result.setText(tr("A gépteszt előtt állítsd le az élő tolmácsolást."))
            return
        ready, voices = modellek.installed("felismeres"), modellek.installed("hang")
        missing = [tr(name) for name, ok in (("Tolmácsmotor", modellek.usable("motor")),
                   ("Whisper felismerő", ready), ("magyar hang", voices)) if not ok]
        if missing:
            if modellek.state("motor") == "regi":
                missing[0] = tr("Tolmácsmotor (frissítendő)")
            self.result.setText(tr("A gépteszthez szükséges: ") + ", ".join(missing) +
                                tr(". Pótlás: Összetevők → Minden elérhető telepítése, vagy Élő tolmács → AI-modellek."))
            return
        from .tolmacs.vezerlo import Vezerlo
        self.tested = "whisper-small" if "whisper-small" in ready else ready[0]
        self.memory = diagnosztika.free_memory_mb()
        self.probe = Vezerlo(self.dialog.ctrl)
        self.probe.measured.connect(self._measured)
        self.result.setText(tr("Helyi hangminta feldolgozása… A mikrofon és a hangszóró kikapcsolva marad."))
        self.benchmark.setText(tr("Megszakítás"))
        self.timer.start()
        self.probe.measure(self.tested, voices[0], profile=True)

    def _measured(self, sample):
        if self.probe is None:
            return
        error = self.probe.problem
        self._cancel()
        self.result.show()
        if not sample:
            self.result.setText(error or tr("A gépteszt nem sikerült vagy túllépte a kétperces időkeretet."))
            return
        self.recommendation = mode = diagnosztika.suggested_profile(self.tested, sample, self.memory)
        name = self.profile.itemText(self.profile.findData(mode))
        model = modellek.BY_KEY[PROFILES[mode]["whisper"]].title
        engine = "Qwen3 4B" if PROFILES[mode]["kontextus"] else "OPUS-MT"
        translation = (f"{sample['forditas']:.2f} mp" if "forditas" in sample else tr("nincs angol–magyar modell, kimaradt"))
        vram = f" · {sample['vram'] / 1024:.1f} GiB szabad VRAM" if sample.get("vram") else ""
        self.result.setText(
            f"A Kapocs ajánlata: {name} · {model} + {engine}\n"
            f"Mérés: {modellek.BY_KEY[self.tested].title} · {sample['eszkoz']} · {diagnosztika.available_cpus()} CPU-szál · "
            f"{self.memory / 1024:.1f} GiB szabad RAM{vram}\n"
            f"{sample['hossz']:.1f} mp hang felismerése: {sample['masodperc']:.2f} mp · "
            f"OPUS-MT: {translation} · Magyar hang: {sample['hangido']:.2f} mp\n"
            "A többi modell sebessége becslés. Az alkalmazás a fordítást külön profilra állítja. Véglegesítés: Mentés.")
        self.meter.feed({**{k: sample[k] for k in ("masodperc", "forditas", "hangido") if k in sample},
                         "profile": f"{name} · {model} + {engine}"})
        self.accept_profile.show()

    def _accept(self):
        self.profile.setCurrentIndex(self.profile.findData(self.recommendation))
        self.accept_profile.hide()

    def show_guide(self):
        guide = TranslationGuide(self.dialog)
        center_over(guide, self.dialog)
        guide.open()

    def opened(self, index):
        if index == self.dialog.TABS.index("translation"):
            self.scan()

    def scan(self):
        if not self.dialog.interpreter.isChecked():
            return

        def work():
            found = hangforras.programs(pipewire.nodes())
            try:
                self.listed.emit(found)
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True).start()

    def sources(self, found):
        for item in found:
            if self.source.findData(item.key) < 0:
                self.source.addItem(item.title, item.key)

    def mic(self, on):
        index = self.source.findData(hangforras.MIC)
        if on and index < 0:
            self.source.addItem(tr("Mikrofon"), hangforras.MIC)
        elif not on and index >= 0:
            if self.source.currentIndex() == index:
                self.source.setCurrentIndex(0)
            self.source.removeItem(index)

    def remove_cache(self):
        from .elemek import confirm
        if not confirm(self.dialog, tr("Törlöd a helyi videók gyorsítótárazott fordításait?"), center=None):
            return
        try:
            gyorsitotar.clear()
            self.clear.setText(tr("Gyorsítótár törölve"))
        except OSError:
            self.clear.setText(tr("A gyorsítótár törlése nem sikerült."))

    def values(self):
        result = {}
        for key, w in self.fields.items():
            if isinstance(w, QComboBox):
                result[key] = w.currentData()
            elif isinstance(w, QCheckBox):
                result[key] = w.isChecked()
            elif isinstance(w, QSpinBox):
                result[key] = w.value()
            else:
                result[key] = w.toPlainText().strip()
        return result

    def save(self):
        values = self.values()
        if values.get("profil") != self.initial.get("profil"):
            self.options["profil"] = values["profil"]
        for key, value in values.items():
            if key == "profil":
                continue
            if key in PROFILES["normal"]:
                if values["profil"] == "custom" and value != self.options.manual(key):
                    self.options[key] = value
            elif value != self.initial[key]:
                self.options[key] = value
        if values["forras"] != self.initial["forras"]:
            self.options["forrasnev"] = self.source.currentText() if values["forras"] else ""
        self.initial = values
        owner = getattr(self.dialog.ctrl, "interpreter", None)
        if owner is not None:
            if not self.dialog.interpreter.isChecked():
                owner.engine.stop()
                owner.lock()
                return
            if not values["mikrofon"] and getattr(owner.engine.follower, "key", None) == hangforras.MIC:
                owner.engine.stop()
            owner.engine.apply()
            if owner.window is not None:
                owner.window.reload_options()
