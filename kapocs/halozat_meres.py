"""Kézi, korlátozott adatforgalmú HTTPS-próba."""
import http.client
import os
import statistics
import time

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal, pyqtSlot
from PyQt6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget


def measure(progress, report=None):
    conn = http.client.HTTPSConnection("speed.cloudflare.com", timeout=10)
    deadline = time.monotonic() + 50

    def request(size, payload=None):
        if time.monotonic() > deadline:
            raise TimeoutError
        path = "/__up" if payload is not None else f"/__down?bytes={size}"
        start = time.monotonic()
        conn.request("POST" if payload is not None else "GET", path, payload,
                     {"Cache-Control": "no-store", "Content-Type": "application/octet-stream"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"HTTP {response.status}")
        limit = size if payload is None else 4096
        count = 0
        while count <= limit:
            block = response.read(min(65536, limit + 1 - count))
            if not block:
                break
            count += len(block)
            if report and size and count % 524288 == 0:
                report({"down": count * 8e-6 / max(.000001, time.monotonic() - start)})
            if time.monotonic() > deadline:
                raise TimeoutError
        if count > limit or (payload is None and count != size):
            raise ValueError("Eltérő válaszméret")
        elapsed = max(0.000001, time.monotonic() - start)
        if report and payload is not None:
            report({"up": len(payload) * 8e-6 / elapsed})
        return elapsed

    try:
        request(0)
        samples = [request(0) * 1000 for _ in range(7)]
        latency = statistics.median(samples)
        jitter = statistics.mean(abs(a-b) for a, b in zip(samples, samples[1:]))
        if report:
            report({"latency": latency, "jitter": jitter})
        line = f"HTTPS-válaszidő: {latency:.1f} ms · Ingadozás: {jitter:.1f} ms"
        progress(line + "\nLetöltés mérése…")
        down = 80 / sum(request(5000000) for _ in range(2))
        if report:
            report({"down": down})
        line += f"\nLetöltés: {down:.1f} Mbit/s"
        progress(line + " · Feltöltés mérése…")
        data = os.urandom(1000000)
        up = 16 / sum(request(0, data) for _ in range(2))
        if report:
            report({"up": up})
        quality = ("Alacsony késleltetés" if latency < 60 and jitter < 15 else
                   "Nagy vagy ingadozó késleltetés" if latency > 150 or jitter > 40 else "Közepes késleltetés")
        return line + f" · Feltöltés: {up:.1f} Mbit/s\n{quality}. A rövid próba tájékoztató jellegű."
    finally:
        conn.close()


class Signals(QObject):
    reading = pyqtSignal(dict)
    status = pyqtSignal(str)
    done = pyqtSignal(str)


class SpeedProbe(QRunnable):
    def __init__(self):
        super().__init__()
        self.signals = Signals()

    def run(self):
        try:
            result = measure(self.signals.status.emit, self.signals.reading.emit)
        except (OSError, ValueError, http.client.HTTPException) as error:
            result = f"A mérés nem fejeződött be ({type(error).__name__}). Ellenőrizd a kapcsolatot."
        except Exception:
            result = "Sikertelen mérés. Próbáld újra."
        self.signals.done.emit(result)


class SpeedTest(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        note = QLabel("Cloudflare · Mérésenként 10 MB letöltés és 2 MB véletlen tesztadat feltöltése, "
                      "a protokollforgalmon felül. A szolgáltató látja a nyilvános IP-címedet.")
        note.setWordWrap(True)
        self.button = QPushButton("Internetsebesség mérése")
        self.button.setAutoDefault(False)
        self.button.clicked.connect(self.begin)
        self.result = QLabel()
        self.result.setWordWrap(True)
        self.result.hide()
        from .merokartya import Meter
        self.meter = Meter("network")
        for widget in (self.button, note, self.meter, self.result):
            layout.addWidget(widget)

    def begin(self):
        self.button.setEnabled(False)
        self.result.show()
        self.result.setText("HTTPS-válaszidő mérése…")
        self.meter.clear()
        job = SpeedProbe()
        job.signals.reading.connect(self.meter.feed)
        job.signals.status.connect(self.result.setText)
        job.signals.done.connect(self.finish)
        QThreadPool.globalInstance().start(job)

    @pyqtSlot(str)
    def finish(self, text):
        if "up" not in self.meter.data:
            self.meter.clear()
        self.result.setText(text)
        self.button.setEnabled(True)
