"""Amit egy meghajtóról jelszó nélkül ki lehet olvasni: modell, típus, fájlrendszer, állapot, hőmérséklet, üzemidő.

A Meghajtók lap sorai mutatják (meghajtovalaszto.py). A lekérdezés pár tizedmásodperc, ezért háttérszálon fut;
Qt-ablakhoz itt semmi nem nyúl. Lemezt nem ébreszt fel: csak azt olvassa, amit a rendszer már tud róla.
"""
import glob
import json
import os
import re
import subprocess
import time
from dataclasses import dataclass, field

from .common import human_size
from .halozati import parse_mounts
from .lemezallapot import BAD, GOOD, UNKNOWN, WARN, detail_text, life_left, nvme_health, sata_health
from .meghajtok import HOME_KEY
from .nyelv import tr

NVME_ROOT, BLOCK_ROOT = "/sys/class/nvme", "/sys/class/block"
HEALTH_TTL = 300                               # ennyi mp-enként kérdezi le újra a lemezek állapotát
COLUMNS = "NAME,PATH,TYPE,FSTYPE,MOUNTPOINTS,MODEL,SERIAL,TRAN,ROTA,RM"
FS_NAMES = {"cifs": "SMB", "smb3": "SMB", "nfs": "NFS", "nfs4": "NFS", "fuse.sshfs": "SFTP", "ntfs3": "NTFS",
            "ntfs": "NTFS", "fuseblk": "NTFS", "vfat": "FAT32", "exfat": "exFAT"}
_health = {"at": None, "nvme": {}, "sata": {}}


@dataclass
class Facts:
    """Egy sor adatai. details: a név alatti sor részei; cells: (felirat, érték) a jobb szélen."""
    details: list = field(default_factory=list)
    cells: list = field(default_factory=list)
    level: str = UNKNOWN
    badge: str = ""
    tip: str = ""


def block_devices(tree: list) -> tuple:
    """({csatolási pont: (kötet, lemez)}, {eszközfájl: (kötet, lemez)}) az lsblk fájából."""
    mounts, paths = {}, {}

    def walk(nodes, disk=None):
        for node in nodes:
            top = disk or node
            paths[node.get("path")] = (node, top)
            for point in node.get("mountpoints") or []:
                if point:
                    mounts[os.path.normpath(point)] = (node, top)
            walk(node.get("children") or [], top)
    walk(tree)
    return mounts, paths


def read_blocks() -> tuple:
    try:
        r = subprocess.run(["lsblk", "-J", "-o", COLUMNS], capture_output=True, text=True, timeout=10)
        return block_devices(json.loads(r.stdout)["blockdevices"])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return {}, {}


def volume_of(drive, mounts: dict, paths: dict):
    """(kötet, lemez), amelyiken a meghajtó van; None, ha nem helyi lemez."""
    if drive.network or drive.cloud:
        return None
    if drive.device and os.path.realpath(drive.device) in paths:
        return paths[os.path.realpath(drive.device)]
    if not drive.usable:
        return paths.get(drive.path)
    path = os.path.normpath(drive.path)
    while path not in mounts:                                # a legközelebbi csatolási pont fölfelé
        if path == "/":
            return None
        path = os.path.dirname(path)
    return mounts[path]


def kind_of_disk(disk: dict) -> str:
    bus, name = disk.get("tran") or "", disk.get("name") or ""
    if bus == "nvme" or name.startswith("nvme"):
        return tr("NVMe SSD")
    if name.startswith("mmcblk"):
        return tr("Memóriakártya")
    if bus == "usb":
        return tr("USB-meghajtó")
    return tr("Merevlemez") if disk.get("rota") else tr("SSD")


def controller(name: str) -> str:
    """nvme0n1p2 → nvme0"""
    m = re.match(r"(nvme\d+)n\d+", name or "")
    return m.group(1) if m else ""


def _degrees(pattern: str):
    for path in glob.glob(pattern):
        try:
            with open(path, encoding="ascii") as f:
                value = int(f.read()) / 1000
        except (OSError, ValueError):
            continue
        if 0 < value < 130:
            return round(value)
    return None


def disk_health(disk: dict, nvme: dict, sata: dict) -> dict:
    """Ennek a lemeznek az állapota; a hőmérséklet mindig a pillanatnyi, ha a rendszer méri."""
    name, serial = disk.get("name") or "", (disk.get("serial") or "").strip()
    ctrl = next((key for key, info in nvme.items() if serial and info.get("serial") == serial), controller(name))
    info = dict(nvme.get(ctrl) or sata.get(name) or {})
    now = (_degrees(os.path.join(NVME_ROOT, ctrl, "hwmon*", "temp1_input")) if ctrl else
           _degrees(os.path.join(BLOCK_ROOT, name, "device", "hwmon", "hwmon*", "temp1_input"))) if name else None
    if now is not None:
        info["temperature"] = now
    return info


def badge(info: dict) -> str:
    level = info.get("level", UNKNOWN)
    if level == GOOD:
        used = info.get("percent_used")
        return tr("Egészséges") + (f" · {life_left(used)}% {tr('élettartam')}" if used is not None else "")
    return {WARN: tr("Figyelj rá"), BAD: tr("Cseréld hamarosan")}.get(level, "")


def age(hours: int) -> str:
    days = int(hours) // 24
    return f"{days:,} {tr('nap')}".replace(",", " ") if days else f"{int(hours)} {tr('óra')}"


def facts_for(drive, mounts, paths, nvme, sata, mount_types=None) -> Facts:
    path = os.path.normpath(drive.path)
    if drive.cloud or drive.network:
        fs = (mount_types or {}).get(path, "")
        server = drive.network if isinstance(drive.network, str) else ""
        if getattr(drive, "ftp_protocol", ""):
            return Facts([tr("FTP / NAS"), drive.ftp_protocol, server, drive.path])
        kind = tr("Felhő") if drive.cloud else tr("Hálózati meghajtó")
        return Facts([x for x in (kind, server, FS_NAMES.get(fs, "rclone" if "rclone" in fs else ""), drive.path) if x])
    found = volume_of(drive, mounts, paths)
    if found is None:
        return Facts([drive.path])
    part, disk = found
    root = mounts.get("/")
    if drive.key == HOME_KEY and root is not None and root[0] is part:       # a lemez adatai a Rendszer sorában vannak
        return Facts([tr("Saját fájljaid"), tr("a Rendszer lemezén"), drive.path])
    fs = part.get("fstype") or ""
    details = [(disk.get("model") or "").strip(), kind_of_disk(disk), FS_NAMES.get(fs, fs), part.get("path") or ""]
    if drive.path not in details:
        details.append(drive.path)
    info = disk_health(disk, nvme, sata)
    cells = []
    if info.get("temperature"):
        cells.append((tr("Hőmérséklet"), f"{info['temperature']} °C"))
    if info.get("power_on_hours"):
        cells.append((tr("Üzemidő"), age(info["power_on_hours"])))
    if info.get("total_data_written"):
        cells.append((tr("Eddig írt adat"), human_size(info["total_data_written"])))
    level = info.get("level", UNKNOWN)
    return Facts([x for x in details if x], cells, level, badge(info), detail_text(info) if level != UNKNOWN else "")


def _mount_types() -> dict:
    try:
        with open("/proc/mounts", encoding="utf-8", errors="replace") as f:
            return {point: fs for _dev, point, fs, _options in parse_mounts(f.read())}
    except OSError:
        return {}


def collect(drives: list) -> dict:
    """{a meghajtó kulcsa: Facts}. Háttérszálról hívandó."""
    mounts, paths = read_blocks()
    if _health["at"] is None or time.monotonic() - _health["at"] > HEALTH_TTL:
        _health.update(nvme=nvme_health(), sata=sata_health(), at=time.monotonic())
    types = _mount_types()
    return {d.key: facts_for(d, mounts, paths, _health["nvme"], _health["sata"], types) for d in drives}
