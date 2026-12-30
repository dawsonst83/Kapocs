"""Magyar beszédhang a Piperrel, a memóriában; hangfájl nem készül.

A Piper GPL-licencű, ezért a Kapocs csak külön folyamatban (worker.py), külön telepítve használja."""
import re

_UNITS = (("km/h", "kilométer per óra"), ("km/ó", "kilométer per óra"), ("m/s", "méter per szekundum"), ("mph", "mérföld per óra"),
          ("°C", "Celsius-fok"), ("°F", "Fahrenheit-fok"), ("°", "fok"), ("%", "százalék"), ("km", "kilométer"), ("cm", "centiméter"),
          ("mm", "milliméter"), ("kg", "kilogramm"), ("dkg", "dekagramm"), ("mg", "milligramm"), ("GB", "gigabájt"),
          ("MB", "megabájt"), ("TB", "terabájt"), ("GHz", "gigahertz"), ("MHz", "megahertz"), ("Hz", "hertz"), ("kW", "kilowatt"),
          ("W", "watt"), ("V", "volt"), ("ml", "milliliter"), ("dl", "deciliter"), ("l", "liter"), ("m", "méter"), ("g", "gramm"),
          ("$", "dollár"), ("€", "euró"), ("£", "font"), ("Ft", "forint"))
_UNIT = re.compile(r"(?<=\d)[ \u00a0]?(" + "|".join(re.escape(u) for u, _ in sorted(_UNITS, key=lambda u: -len(u[0]))) + r")(?![\w/])")
_MONEY = re.compile(r"([$€£])\s?(\d[\d .,\u00a0]*\d|\d)(\s+(?:millió|milliárd|ezer|billió))?")
_SPOKEN = (("pl.", "például"), ("stb.", "satöbbi"), ("kb.", "körülbelül"), ("ún.", "úgynevezett"), ("ill.", "illetve"),
           ("Dr.", "doktor"), ("dr.", "doktor"), ("Mr.", "míszter"), ("Mrs.", "misszisz"), ("&", " és "))


def spoken(text) -> str:
    """A magyar szöveg kimondható alakja: a zárójeles hangleírás, a jelek és a mértékegységek nélkül."""
    text = re.sub(r"\[[^\]]*\]|\([^)]*\)|[♪♫#*_~<>|{}\[\]\\]", " ", text)
    text = re.sub(r"https?://\S+|www\.\S+", " ", text)
    text = _MONEY.sub(lambda m: f"{m[2]}{m[3] or ''} {dict(_UNITS)[m[1]]}", text)
    text = _UNIT.sub(lambda m: " " + dict(_UNITS)[m[1]], text)
    for short, whole in _SPOKEN:
        text = re.sub(r"(?<!\w)" + re.escape(short) + (r"(?!\w)" if short != "&" else ""), whole, text)
    text = re.sub(r"\s+([,.!?;:…])", r"\1", re.sub(r"\s+", " ", text)).strip(" -–—,;:")
    return text if re.search(r"\w", text) else ""


def trim_edges(samples, rate):
    """Csak a külső csendből vág. A halk mássalhangzók körül maradjon tartalék."""
    import numpy as np
    # A küszöböt hangerőszabályozás előtt vizsgáljuk. Belső szünethez nem nyúlunk.
    edge = min(len(samples) // 2, int(rate * 0.3))
    if not edge:
        return samples
    first = np.flatnonzero(np.abs(samples[:edge]) >= 0.001)
    last = np.flatnonzero(np.abs(samples[-edge:][::-1]) >= 0.001)
    head = max(0, int(first[0]) - round(rate * 0.065)) if first.size else 0
    tail = max(0, int(last[0]) - round(rate * 0.095)) if last.size else 0
    return samples[head:len(samples) - tail]


class Voice:
    def __init__(self, path):
        import json
        import onnxruntime
        from .diagnosztika import available_cpus
        from piper_tts import PiperVoice
        from piper_tts.config import PiperConfig
        # A Piper saját betöltője minden magra külön szálat köt, és két mondat között is pörgeti őket: ettől a beszéd közbeni
        # felismerés kétszer annyi ideig tartott. Négy, várakozáskor alvó szál itt ugyanolyan jó.
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads, options.inter_op_num_threads = min(4, available_cpus()), 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        with open(f"{path}.json", encoding="utf-8") as f:
            config = PiperConfig.from_dict(json.load(f))
        self.voice = PiperVoice(onnxruntime.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"]), config)
        self.rate = self.voice.config.sample_rate

    def say(self, text, speed=1.0, volume=1.0) -> bytes:
        """16 bites, egycsatornás hang; üres, ha a szövegben nincs kimondható rész."""
        import numpy as np
        from piper_tts import SynthesisConfig
        text = spoken(text)
        if not text:
            return b""
        parts = [c.audio_float_array for c in self.voice.synthesize(text, SynthesisConfig(length_scale=1 / speed))]
        if not parts:
            return b""
        samples = trim_edges(np.concatenate(parts), self.rate)
        return (np.clip(samples * volume, -1, 1) * 32767).astype("<i2").tobytes()
