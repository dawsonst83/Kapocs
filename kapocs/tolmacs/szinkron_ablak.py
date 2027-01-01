"""Videós szinkron szerkesztése. A számítás a Tolmács saját környezetében fut."""
import json
from pathlib import Path

from PyQt6.QtCore import QProcess, QTemporaryFile, Qt
from PyQt6.QtWidgets import (QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout,
                             QHeaderView, QLabel, QPushButton, QSpinBox, QTableWidget,
                             QTableWidgetItem, QVBoxLayout)

from . import modellek
from ..nyelv import tr


class Studio(QDialog):
    def __init__(self, parent, options, path, subtitle, audio):
        super().__init__(parent)
        self.setWindowTitle(tr("Magyar szinkron") + " – " + Path(path).name)
        self.resize(880, 580)
        self.options, self.path = options, path
        self.source = dict(video=path, felirat=subtitle, hangsav=audio, nyelv=options["nyelv"],
                           eszkoz=options["eszkoz"], whisper=str(modellek.folder(options["whisper"])),
                           forditok=modellek.translators())
        self.temp = self.process = None
        self.player = QProcess(self)
        self.player.setStandardOutputFile(QProcess.nullDevice())
        self.player.setStandardErrorFile(QProcess.nullDevice())
        self.player.errorOccurred.connect(lambda _: self.status.setText(tr("Az mpv nem indult el.")))
        layout = QVBoxLayout(self)
        note = QLabel("A beszélők csoportosítása becslés. Elemzés után dupla kattintással javíthatod a "
                      "beszélő számát, a szöveget és a beszédhez igazított időket. Az üres sor kimarad.")
        note.setWordWrap(True)
        layout.addWidget(note)
        top = QHBoxLayout()
        layout.addLayout(top)
        top.addWidget(QLabel("Beszélők száma"))
        self.count = QSpinBox()
        self.count.setRange(1, 8)
        self.count.setValue(2)
        top.addWidget(self.count)
        self.analyze = QPushButton("Elemzés és fordítás")
        self.analyze.setAutoDefault(False)
        self.analyze.clicked.connect(self.begin)
        top.addWidget(self.analyze)
        top.addStretch()
        grid = QGridLayout()
        layout.addLayout(grid)
        self.boxes = []
        keys = modellek.installed("hang")
        if options["hang"] in keys:
            keys.insert(0, keys.pop(keys.index(options["hang"])))
        for i in range(8):
            box = QComboBox()
            for key in keys:
                box.addItem(f"{i+1}. – " + modellek.BY_KEY[key].title, str(modellek.folder(key) / "hang.onnx"))
            box.setCurrentIndex(i % len(keys))
            grid.addWidget(box, i // 4, i % 4)
            self.boxes.append(box)
        if len(keys) == 1:
            note.setText(tr(note.text()) + " " + tr("Csak egy hang van telepítve. További hangokat a modellkezelőből választhatsz."))
        self.count.valueChanged.connect(self.show_voices)
        self.show_voices()
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([tr(t) for t in ("Kezdet (mp)", "Vég (mp)", "Beszélő", "Magyar szöveg")])
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)
        self.status = QLabel("A hangok a Tolmács modellkezelőjében bővíthetők. Az export csak a magyar beszédet tartalmazza.")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        bottom = QHBoxLayout()
        layout.addLayout(bottom)
        self.preview = QPushButton("Kijelölt sor meghallgatása")
        self.save = QPushButton("Magyar WAV mentése…")
        self.preview.clicked.connect(lambda: self.export(True))
        self.save.clicked.connect(lambda: self.export(False))
        close = QPushButton("Bezárás")
        close.clicked.connect(self.reject)
        for button in (self.preview, self.save, close):
            button.setAutoDefault(False)
            bottom.addWidget(button)
        self.busy(False)

    def show_voices(self):
        for i, box in enumerate(self.boxes):
            box.setVisible(i < self.count.value())

    def busy(self, active):
        for item in [self.table, self.count, *self.boxes]:
            item.setEnabled(not active)
        self.analyze.setEnabled(not active and not self.table.rowCount())
        for button in (self.preview, self.save):
            button.setEnabled(not active and bool(self.table.rowCount()))

    def begin(self):
        self.start(dict(self.source, count=self.count.value()))

    def export(self, preview):
        rows = []
        for i in range(self.table.rowCount()):
            if preview and self.table.currentRow() != i:
                continue
            a, b, who, text = [self.table.item(i, j).text().strip() for j in range(4)]
            if not text:
                continue
            try:
                a, b, who = float(a.replace(",", ".")), float(b.replace(",", ".")), int(who)
                if not (0 <= a < b <= 86400 and 1 <= who <= self.count.value()):
                    raise ValueError
            except ValueError:
                self.status.setText(tr(f"Hibás idő vagy beszélő a(z) {i+1}. sorban."))
                return
            rows.append([0 if preview else a, b-a if preview else b, text, who])
        if not rows:
            self.status.setText(tr("Válassz ki egy nem üres sort."))
            return
        target = ""
        if not preview:
            target, _ = QFileDialog.getSaveFileName(self, tr("Új magyar hangsáv"), str(Path(self.path).with_suffix(".hu.wav")),
                                                    "WAV (*.wav)", options=QFileDialog.Option.DontConfirmOverwrite)
            if not target or not self.isVisible():
                return
            if not target.lower().endswith(".wav"):
                target += ".wav"
            if Path(target).exists():
                self.status.setText(tr("Ilyen fájl már van. Válassz új nevet."))
                return
        self.cleanup()
        self.target = target
        self.temp = QTemporaryFile(target + ".XXXXXX") if target else QTemporaryFile()
        if not self.temp.open():
            self.status.setText(tr("Nem hozható létre az ideiglenes hangfájl."))
            return
        self.temp.close()
        self.start(dict(rows=rows, output=self.temp.fileName(), duration=0 if preview else self.duration,
                        voices=[box.currentData() for box in self.boxes], sebesseg=self.options["sebesseg"]/100,
                        hangero=self.options["magyar"]/100))

    def start(self, job):
        self.busy(True)
        self.status.setText(tr("Feldolgozás…"))
        self.result = {}
        p = self.process = QProcess(self)
        p.setStandardErrorFile(QProcess.nullDevice())
        p.readyReadStandardOutput.connect(self.read)
        p.finished.connect(lambda code, status: self.finish(code))
        p.errorOccurred.connect(lambda e: self.finish(1) if e == QProcess.ProcessError.FailedToStart else None)
        p.start(modellek.python(), ["-I", "-B", str(Path(__file__).with_name("szinkron_export.py"))])
        p.write(json.dumps(job).encode() + b"\n")
        p.closeWriteChannel()

    def read(self):
        while self.process and self.process.canReadLine():
            try:
                data = json.loads(bytes(self.process.readLine()))
            except ValueError:
                continue
            if "progress" in data:
                self.status.setText(tr(f"Feldolgozva: {data['progress']} sor"))
            else:
                self.result = data

    def finish(self, code):
        if not self.process:
            return
        self.read()
        self.process.deleteLater()
        self.process = None
        data = self.result
        if code or not data:
            self.cleanup()
            self.status.setText(tr(data.get("error", "A feldolgozás sikertelen. Ellenőrizd a Tolmács motorját és a modelleket.")))
        elif "rows" in data:
            self.duration = data["duration"]
            self.table.setRowCount(len(data["rows"]))
            for i, (a, b, text, who) in enumerate(data["rows"]):
                for j, value in enumerate((a, b, who, text)):
                    self.table.setItem(i, j, QTableWidgetItem(str(value)))
            self.table.setCurrentCell(0, 3)
            self.status.setText(tr("Ellenőrizd a beszélők számait és a hangokat. Az időzítés a hangot követi."))
        elif data.get("done"):
            warning = " " + tr(f"{data['late']} sor túlnyúlik az időkeretén.") if data["late"] else ""
            if self.target:
                if self.temp.rename(self.target):
                    self.temp.setAutoRemove(False)
                    self.status.setText(tr("Elmentve") + ": " + self.target + warning)
                else:
                    self.status.setText(tr("A mentés sikertelen. Válassz másik nevet vagy mappát."))
                self.cleanup()
            else:
                self.player.start("mpv", ["--no-config", "--no-video", self.temp.fileName()])
                self.status.setText(tr("Előhallgatás") + warning)
        self.busy(False)

    def cleanup(self):
        if self.player.state() != QProcess.ProcessState.NotRunning:
            self.player.kill()
            self.player.waitForFinished(1000)
        if self.temp:
            if self.temp.autoRemove():
                self.temp.remove()
            self.temp = None

    def done(self, result):
        if self.process:
            proc, self.process = self.process, None
            proc.kill()
            proc.waitForFinished(1500)
        self.cleanup()
        super().done(result)
