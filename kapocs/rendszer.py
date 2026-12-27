"""Rendszeradatok a Kezdőlaphoz, csak a Linux saját fájljaiból (/proc, /sys) – új csomag nélkül:
processzor, memória, hálózat, videókártya, NVMe-hőfokok, meghajtók kiadása."""
from .fajlkezelo import *  # noqa: F401,F403

import csv as _csv
import glob as _glob
import math as _math
import time


def _read(path, default=""):
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            return f.read().strip()
    except OSError:
        return default


def _read_int(path, default=None):
    try:
        return int(_read(path, ""))
    except ValueError:
        return default


# ---------------------------------------------------------------- processzor
def cpu_model() -> str:
    for line in _read("/proc/cpuinfo").splitlines():
        if line.lower().startswith("model name"):
            name = line.split(":", 1)[1].strip()
            name = re.sub(r"\((R|TM)\)|®|™", "", name)
            name = re.sub(r"\s*@\s*[\d.]+\s*GHz", "", name)
            name = re.sub(r"\s+\d+-Core Processor|\s+CPU$|\s+Processor$", "", name.strip())
            return re.sub(r"\s{2,}", " ", name).strip()
    return "Processzor"


def cpu_freq(root: str = "/sys/devices/system/cpu"):
    """A processzor pillanatnyi órajele GHz-ben: a magok átlaga (None, ha nem olvasható)."""
    vals = []
    for f in _glob.glob(os.path.join(root, "cpu[0-9]*", "cpufreq", "scaling_cur_freq")):
        v = _read_int(f)
        if v:
            vals.append(v)
    return round(sum(vals) / len(vals) / 1e6, 1) if vals else None


def fmt_ghz(ghz) -> str:
    return f"{ghz:.1f} GHz".replace(".", ",")


class CpuMeter:
    """A /proc/stat egymást követő mintáiból számolja az össz- és a logikai CPU-terhelést."""

    def __init__(self, *, include_cores=False):
        self.include_cores = include_cores
        self.prev = {}
        self.per_core = {}

    def sample(self):
        current = {}
        for line in _read("/proc/stat").splitlines():
            fields = line.split()
            if not fields or not fields[0].startswith("cpu"):
                break
            key = fields[0]
            if key != "cpu" and not self.include_cores:
                break
            try:
                vals = [int(value) for value in fields[1:]]
                idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
            except (IndexError, ValueError):
                continue
            current[key] = (idle, sum(vals[:8]))
        previous, self.prev = self.prev, current
        loads = {}
        for key, (idle, total) in current.items():
            prev = previous.get(key)
            loads[key] = None
            if prev is not None and total > prev[1]:
                usage = 100 * (1 - (idle - prev[0]) / (total - prev[1]))
                loads[key] = max(0.0, min(100.0, usage))
        self.per_core = {int(key[3:]): load for key, load in loads.items() if key[3:].isdigit()}
        return loads.get("cpu")


def system_uptime(path="/proc/uptime"):
    fields = _read(path).split()
    try:
        return max(0, int(float(fields[0])))
    except (IndexError, ValueError, OverflowError):
        return None


def fmt_uptime(seconds):
    if seconds is None:
        return "–"
    days, minutes = divmod(seconds // 60, 24 * 60)
    hours, minutes = divmod(minutes, 60)
    return (f"{days} nap · " if days else "") + f"{hours:02d}:{minutes:02d}"


def _hwmons():
    for d in sorted(_glob.glob("/sys/class/hwmon/hwmon*")):
        yield d, _read(os.path.join(d, "name"))


def cpu_temp():
    """°C: Intel coretemp „Package”, AMD k10temp „Tctl/Tdie”, különben az első értelmes."""
    best = None
    for d, name in _hwmons():
        if name not in ("coretemp", "k10temp", "zenpower", "cpu_thermal"):
            continue
        for lbl in sorted(_glob.glob(os.path.join(d, "temp*_label"))):
            label = _read(lbl)
            if label.startswith(("Package", "Tctl", "Tdie")):
                v = _read_int(lbl.replace("_label", "_input"))
                if v:
                    return v / 1000
        v = _read_int(os.path.join(d, "temp1_input"))
        if v and best is None:
            best = v / 1000
    return best


# ---------------------------------------------------------------- memória
# ---------------------------------------------------------------- ventilátorok
import ctypes as _ctypes  # noqa: E402
_NOT_BOARD_FANS = ("acpi_fan", "amdgpu", "nouveau", "radeon")   # nem alaplapi (vagy nincs fordulatszám)


def board_fans(root: str = "/sys/class/hwmon") -> list:
    """Az alaplap ventilátor-csatlakozói: [{'key': 'it8696_a0060607/fan1', 'label': 'fan1',
    'rpm': 874}, …]. A kulcs a chip nevéből és a sorszámból áll, így újraindítás után is ugyanaz."""
    out = []
    for d in sorted(_glob.glob(os.path.join(root, "hwmon*"))):
        chip = _read(os.path.join(d, "name"))
        if not chip or chip in _NOT_BOARD_FANS:
            continue
        files = _glob.glob(os.path.join(d, "fan*_input"))
        for f in sorted(files, key=lambda x: int(re.search(r"fan(\d+)_input", x).group(1))):
            n = re.search(r"fan(\d+)_input", f).group(1)
            rpm = _read_int(f)
            if rpm is None:
                continue
            label = _read(os.path.join(d, f"fan{n}_label")) or f"fan{n}"
            out.append(dict(key=f"{chip}/fan{n}", label=label, rpm=rpm, chip=chip))
    return out


def guess_cpu_fan(fans) -> str:
    """Melyik a CPU-ventilátor, ha még nincs beállítva: a „CPU” feliratú, különben a fan1."""
    for f in fans:
        if "cpu" in f["label"].lower():
            return f["key"]
    for f in fans:
        if f["key"].endswith("/fan1"):
            return f["key"]
    return ""


def fan_choice(settings, fans):
    """(CPU-ventilátor kulcsa, [ház-ventilátorok kulcsai]) a Beállításokból; alapból:
    CPU = a „CPU” feliratú vagy a fan1, ház = a többi, ami épp forog. '-' = ne írja ki."""
    cpu = settings.value("fans/cpu", None)
    cpu = guess_cpu_fan(fans) if cpu is None else str(cpu)
    try:
        case = json.loads(str(settings.value("fans/case", "") or "null"))
    except ValueError:
        case = None
    if not isinstance(case, list):
        case = [f["key"] for f in fans if f["key"] != cpu and f["rpm"]]
    return cpu, [str(k) for k in case]


def fmt_rpm(n) -> str:
    return f"{int(n):,}".replace(",", " ")


def rpm_text(values) -> str:
    """„RPM: 874” vagy több ventilátornál „RPM: 874 / 866”."""
    vals = [v for v in values if v is not None]
    return ("RPM: " + " / ".join(fmt_rpm(v) for v in vals)) if vals else ""


class _NvmlFan:
    """Az NVIDIA-kártya ventilátorának fordulatszáma az NVML-ből (a meghajtó része), ctypes-szal.
    Az nvidia-smi csak %-ot ad; ha a meghajtó túl régi a fordulatszámhoz, None-t ad."""

    class _Info(_ctypes.Structure):
        _fields_ = [("version", _ctypes.c_uint), ("fan", _ctypes.c_uint), ("speed", _ctypes.c_uint)]

    def __init__(self):
        ctypes = _ctypes
        self.ok, self.lib, self.dev, self.fans = False, None, None, 0
        try:
            self.lib = ctypes.CDLL("libnvidia-ml.so.1")
            if self.lib.nvmlInit_v2() != 0:
                return
            dev = ctypes.c_void_p()
            if self.lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(dev)) != 0:
                return
            n = ctypes.c_uint(0)
            if self.lib.nvmlDeviceGetNumFans(dev, ctypes.byref(n)) != 0 or not n.value:
                return
            if not hasattr(self.lib, "nvmlDeviceGetFanSpeedRPM"):
                return
            self.dev, self.fans = dev, n.value
            self.ok = self.rpm() is not None
        except (OSError, AttributeError):
            self.ok = False

    def rpm(self):
        ctypes = _ctypes
        if self.dev is None:
            return None
        vals = []
        for i in range(self.fans):
            info = self._Info(ctypes.sizeof(self._Info) | (1 << 24), i, 0)
            if self.lib.nvmlDeviceGetFanSpeedRPM(self.dev, ctypes.byref(info)) != 0:
                return None
            vals.append(info.speed)
        return max(vals) if vals else None


def ram_temps() -> list:
    """A memóriamodulok hőfoka (°C), modulonként. DDR5: spd5118, DDR4 (ha van rajta hőmérő): jc42.
    Üres lista, ha a rendszer nem adja (pl. nincs betöltve a kernelmodul)."""
    out = []
    for d, name in _hwmons():
        if name in ("spd5118", "jc42"):
            v = _read_int(os.path.join(d, "temp1_input"))
            if v:
                out.append(v / 1000)
    return out

def memory():
    """(összes, használt, gyorsítótár) bájtban."""
    m = {}
    for line in _read("/proc/meminfo").splitlines():
        k, _, rest = line.partition(":")
        try:
            m[k] = int(rest.split()[0]) * 1024
        except (IndexError, ValueError):
            pass
    total = m.get("MemTotal", 0)
    avail = m.get("MemAvailable", 0)
    used = max(0, total - avail)
    cache = max(0, m.get("Buffers", 0) + m.get("Cached", 0) + m.get("SReclaimable", 0)
                - m.get("Shmem", 0))
    return total, used, min(cache, max(0, total - used))


# ---------------------------------------------------------------- hálózat
def default_iface():
    for line in _read("/proc/net/route").splitlines()[1:]:
        p = line.split()
        if len(p) > 2 and p[1] == "00000000":
            return p[0]
    return None


def iface_ipv4(iface):
    try:
        import fcntl
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            raw = fcntl.ioctl(s.fileno(), 0x8915, struct.pack("256s", iface[:15].encode()))
            return socket.inet_ntoa(raw[20:24])
        finally:
            s.close()
    except (OSError, ImportError):
        return None


class NetMeter:
    """Le/fel sebesség (bájt/mp) az alapértelmezett hálózati csatolón."""
    def __init__(self):
        self.prev = None
        self.iface = None

    def sample(self):
        iface = default_iface()
        if iface != self.iface:
            self.iface, self.prev = iface, None
        if not iface:
            return None
        for line in _read("/proc/net/dev").splitlines()[2:]:
            name, _, rest = line.partition(":")
            if name.strip() == iface:
                p = rest.split()
                rx, tx, now = int(p[0]), int(p[8]), time.monotonic()
                prev, self.prev = self.prev, (rx, tx, now)
                if prev is None or now <= prev[2]:
                    return None
                dt = now - prev[2]
                return max(0, rx - prev[0]) / dt, max(0, tx - prev[1]) / dt
        return None


def is_wifi_iface(iface):
    return bool(iface and (os.path.isdir(f"/sys/class/net/{iface}/wireless") or iface.startswith("wl")))


def iface_label(iface):
    if not iface:
        return "Hálózat"
    if is_wifi_iface(iface):
        return f"Wifi ({iface})"
    return f"Vezetékes ({iface})"


def human_rate(bps) -> str:
    bits = bps * 8
    for unit, div in (("Gbps", 1e9), ("Mbps", 1e6), ("Kbps", 1e3)):
        if bits >= div:
            return f"{bits / div:.2f}".replace(".", ",").rstrip("0").rstrip(",") + " " + unit
    return f"{int(bits)} bps"


# ---------------------------------------------------------------- videókártya
_VENDORS = {"0x1002": "AMD", "0x10de": "NVIDIA", "0x8086": "Intel"}


def _lspci_name(slot):
    if not shutil.which("lspci"):
        return None
    try:
        out = subprocess.run(["lspci", "-s", slot], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r":\s*(?:VGA compatible controller|3D controller|Display controller):\s*(.+)", out)
    if not m:
        return None
    name = m.group(1)
    br = re.findall(r"\[([^\]]+)\]", name)           # pl. „... [GeForce RTX 4060]”
    vendor = name.split()[0]
    if br:
        return f"{vendor} {br[-1]}" if not br[-1].startswith(vendor) else br[-1]
    return re.sub(r"\s*\(rev [0-9a-f]+\)", "", name)


_NVIDIA_BASE = (
    ("utilization.gpu", "load"), ("temperature.gpu", "temp"),
    ("memory.used", "vram_used"), ("memory.total", "vram_total"),
    ("fan.speed", "fan_pct"), ("name", "name"),
)
_NVIDIA_DETAIL = (
    ("clocks.current.graphics", "clock"), ("clocks.max.graphics", "clock_max"),
    ("power.draw", "power"), ("power.limit", "power_limit"),
    ("clocks.current.memory", "memory_clock"), ("clocks.max.memory", "memory_clock_max"),
    ("utilization.encoder", "encoder"), ("utilization.decoder", "decoder"),
)


def _gpu_number(value):
    try:
        number = float(value)
    except (ValueError, TypeError):
        return None
    return number if _math.isfinite(number) else None


def _amd_clocks(path):
    entries = re.findall(r"^\s*\d+:\s*(\d+(?:\.\d+)?)\s*MHz(.*)$",
                         _read(path), re.IGNORECASE | re.MULTILINE)
    current = next((float(value) for value, flags in entries if "*" in flags), None)
    return current, max((float(value) for value, _ in entries), default=None)


class GpuMeter:
    """A gép videókártyája. A külön kártyát (AMD/NVIDIA) részesíti előnyben a beépítettel
    szemben. sample() -> dict(load, temp, vram_used, vram_total) – ami nem ismert, az None."""

    def __init__(self):
        self.vendor = self.dev = self.name = None
        cards = []
        for dev in sorted(_glob.glob("/sys/class/drm/card[0-9]*/device")):
            if "-" in os.path.basename(os.path.dirname(dev)):
                continue                                   # card0-HDMI-A-1 stb.
            v = _read(os.path.join(dev, "vendor"))
            if v in _VENDORS:
                cards.append((v != "0x8086", v, dev))
        if not cards and shutil.which("nvidia-smi"):
            cards.append((True, "0x10de", None))
        if cards:
            _, v, dev = sorted(cards, reverse=True)[0]
            self.vendor, self.dev = _VENDORS[v], dev
            slot = os.path.basename(os.path.realpath(dev)) if dev else None
            self.name = (_lspci_name(slot) if slot else None) or f"{self.vendor} grafika"
            if self.vendor == "NVIDIA" and shutil.which("nvidia-smi"):
                try:
                    out = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                                         capture_output=True, text=True, timeout=3).stdout.strip()
                    if out:
                        self.name = out.splitlines()[0].strip()
                except (OSError, subprocess.SubprocessError):
                    pass
        self.load_label = "terhelés" if self.vendor != "Intel" else "órajel"
        self._nvml = None
        self._nvidia_detail_supported = True

    def _hwmon_temp(self):
        if not self.dev:
            return None
        for t in _glob.glob(os.path.join(self.dev, "hwmon", "hwmon*", "temp1_input")):
            v = _read_int(t)
            if v:
                return v / 1000
        return None

    def _nvidia_sample(self, program, fields):
        args = [program, "--query-gpu=" + ",".join(field for field, _ in fields), "--format=csv,noheader,nounits"]
        if self.dev:
            slot = os.path.basename(os.path.realpath(self.dev))
            if re.fullmatch(r"[0-9a-f]{4,8}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]", slot, re.IGNORECASE):
                args.append(f"--id={slot}")
        try:
            result = subprocess.run(args, capture_output=True, text=True, timeout=3)
        except (OSError, subprocess.SubprocessError):
            return {}
        if result.returncode:
            if len(fields) > len(_NVIDIA_BASE) and "not a valid field" in (result.stdout + result.stderr).lower():
                self._nvidia_detail_supported = False
                return self._nvidia_sample(program, _NVIDIA_BASE)
            return {}
        row = next(_csv.reader(result.stdout.splitlines(), skipinitialspace=True), [])
        data = {}
        for (_, key), raw in zip(fields, row):
            if key == "name":
                if self.name in (None, "NVIDIA grafika") and raw.strip():
                    self.name = raw.strip()
                continue
            value = _gpu_number(raw)
            if value is not None:
                data[key] = value * 1048576 if key in ("vram_used", "vram_total") else value
        return data

    def sample(self):
        out = dict(load=None, temp=None, vram_used=None, vram_total=None, fan_rpm=None, fan_pct=None)
        if self.vendor == "AMD":
            hwmons = _glob.glob(os.path.join(self.dev, "hwmon", "hwmon*"))
            for hwmon in hwmons:
                paths = {
                    "fan_rpm": ("fan1_input",),
                    "power": ("power1_average", "power1_input"),
                    "power_limit": ("power1_cap",),
                }
                for key, names in paths.items():
                    for name in names:
                        value = _read_int(os.path.join(hwmon, name))
                        if value is not None:
                            out[key] = value if key == "fan_rpm" else value / 1e6
                            break
            out["load"] = _read_int(os.path.join(self.dev, "gpu_busy_percent"))
            out["vram_used"] = _read_int(os.path.join(self.dev, "mem_info_vram_used"))
            out["vram_total"] = _read_int(os.path.join(self.dev, "mem_info_vram_total"))
            out["clock"], out["clock_max"] = _amd_clocks(os.path.join(self.dev, "pp_dpm_sclk"))
            out["memory_clock"], out["memory_clock_max"] = _amd_clocks(os.path.join(self.dev, "pp_dpm_mclk"))
            out["temp"] = self._hwmon_temp()
        elif self.vendor == "NVIDIA":
            program = shutil.which("nvidia-smi")
            if program:
                fields = _NVIDIA_BASE + _NVIDIA_DETAIL if self._nvidia_detail_supported else _NVIDIA_BASE
                out.update(self._nvidia_sample(program, fields))
                if self._nvml is None:
                    self._nvml = _NvmlFan()
                if self._nvml.ok:
                    out["fan_rpm"] = self._nvml.rpm()
        elif self.vendor == "Intel":
            # A régi kijelzés órajelarányt mutat azoknál az Intel eszközöknél, amelyek nem adnak terhelést.
            card = os.path.dirname(self.dev)
            pairs = [(os.path.join(card, "gt_act_freq_mhz"), os.path.join(card, "gt_RP0_freq_mhz"))]
            pairs += [(f, f.replace("act_freq", "max_freq"))
                      for f in _glob.glob(os.path.join(self.dev, "tile0", "gt0", "freq0", "act_freq"))]
            for act, mx in pairs:
                a, m = _read_int(act), _read_int(mx)
                if a is not None and m:
                    out.update(load=100.0 * a / m, clock=a, clock_max=m)
                    break
            out["temp"] = self._hwmon_temp()
        return out


# ---------------------------------------------------------------- NVMe és meghajtók
def nvme_temps() -> dict:
    """{'nvme0': (°C, modell), …}"""
    out = {}
    for d, name in _hwmons():
        if name != "nvme":
            continue
        ctrl = os.path.basename(os.path.realpath(os.path.join(d, "device")))
        if not ctrl.startswith("nvme"):
            m = re.search(r"(nvme\d+)", os.path.realpath(d))
            ctrl = m.group(1) if m else ctrl
        v = _read_int(os.path.join(d, "temp1_input"))
        model = _read(f"/sys/class/nvme/{ctrl}/model") or "NVMe"
        if v:
            out[ctrl] = (v / 1000, model)
    return out


def drive_device(path):
    """A meghajtó eszközfájlja (pl. /dev/nvme0n1p2) a /proc/mounts alapján."""
    best, best_len = None, -1
    for line in _read("/proc/mounts").splitlines():
        p = line.split()
        if len(p) < 2:
            continue
        mnt = p[1].replace("\\040", " ")
        if (path == mnt or path.startswith(mnt.rstrip("/") + "/")) and len(mnt) > best_len:
            best, best_len = p[0], len(mnt)
    return best


def drive_model(dev):
    """Lemez típusa a /sys alapján (nvme0n1p2 → nvme0 modellje; sdb1 → sdb gyártó+típus)."""
    if not dev or not dev.startswith("/dev/"):
        return None
    base = os.path.basename(dev)
    m = re.match(r"(nvme\d+)n\d+", base)
    if m:
        return _read(f"/sys/class/nvme/{m.group(1)}/model") or None
    m = re.match(r"(sd[a-z]+|mmcblk\d+|vd[a-z]+)", base)
    if m:
        blk = m.group(1)
        vend = _read(f"/sys/block/{blk}/device/vendor")
        mod = _read(f"/sys/block/{blk}/device/model")
        return " ".join(x for x in (vend, mod) if x and not x.startswith("0x")) or None
    return None


def is_removable(path, dev):
    if path.startswith(("/run/media/", "/media/")):
        return True
    m = re.match(r"/dev/(sd[a-z]+|mmcblk\d+)", dev or "")
    return bool(m) and _read(f"/sys/block/{m.group(1)}/removable") == "1"


# ---------------------------------------------------------------- rendszerfrissítések
def check_updates():
    """Elérhető frissítések: (csomaglista, hibaüzenet). Nem változtat a rendszeren, jelszó nem kell.
    Arch/CachyOS: checkupdates (pacman-contrib); Debian: apt; Fedora: dnf; + Flatpak."""
    pkgs, err = [], ""

    def run(cmd, timeout=180):
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    try:
        if shutil.which("pacman"):
            if shutil.which("checkupdates"):
                r = run(["checkupdates"])
                if r.returncode in (0, 2):              # 2 = nincs frissítés
                    pkgs += [ln.split()[0] + "  " + " ".join(ln.split()[1:])
                             for ln in r.stdout.splitlines() if ln.strip()]
                else:
                    err = "A frissítések ellenőrzése nem sikerült (nincs internet?)."
            else:
                err = "Telepítsd a pacman-contrib csomagot: sudo pacman -S pacman-contrib"
        elif shutil.which("apt"):
            r = run(["apt", "list", "--upgradable"])
            pkgs += [ln.split("/")[0] for ln in r.stdout.splitlines() if "/" in ln and "upgradable" in ln]
        elif shutil.which("dnf"):
            r = run(["dnf", "-q", "check-update"])
            if r.returncode == 100:
                pkgs += [ln.split()[0] for ln in r.stdout.splitlines() if ln and not ln.startswith(" ")
                         and len(ln.split()) >= 3]
        if shutil.which("flatpak"):
            r = run(["flatpak", "remote-ls", "--updates", "--columns=application"], timeout=120)
            pkgs += ["flatpak: " + ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
    except (OSError, subprocess.SubprocessError):
        err = err or "A frissítések ellenőrzése nem sikerült."
    return pkgs, err


def update_command() -> str:
    """A frissítés parancsa a terminálban (a jelszót a felhasználó írja be)."""
    parts = []
    if shutil.which("pacman"):
        parts.append("sudo pacman -Syu")
    elif shutil.which("apt"):
        parts.append("sudo apt update && sudo apt upgrade")
    elif shutil.which("dnf"):
        parts.append("sudo dnf upgrade")
    if shutil.which("flatpak"):
        parts.append("flatpak update")
    return "; ".join(parts) or "echo 'Ismeretlen csomagkezelő'"


# ---------------------------------------------------------------- külső eszközök akkuja
SYSFS_PS = "/sys/class/power_supply"
# UPower eszköztípusok → ikon (5 egér, 6 billentyűzet, 8 telefon, 10 tablet, 12 kontroller, 17/18/19/21 hang)
UPOWER_KIND = {5: "mouse", 6: "keyboard", 8: "smartphone", 10: "tablet", 12: "gamepad-2",
               17: "headphones", 18: "headphones", 19: "headphones", 21: "headphones"}
_LEVELS = {"full": 100, "high": 80, "normal": 55, "low": 20, "critical": 5}


def guess_kind(name: str) -> str:
    """Az ikon a névből, ha a rendszer nem mondja meg (pl. Logitech: „MX Keys S”, „MX Master 3S”)."""
    n = name.lower()
    if re.search(r"keys|keyboard|billenty|\bk\d{3}\b|craft", n):
        return "keyboard"
    if re.search(r"mouse|master|anywhere|trackball|ergo m|\b[mg]\d{3}\b|lift|pebble|mx vertical", n):
        return "mouse"
    if re.search(r"head|buds|airpods|wh-|wf-|earbud|fülhallgató|fejhallgató|jbl|bose", n):
        return "headphones"
    if re.search(r"controller|gamepad|dualsense|dualshock|xbox|joy-?con|8bitdo", n):
        return "gamepad-2"
    return "bluetooth"


def _upower_entry(d: dict):
    """Egy UPower-eszköz tulajdonságaiból a kártya adata; None, ha nem kell. A gép saját akkuja sem: azt a
    laptop_battery() olvassa."""
    typ = int(d.get("Type") or 0)
    if d.get("PowerSupply") or typ in (0, 1, 2, 3, 4) or not d.get("IsPresent", True):
        return None                                   # a gép saját akkuja / tápja / szünetmentes nem kell
    name = str(d.get("Model") or "").strip() or str(d.get("Vendor") or "").strip() or "Eszköz"
    pct = d.get("Percentage")
    state = int(d.get("State") or 0)
    return dict(name=name, kind=UPOWER_KIND.get(typ) or guess_kind(name),
                pct=int(round(float(pct))) if pct is not None else None,
                charging=state == 1, full=state == 4)


def _upower_busctl():
    """UPower a `busctl --json` kimenetéből (ugyanígy olvassa a lemezállapotot is) – None, ha nem megy."""
    from .lemezallapot import _busctl, _val
    lst = _busctl("call", "org.freedesktop.UPower", "/org/freedesktop/UPower",
                  "org.freedesktop.UPower", "EnumerateDevices", timeout=4)
    if not lst:
        return None
    try:
        paths = _val(lst["data"][0])
    except (KeyError, IndexError, TypeError):
        return None
    out = []
    for path in paths or []:
        r = _busctl("call", "org.freedesktop.UPower", str(path), "org.freedesktop.DBus.Properties",
                    "GetAll", "s", "org.freedesktop.UPower.Device", timeout=4)
        try:
            props = {k: _val(v) for k, v in _val(r["data"][0]).items()} if r else None
        except (KeyError, IndexError, TypeError, AttributeError):
            props = None
        e = _upower_entry(props) if props else None
        if e:
            out.append(e)
    return out


def _upower_devices():
    """UPower (ugyanez a KDE akkujelzőjének forrása): None, ha nem érhető el."""
    try:
        via_busctl = _upower_busctl()
    except Exception:                                 # noqa: BLE001
        via_busctl = None
    if via_busctl is not None:
        return via_busctl
    try:
        from PyQt6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage
    except ImportError:
        return None
    bus = QDBusConnection.systemBus()
    if not bus.isConnected():
        return None
    up = QDBusInterface("org.freedesktop.UPower", "/org/freedesktop/UPower", "org.freedesktop.UPower", bus)
    if not up.isValid():
        return None
    up.setTimeout(1500)
    msg = up.call("EnumerateDevices")
    if msg.type() == QDBusMessage.MessageType.ErrorMessage or not msg.arguments():
        return None
    out = []
    for obj in msg.arguments()[0] or []:
        path = obj.path() if hasattr(obj, "path") else str(obj)
        pr = QDBusInterface("org.freedesktop.UPower", path, "org.freedesktop.DBus.Properties", bus)
        pr.setTimeout(1500)
        r = pr.call("GetAll", "org.freedesktop.UPower.Device")
        if r.type() == QDBusMessage.MessageType.ErrorMessage or not r.arguments():
            continue
        try:
            d = {str(k): (v.variant() if hasattr(v, "variant") else v)
                 for k, v in dict(r.arguments()[0]).items()}
        except (TypeError, ValueError):
            continue
        e = _upower_entry(d)
        if e:
            out.append(e)
    return out


def _sysfs_names() -> list:
    try:
        return sorted(os.listdir(SYSFS_PS))
    except OSError:
        return []


def _sysfs_text(base: str, f: str) -> str:
    try:
        with open(os.path.join(base, f), encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def laptop_battery():
    """A laptop saját akkumulátora a kernel listájából, ugyanolyan adatokkal, mint a külső eszközöké; None, ha a
    gépben nincs akku (asztali gép). plugged: hálózatról megy. Két akkunál a közös töltöttség, a méretük arányában."""
    cells, mains = [], False
    for n in _sysfs_names():
        base = os.path.join(SYSFS_PS, n)
        kind = _sysfs_text(base, "type").lower()
        if kind in ("mains", "usb"):                  # az USB-C töltő „USB” néven látszik
            mains = mains or _sysfs_text(base, "online") not in ("", "0")
        if kind != "battery" or _sysfs_text(base, "scope").lower() == "device" or _sysfs_text(base, "present") == "0":
            continue                                  # a „Device” az egér, a billentyűzet és a többi külső eszköz
        cap = _sysfs_text(base, "capacity")
        pct = int(cap) if cap.isdigit() else _LEVELS.get(_sysfs_text(base, "capacity_level").lower())
        if pct is None:
            continue
        size = next((int(v) for f in ("energy_full", "charge_full") if (v := _sysfs_text(base, f)).isdigit()), 0)
        cells.append((min(100, pct), size, _sysfs_text(base, "status").lower()))
    if not cells:
        return None
    if not all(size for _pct, size, _state in cells):
        cells = [(pct, 1, state) for pct, _size, state in cells]
    states = {state for _pct, _size, state in cells}
    charging = "charging" in states
    return dict(name="Laptop", kind="laptop",
                pct=round(sum(pct * size for pct, size, _state in cells) / sum(size for _pct, size, _state in cells)),
                charging=charging, full=states == {"full"},
                plugged=charging or mains or states <= {"full", "not charging"})


def _sysfs_devices():
    """Tartalék: a kernel saját listája (a Logitech adó-vevős eszközök is itt vannak)."""
    out, rd = [], _sysfs_text
    for n in _sysfs_names():
        base = os.path.join(SYSFS_PS, n)
        if rd(base, "scope").lower() != "device":
            continue                                  # a gép saját akkuja „System”: laptop_battery()
        if rd(base, "present") == "0" or rd(base, "online") == "0":
            continue
        cap = rd(base, "capacity")
        pct = int(cap) if cap.isdigit() else _LEVELS.get(rd(base, "capacity_level").lower())
        name = rd(base, "model_name") or n
        status = rd(base, "status").lower()
        out.append(dict(name=name, kind=guess_kind(name), pct=pct,
                        charging=status == "charging", full=status == "full"))
    return out


SOLAAR_KIND = {"keyboard": "keyboard", "mouse": "mouse", "trackball": "mouse", "touchpad": "mouse",
               "headset": "headphones", "gamepad": "gamepad-2"}


def _solaar_name(raw: str) -> str:
    """Az eszköz neve, vagy üres szöveg, ha a Solaar épp nem tudta kiolvasni (ilyenkor nulla karakterek, „None”
    vagy „Device not found” áll a helyén)."""
    name = raw.strip()
    return name if name.isprintable() and "\ufffd" not in name and name not in ("None", "Device not found") else ""


def parse_solaar(text: str, every: bool = False) -> list:
    """A `solaar show` kimenete → eszközök akkuja. Eszközsor: „  1: MX Keys S”, alatta
    „     Kind : keyboard” és „     Battery: 45%, BatteryStatus.DISCHARGING.” Az alvó eszköznél csak
    „     Device is offline.” áll; every: ezek is kellenek, pct=None értékkel, és üres névvel azok is, amelyeknek
    a nevét most nem lehetett kiolvasni, vagy a párosítottak számához képest kimaradtak a listából."""
    out, dev, paired = [], None, 0
    for ln in text.split("\n"):
        m = re.match(r"^  Has (\d+) paired device", ln)
        if m:
            paired += int(m.group(1))
            continue
        m = re.match(r"^  (\d+):(.*)$", ln)
        if m:
            name = _solaar_name(m.group(2))
            dev = dict(name=name, kind=guess_kind(name), pct=None, charging=False, full=False)
            out.append(dev)
            continue
        if dev is None:
            continue
        m = re.match(r"^     Kind\s*:\s*(\w+)", ln)
        if m:
            dev["kind"] = SOLAAR_KIND.get(m.group(1).lower(), dev["kind"])
            continue
        m = re.match(r"^     Battery:\s*(\d+)%(?:,\s*BatteryStatus\.(\w+))?", ln)
        if m and int(m.group(1)):                    # 0%: üres válasz; a tényleg lemerült eszköz már nem felel
            st = (m.group(2) or "").upper()
            dev.update(pct=int(m.group(1)), charging=st in ("RECHARGING", "SLOW_RECHARGE", "ALMOST_FULL"),
                       full=st == "FULL", sure=bool(st))
    if every:
        return out + [dict(name="", kind="", pct=None) for _ in range(paired - len(out))]
    return [d for d in out if d["name"] and d["pct"] is not None]


SOLAAR_KEY = "home/solaar_known"             # {név: a legutóbb mért adat és ideje}
SOLAAR_KEEP = 7 * 86400                       # ennyi ideig marad kint egy párosított, de nem válaszoló eszköz


def remember_solaar(devs, known: dict, now: float) -> tuple:
    """(kirakandó eszközök, az új emlékezet). Az egér és a billentyűzet pár perc után elalszik, és olyankor nem
    árulja el a töltöttségét: ilyenkor a legutóbb mért érték marad kint („asleep”). devs: a párosított eszközök;
    None: most nem sikerült a lekérdezés, így mindegyik a régi értékével marad. Akinek a neve most nem volt
    olvasható, az a legutóbb látott, a listából hiányzó eszköz (lehetőleg ugyanolyan fajta)."""
    out, fresh = [], {name: old for name, old in known.items() if 0 <= now - old["at"] < SOLAAR_KEEP}
    if devs is None:
        devs = [dict(name=name, pct=None) for name in known]
    same = {name.casefold(): name for name in fresh}
    devs = [dict(d, name=same.get(d["name"].casefold(), d["name"])) for d in devs]   # „MX KEYS S” = „MX Keys S”
    listed = {d["name"] for d in devs}
    lost = sorted((n for n in fresh if n not in listed), key=lambda n: -fresh[n]["at"])
    for d in devs:
        if not d["name"]:
            if not lost:
                continue
            name = next((n for n in lost if fresh[n]["kind"] == d.get("kind")), lost[0])
            lost.remove(name)
            d = dict(name=name, pct=None)
        old = fresh.get(d["name"])
        if d["pct"] is None or not d.get("sure", True) and old:    # állapot nélkül a százalék is téves (pl. 1%)
            if old:
                out.append(dict(name=d["name"], kind=old["kind"], pct=old["pct"], charging=False, full=False,
                                asleep=True))
            continue
        fresh[d["name"]] = dict(kind=d["kind"], pct=d["pct"], at=now)
        out.append({k: d[k] for k in ("name", "kind", "pct", "charging", "full")})
    names = [d["name"] for d in out]                         # a sorrend hibás lekérdezésnél se változzon
    return out, {name: fresh[name] for name in [*names, *(n for n in fresh if n not in names)]}


def _solaar_known(settings) -> dict:
    try:
        data = json.loads(str(settings.value(SOLAAR_KEY, "{}") or "{}"))
        return {str(k): dict(kind=str(v["kind"]), pct=int(v["pct"]), at=float(v["at"])) for k, v in data.items()
                if _solaar_name(str(k)) and int(v["pct"]) > 0}    # régebben hibásan kiolvasott adat is bekerülhetett
    except (ValueError, TypeError, KeyError, AttributeError):
        return {}


def _solaar_devices():
    """Logitech-eszközök a Solaaron át (ha a UPower nem látja őket, pl. Bolt vevővel). Lassú (10-30 mp),
    ezért a Kezdőlap háttérszálon hívja."""
    if not shutil.which("solaar"):
        return []
    try:
        r = subprocess.run(["solaar", "show"], capture_output=True, encoding="utf-8", errors="replace", timeout=50)
        devs = parse_solaar(r.stdout, every=True) if r.returncode == 0 else None
        devs = devs or None                                      # van vevő, de egy eszközt sem ad: most nem olvasható
        if "No supported device found" in r.stderr:              # kihúzták a vevőt
            devs = []
    except (OSError, subprocess.SubprocessError):
        devs = None
    settings = QSettings(APP_ID, APP_ID)
    known = _solaar_known(settings)
    out, fresh = remember_solaar(devs, known, time.time())
    if fresh != known:
        settings.setValue(SOLAAR_KEY, json.dumps(fresh, ensure_ascii=False))
    return out


def peripheral_batteries() -> list:
    """A csatlakozott külső eszközök (egér, billentyűzet, fejhallgató, kontroller…) akkuja.
    Elem: dict(name, kind, pct, charging, full). Névre egyszer szerepel minden eszköz."""
    try:
        devs = _upower_devices()
    except Exception:                                 # noqa: BLE001
        devs = None
    if not devs:
        devs = _sysfs_devices()                       # tartalék: a kernel listája (Logitech adó-vevő is)
    if not devs:
        devs = _solaar_devices()                      # végül: a Solaar (Logitech Bolt / Unifying)
    seen, out = set(), []
    for d in devs:
        if d["pct"] is None or d["name"].lower() in seen:
            continue
        seen.add(d["name"].lower())
        out.append(d)
    return out


# ---------------------------------------------------------------- zárolás, kijelentkezés, újraindítás, leállítás
def _dbus_call(service, path, iface, method, *args) -> bool:
    """Munkamenet-buszos hívás; igaz, ha a szolgáltatás válaszolt (nem hiba jött vissza)."""
    try:
        from PyQt6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage
    except ImportError:
        return False
    i = QDBusInterface(service, path, iface, QDBusConnection.sessionBus())
    if not i.isValid():
        return False
    i.setTimeout(3000)
    return i.call(method, *args).type() != QDBusMessage.MessageType.ErrorMessage


def _detached(cmd) -> bool:
    if not shutil.which(cmd[0]):
        return False
    r = QProcess.startDetached(cmd[0], cmd[1:])
    return bool(r[0] if isinstance(r, tuple) else r)


def power_action(action: str) -> bool:
    """lock / logout / reboot / shutdown. KDE-ben a Plasma saját útját használja (rendben
    elmenti a munkamenetet), máshol a systemd/loginctl parancsait."""
    if action == "lock":
        return (_dbus_call("org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver", "Lock")
                or _dbus_call("org.cinnamon.ScreenSaver", "/org/cinnamon/ScreenSaver",
                              "org.cinnamon.ScreenSaver", "Lock", "")
                or _detached(["loginctl", "lock-session"]))
    kde = {"logout": "logout", "reboot": "logoutAndReboot", "shutdown": "logoutAndShutdown"}[action]
    if _dbus_call("org.kde.Shutdown", "/Shutdown", "org.kde.Shutdown", kde):          # Plasma 6
        return True
    old = {"logout": (0, 0, 0), "reboot": (0, 1, 0), "shutdown": (0, 2, 0)}[action]     # Plasma 5
    if _dbus_call("org.kde.ksmserver", "/KSMServer", "org.kde.KSMServerInterface", "logout", *old):
        return True
    if action == "logout":                                       # Cinnamon (Mint), GNOME, MATE, Xfce
        for cmd in (["cinnamon-session-quit", "--logout", "--no-prompt"],
                    ["gnome-session-quit", "--logout", "--no-prompt"],
                    ["mate-session-save", "--logout"], ["xfce4-session-logout", "--logout"]):
            if _detached(cmd):
                return True
        sid = os.environ.get("XDG_SESSION_ID", "")
        return bool(sid) and _detached(["loginctl", "terminate-session", sid])
    return _detached(["systemctl", "reboot" if action == "reboot" else "poweroff"])


def open_terminal(command: str, mark: str = "") -> bool:
    """Terminál nyitása a megadott paranccsal (Konsole, GNOME Terminal, … ami van).
    mark: a parancssorba kerülő jel, amelyről a Kapocs felismeri, melyik ablak az övé."""
    script = f"{command}; echo; read -rp 'Kész. Enter a bezáráshoz… '"
    tail = [mark] if mark else []                            # a bash -c után ez csak a $0 értéke
    for term, args in (("konsole", ["-e", "bash", "-c", script]),
                       ("kgx", ["--", "bash", "-c", script]),
                       ("gnome-terminal", ["--", "bash", "-c", script]),
                       ("xfce4-terminal", ["-x", "bash", "-c", script]),
                       ("alacritty", ["-e", "bash", "-c", script]),
                       ("kitty", ["bash", "-c", script]),
                       ("xterm", ["-e", "bash", "-c", script])):
        if shutil.which(term):
            r = QProcess.startDetached(term, args + tail)
            return bool(r[0] if isinstance(r, tuple) else r)
    return False


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
