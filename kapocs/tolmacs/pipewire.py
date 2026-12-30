"""A kiválasztott program hangjának ideiglenes, virtuális útvonala. Qt nélkül is használható.

    program → Kapocs-nyelő (innen hallgat a tolmács) → állítható hangerejű kimenet → a rendes hangszóró

A nyelőt egy pw-loopback folyamat tartja életben. Ha az leáll (akár a Kapocs összeomlásakor, a setpriv miatt), a nyelő
eltűnik, és a program hangja magától visszakerül a rendes kimenetére. A program saját hangerejéhez soha nem nyúl:
csak a nyelő kimenetét halkítja, így a felismerő mindig a teljes hangot kapja."""
import json
import os
import re
import shutil
import subprocess

PREFIX = "kapocs_tolmacs"
TOOLS = ("pw-dump", "pw-loopback", "pw-cat", "pw-cli", "pw-metadata")


def available() -> bool:
    return all(map(shutil.which, TOOLS))


def bound(args) -> list:
    """A segédfolyamat az indítójával együtt álljon le, az összeomlásakor is."""
    return ["setpriv", "--pdeathsig", "TERM", *args] if shutil.which("setpriv") else list(args)


def _run(*args, timeout=5) -> str:
    try:
        return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def nodes(text=None) -> list:
    """A hangcsomópontok: [{"id", "state", és a PipeWire tulajdonságai}]."""
    try:
        found = json.loads(_run("pw-dump") if text is None else text)
    except ValueError:
        return []
    out = []
    for one in found if isinstance(found, list) else ():
        info = one.get("info") if isinstance(one, dict) else None
        props = info.get("props") if isinstance(info, dict) else None
        if isinstance(props, dict) and one.get("type") == "PipeWire:Interface:Node" and props.get("media.class"):
            out.append({**props, "id": one["id"], "state": info.get("state", "")})
    return out


def own(node) -> bool:
    return str(node.get("node.name", "")).startswith(PREFIX)


def record_command(target, monitor=True) -> list:
    """16 kHz-es, egycsatornás hang a szabványos kimenetre. monitor: egy nyelő hangja (különben mikrofon)."""
    props = {"node.name": PREFIX + "_be", "state.restore-props": False, "state.restore-target": False}
    if monitor:                                          # ha a nyelő eltűnik, soha ne a mikrofonra álljon át
        props.update({"stream.capture.sink": True, "node.dont-fallback": True})
    return ["pw-cat", "--record", "--raw", *(["--target", target] if target else []), "--latency", "30ms",
            "-P", json.dumps(props), "--rate", "16000", "--channels", "1", "--format", "f32", "-"]


def play_command(rate, target="") -> list:
    """Egycsatornás, 16 bites hang a szabványos bemenetről."""
    props = {"node.name": PREFIX + "_hang", "application.name": "Kapocs", "media.name": "Magyar tolmács",
             "state.restore-props": False, "state.restore-target": False}
    if target:
        props["node.dont-fallback"] = True
    return ["pw-cat", "--playback", "--raw", *(["--target", target] if target else []), "--latency", "50ms",
            "-P", json.dumps(props, ensure_ascii=False), "--rate", str(rate), "--channels", "1", "--format", "s16", "-"]


class Route:
    """Egy futó tolmácsolás hangútvonala. A nyelő neve egyedi, így egy régi, beragadt név soha nem érvényes."""

    def __init__(self, output=""):
        self.name = f"{PREFIX}_{os.getpid()}"
        self.output = output                           # próbához: a rendes kimenet helyett ide
        self.process = None
        self.sink = self.out = None                    # a nyelő sorszáma és a halkítható kimenet azonosítója
        # {sorszám: (azonosító, a korábbi kézi cél vagy "")}. A sorszám egyedi, az azonosítót viszont a PipeWire rögtön
        # újra kiosztja: a Firefox szünet vagy tekerés után új hangfolyamot nyit, gyakran ugyanazzal az azonosítóval.
        self.moved = {}

    def command(self) -> list:
        inside = {"media.class": "Audio/Sink", "node.name": self.name, "node.description": "Kapocs tolmács", "node.virtual": True,
                  "priority.session": 0, "state.restore-props": False}
        outside = {"node.name": self.name + "_ki", "application.name": "Kapocs", "media.name": "Eredeti hang (tolmácsolás közben)",
                   "state.restore-props": False, "state.restore-target": False}
        if self.output:
            outside.update({"target.object": self.output, "node.dont-fallback": True})
        return bound(["pw-loopback", "--name", self.name, "--latency", "20", "--capture-props", json.dumps(inside, ensure_ascii=False),
                      "--playback-props", json.dumps(outside, ensure_ascii=False)])

    def found(self, listed) -> bool:
        """Elkészült-e a nyelő; a sorszáma kell az áthelyezéshez."""
        for node in listed:
            if node.get("node.name") == self.name:
                self.sink = node.get("object.serial")
            elif node.get("node.name") == self.name + "_ki":
                self.out = node["id"]
        return self.sink is not None and self.out is not None

    def follow(self, wanted, listed=()) -> list:
        """A kiválasztott program minden (később indult) hangfolyamát is a nyelőbe viszi. Az újak azonosítója.
        listed: minden csomópont; egy összeomlásból ottmaradt, már nem létező célt nem jegyez meg visszaállításra."""
        new = [(node.get("object.serial"), node["id"]) for node in wanted if node.get("object.serial") not in self.moved]
        alive = {str(node.get(k)) for node in listed for k in ("object.serial", "node.name")}
        for serial, node_id in new:
            before = re.search(r"key:'target\.object' value:'([^']*)'", _run("pw-metadata", str(node_id)))
            self.moved[serial] = node_id, before[1] if before and (not listed or before[1] in alive) else ""
            _run("pw-metadata", str(node_id), "target.object", str(self.sink), "Spa:Id")
        return [node_id for _, node_id in new]

    def forget(self, listed):
        """A megszűnt hangfolyamok."""
        alive = {node.get("object.serial") for node in listed}
        self.moved = {k: v for k, v in self.moved.items() if k in alive}

    def volume(self, value):
        """0–1; csak a nyelő kimenetét halkítja."""
        if self.out is not None:
            value = min(1.0, max(0.0, value))
            _run("pw-cli", "set-param", str(self.out), "Props", f"{{ channelVolumes: [ {value:.4f}, {value:.4f} ] }}")

    def release(self):
        """Minden hangfolyam vissza a korábbi helyére."""
        for node_id, before in self.moved.values():
            if before and before not in ("-1", str(self.sink)):
                _run("pw-metadata", str(node_id), "target.object", before, "Spa:Id")
            else:
                _run("pw-metadata", "-d", str(node_id), "target.object")
        self.moved, self.sink, self.out = {}, None, None


def clean_up(listed=None) -> int:
    """Összeomlás utáni takarítás: a már nem futó Kapocs ottmaradt útvonalai. A visszaállított útvonalak száma."""
    count = 0
    for node in nodes() if listed is None else listed:
        m = re.fullmatch(PREFIX + r"_(\d+)", str(node.get("node.name", "")))
        if m is None or os.path.exists(f"/proc/{m[1]}"):
            continue
        pid = str(node.get("application.process.id") or _owner(node["node.name"]))
        if pid.isdigit() and PREFIX in _command(pid):
            try:
                os.kill(int(pid), 15)
                count += 1
            except OSError:
                pass
    return count


def _command(pid) -> str:
    try:
        with open(f"/proc/{pid}/cmdline", encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _owner(name) -> str:
    """A nyelőt fenntartó pw-loopback folyamat; a csomópont maga nem mindig tudja a számát."""
    return next((p for p in os.listdir("/proc") if p.isdigit() and "pw-loopback" in (line := _command(p)) and name in line), "")
