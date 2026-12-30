"""Az eredeti és a magyar hang keverése: fokozatos halkítás és a felolvasás lejátszása. Qt nélkül."""
import fcntl
import subprocess
import threading
import time

from .pipewire import play_command

STEPS, FADE = 8, 0.24                        # ennyi lépésben, ennyi idő alatt halkul


class Ducker:
    """A magyar hang alatt lehalkítja az eredetit. set_volume: függvény, 0–1 közötti hangerővel; háttérszálról hívja."""

    def __init__(self, set_volume, low=0.25, high=1.0, hold=0.7):
        self.set_volume, self.low, self.high, self.hold = set_volume, low, high, hold
        self.level, self.target, self.until, self.over = high, high, 0.0, False
        self.wake = threading.Condition()
        self.thread = threading.Thread(target=self._work, name="kapocs-tolmacs-halkitas", daemon=True)
        self.thread.start()

    def speaking(self, on):
        """Két mondat között `hold` ideig halk marad, hogy ne pumpáljon."""
        with self.wake:
            if on:
                self.target, self.until = self.low, 0.0
            elif self.target != self.high:
                self.until = time.monotonic() + self.hold
            self.wake.notify()

    def levels(self, low, high=1.0):
        with self.wake:
            quiet = self.target != self.high
            self.low, self.high = low, high
            self.target = low if quiet else high
            self.wake.notify()

    def _work(self):
        while True:
            with self.wake:
                if self.over:
                    return
                if self.until and time.monotonic() >= self.until:
                    self.target, self.until = self.high, 0.0
                gap = self.target - self.level
                if abs(gap) < 0.002:
                    self.wake.wait(max(0.01, self.until - time.monotonic()) if self.until else None)
                    continue
                step = (self.high - self.low or 1.0) / STEPS
                self.level = self.target if abs(gap) <= abs(step) else self.level + abs(step) * (1 if gap > 0 else -1)
                level = self.level
            started = time.monotonic()
            self.set_volume(level)
            time.sleep(max(0.0, FADE / STEPS - (time.monotonic() - started)))

    def close(self):
        """Leállítja a szálat, és az eredeti hangerőt adja vissza."""
        with self.wake:
            self.over = True
            self.wake.notify()
        if self.thread is not threading.current_thread():
            self.thread.join(2)
        if self.level != 1.0:
            self.set_volume(1.0)
            self.level = 1.0


class Speaker:
    """Egy-egy kész mondat lejátszása. Mondatonként külön pw-cat: megszakítható, és a vége pontosan tudható.
    A hangot kis adagokban kapja, így szünetnél a mondat közepén is megáll, és onnan folytatja."""
    CHUNK = 4096

    def __init__(self, target=""):
        self.target, self.process, self.lock, self.cancelled = target, None, threading.Lock(), 0
        self.free = threading.Event()
        self.free.set()

    def play(self, sound, rate) -> bool:
        """Megvárja a végét. Hamis, ha közben megszakították."""
        with self.lock:
            turn = self.cancelled
            process = self.process = subprocess.Popen(play_command(rate, self.target), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                                      stderr=subprocess.DEVNULL, bufsize=0)
        try:
            fcntl.fcntl(process.stdin, fcntl.F_SETPIPE_SZ, self.CHUNK)       # a csőben ne várjon másodpercnyi hang
        except OSError:
            pass
        try:
            for at in range(0, len(sound), self.CHUNK):
                self.free.wait()
                if turn != self.cancelled:
                    break
                process.stdin.write(sound[at:at + self.CHUNK])
        except OSError:                                  # megszakították
            pass
        try:
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(5)
        except subprocess.TimeoutExpired:                # nem jut kimenethez (nincs hangszóró): a sor ne álljon meg
            process.kill()
            process.wait()
        return turn == self.cancelled

    def hold(self, on):
        """Szünet: a megkezdett mondat ott folytatódik, ahol megállt."""
        (self.free.clear if on else self.free.set)()

    def stop(self):
        with self.lock:
            self.cancelled += 1
            self.free.set()
            if self.process is not None and self.process.poll() is None:
                self.process.terminate()
