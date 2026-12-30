"""Az Élő tolmács erőforrásai: szálak, videókártya, a háttérfolyamat terhelése és a modellválasztó sebességpróba."""
import glob
import os

# A Whisper-modellek egymáshoz mért számítási igénye (a Small = 1) és körülbelüli memóriája processzoron, MB-ban
WEIGHT = {"tiny": 0.22, "base": 0.38, "small": 1.0, "medium": 2.8, "large-v3": 5.2}
MEMORY = {"tiny": 250, "base": 350, "small": 800, "medium": 2000, "large-v3": 3700}
GOOD = 0.35                                  # egy másodperc hangra legfeljebb ennyi számítás: így marad tartalék a videónak


def available_cpus() -> int:
    """A folyamatnak ténylegesen engedélyezett processzorok száma."""
    try:
        return max(1, len(os.sched_getaffinity(0)))
    except (AttributeError, OSError):
        return os.cpu_count() or 1


def threads(device="auto") -> int:
    count = available_cpus()
    if device == "eco" or count <= 2:
        return min(2, count)
    return max(2, min(8, count // 2))


def load_cuda():
    """A külön telepített CUDA-könyvtár betöltése a tolmács saját környezetéből, ha van."""
    import ctypes
    import sysconfig
    for path in sorted(glob.glob(os.path.join(sysconfig.get_paths()["purelib"], "nvidia", "*", "lib", "lib*.so*")),
                       key=lambda p: ("cublas.so" in p, p)):
        if "cublas" in path or "nvrtc" in path:
            try:
                ctypes.CDLL(path, ctypes.RTLD_GLOBAL)
            except OSError:
                continue


def recommended(measured, ratio, memory_mb) -> str:
    """A legnagyobb modell, amelyik a mért sebességből számolva kényelmesen élőben fut.
    measured: a kimért modell; ratio: hány másodperc alatt dolgozott fel egy másodperc hangot."""
    unit = ratio / WEIGHT[measured]
    fits = [m for m in WEIGHT if unit * WEIGHT[m] <= GOOD and MEMORY[m] * 1.5 <= memory_mb]
    return fits[-1] if fits else "tiny"


def free_memory_mb() -> int:
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            return next(int(line.split()[1]) // 1024 for line in f if line.startswith("MemAvailable"))
    except (OSError, StopIteration, ValueError):
        return 0


class Load:
    """Egy folyamat processzor- és memóriahasználata; a processzor a teljes géphez mérve, százalékban."""

    def __init__(self, pid):
        self.pid, self.last = pid, None

    def sample(self):
        """(processzor % vagy None az első méréskor, memória bájtban), vagy None, ha a folyamat már nem fut."""
        import time
        try:
            with open(f"/proc/{self.pid}/stat", encoding="utf-8", errors="replace") as f:
                fields = f.read().rsplit(")", 1)[1].split()
            with open(f"/proc/{self.pid}/statm", encoding="ascii") as f:
                memory = int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
        except (OSError, IndexError, ValueError):
            return None
        used, now, before = (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK"), time.monotonic(), self.last
        self.last = (used, now)
        share = None if before is None or now <= before[1] else 100 * (used - before[0]) / (now - before[1]) / (os.cpu_count() or 1)
        return share, memory


def free_vram_mb():
    """Az első NVIDIA kártya szabad memóriája a modell betöltése előtt."""
    import subprocess
    try:
        out = subprocess.run(["nvidia-smi", "-i", "0", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=3, check=True)
        return int(out.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def suggested_profile(model, sample, memory):
    """Más modellekre becsült futásidő, tartalékkal a videónak és a Qwennek."""
    unit = sample["arany"] / WEIGHT[model.removeprefix("whisper-")]
    other = (sample.get("forditas", .5) + sample["hangido"]) / sample["hossz"]
    if (sample["eszkoz"] == "NVIDIA GPU" and (sample.get("vram") or 0) >= 6000 and memory >= 10000 and "forditas" in sample
            and unit * WEIGHT["large-v3"] <= GOOD and other < .2):
        return "ultra"
    if memory >= 2500 and unit <= GOOD and unit + other <= .7:
        return "normal"
    return "eco"
