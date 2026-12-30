"""Beszéd érzékelése (Silero VAD) és a hang beszédszakaszokra bontása.

A darabolónak nem kell külső csomag; a valószínűséget adó modell a faster-whisperrel érkezik."""
from collections import deque
from dataclasses import dataclass, field

RATE = 16000
FRAME = 512                                  # a Silero VAD ennyi mintát kér egyszerre (32 ms)
STEP = FRAME / RATE


@dataclass
class Piece:
    """Egy felismerésre váró beszédszakasz."""
    start: float
    end: float
    frames: list
    forced: bool = False                     # szünet nélkül kellett elvágni: a következő átfedi


@dataclass
class Slicer:
    """A hangkockákból és a beszéd valószínűségéből beszédszakaszokat állít össze, lehetőleg szünetnél vágva."""
    silence: float = 0.5                     # ennyi csend zárja le a beszédet
    soft: float = 5.0                        # e fölött már egy rövidebb szünet is elég
    hard: float = 8.0                        # ennél hosszabb darab nem lesz
    overlap: float = 0.4                     # szünet nélküli vágásnál ennyi kerül a következőbe is
    before: float = 0.3                      # a beszéd kezdete előtti hang
    least: float = 0.25                      # ennél rövidebb zörej nem beszéd
    on: float = 0.5
    off: float = 0.35
    at: float = 0.0                          # az eddig kapott hang hossza
    frames: list = field(default_factory=list)
    chances: list = field(default_factory=list)
    speaking: bool = False
    quiet: int = 0
    waiting: deque = field(default_factory=deque)

    def add(self, frame, chance) -> list:
        """Egy hangkocka; az ezzel elkészült szakaszokat adja vissza."""
        self.at += STEP
        if not self.speaking:
            self.waiting.append((frame, chance))
            while len(self.waiting) > max(3, round(self.before / STEP) + 3):
                self.waiting.popleft()
            if len(self.waiting) >= 3 and all(c >= self.on for _, c in list(self.waiting)[-3:]):
                self.speaking, self.quiet = True, 0
                self.frames, self.chances = [list(x) for x in zip(*self.waiting)]
                self.waiting.clear()
            return []
        self.frames.append(frame)
        self.chances.append(chance)
        self.quiet = self.quiet + 1 if chance < self.off else 0
        length, quiet = len(self.frames) * STEP, self.quiet * STEP
        if quiet >= self.silence or length >= self.soft and quiet >= self.silence / 3:
            return self._close()
        if length >= self.hard:
            return self._cut()
        return []

    def flush(self) -> list:
        """A hang végén a megkezdett szakasz."""
        return self._close() if self.speaking else []

    def reset(self, at=0.0):
        self.at, self.speaking, self.quiet = at, False, 0
        self.frames, self.chances = [], []
        self.waiting.clear()

    def _piece(self, count, forced):
        start = self.at - len(self.frames) * STEP
        return Piece(start, start + count * STEP, self.frames[:count], forced)

    def _close(self):
        voiced = sum(c >= self.on for c in self.chances) * STEP
        keep = len(self.frames) - max(0, self.quiet - round(0.2 / STEP))      # 0,2 mp csend marad a végén
        out = [self._piece(keep, False)] if voiced >= self.least else []
        self.speaking, self.quiet = False, 0
        self.frames, self.chances = [], []
        return out

    def _cut(self):
        """Folyamatos beszéd: a hátsó harmad leghalkabb pontján vág; ha ott sincs szünet, átfedéssel."""
        total = len(self.frames)
        first = total * 2 // 3
        at = min(range(first, total), key=lambda i: (self.chances[i], -i))
        forced = self.chances[at] >= self.off
        if forced:
            at = total - 1
        out = [self._piece(at + 1, forced)]
        rest = max(0, at + 1 - round(self.overlap / STEP)) if forced else at + 1
        self.frames, self.chances = self.frames[rest:], self.chances[rest:]
        self.quiet = 0
        return out


class Detector:
    """A Silero VAD folyamatos hanghoz: kockánként a beszéd valószínűsége, az előzmény megtartásával."""
    CONTEXT = 64

    def __init__(self):
        import faster_whisper
        import numpy as np
        import onnxruntime
        from pathlib import Path
        options = onnxruntime.SessionOptions()
        options.inter_op_num_threads = options.intra_op_num_threads = 1
        options.log_severity_level = 4
        model = sorted((Path(faster_whisper.__file__).parent / "assets").glob("silero_vad*.onnx"))[-1]
        self.session = onnxruntime.InferenceSession(str(model), providers=["CPUExecutionProvider"], sess_options=options)
        self.np = np
        self.reset()

    def reset(self):
        self.h = self.np.zeros((1, 1, 128), "float32")
        self.c = self.np.zeros((1, 1, 128), "float32")
        self.tail = self.np.zeros(self.CONTEXT, "float32")

    def chance(self, frame) -> float:
        joined = self.np.concatenate([self.tail, frame])[None, :]
        self.tail = frame[-self.CONTEXT:]
        out, self.h, self.c = self.session.run(None, {"input": joined, "h": self.h, "c": self.c})
        return float(out.reshape(-1)[0])


def suppress_background(audio):
    """A beszédszakasz tartós zaját becsüli frekvenciasávonként, átfedő ablakokkal."""
    import numpy as np
    if len(audio) < 4 * FRAME:
        return audio
    hop = FRAME // 2
    padded = np.pad(audio, (hop, FRAME))
    frames = np.lib.stride_tricks.sliding_window_view(padded, FRAME)[::hop]
    window = np.sqrt(np.hanning(FRAME + 1)[:-1]).astype("float32")
    spectrum = np.fft.rfft(frames * window, axis=1)
    power = np.abs(spectrum) ** 2
    floor = np.quantile(power, 0.2, axis=0)
    gain = np.clip(1 - 1.6 * floor / (power + 1e-10), 0.25, 1)
    gain[:, :3] *= 0.25
    clean = np.fft.irfft(spectrum * gain, axis=1) * window
    out = np.zeros_like(padded)
    for i, frame in enumerate(clean):
        out[i * hop:i * hop + FRAME] += frame
    return out[hop:hop + len(audio)]
