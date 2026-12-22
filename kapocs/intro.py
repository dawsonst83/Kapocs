"""🎬 Szétcsúszás: a Kapocs megnyitásakor az ablak képe vízszintes csíkokra tépve, szétcsúszva jelenik
meg, és kb. 5 mp alatt rángatózva összeáll (a Számtan V69-es intrója Qt-ra átírva).

A főablak tartalmáról egy pillanatképet készít, azt egy fedőréteg rajzolja ki csíkonként eltolva.
Kattintásra vagy billentyűre azonnal összeáll (és ez a kattintás nem nyom meg semmit a torz képen).
Gépi effekthang: recsegő, szaggatott zaj, mély „ejtés”, összeálláskor két csippanás – egy WAV-ba
generálva, és a pw-play / paplay / aplay játssza le (ha egyik sincs, csendben marad).
"""
import array
import math
import os
import random
import shutil
import subprocess
import tempfile
import threading
import time
import wave

from . import felulet
from PyQt6.QtCore import Qt, QTimer, QRectF, QElapsedTimer
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QWidget

DURATION = 5.0                  # ennyi mp alatt áll össze (a Számtanban BE = 5)
MAX_SHIFT = 340                 # a legnagyobb eltolás px-ben (scale = 340)
SEED_EVERY = 1.8                # ennyi mp-enként rendeződnek át a csíkok
LEVELS = (0.5, 0.12, 0.5, 0.9, 0.38, 0.05, 0.7, 0.5, 0.95, 0.25)   # a Számtan lépcsős táblája


def strength(t: float, duration: float = DURATION, rnd=random.random) -> float:
    """Az eltolás erőssége 0..~1,35 az indulás óta eltelt t mp-ben: egyenletesen, lassan csillapodik,
    néha visszarándul. t ≥ duration → 0."""
    q = t / duration
    if q >= 1:
        return 0.0
    e = math.pow(1 - q, 0.85)
    if rnd() < 0.04 * (1 - q):
        e *= 1.35
    return min(e, 1.35)


def make_strips(height: int, rnd: random.Random):
    """Csíkok: [(y, magasság, eltolás-szint -0,5..0,5)]. A Számtan zajszűrőjéhez hasonlóan
    változó (kb. 6–80 px) magasságú sávok, a lépcsős táblából vett szinttel."""
    strips, y = [], 0
    freq = 0.012 + rnd.random() * 0.05            # mint a baseFrequency: ritkább vagy sűrűbb csíkok
    while y < height:
        h = max(3, int(rnd.expovariate(freq * 1.6)))
        h = min(h, 90, height - y)
        strips.append((y, h, rnd.choice(LEVELS) - 0.5))
        y += h
    return strips


class Szetcsuszas(QWidget):
    """Fedőréteg a főablak fölött. Használat: Szetcsuszas.play(window, central, sound=True)."""

    def __init__(self, window, target, sound=True):
        super().__init__(window)
        self.target = target
        self.sound = sound
        self.pix = None
        self.strips = []
        self.e = 1.0
        self._rnd = random.Random()
        self._last_seed = -SEED_EVERY
        self._clock = QElapsedTimer()
        self._timer = QTimer(self, interval=16)
        self._timer.timeout.connect(self._tick)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setGeometry(target.geometry())
        window.installEventFilter(self)

    @classmethod
    def play(cls, window, target, sound=True):
        """Már látható ablakon indítja (a fedőréteg azonnal takar, a képet a következő körben fotózza)."""
        w = cls(window, target, sound)
        w.show()
        w.raise_()
        QTimer.singleShot(50, w._begin)                # az első kirajzolás után fotózza (ne üres hátteret)
        return w

    def _begin(self):
        if self.pix is None:
            self.hide()                                # a pillanatképen ne legyen rajta
            self.pix = self.target.grab()
            self.setGeometry(self.target.geometry())
            self.show()
            self.raise_()
            self.setFocus()
        self._clock.start()
        self._timer.start()
        if self.sound:
            play_sound()
        self.update()

    def _tick(self):
        t = self._clock.elapsed() * felulet.speed() / 1000
        if t - self._last_seed >= SEED_EVERY:
            self._last_seed = t
            self.strips = make_strips(self.height(), self._rnd)
        self.e = strength(t)
        if t >= DURATION:
            return self.finish(cut_sound=False)          # a végén a két csippanás még szóljon
        self.update()

    def finish(self, cut_sound=True):
        self._timer.stop()
        self.window().removeEventFilter(self)
        if cut_sound:
            stop_sound()
        self.hide()
        self.deleteLater()

    # --- rajzolás
    def paintEvent(self, e):
        p = QPainter(self)
        bg = self.palette().color(self.backgroundRole())
        p.fillRect(self.rect(), bg)
        if self.pix is None:
            return
        if not self.strips:
            self.strips = make_strips(self.height(), self._rnd)
        dpr = self.pix.devicePixelRatio() or 1.0
        w = self.width()
        shift = self.e * MAX_SHIFT
        for y, h, lvl in self.strips:
            dx = lvl * 2 * shift
            p.drawPixmap(QRectF(dx, y, w, h), self.pix, QRectF(0, y * dpr, w * dpr, h * dpr))
        p.end()

    # --- azonnali összeállás
    def mousePressEvent(self, e):
        e.accept()
        self.finish()

    def mouseReleaseEvent(self, e):
        e.accept()

    def keyPressEvent(self, e):
        e.accept()
        self.finish()

    def eventFilter(self, obj, ev):
        if ev.type() == ev.Type.Resize and self.isVisible():
            self.setGeometry(self.target.geometry())
            if self.pix is not None:                   # pl. a KWin közben maximalizálta: új kép, új csíkok
                self.hide()
                self.pix = self.target.grab()
                self.strips = make_strips(self.height(), self._rnd)
                self.show()
                self.raise_()
        return False


# ---------------------------------------------------------------- hang
_proc = None
_proc_lock = threading.Lock()
_stopped = threading.Event()
SR = 22050


def _sound_samples(ki=0.0, be=DURATION, sr=SR, rnd=None):
    """A Számtan scHang()-ja mintánként: szaggatott, sávszűrt zaj + mély ejtés + két csippanás. → float lista."""
    rnd = rnd or random.Random()
    t0 = 0.02
    total = ki + be + 0.2
    n = int(sr * (total + t0))
    out = [0.0] * n

    # 1) lépcsős zaj (50 mintánként új érték), sávszűrő 300 → 4000 → 500 Hz, szaggatott hangerő
    gates, tt = [], t0
    while tt < t0 + ki + be * 0.7:
        p = (tt - t0) / (ki + be * 0.7)
        on = 0.02 + rnd.random() * 0.07
        g = (0.08 + rnd.random() * 0.25) * ((0.4 + p) if tt - t0 < ki else (1.4 - p))
        gates.append((tt, tt + on, g))
        tt += on + 0.01 + rnd.random() * 0.05
    gi, v, k = 0, 0.0, 0
    x1 = x2 = y1 = y2 = 0.0
    q = 2.0
    for i in range(n):
        s = i / sr
        if k <= 0:
            v, k = rnd.random() * 2 - 1, int(rnd.random() * 50 * sr / 44100) + 1
        k -= 1
        while gi < len(gates) and s >= gates[gi][1]:
            gi += 1
        g = gates[gi][2] if gi < len(gates) and gates[gi][0] <= s else 0.0
        # sávszűrő frekvenciája (exponenciális rámpák)
        if s < t0:
            f = 300.0
        elif s < t0 + ki + 0.01:
            f = 300.0 * (4000 / 300) ** ((s - t0) / (ki + 0.01))
        else:
            f = 4000.0 * (500 / 4000) ** min(1.0, (s - t0 - ki - 0.01) / max(0.01, be - 0.01))
        w0 = 2 * math.pi * f / sr
        alpha = math.sin(w0) / (2 * q)
        a0 = 1 + alpha
        b0, b2 = alpha / a0, -alpha / a0
        a1, a2 = -2 * math.cos(w0) / a0, (1 - alpha) / a0
        y = b0 * v + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, v, y1, y
        out[i] += y * g

    # 2) mély „ejtés”: 160 → 40 Hz szinusz (megnyitáskor ki = 0, tehát rögtön az elején)
    ds = t0 + max(0.0, ki - 0.15)
    ph = 0.0
    for i in range(int(ds * sr), min(n, int((t0 + ki + 0.75) * sr))):
        s = i / sr
        f = 160 * (40 / 160) ** min(1.0, max(0.0, (s - ds) / (ki + 0.6 - (ds - t0))))
        ph += 2 * math.pi * f / sr
        if s < t0 + ki:
            a = 0.0001 * (0.45 / 0.0001) ** min(1.0, (s - ds) / max(0.01, t0 + ki - ds))
        else:
            a = 0.45 * (0.0001 / 0.45) ** min(1.0, (s - t0 - ki) / 0.7)
        out[i] += math.sin(ph) * a

    # 3) két csippanás a végén (880 és 1320 Hz, négyszög)
    for f, st in ((880, ki + be - 0.12), (1320, ki + be - 0.04)):
        s0 = t0 + st
        for i in range(int(s0 * sr), min(n, int((s0 + 0.13) * sr))):
            d = i / sr - s0
            a = 0.07 * (d / 0.01) if d < 0.01 else 0.07 * (0.0001 / 0.07) ** min(1.0, (d - 0.01) / 0.1)
            out[i] += (1.0 if math.sin(2 * math.pi * f * d) >= 0 else -1.0) * a
    return [x * 0.5 for x in out]                    # fő hangerő (out.gain = .5)


def write_wav(path, samples, sr=SR):
    data = array.array("h", (int(max(-1.0, min(1.0, x)) * 32000) for x in samples))
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(data.tobytes())


def player():
    for cmd in ("pw-play", "paplay", "aplay"):
        exe = shutil.which(cmd)
        if exe:
            return [exe] if cmd != "aplay" else [exe, "-q"]
    return None


def play_sound():
    """Háttérszálon legenerálja (minden indításkor kicsit más, mint a Számtanban), aztán lejátssza."""
    cmd = player()
    if not cmd:
        return
    _stopped.clear()

    def work():
        global _proc
        path = ""
        try:
            fd, path = tempfile.mkstemp(prefix="kapocs-intro-", suffix=".wav")
            os.close(fd)
            write_wav(path, _sound_samples())
            with _proc_lock:                           # a kattintás (stop_sound) ne csússzon közé
                if _stopped.is_set():                  # közben rákattintott: már ne szóljon
                    return
                p = subprocess.Popen(cmd + [path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                _proc = p
            p.wait(timeout=DURATION + 5)               # a végéig (vagy amíg le nem állítják)
        except Exception:                              # noqa: BLE001
            pass
        finally:
            if path:
                try:
                    os.remove(path)                    # ne maradjon a /tmp-ben
                except OSError:
                    pass
    threading.Thread(target=work, daemon=True).start()


def stop_sound():
    _stopped.set()
    with _proc_lock:
        p = _proc
    if p is not None and p.poll() is None:
        try:
            p.terminate()
        except OSError:
            pass
