"""Videós szinkron külön folyamatban. A hangmodellek csak itt töltődnek be."""
import json
import os
import subprocess
import sys
import wave
from pathlib import Path

if not __package__:
    sys.path.append(str(Path(__file__).resolve().parents[2]))
    __package__ = "kapocs.tolmacs"

from .beszed_erzekeles import Detector, FRAME, RATE, Slicer
from . import felirat_olvaso

OUTPUT = 22050


def features(audio):
    """Hangmagasság és spektrális burkoló. Rövid, zajos mondatoknál csak becslés."""
    import numpy as np
    if len(audio) < 640:
        return None
    frames = np.lib.stride_tricks.sliding_window_view(audio, 640)[::320]
    frames = frames[::max(1, len(frames) // 150)]
    energy = np.mean(frames ** 2, axis=1)
    frames = frames[energy > max(1e-8, np.percentile(energy, 90) * .1)]
    if not len(frames):
        return None
    frames = frames - frames.mean(axis=1, keepdims=True)
    power = abs(np.fft.rfft(frames * np.hanning(640), 2048)) ** 2
    corr = np.fft.irfft(power)[:, :241]
    lag = corr[:, 45:].argmax(axis=1) + 45
    good = corr[np.arange(len(lag)), lag] > .36 * corr[:, 0]
    pitch = np.median(np.log2(RATE / lag[good])) if good.any() else None
    bands = np.geomspace(12, 900, 17).astype(int)
    envelope = np.log(np.add.reduceat(power[:, :900], bands[:-1], axis=1) + 1e-8)
    shape = np.median(envelope - envelope.mean(axis=1, keepdims=True), axis=0)
    return pitch, shape


def speakers(samples, count):
    """Távoli kezdőpontok, majd csoportosítás a teljes film alapján."""
    import numpy as np
    valid = [s for s in samples if s is not None]
    if not valid:
        return [1] * len(samples)
    pitches = [p for p, _ in valid if p is not None]
    middle = np.median(pitches) if pitches else 0
    x = np.array([np.r_[4 * ((middle if p is None else p) - middle), shape / 5] for p, shape in valid])
    centers = [x[0]]
    def distances():
        return np.sum((x[:, None, :] - np.array(centers)) ** 2, axis=2)
    while len(centers) < min(count, len(x)):
        gap = distances().min(axis=1)
        if gap.max() < .01:
            break
        centers.append(x[gap.argmax()])
    for _ in range(12):
        labels = distances().argmin(axis=1)
        for i in range(len(centers)):
            if (labels == i).any():
                centers[i] = x[labels == i].mean(axis=0)
    ids = iter((labels + 1).tolist())
    result = []
    for sample in samples:
        result.append(next(ids) if sample is not None else (result[-1] if result else 1))
    return result


def segments(stream, cues):
    """Folyamatos dekódolás, legfeljebb egy rövid feliratszakasz a memóriában."""
    import numpy as np
    detector = Detector()
    if cues is None:
        def speech(piece):
            # A felismerőnek maradjon meg a ráhagyás, de az export idejébe ne számítson bele.
            audio = np.concatenate(piece.frames)
            level = np.array([np.mean(frame ** 2) for frame in piece.frames])
            active = np.flatnonzero(level > max(1e-8, np.percentile(level, 90) * .025))
            if not len(active):
                return piece.start, piece.end, None, audio
            return (piece.start + max(0, active[0] - 1) * FRAME / RATE,
                    min(piece.end, piece.start + (active[-1] + 2) * FRAME / RATE), None, audio)

        slicer = Slicer(silence=.32, before=.12, overlap=0)
        while True:
            raw = stream.read(FRAME * 4)
            if len(raw) != FRAME * 4:
                break
            frame = np.frombuffer(raw, '<f4')
            for piece in slicer.add(frame, detector.chance(frame)):
                yield speech(piece)
        for piece in slicer.flush():
            yield speech(piece)
        return
    offset, buffer = 0, b''
    for start, end, text in cues:
        first = round(start * RATE)
        while offset < first:
            size = min(RATE, first - offset)
            if len(buffer) < size * 4:
                if len(stream.read(size * 4 - len(buffer))) < size * 4 - len(buffer):
                    raise ValueError("A felirat túlnyúlik a hangsávon.")
            buffer = buffer[size * 4:]
            offset += size
        n = min(30 * RATE, round(end * RATE) - first)
        if len(buffer) < n * 4:
            buffer += stream.read(n * 4 - len(buffer))
        audio = np.frombuffer(buffer[:n * 4], '<f4')
        detector.reset()
        active = [i for i in range(0, len(audio) - FRAME + 1, FRAME)
                  if detector.chance(audio[i:i + FRAME]) >= .5]
        if active and end - start <= 30:
            left, right = max(0, active[0] - FRAME), min(len(audio), active[-1] + 2 * FRAME)
            start, end, audio = start + left / RATE, start + right / RATE, audio[left:right]
        yield start, end, text, audio


def analyze(o, send):
    from .worker import Engine
    engine = Engine(lambda *a, **k: None)
    engine.options = o
    sub, lang = o.get("felirat"), o["nyelv"]
    cues = None
    if sub:
        cues = felirat_olvaso.read(sub["fajl"], sub.get("sav"))
        lang = lang or felirat_olvaso.guess_language(" ".join(c[2] for c in cues[:400]))
        if not lang:
            raise ValueError("Válaszd ki a felirat nyelvét a Tolmácsban.")
    duration = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                       "-of", "csv=p=0", o["video"]], timeout=30).strip()
    seconds = float(duration) if duration not in (b"", b"N/A") else 0
    if not 0 <= seconds <= 86400:
        raise ValueError("A videó hossza nem megfelelő (legfeljebb 24 óra).")
    rows, samples = [], []
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-i", o["video"], "-map", f"0:a:{o['hangsav']}",
           "-ac", "1", "-ar", str(RATE), "-af", "aresample=async=1:first_pts=0", "-f", "f32le", "-"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        try:
            for start, end, text, audio in segments(proc.stdout, cues):
                code = lang
                if text is None:
                    text, code, _, _ = engine._recognizer().hear(audio, lang, engine._direct)
                if not text:
                    continue
                hu = text if code == "hu" else engine._translate(text, code, start, end)
                if hu:
                    samples.append(features(audio))
                    rows.append([round(start, 3), round(end, 3), hu])
                    send(progress=len(rows))
            if cues is None and proc.wait():
                raise ValueError("A hangsáv dekódolása sikertelen.")
        finally:
            if proc.poll() is None:
                proc.kill()
    if not rows or (cues and not any(s is not None for s in samples)):
        raise ValueError("Nincs feldolgozható beszéd vagy hangsáv.")
    for row, number in zip(rows, speakers(samples, o["count"])):
        row.append(number)
    send(rows=rows, duration=seconds)


def fit(raw, rate, room):
    """Hangmagasságot megőrző időigazítás, a szöveg végét nem vágjuk le."""
    ratio = len(raw) / (2 * rate * room)
    tempo = max(.85, min(1.65, ratio))
    if rate == OUTPUT and abs(tempo - 1) < .02:
        return raw
    return subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "s16le", "-ar", str(rate),
                           "-ac", "1", "-i", "-", "-af", f"atempo={tempo}", "-ar", str(OUTPUT),
                           "-f", "s16le", "-"], input=raw, stdout=subprocess.PIPE, check=True, timeout=60).stdout


def render(o, send, factory=None):
    import numpy as np
    if factory is None:
        from .beszedszintezis import Voice as factory
    voices, late, position = {}, 0, 0
    pending = np.zeros(0, dtype=np.int32)
    def flush(target):
        nonlocal pending, position
        while position < target:
            n = min(OUTPUT, target - position)
            part = pending[:n]
            output.writeframesraw(np.clip(part, -32768, 32767).astype('<i2').tobytes() + bytes(2 * (n - len(part))))
            pending = pending[n:]
            position += n

    with wave.open(o["output"], "wb") as output:
        output.setparams((1, 2, OUTPUT, 0, "NONE", ""))
        for index, (start, end, text, number) in enumerate(sorted(o["rows"]), 1):
            path = o["voices"][number - 1]
            if path not in voices:
                voices[path] = factory(path)
            voice = voices[path]
            raw = voice.say(text, o["sebesseg"], o["hangero"])
            if not raw:
                raise ValueError(f"A(z) {index}. sor nem olvasható fel.")
            speech = np.frombuffer(fit(raw, voice.rate, end - start), '<i2')
            if not len(speech):
                raise ValueError(f"A(z) {index}. sor túl rövid.")
            late += len(speech) > (end - start + .08) * OUTPUT
            flush(round(start * OUTPUT))
            if len(pending) < len(speech):
                pending = np.pad(pending, (0, len(speech) - len(pending)))
            pending[:len(speech)] += speech
            send(progress=index)
        flush(max(position + len(pending), round(o["duration"] * OUTPUT)))
    send(done=True, late=int(late))


if __name__ == "__main__":
    out = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    def send(**data):
        print(json.dumps(data), file=out, flush=True)
    try:
        job = json.loads(sys.stdin.buffer.readline())
        (render if "output" in job else analyze)(job, send)
    except Exception as error:
        send(error=str(error)[:250] or type(error).__name__)
        sys.exit(1)
