"""A felolvasás időzítése élő hangnál és előre feldolgozott videónál. Qt és külső csomag nélkül."""
from collections import deque
from dataclasses import dataclass, field


@dataclass
class Line:
    """Egy lefordított, felolvasásra váró mondat. A start és az end a forrás ideje szerint értendő."""
    number: int
    start: float
    end: float
    text: str
    length: float = 0.0                      # a kész hang hossza rendes sebességgel
    sound: object = None


FASTEST = 1.4


def live_speed(lag, base=1.0) -> float:
    """Élő hangnál a lemaradással fokozatosan gyorsul: 3 mp-ig rendes, 9 mp-nél a leggyorsabb."""
    return min(max(FASTEST, base), base * (1 + (FASTEST - 1) * min(1.0, max(0.0, (lag - 3.0) / 6.0))))


def fitted_speed(length, room, base=1.0, tempo=1.0) -> float:
    """Előre feldolgozott videónál annyival gyorsabb, hogy a következő mondatig beleférjen."""
    # Gyorsított videónál a hang is követheti a tempót, legfeljebb kétszeresig.
    limit = max(FASTEST, base, min(2.0, tempo))
    return limit if room <= 0 else min(limit, max(base, length / room))


@dataclass
class Overflow:
    """Élő hang: ami túl régi, azt már nem érdemes felolvasni. Többszöri kihagyás: a gép nem bírja a tempót."""
    limit: float = 14.0
    dropped: deque = field(default_factory=lambda: deque(maxlen=20))

    def keep(self, line, now) -> bool:
        if now - line.end <= self.limit:
            return True
        self.dropped.append(now)
        return False

    def overloaded(self, now) -> bool:
        return sum(now - t < 60 for t in self.dropped) >= 3


class Joiner:
    """A szünetnél félbevágott mondatokat összefűzi, hogy a fordító ne töredékeket kapjon.
    Minden kész elem: (kezdet, vég, szöveg, a szöveg nyelve, az elhangzott nyelv)."""
    WAIT = 1.3                                           # élőben ennyit vár a mondat folytatására

    def __init__(self):
        self.held = None

    def add(self, start, end, text, language, spoken, forced=False) -> list:
        from .fordito import sentences
        if self.held is not None:
            first, _, before, old, _ = self.held
            if old == language and start - self.held[1] < 2.5:
                start, text = first, before + " " + text
                self.held = None
                return self._split(start, end, text, language, spoken, forced and end - start < 14, sentences)
        out = self.flush()
        return out + self._split(start, end, text, language, spoken, forced, sentences)

    def _split(self, start, end, text, language, spoken, forced, sentences):
        """A szakasz idejét a mondatok hosszának arányában osztja el; a befejezetlen vége a folytatásra vár."""
        parts, whole, at, out = sentences(text), max(1, len(text)), start, []
        for n, part in enumerate(parts):
            until = end if n == len(parts) - 1 else at + (end - start) * len(part) / whole
            out.append((at, until, part, language, spoken))
            at = until
        if forced or parts and not parts[-1].rstrip("\"'”»)").endswith((".", "!", "?", "…")) and end - start < 8:
            self.held = out.pop()
        return out

    def late(self, now) -> list:
        return self.flush() if self.held is not None and now - self.held[1] > self.WAIT else []

    def flush(self) -> list:
        out, self.held = [self.held] if self.held is not None else [], None
        return out
