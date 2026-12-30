"""Beszédfelismerés a Faster-Whisperrel, és a felismert szöveg tisztítása.

A külső csomag csak a Recognizer létrehozásakor töltődik be, így a szövegkezelés nélküle is használható."""
import math
from pathlib import Path
import re

_WORD = re.compile(r"\w+(?:['’.\-]\w+)*")
# A felismerő csendben vagy zene alatt ezeket szokta kitalálni; önmagukban, bizonytalan felismerésnél nem beszéd.
_GHOSTS = {"thanks for watching", "thank you for watching", "thank you", "thanks", "please subscribe", "subscribe", "bye",
           "you", "vielen dank", "untertitel der amara.org-community", "sous-titres réalisés par la communauté d'amara.org",
           "subtítulos realizados por la comunidad de amara.org", "sottotitoli creati dalla comunità amara.org",
           "untertitel im auftrag des zdf", "köszönöm, hogy megnézted", "köszönöm", "feliratok az amara.org közösségtől"}


def words(text) -> list:
    return [w.lower() for w in _WORD.findall(text)]


def without_overlap(previous, text, most=8) -> str:
    """Az előző darab végén már elhangzott szavak elhagyása (a szünet nélkül elvágott darabok átfedik egymást)."""
    old, found = words(previous)[-most:], list(_WORD.finditer(text))
    new = [m[0].lower() for m in found[:most]]
    for size in range(min(len(old), len(new)), 0, -1):
        if old[-size:] == new[:size]:
            return text[found[size - 1].end():].lstrip(" ,.;:!?…-–")
    return text


def without_loops(text) -> str:
    """A beragadt felismerő ismételgetése: háromnál több egyforma szó vagy kifejezés egymás után egyszer marad."""
    for size in range(1, 9):
        text = re.sub(r"(?i)\b((?:[\w'’\-]+[\s,.!?…]+){%d}[\w'’\-]+)(?:[\s,.!?…]+\1\b){3,}" % (size - 1), r"\1", text)
    return text


def is_ghost(text, doubt) -> bool:
    """Csendben kitalált szöveg. doubt: mennyire bizonytalan a felismerő abban, hogy beszédet hallott (0–1)."""
    clean = text.strip(" .!?…-–♪♫[]()*\"'").lower()
    return not clean or not words(clean) or clean in _GHOSTS and doubt > 0.3


def cuda_precision(supported):
    """Régebbi kártyán is a futtatókörnyezet által jelzett számábrázolást használjuk."""
    for kind in ("float16", "int8_float32", "float32"):
        if kind in supported:
            return kind
    raise RuntimeError("A CUDA-eszközön nincs támogatott számábrázolás a felismeréshez.")


class Recognizer:
    """A betöltött Whisper-modell. device: auto, gpu, cpu vagy eco."""

    def __init__(self, folder, device="auto"):
        from .diagnosztika import threads
        self.beam, self.note = 5, ""
        self.model = None
        if device in ("auto", "gpu"):
            try:
                self.model = self._gpu(folder)
                self.device = "NVIDIA GPU"
            except Exception as error:                       # noqa: BLE001 – nincs kártya vagy hiányzik a CUDA: marad a processzor
                if device == "gpu":
                    self.note = str(error)
        if self.model is None:
            from faster_whisper import WhisperModel
            self.device, self.beam = "CPU", 1 if device == "eco" else 5
            self.model = WhisperModel(str(folder), device="cpu", compute_type="int8", cpu_threads=threads(device))
        self.language = ""

    @staticmethod
    def _gpu(folder):
        import ctranslate2
        import numpy as np
        from faster_whisper import WhisperModel
        from .diagnosztika import load_cuda
        load_cuda()
        if not ctranslate2.get_cuda_device_count():
            if Path("/proc/driver/nvidia/version").exists() and not Path("/dev/nvidiactl").exists():
                raise RuntimeError("Az NVIDIA-modul betöltődött, de a /dev/nvidiactl eszköz nem látható a program számára.")
            raise RuntimeError("A CUDA nem talál használható NVIDIA-eszközt.")
        precision = cuda_precision(ctranslate2.get_supported_compute_types("cuda"))
        model = WhisperModel(str(folder), device="cuda", compute_type=precision)
        list(model.transcribe(np.zeros(16000, "float32"), language="en")[0])     # a hiányzó CUDA-könyvtár csak itt derül ki
        return model

    def hear(self, audio, language="", direct=lambda code: True, *, catch_up=False):
        """(szöveg, a szöveg nyelve, az elhangzott nyelv, kétség). Amelyik nyelvhez nincs fordító, azt a Whisper
        angolra fordítja, és onnan megy tovább. Üres szöveg: nem volt benne érthető beszéd."""
        spoken = language or self._language(audio)
        translate = not direct(spoken)
        found, _ = self.model.transcribe(audio, language=spoken, task="translate" if translate else "transcribe", beam_size=1 if catch_up else self.beam,
                                         temperature=[0.0, 0.2, 0.4], condition_on_previous_text=False, vad_filter=False)
        found = list(found)
        text = without_loops(" ".join(s.text.strip() for s in found)).strip()
        doubt = max((max(s.no_speech_prob, 1 - math.exp(min(0.0, s.avg_logprob)) - 0.35) for s in found), default=1.0)
        if is_ghost(text, doubt):
            text = ""
        return text, "en" if translate else spoken, spoken, doubt

    def _language(self, audio):
        """A felismert nyelv; bizonytalan esetben marad az előző, hogy egy-egy szó miatt ne ugráljon."""
        code, chance, _ = self.model.detect_language(audio)
        if not self.language or code == self.language or chance >= 0.7:
            self.language = code
        return self.language
