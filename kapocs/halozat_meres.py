"""Kézi, korlátozott adatforgalmú HTTPS-próba."""
import http.client
import os
import statistics
import time

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal, pyqtSlot
from PyQt6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget


def measure(progress):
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
            if time.monotonic() > deadline:
                raise TimeoutError
        if count > limit or (payload is None and count != size):
            raise ValueError("Eltérő válaszméret")
        return max(0.000001, time.monotonic() - start)

    try:
        request(0)
        samples = [request(0) * 1000 for _ in range(7)]
        latency = statistics.median(samples)
        jitter = statistics.mean(abs(a-b) for a, b in zip(samples, samples[1:]))
        line = f"HTTPS-válaszidő: {latency:.1f} ms · Ingadozás: {jitter:.1f} ms"
        progress(line + "\nLetöltés mérése…")
        down = 80 / sum(request(5000000) for _ in range(2))
        line += f"\nLetöltés: {down:.1f} Mbit/s"
        progress(line + " · Feltöltés mérése…")
        data = os.urandom(1000000)
        up = 16 / sum(request(0, data) for _ in range(2))
        quality = ("Alacsony késleltetés" if latency < 60 and jitter < 15 else
                   "Nagy vagy ingadozó késleltetés" if latency > 150 or jitter > 40 else "Közepes késleltetés")
        return line + f" · Feltöltés: {up:.1f} Mbit/s\n{quality}. A rövid próba tájékoztató jellegű."
    finally:
        conn.close()


class Signals(QObject):
    status = pyqtSignal(str)
    done = pyqtSignal(str)


class SpeedProbe(QRunnable):
    def __init__(self):
        super().__init__()
        self.signals = Signals()

    def run(self):
        try:
            result = measure(self.signals.status.emit)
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
        for widget in (self.button, note, self.result):
            layout.addWidget(widget)

    def begin(self):
        self.button.setEnabled(False)
        self.result.show()
        self.result.setText("HTTPS-válaszidő mérése…")
        job = SpeedProbe()
        job.signals.status.connect(self.result.setText)
        job.signals.done.connect(self.finish)
        QThreadPool.globalInstance().start(job)

    @pyqtSlot(str)
    def finish(self, text):
        self.result.setText(text)
        self.button.setEnabled(True)
