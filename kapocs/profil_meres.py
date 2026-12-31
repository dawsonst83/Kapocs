"""Rövid helyi próba az általános Kapocs-profil kiválasztásához."""
import os
import statistics
import tempfile
import time
from pathlib import Path

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal, pyqtSlot
from PyQt6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget


def recommend(cpu, free, refresh, gpu, disk, battery, process):
    """Irányadó határok: százalék, GiB, ms, százalék, MiB/s, telep, egy mag százaléka."""
    if battery:
        return "auto", "A gép akkumulátorról működik. Így most Eco, hálózatról Normál módot használ."
    for condition, reason in (
        (free < 1.5, "Kevés a szabad memória."),
        (cpu >= 80, "Magas a processzor terhelése."),
        (process >= 70, "A Kapocs főfolyamata erősen terheli a processzort."),
        (gpu is not None and gpu >= 90, "Magas a grafikus terhelés."),
        (refresh >= 200, "A gépadatok lekérése lassú."),
    ):
        if condition:
            return "eco", reason + " Az 5 másodperces frissítés csökkenti a terhelést."
    if (free >= 6 and cpu < 35 and process < 25 and refresh < 40
            and gpu is not None and gpu < 50 and disk is not None and disk >= 40):
        return "ultra", "Gyors az adatlekérés, alacsony a terhelés és elegendő a szabad memória."
    if gpu is None or disk is None:
        return "normal", "Néhány adat nem mérhető. A 2 másodperces frissítés óvatos választás."
    return "normal", "A mért tartalék alapján 2 másodperces frissítést és a rejtett webkártyák szüneteltetését javaslom."


def write_speed():
    try:
        folder = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "kapocs"
        folder.mkdir(parents=True, exist_ok=True)
        block = os.urandom(1024 * 1024)
        with tempfile.TemporaryFile(dir=folder) as target:
            start = time.monotonic()
            for _ in range(8):
                target.write(block)
            target.flush()
            os.fsync(target.fileno())
            return 8 / max(time.monotonic() - start, 1e-6)
    except OSError:
        return None


def measure(report=None):
    from . import profil, rendszer
    cpu, gpu = rendszer.CpuMeter(), rendszer.GpuMeter()
    cpu.sample()
    loads, graphics, durations = [], [], []
    start, work = time.monotonic(), time.process_time()
    for _ in range(5):
        time.sleep(0.4)
        tick = time.monotonic()
        usage = cpu.sample()
        total, used, _ = rendszer.memory()
        load = gpu.sample().get("load")
        if report:
            report({"cpu": usage, "gpu": load, "ram": used * 100 / total if total else None})
        durations.append(1000 * (time.monotonic() - tick))
        if usage is not None:
            loads.append(usage)
        if load is not None:
            graphics.append(load)
    process = 100 * (time.process_time() - work) / (time.monotonic() - start)
    if not loads or not total:
        return "", "A processzor vagy a memória adatai nem olvashatók."
    cpu = statistics.mean(loads)
    gpu_load = statistics.mean(graphics) if graphics else None
    refresh = statistics.median(durations)
    disk = write_speed()
    if report:
        report({"cpu": cpu, "gpu": gpu_load, "disk": disk})
    free = (total - used) / 2**30
    battery = profil.battery()
    mode, why = recommend(cpu, free, refresh, gpu_load, disk, battery, process)
    speed = "nem mérhető" if disk is None else f"{disk:.0f} MiB/s"
    graphics_text = "nem mérhető" if gpu_load is None else f"{gpu_load:.0f}%"
    source = "Akkumulátor" if battery else "Hálózat / nincs merülés"
    return mode, (f"{source} · Javaslat: {profil.PROFILES[mode]}\n{why}\n"
                  f"{rendszer.cpu_model()} · CPU-terhelés {cpu:.0f}% · RAM {free:.1f} / {total / 2**30:.1f} GiB szabad\n"
                  f"{gpu.name or 'GPU'} · terhelés {graphics_text} · Próbaírás {speed}\n"
                  f"Kapocs főfolyamat: egy CPU-mag {process:.1f}%-a · Adatlekérés {refresh:.1f} ms")


class Signals(QObject):
    reading = pyqtSignal(dict)
    done = pyqtSignal(str, str)


class Probe(QRunnable):
    def __init__(self):
        super().__init__()
        self.signals = Signals()

    def run(self):
        try:
            result = measure(self.signals.reading.emit)
        except Exception as error:
            result = "", f"A mérés sikertelen ({type(error).__name__}). Próbáld újra."
        self.signals.done.emit(*result)


class ProfileTest(QWidget):
    def __init__(self, combo):
        super().__init__()
        self.combo = combo
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.start = QPushButton("Gép teljesítményének mérése")
        self.result = QLabel("Rövid helyi próba 8 MiB ideiglenes írással a gyorsítótárban. A szokásos programjaid mellett mérj.")
        self.result.setWordWrap(True)
        self.previous = {}
        self.comparison = QLabel()
        self.comparison.setWordWrap(True)
        self.comparison.hide()
        self.apply = QPushButton("Javasolt beállítások alkalmazása")
        self.apply.hide()
        for button in (self.start, self.apply):
            button.setAutoDefault(False)
        from .merokartya import Meter
        self.meter = Meter("system")
        for widget in (self.start, self.meter, self.result, self.apply, self.comparison):
            layout.addWidget(widget)
        self.start.clicked.connect(self.begin)
        self.apply.clicked.connect(self.accept)

    def begin(self):
        self.start.setEnabled(False)
        self.comparison.hide()
        self.apply.hide()
        self.result.setText("A gép terhelésének és a Kapocs adatlekérési idejének mérése…")
        self.meter.clear()
        probe = Probe()
        probe.signals.reading.connect(self.meter.feed)
        probe.signals.done.connect(self.finish)
        QThreadPool.globalInstance().start(probe)

    @pyqtSlot(str, str)
    def finish(self, mode, text):
        if not mode:
            self.meter.clear()
        self.mode = mode
        self.result.setText(text)
        if mode:
            # Az automatikus ajánlás kizárólag merülő akkumulátornál születik.
            battery = mode == "auto"
            self.previous[battery] = text
            if len(self.previous) < 2:
                self.comparison.hide()
            else:
                self.comparison.setText("Összehasonlítás · korábbi mérés\n" + self.previous[not battery])
                self.comparison.show()
        self.apply.setVisible(bool(mode))
        self.start.setEnabled(True)

    def accept(self):
        self.combo.setCurrentIndex(self.combo.findData(self.mode))
        self.apply.hide()
        self.result.setText(self.result.text() + "\nA kiválasztott profilt a Mentés gombbal véglegesítheted.")
