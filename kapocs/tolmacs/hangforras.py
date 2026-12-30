"""A választható hangforrások: a most szóló programok, a teljes rendszerhang és a mikrofon."""
import os
from dataclasses import dataclass, field

from .pipewire import own

ALL, MIC = "rendszer", "mikrofon"
_DULL = {"audiostream", "audio stream", "playback", "playback stream", "audio-src", "alsa playback", "simple dbus", ""}


@dataclass
class Source:
    key: str                                 # megjegyezhető azonosító: „program:firefox”
    title: str
    detail: str = ""                         # a szóló videó vagy szám címe, ha a program elárulja
    nodes: list = field(default_factory=list)

    @property
    def playing(self) -> bool:
        return any(n.get("state") == "running" for n in self.nodes)


def _is_kapocs(node) -> bool:
    """A beépített böngésző hangja egy külön Chromium-folyamatból jön."""
    if node.get("application.process.binary") != "QtWebEngineProcess":
        return False
    try:
        with open(f"/proc/{int(node.get('application.process.id'))}/cmdline", encoding="utf-8", errors="replace") as f:
            return "--application-name=kapocs" in f.read()
    except (OSError, TypeError, ValueError):
        return False


def _label(node):
    binary, name = str(node.get("application.process.binary") or ""), str(node.get("application.name") or "")
    if _is_kapocs(node):
        return "kapocs-bongeszo", "Kapocs böngésző"
    return (binary or name or str(node.get("node.name"))).lower(), name or binary or str(node.get("node.name"))


def programs(listed) -> list:
    """A hangot lejátszó programok, mindegyik egyszer, akárhány hangfolyama van."""
    found = {}
    for node in listed:
        if node.get("media.class") != "Stream/Output/Audio" or own(node) or node.get("media.role") in ("event", "Notification"):
            continue
        key, title = _label(node)
        one = found.setdefault(key, Source("program:" + key, title[:1].upper() + title[1:]))
        one.nodes.append(node)
        media = str(node.get("media.name") or "").strip()
        if media.lower() not in _DULL and media != title and media not in one.detail:
            one.detail = f"{one.detail}, {media}" if one.detail else media
    return sorted(found.values(), key=lambda s: (not s.playing, s.title.lower()))


def streams(listed, key) -> list:
    """A választott forráshoz tartozó hangfolyamok. A tolmács saját hangja soha nincs köztük."""
    found = programs(listed)
    return [n for s in found if key == ALL or s.key == key for n in s.nodes]


def processes(chosen) -> set:
    """A forrás folyamatai: ezek alapján ismerhető fel a hozzá tartozó médialejátszó."""
    out = set()
    for node in chosen:
        pid = node.get("application.process.id")
        while pid and str(pid) not in ("0", "1") and len(out) < 40:
            out.add(int(pid))
            try:
                with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as f:
                    pid = f.read().rsplit(")", 1)[1].split()[1]
            except (OSError, IndexError):
                break
    out.discard(os.getpid())
    return out
