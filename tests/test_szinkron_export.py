"""Helyi, mesterséges hangminták. Nem igényel letöltött beszédmodellt."""
import io
import shutil
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

try:
    import numpy as np
except ImportError:
    np = None

from kapocs.tolmacs import szinkron_export as dub


class Detector:
    def reset(self):
        pass

    def chance(self, frame):
        return float(np.max(abs(frame)) > .1)


class Voice:
    rate = dub.OUTPUT

    def __init__(self, path):
        self.amplitude = 18000 if path == "a" else 20000

    def say(self, text, speed, volume):
        return np.full(self.rate, self.amplitude, dtype="<i2").tobytes()


@unittest.skipIf(np is None, "A Tolmács NumPy csomagja szükséges.")
class Dubbing(unittest.TestCase):
    def test_returning_voice(self):
        t = np.arange(dub.RATE) / dub.RATE
        samples = [dub.features(np.sin(t * f * 2 * np.pi)) for f in (105, 218, 108, 222)]
        self.assertEqual(dub.speakers(samples, 2), [1, 2, 1, 2])
        self.assertEqual(dub.speakers([None, None], 3), [1, 1])

    @patch.object(dub, "Detector", Detector)
    def test_cue_edges_and_overlap(self):
        audio = np.zeros(3 * dub.RATE, dtype="<f4")
        audio[8000:16000] = .7
        audio[26000:32000] = .6
        rows = list(dub.segments(io.BytesIO(audio.tobytes()), [(0, 1.4, "a"), (1.2, 2.5, "b")]))
        self.assertAlmostEqual(rows[0][0], .5, delta=.07)
        self.assertAlmostEqual(rows[1][0], 1.625, delta=.07)
        self.assertAlmostEqual(rows[1][1], 2, delta=.07)

    def test_wave_mix(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "hu.wav")
            events = []
            dub.render(dict(output=path, rows=[[1, 2, "A", 1], [1.5, 2.5, "B", 2]], voices=["a", "b"],
                            sebesseg=1, hangero=1, duration=3), lambda **v: events.append(v), Voice)
            with wave.open(path) as src:
                self.assertEqual(src.getframerate(), dub.OUTPUT)
                data = np.frombuffer(src.readframes(src.getnframes()), "<i2")
            self.assertEqual(len(data), 3 * dub.OUTPUT)
            self.assertEqual(data[::dub.OUTPUT//2].tolist(), [0, 0, 18000, 32767, 20000, 0])
            self.assertEqual(events[-1], dict(done=True, late=0))

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg szükséges")
    def test_tempo(self):
        t = np.arange(16000) / 16000
        raw = (18000 * np.sin(t * 115 * 2 * np.pi)).astype("<i2").tobytes()
        sound = dub.fit(raw, 16000, .75)
        self.assertAlmostEqual(len(sound) / (2 * dub.OUTPUT), .75, delta=.05)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg és ffprobe szükséges")
    @patch.object(dub, "Detector", Detector)
    def test_subtitle_analysis(self):
        with tempfile.TemporaryDirectory() as folder:
            wav = Path(folder) / "source.wav"
            sub = wav.with_suffix(".srt")
            sub.write_text("1\n00:00:00,000 --> 00:00:01,000\nSzia!\n\n"
                           "2\n00:00:01,000 --> 00:00:02,000\nJó napot!\n", encoding="utf-8")
            with wave.open(str(wav), "wb") as track:
                track.setparams((1, 2, dub.RATE, 0, "NONE", ""))
                for f in (110, 220):
                    t = np.arange(dub.RATE) / dub.RATE
                    track.writeframes((15000 * np.sin(t * f * 2 * np.pi)).astype("<i2").tobytes())
            events = []
            dub.analyze(dict(video=str(wav), felirat=dict(fajl=str(sub)), nyelv="hu", hangsav=0, count=2),
                        lambda **v: events.append(v))
            self.assertEqual(events[-1]["duration"], 2)
            self.assertEqual([r[2:] for r in events[-1]["rows"]], [["Szia!", 1], ["Jó napot!", 2]])
