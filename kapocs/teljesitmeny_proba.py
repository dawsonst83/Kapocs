"""Csak kézi indításra futó mérés a Kapocs főfolyamatában."""
from pathlib import Path
from statistics import mean
from time import monotonic, process_time

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QPushButton

from .extrak import ButtonLift, Glow
from .nyelv import tr


def rss():
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) / 1024
    raise OSError("VmRSS")


class Measurement:
    def __init__(self, dialog):
        self.dialog = dialog
        self.button = QPushButton("Kapocs")
        self.button.resize(144, 40)
        self.glow = Glow(self.button, compact=True)
        self.glow.setGeometry(self.button.rect())
        self.effect = ButtonLift(self.button)
        self.button.setGraphicsEffect(self.effect)
        self.timer = QTimer(dialog)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.sample)
        self.memory = []
        self.frames = []
        self.delays = []
        self.start = self.last = monotonic()
        self.cpu = process_time()
        self.timer.start()

    def stop(self):
        self.timer.stop()
        self.timer.deleteLater()
        self.button.deleteLater()

    def sample(self):
        now = monotonic()
        elapsed = now - self.start
        self.delays.append(max(0, now - self.last - 1))
        self.last = now
        try:
            self.memory.append(rss())
        except OSError:
            self.memory.clear()
        if 20 <= elapsed < 40:
            begin = monotonic()
            for step in range(10):
                self.effect.frame(step / 9)
                self.glow.update()
                self.button.grab()
            self.frames.append((monotonic() - begin) * 100)
        cpu = (process_time() - self.cpu) * 100 / elapsed
        d = self.dialog
        d.progress.setValue(min(60, int(elapsed)))
        mem = f"   ·   {self.memory[-1]:.1f} MiB" if self.memory else ""
        d.status.setText(f"{int(elapsed)} / 60 mp   ·   CPU {cpu:.1f}%{mem}")
        if elapsed < 60:
            return
        d.row("CPU", "Mérés", f"{cpu:.2f}% átlag egy logikai maghoz viszonyítva. Csak a főfolyamat.")
        if len(self.memory) >= 20:
            diff = mean(self.memory[-10:]) - mean(self.memory[:10])
            growing = diff > 20 and mean(self.memory[-10:]) > mean(self.memory[-20:-10])
            d.row("Memória", "Figyelem" if growing else "Mérés",
                  tr(f"Csúcs {max(self.memory):.1f} MiB, változás {diff:+.1f} MiB az első és utolsó tíz minta között. ")
                  + (tr("Ismételd meg nyugalomban. A növekedés önmagában nem bizonyít szivárgást.") if growing else ""))
        else:
            d.row("Memória", "Figyelem", "Kevés minta vagy nem olvasható a folyamatmemória.")
        lag = max(self.delays) * 1000
        d.row("Válaszidő", "Figyelem" if lag > 250 else "Mérés",
              f"Az egy másodperces időzítő legnagyobb késése {lag:.0f} ms.")
        if self.frames:
            ms = mean(self.frames)
            d.row("Emelés és fényperem", "Figyelem" if ms > 16.7 else "Mérés",
                  f"{ms:.2f} ms/kép egy próbagombon, {len(self.frames)*10} kép alapján. "
                  "Ez a rajzolási idő, a kijelző frissítését nem méri.")
        else:
            d.row("Emelés és fényperem", "Figyelem", "A mérés közben szünetelt a program.")
        d.complete()
