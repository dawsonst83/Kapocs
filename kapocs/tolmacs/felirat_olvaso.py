"""Meglévő feliratok beolvasása. Az SRT-n és a WebVTT-n kívül mindent az ffmpeg alakít SRT-vé (lásd read)."""
import re
import subprocess

_TIME = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})\s*-->\s*(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})")


def _seconds(hours, minutes, seconds, parts) -> float:
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds) + int(parts.ljust(3, "0")) / 1000


def cues(source) -> list:
    """SRT vagy WebVTT szövegéből [(kezdet, vég, szöveg)], időrendben. A formázás kimarad."""
    out = []
    for block in re.split(r"\n\s*\n", source.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")):
        lines = block.strip().split("\n")
        at = next((i for i, line in enumerate(lines[:3]) if _TIME.search(line)), None)
        if at is None:
            continue
        m = _TIME.search(lines[at])
        start, end = _seconds(*m.groups()[:4]), _seconds(*m.groups()[4:])
        text = re.sub(r"<[^>]*>|\{\\[^}]*\}", "", " ".join(lines[at + 1:]))
        text = re.sub(r"\s+", " ", text.replace("\\N", " ").replace("\\h", " ")).strip()
        if text and end > start:
            out.append((start, end, text))
    return sorted(out)


def joined_cues(found, gap=0.6, longest=9.0) -> list:
    """A több feliratra tört mondat egyben, hogy a fordító és a felolvasás ne fél mondatokat kapjon."""
    out = []
    for start, end, text in found:
        if out:
            first, last, before = out[-1]
            if text == before.split("\n")[-1]:                       # ugyanaz a sor kétszer (gördülő felirat)
                out[-1] = (first, max(last, end), before)
                continue
            if start - last <= gap and end - first <= longest and not re.search(r"[.!?…:][\"'”»)]*$", before):
                out[-1] = (first, end, before + " " + text)
                continue
        out.append((start, end, text))
    return out


def srt(rows) -> str:
    """[(kezdet, vég, szöveg)] SRT-fájlként."""
    def stamp(t):
        ms = max(0, round(t * 1000))
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"
    return "".join(f"{n}\n{stamp(a)} --> {stamp(b)}\n{text}\n\n" for n, (a, b, text) in enumerate(rows, 1))


# ---------------------------------------------------------------- a feliratfájlok és a videók feliratsávjai
SUBTITLES = (".srt", ".vtt", ".ass", ".ssa")
TEXT_CODECS = {"subrip", "srt", "webvtt", "ass", "ssa", "mov_text", "text"}      # a képként tárolt felirat nem olvasható
_COMMON = {"en": "the and you that is of to it what this have not we are", "de": "der die und das ich nicht ist sie es wir ein zu mit",
           "fr": "le la les et je est pas vous que un une des nous", "es": "el la los que de no es y en una por lo con",
           "it": "il che di non è la un per sono una mi ho gli", "hu": "a az és hogy nem is egy ez meg van de csak"}


def guess_language(text) -> str:
    """A felirat nyelve a leggyakoribb szavai alapján; ismeretlennél üres."""
    found = re.findall(r"\w+", text.lower())[:4000]
    score = {code: sum(w in common for w in found) for code, common in ((c, set(t.split())) for c, t in _COMMON.items())}
    best = max(score, key=score.get)
    return best if found and score[best] >= max(2, len(found) * 0.06) else ""


def audio_tracks(path):
    import json
    try:
        done = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                               "stream=codec_name:stream_tags=language,title", "-of", "json", path],
                              capture_output=True, timeout=30, check=True)
        return [" – ".join(str(x) for x in (n, (s.get("tags") or {}).get("language"),
                                            (s.get("tags") or {}).get("title"), s.get("codec_name")) if x)
                for n, s in enumerate(json.loads(done.stdout).get("streams", []), 1)]
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def tracks(path) -> list:
    """A videóban lévő szöveges feliratsávok: [(sorszám a feliratok között, nyelv, cím)]."""
    import json
    try:
        done = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "s", "-show_entries", "stream=codec_name:stream_tags=language,title",
                               "-of", "json", path], capture_output=True, timeout=30, check=True)
        found = json.loads(done.stdout).get("streams", [])
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    return [(n, (s.get("tags") or {}).get("language", ""), (s.get("tags") or {}).get("title", ""))
            for n, s in enumerate(found) if s.get("codec_name") in TEXT_CODECS]


def _decoded(raw) -> str:
    for code in ("utf-8-sig", "utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1250"):
        try:
            return raw.decode(code)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def read(path, track=None) -> list:
    """Egy feliratfájl vagy a videó egyik feliratsávja. Hibánál RuntimeError, a felhasználónak szóló szöveggel."""
    if track is None and path.lower().endswith((".srt", ".vtt")):
        try:
            with open(path, "rb") as f:
                return cues(_decoded(f.read(20 << 20)))
        except OSError as e:
            raise RuntimeError("A felirat nem olvasható.") from e
    try:
        done = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", path, "-map", f"0:s:{track or 0}", "-f", "srt", "-"],
                              capture_output=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as e:
        raise RuntimeError("A felirat nem olvasható.") from e
    found = cues(done.stdout.decode("utf-8", "replace"))
    if done.returncode and not found:
        raise RuntimeError("A felirat nem olvasható.")
    return found
