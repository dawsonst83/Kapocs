"""Programok erőforrás-használata (mint a Mission Center „Alkalmazások” listája).

A /proc alapján, rendszergazdai jog nélkül, csak a saját felhasználó programjai:
- csoportosítás programonként: a systemd „app-….scope” csoportja (KDE, GNOME), ennek hiányában
  (pl. Cinnamon) a folyamatfa: egy program gyermekei (pl. a böngésző lapjai) a szülőhöz tartoznak;
- processzor (a gép egészéhez mért %, és magokban), memória (a Kapocsnál PSS, egyébként RSS), lemez olvasás/írás (B/s);
- videókártya: NVIDIA-nál az `nvidia-smi pmon`, AMD/Intel kártyánál a /proc/<pid>/fdinfo.
Önálló modul (Qt nélkül), így háttérszálon is fut. Kézi próba:  python3 -m kapocs.folyamatok
"""
import glob
import os
import re
import shlex
import shutil
import signal
import subprocess
import time

CLK = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
NCPU = os.cpu_count() or 1

# Ezek „gyökerek”: a gyermekeik önálló programok, nem az ő részeik.
ROOT_NAMES = {
    "systemd", "init", "login", "sshd", "sddm", "lightdm", "gdm", "gdm-session-wor", "sddm-helper",
    "plasmashell", "kwin_wayland", "kwin_x11", "krunner", "kded5", "kded6", "ksmserver", "startplasma-wayland",
    "startplasma-x11", "plasma_session", "gnome-shell", "gnome-session-b", "cinnamon", "cinnamon-session",
    "cinnamon-launcher", "csd-keyboard", "xfce4-panel", "xfce4-session", "mate-panel", "budgie-panel",
    "dbus-daemon", "dbus-broker", "xdg-desktop-por", "bash", "zsh", "fish", "sh", "dash", "tmux: server",
    "screen", "nohup", "sudo", "setsid", "konsole", "gnome-terminal-", "xfce4-terminal", "tilix", "kitty",
    "alacritty", "foot", "wezterm-gui", "x-terminal-emul", "mate-terminal", "lxterminal", "terminator",
}
ROOT15 = {n[:15] for n in ROOT_NAMES}        # a kernel a folyamatnevet 15 karakterre vágja
TERMINALS = {"konsole", "gnome-terminal-", "xfce4-terminal", "tilix", "kitty", "alacritty", "foot",
             "wezterm-gui", "x-terminal-emul", "mate-terminal", "lxterminal", "terminator"}
INTERPRETERS = re.compile(r"^(python[\d.]*|node|java|ruby|perl|php|lua|bun|deno|mono)$")
GENERIC_SCRIPTS = {"main.py", "app.py", "run.py", "__main__.py", "start.py", "index.js", "main.js", "server.js"}
LAUNCHER_PREFIXES = ("flatpak-", "gnome-", "cinnamon-", "kde-", "xfce-")


def _read(path, binary=False):
    try:
        with open(path, "rb" if binary else "r", **({} if binary else {"errors": "replace"})) as f:
            return f.read()
    except OSError:
        return b"" if binary else ""


def parse_stat(text: str):
    """(comm, ppid, cpu-tickek) a /proc/<pid>/stat tartalmából (a név zárójelben szóközt is tartalmazhat)."""
    a, b = text.find("("), text.rfind(")")
    if a < 0 or b < 0:
        return None
    comm = text[a + 1:b]
    f = text[b + 2:].split()
    try:
        return comm, int(f[1]), int(f[11]) + int(f[12])
    except (IndexError, ValueError):
        return None


def app_id_from_cgroup(text: str) -> str:
    """systemd-csoport → alkalmazás-azonosító: …/app-org.kde.dolphin-1234.scope → org.kde.dolphin."""
    line = ""
    for ln in text.splitlines():
        if ln.startswith("0::"):
            line = ln[3:]
    last = line.rstrip("/").rsplit("/", 1)[-1]
    m = re.match(r"^app-(.+?)(?:-[0-9a-f]+|@[^.]*)?\.(?:scope|service)$", last)
    if not m:
        return ""
    aid = re.sub(r"\\x([0-9a-fA-F]{2})", lambda x: chr(int(x.group(1), 16)), m.group(1))
    for p in LAUNCHER_PREFIXES:
        if aid.startswith(p) and len(aid) > len(p) + 2:
            aid = aid[len(p):]
            break
    return aid


def own_label(pid: str, comm: str, cmdline: list, proc="/proc") -> str:
    """Saját név annak a folyamatnak, amelyik nincs alkalmazás-csoportban.
    Python/Node szkriptnél a szkript (és ha általános a neve, a mappája) – így látszik pl. hogy
    a „python3” valójában a turing-smart-screen-python main.py-ja."""
    exe = os.path.basename(cmdline[0]) if cmdline else comm
    if any("kapocs" in a.lower() for a in cmdline[:3]) and INTERPRETERS.match(exe or ""):
        return "Kapocs"
    if INTERPRETERS.match(exe or comm or ""):
        script = next((a for a in cmdline[1:] if a and not a.startswith("-")), "")
        if script:
            base = os.path.basename(script.rstrip("/"))
            if base in GENERIC_SCRIPTS or base.startswith("__"):
                folder = os.path.dirname(script)
                if not folder:
                    try:
                        folder = os.readlink(os.path.join(proc, pid, "cwd"))
                    except OSError:
                        folder = ""
                return f"{os.path.basename(folder.rstrip('/')) or exe} ({base})"
            return base
    return comm or exe


# ---------------------------------------------------------------- .desktop fájlok (név és ikon)
_DESKTOP = {"index": None}


def _desktop_dirs():
    dirs = [os.path.expanduser("~/.local/share")]
    dirs += (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    dirs += ["/var/lib/flatpak/exports/share", os.path.expanduser("~/.local/share/flatpak/exports/share")]
    return [os.path.join(d, "applications") for d in dirs if d]


def desktop_index() -> dict:
    """{kulcs (kisbetűs): (név, ikon)} – kulcs: a .desktop azonosítója, az Exec programneve, StartupWMClass."""
    if _DESKTOP["index"] is not None:
        return _DESKTOP["index"]
    idx, hidden = {}, {}
    for d in _desktop_dirs():
        for f in glob.glob(os.path.join(d, "**", "*.desktop"), recursive=True):
            name = name_hu = icon = execn = wm = ""
            nodisplay = False
            in_main = False
            for ln in _read(f).splitlines():
                if ln.startswith("["):
                    in_main = ln.strip() == "[Desktop Entry]"
                    continue
                if not in_main or "=" not in ln:
                    continue
                k, v = ln.split("=", 1)
                k, v = k.strip(), v.strip()
                if k == "Name":
                    name = v
                elif k == "Name[hu]":
                    name_hu = v
                elif k == "Icon":
                    icon = v
                elif k == "Exec" and not execn:
                    try:                                # idézőjeles, szóközös út (AppImage, Wine)
                        words = shlex.split(v)
                    except ValueError:
                        words = v.split()
                    parts = [p for p in words if "=" not in p or p.startswith("/")]
                    while parts and parts[0] in ("env", "flatpak", "run") and len(parts) > 1:
                        parts = parts[1:]
                    execn = os.path.basename(parts[0].strip('"')) if parts else ""
                elif k == "StartupWMClass":
                    wm = v
                elif k == "NoDisplay" and v.lower() == "true":
                    nodisplay = True
            if not name:
                continue
            entry = (name_hu or name, icon)
            did = os.path.basename(f)[:-8]
            for key in (did, execn, wm):
                key = key.lower()
                # a látható (menüben szereplő) bejegyzés erősebb a rejtettnél
                if key and (key not in idx or (hidden.get(key) and not nodisplay)):
                    idx[key] = entry
                    hidden[key] = nodisplay
    _DESKTOP["index"] = idx
    return idx


def pretty(key: str):
    """(megjelenő név, ikonnév) egy csoportkulcshoz."""
    if key == "Kapocs":
        return "Kapocs", "kapocs"
    idx = desktop_index()
    k = key.lower()
    for cand in (k, k.rsplit(".", 1)[-1], k.split(" (")[0]):
        if cand in idx:
            return idx[cand]
    return key, ""


# ---------------------------------------------------------------- videókártya programonként
def nvidia_pmon(timeout=4):
    """{pid: (sm%, fb_MiB)} az nvidia-smi pmon egyetlen mintájából; None, ha nincs NVIDIA."""
    if not shutil.which("nvidia-smi") or not os.path.isdir("/proc/driver/nvidia"):
        return None
    for st in glob.glob("/sys/bus/pci/drivers/nvidia/*/power/runtime_status"):
        if _read(st).strip() == "suspended":
            return {}                                   # alszik (hibrid laptop): ne ébresszük fel
    try:
        r = subprocess.run(["nvidia-smi", "pmon", "-c", "1", "-s", "um"],
                           capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_pmon(r.stdout)


def parse_pmon(text: str) -> dict:
    cols, out = [], {}
    for ln in text.splitlines():
        if ln.startswith("#"):
            if not cols and "pid" in ln:
                cols = ln.lstrip("#").split()
            continue
        f = ln.split()
        if not cols or len(f) < len(cols) - 1:
            continue
        row = dict(zip(cols, f))

        def num(k):
            try:
                return float(row.get(k, "-"))
            except ValueError:
                return 0.0
        try:
            pid = int(row.get("pid", "-"))
        except ValueError:
            continue
        sm, fb = num("sm"), num("fb")
        old = out.get(pid, (0.0, 0.0))
        out[pid] = (old[0] + sm, old[1] + fb)
    return out


def drm_fdinfo(pid: str, proc="/proc"):
    """(GPU-idő ns, VRAM bájt) a /proc/<pid>/fdinfo DRM-soraiból (AMD, Intel; kliensenként egyszer)."""
    base = os.path.join(proc, pid, "fdinfo")
    fd_dir = os.path.join(proc, pid, "fd")
    try:
        fds = os.listdir(base)
    except OSError:
        return 0, 0
    seen, busy, vram = set(), 0, 0
    for fd in fds:
        try:                                            # csak a videókártya-eszközök (a többi socket stb.)
            if not os.readlink(os.path.join(fd_dir, fd)).startswith("/dev/dri/"):
                continue
        except OSError:
            continue
        t = _read(os.path.join(base, fd))
        if "drm-client-id" not in t:
            continue
        m = re.search(r"drm-client-id:\s*(\d+)", t)
        if not m or m.group(1) in seen:
            continue
        seen.add(m.group(1))
        busy += sum(int(x) for x in re.findall(r"drm-engine-[\w-]+:\s*(\d+)\s*ns", t))
        mv = re.search(r"drm-(?:memory-vram|total-vram|resident-memory):\s*(\d+)\s*(KiB|MiB|B)?", t)
        if mv:
            vram += int(mv.group(1)) * {"KiB": 1024, "MiB": 1048576}.get(mv.group(2) or "B", 1)
    return busy, vram


# ---------------------------------------------------------------- mintavétel
def proportional_bytes(proc, pid):
    """Linux PSS: a megosztott lapoknak csak a folyamatra jutó része."""
    data = _read(os.path.join(proc, str(pid), "smaps_rollup"))
    match = re.search(r"^Pss:\s+(\d+) kB", data, re.M)
    return int(match[1]) * 1024 if match else None


class ProcessSampler:
    """Két egymás utáni minta különbségéből számol: sample() → programok listája (dict-ek)."""

    def __init__(self, proc="/proc", uid=None, gpu=True):
        self.proc = proc
        self.uid = os.getuid() if uid is None else uid
        self.gpu = gpu
        self.pss_cache = {}
        self.prev = None                       # (idő, {pid: (tick, olvasott, írt, gpu_ns)})
        self.labels = {}                       # pid → saját név (gyorsítótár)

    def _scan(self):
        procs = {}
        for pid in os.listdir(self.proc):
            if not pid.isdigit():
                continue
            base = os.path.join(self.proc, pid)
            try:
                if os.stat(base).st_uid != self.uid:
                    continue
            except OSError:
                continue
            st = parse_stat(_read(os.path.join(base, "stat")))
            if st is None:
                continue
            comm, ppid, ticks = st
            statm = _read(os.path.join(base, "statm")).split()
            rss = int(statm[1]) * PAGE if len(statm) > 1 and statm[1].isdigit() else 0
            if rss == 0 or ppid == 2:
                continue                        # kernelszál / zombi
            io = _read(os.path.join(base, "io"))
            rb = int(m.group(1)) if (m := re.search(r"read_bytes:\s*(\d+)", io)) else 0
            wb = int(m.group(1)) if (m := re.search(r"^write_bytes:\s*(\d+)", io, re.M)) else 0
            procs[pid] = dict(comm=comm, ppid=str(ppid), ticks=ticks, rss=rss, rb=rb, wb=wb,
                              app=app_id_from_cgroup(_read(os.path.join(base, "cgroup"))))
        return procs

    def _group_key(self, pid, procs, memo):
        if pid in memo:
            return memo[pid]
        p = procs[pid]
        # A terminálból indított szkript örökölheti a héj alkalmazáscsoportját.
        parent = procs.get(p["ppid"])
        if (parent and parent["comm"] in {"sh", "bash", "zsh", "dash", "fish"}
                and INTERPRETERS.fullmatch(p["comm"]) and p["app"] == parent["app"]):
            if pid not in self.labels:
                args = _read(os.path.join(self.proc, pid, "cmdline"), binary=True).split(b"\0")
                self.labels[pid] = own_label(pid, p["comm"], [os.fsdecode(a) for a in args], self.proc)
            memo[pid] = self.labels[pid]
            return memo[pid]
        if p["app"]:
            memo[pid] = p["app"]
            return memo[pid]
        chain, cur = [], pid
        while cur in procs and procs[cur]["comm"] not in ROOT15 and len(chain) < 64:
            if procs[cur]["app"]:
                break
            chain.append(cur)
            cur = procs[cur]["ppid"]
        if cur in procs and procs[cur]["app"] and procs[cur]["comm"][:15] not in {t[:15] for t in TERMINALS}:
            key = procs[cur]["app"]             # egy alkalmazás gyermeke (cgroup nélkül)
        else:
            top = chain[-1] if chain else pid
            if top not in self.labels:
                cmd = [a.decode("utf-8", "replace") for a in
                       _read(os.path.join(self.proc, top, "cmdline"), binary=True).split(b"\0") if a]
                self.labels[top] = own_label(top, procs[top]["comm"], cmd, self.proc)
            key = self.labels[top]
        for c in chain or [pid]:
            memo[c] = key
        return key

    @staticmethod
    def _split_launched(root, procs, memo):
        """A Kapocsból indított program (pl. Claude, Steam) a Kapocs cgroup-jában marad, vagy csak a fő
        folyamata kap sajátot. Ami nem a mi gyermekünk, azt a saját folyamatfája szerint csoportosítjuk."""
        inherited = [pid for pid, p in procs.items() if p["app"].lower() == "kapocs" and pid != root]
        for pid in inherited:
            cur, steps = procs[pid]["ppid"], 0
            while cur in procs and cur != root and steps < 64:
                cur, steps = procs[cur]["ppid"], steps + 1
            if cur == root:
                memo[pid] = "Kapocs"                # segédfolyamat (videó, terminál, élő beszélgetés…)
        for pid in inherited:
            if pid not in memo:
                procs[pid]["app"] = ""

    def sample(self):
        now = time.monotonic()
        procs = self._scan()
        memo, groups = {}, {}
        # A saját böngészőfolyamatok akkor is a Kapocshoz tartoznak, ha
        # másik programból indultunk és annak a cgroup-ját örököltük.
        root = str(os.getpid())
        if root in procs:
            memo[root] = "Kapocs"
            for pid, proc in procs.items():
                if not proc["comm"].startswith("QtWebEngine"):
                    continue
                cur = proc["ppid"]
                while cur in procs and procs[cur]["comm"].startswith("QtWebEngine"):
                    cur = procs[cur]["ppid"]
                if cur == root:
                    memo[pid] = "Kapocs"
            self._split_launched(root, procs, memo)
        self.pss_cache = {k: v for k, v in self.pss_cache.items() if k in procs}
        for pid in procs:
            key = self._group_key(pid, procs, memo)
            groups.setdefault(key, []).append(pid)
        self.labels = {k: v for k, v in self.labels.items() if k in procs}

        pmon = nvidia_pmon() if self.gpu else None
        prev_t, prev = self.prev if self.prev else (None, {})
        dt = (now - prev_t) if prev_t else 0
        cur = {}
        out = []
        for key, pids in groups.items():
            cpu_ticks = rb_d = wb_d = gpu_ns_d = 0
            mem = gpu_pct = vram = 0
            use_pss = key.lower() == "kapocs"
            rss_total = 0
            for pid in pids:
                p = procs[pid]
                gns = 0
                if self.gpu and pmon is None:
                    gns, gv = drm_fdinfo(pid, self.proc) if p["rss"] > 50 * 1048576 else (0, 0)
                    vram += gv
                elif pmon and int(pid) in pmon:
                    gpu_pct += pmon[int(pid)][0]
                    vram += int(pmon[int(pid)][1] * 1048576)
                cur[pid] = (p["ticks"], p["rb"], p["wb"], gns)
                rss_total += p["rss"]
                amount = None
                if use_pss:
                    cached = self.pss_cache.get(pid)
                    if not cached or now - cached[0] >= 10:
                        cached = self.pss_cache[pid] = (now, proportional_bytes(self.proc, pid))
                    amount = cached[1]
                mem += amount if amount is not None else p["rss"]
                if pid in prev:
                    t0, r0, w0, g0 = prev[pid]
                    cpu_ticks += max(0, p["ticks"] - t0)
                    rb_d += max(0, p["rb"] - r0)
                    wb_d += max(0, p["wb"] - w0)
                    gpu_ns_d += max(0, gns - g0)
            name, icon = pretty(key)
            cores = (cpu_ticks / CLK / dt) if dt else 0.0
            if pmon is None and dt:
                gpu_pct = min(100.0, gpu_ns_d / (dt * 1e9) * 100)
            out.append(dict(key=key, name=name, icon=icon, rss=rss_total, pids=[int(p) for p in pids],
                            cores=cores, cpu=min(100.0, cores / NCPU * 100), mem=mem,
                            read=(rb_d / dt) if dt else 0.0, write=(wb_d / dt) if dt else 0.0,
                            gpu=gpu_pct, vram=vram))
        self.prev = (now, cur)
        out.sort(key=lambda a: (a["cpu"], a["mem"]), reverse=True)
        return out


def terminate(pids, force=False) -> int:
    """A program összes folyamatának leállítása (SIGTERM, vagy kényszerítve SIGKILL). Hány sikerült."""
    n = 0
    for pid in pids:
        if pid <= 1:
            continue
        try:
            os.kill(pid, signal.SIGKILL if force else signal.SIGTERM)
            n += 1
        except OSError:
            pass
    return n


class LoadWatcher:
    """Tartósan magas CPU-használat figyelése: ha egy program `minutes` egymás utáni mérésen át
    legalább `cores` magot használ, egyszer jelez; újra csak akkor, ha előbb lenyugodott."""

    def __init__(self, cores=1.0, minutes=3, calm=0.5):
        self.cores, self.minutes, self.calm = cores, minutes, calm
        self.streak, self.alerted = {}, set()

    def feed(self, apps) -> list:
        hits, seen = [], set()
        for a in apps:
            k = a["key"]
            seen.add(k)
            if a["cores"] >= self.cores:
                self.streak[k] = self.streak.get(k, 0) + 1
                if self.streak[k] >= self.minutes and k not in self.alerted:
                    self.alerted.add(k)
                    hits.append(a)
            else:
                self.streak[k] = 0
                if a["cores"] < self.calm:
                    self.alerted.discard(k)
        for k in list(self.streak):
            if k not in seen:
                self.streak.pop(k, None)
                self.alerted.discard(k)
        return hits


def fmt_rate(bps) -> str:
    if bps < 1024:
        return "0 KB/s" if bps < 1 else f"{bps:.0f} B/s"
    for unit in ("KB/s", "MB/s", "GB/s"):
        bps /= 1024
        if bps < 1024 or unit == "GB/s":
            return f"{bps:.1f} {unit}".replace(".", ",")
    return ""


if __name__ == "__main__":
    s = ProcessSampler()
    s.sample()
    time.sleep(2)
    for a in s.sample()[:12]:
        print(f"{a['name'][:34]:34} CPU {a['cpu']:5.1f}%  ({a['cores']:.2f} mag)  "
              f"mem {a['mem'] / 1048576:7.0f} MiB  lemez {fmt_rate(a['read'] + a['write']):>10}  "
              f"GPU {a['gpu']:4.0f}%  [{len(a['pids'])} folyamat]")
