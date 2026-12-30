"""Fordítás magyarra a gépen, az OPUS-MT modelljeivel (CTranslate2). A képernyőszöveg Google-fordítójához nincs köze."""
import re
from pathlib import Path

_SHORT = {"mr", "mrs", "ms", "dr", "prof", "st", "vs", "etc", "e.g", "i.e", "no", "jr", "sr", "inc", "ltd", "approx",
          "z.b", "bzw", "usw", "nr", "ca", "sig", "sra", "m", "mme", "kb", "pl", "stb", "ún", "ill", "u.s", "u.k", "a.m", "p.m"}
_END = re.compile(r"[.!?…]+[\"'”»)]*\s+")


def sentences(text) -> list:
    """Mondatokra bontás; a rövidítés, a sorszám és a tizedes pontja nem mondatvég."""
    out, start = [], 0
    for m in _END.finditer(text):
        before = text[start:m.start()].split()
        last = before[-1].lower().strip("\"'„”(") if before else ""
        following = text[m.end():m.end() + 1]
        if m[0].strip() == "." and (last in _SHORT or len(last) == 1 and last.isalpha() or last.isdigit() and following.islower()):
            continue
        out.append(text[start:m.end()].strip())
        start = m.end()
    out.append(text[start:].strip())
    return [s for s in out if s]


_SIGNS = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "„": '"', "…": "...", "–": "-", "—": "-", "\u00a0": " "})


class Translator:
    """Nyelvpáronként egy modell, az első használatkor betöltve. folders: {(honnan, hova): mappa}."""

    def __init__(self, folders, threads=4):
        self.folders, self.threads, self.ready = dict(folders), threads, {}

    def path(self, language) -> list:
        """A nyelvtől a magyarig vezető lépések: közvetlenül vagy angolon keresztül; üres, ha nincs út."""
        if (language, "hu") in self.folders:
            return [(language, "hu")]
        if (language, "en") in self.folders and ("en", "hu") in self.folders:
            return [(language, "en"), ("en", "hu")]
        return []

    def _pair(self, pair):
        if pair not in self.ready:
            import ctranslate2
            import sentencepiece
            folder = Path(self.folders[pair])
            self.ready[pair] = (ctranslate2.Translator(str(folder), device="cpu", compute_type="int8", intra_threads=self.threads),
                                sentencepiece.SentencePieceProcessor(model_file=str(folder / "source.spm")),
                                sentencepiece.SentencePieceProcessor(model_file=str(folder / "target.spm")))
        return self.ready[pair]

    def prepare(self, language):
        """Élő módban a beszéd első másodpercei alatt betölthető az ismert nyelvpár."""
        for pair in self.path(language):
            self._pair(pair)

    def translate(self, text, language) -> str:
        steps = self.path(language)
        if not steps:
            raise LookupError(language)
        for pair in steps:
            model, source, target = self._pair(pair)
            rows = [source.encode(s.translate(_SIGNS), out_type=str)[:400] + ["</s>"] for s in sentences(text)]
            if not rows:
                return ""
            done = model.translate_batch(rows, beam_size=4, no_repeat_ngram_size=5, max_decoding_length=300)
            text = " ".join(target.decode(d.hypotheses[0]).strip() for d in done)
        return text
