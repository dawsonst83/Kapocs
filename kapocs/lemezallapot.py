"""NVMe-lemezek egészsége (SMART) a UDisks2-n át – rendszergazdai jog nélkül.

A UDisks2 (2.10+) az NVMe-vezérlőkhöz ad egy NVMe.Controller felületet: a kritikus
figyelmeztetések és az üzemórák tulajdonságként olvashatók, a többi (kopás, tartalék, médiahibák)
a SmartGetAttributes() hívással. A `busctl --json` kimenetét dolgozzuk fel, így nem kell hozzá
külön Python-csomag. Kézi próba:  python3 -m kapocs.lemezallapot
"""
import json
import os
import shutil
import subprocess

UDISKS = "org.freedesktop.UDisks2"
NVME_IF = "org.freedesktop.UDisks2.NVMe.Controller"
DRIVE_IF = "org.freedesktop.UDisks2.Drive"
ATA_IF = "org.freedesktop.UDisks2.Drive.Ata"
BLOCK_IF = "org.freedesktop.UDisks2.Block"
PARTITION_IF = "org.freedesktop.UDisks2.Partition"

CRITICAL_TEXT = {
    "spare": "elfogyóban a tartalék terület",
    "temperature": "túlmelegedett",
    "degraded": "megbízhatósága csökkent",
    "readonly": "csak olvasható lett",
    "volatile_mem": "a gyorsítótár mentése meghibásodott",
    "pmr_readonly": "a tartós memória csak olvasható",
}

GOOD, WARN, BAD, UNKNOWN = "jo", "figyelj", "rossz", "ismeretlen"


def _busctl(*args, timeout=8):
    if not shutil.which("busctl"):
        return None
    try:
        # jelszót soha ne kérjen (különben félóránként felugrana egy ablak)
        r = subprocess.run(["busctl", "--system", "--json=short",
                            "--allow-interactive-authorization=no", *args],
                           capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout)
    except ValueError:
        return None


def _val(v):
    """A busctl a változó típusú értékeket {"type": …, "data": …} alakban adja."""
    while isinstance(v, dict) and set(v) == {"type", "data"}:
        v = v["data"]
    return v


def _sys_read(path):
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            return f.read().strip()
    except OSError:
        return ""


def sys_controllers(sys_root="/sys/class/nvme") -> dict:
    """{sorozatszám: 'nvme0', …} a /sys alapján."""
    out = {}
    try:
        names = os.listdir(sys_root)
    except OSError:
        return out
    for n in names:
        serial = _sys_read(os.path.join(sys_root, n, "serial"))
        if serial:
            out[serial] = n
    return out


def life_left(percent_used) -> int:
    """A hátralévő élettartam %-ban (a gyártó becslése: 100 − elhasznált, 0 alá nem megy)."""
    return max(0, 100 - int(percent_used))


def assess(info: dict) -> tuple:
    """(szint, rövid szöveg, részletek listája) a SMART-adatokból."""
    crit = [c for c in info.get("critical", []) if c]
    used = info.get("percent_used")
    spare, thresh = info.get("avail_spare"), info.get("spare_thresh")
    media = info.get("media_errors") or 0
    level, notes = GOOD, []
    for c in crit:
        notes.append(CRITICAL_TEXT.get(c, c))
        level = WARN if c == "temperature" and level != BAD else BAD
    if spare is not None and thresh is not None and spare <= thresh:
        level = BAD
        if "elfogyóban a tartalék terület" not in notes:
            notes.append("elfogyóban a tartalék terület")
    if used is not None:
        if used >= 100:
            level = BAD
            notes.append("elérte a gyártó által becsült élettartamot")
        elif used >= 80 and level == GOOD:
            level = WARN
            notes.append("a becsült élettartam vége felé jár")
    if media:
        if level == GOOD:
            level = WARN
        notes.append(f"{media} adathiba (médiahiba)")
    if used is None and not crit and spare is None and not media:
        if info.get("updated"):
            return GOOD, "nincs hibajelzés", notes      # a részletek nem olvashatók, de hiba nincs
        return UNKNOWN, "állapot nem olvasható", notes
    if level == GOOD:
        short = f"egészséges, {life_left(used)}% élettartam" if used is not None else "egészséges"
    elif level == WARN:
        short = "figyelj rá: " + notes[0]
    else:
        short = "cseréld hamarosan: " + notes[0]
    return level, short, notes


def nvme_health() -> dict:
    """{'nvme0': {...}, …}: modell, kritikus figyelmeztetések, kopás %, tartalék, médiahibák,
    üzemórák, írt adat, váratlan leállások; mellé 'level', 'short', 'notes'. Üres, ha nem elérhető."""
    data = _busctl("call", UDISKS, "/org/freedesktop/UDisks2",
                   "org.freedesktop.DBus.ObjectManager", "GetManagedObjects")
    try:
        objects = _val(data["data"][0]) if data else {}
    except (KeyError, IndexError, TypeError):
        objects = {}
    serials = sys_controllers()
    out = {}
    for path, ifaces in (objects or {}).items():
        nv = ifaces.get(NVME_IF)
        if not nv:
            continue
        drive = ifaces.get(DRIVE_IF, {})
        serial = str(_val(drive.get("Serial", "")) or "").strip()
        name = serials.get(serial)
        if not name:
            continue
        info = {
            "path": path,
            "model": str(_val(drive.get("Model", "")) or ""),
            "serial": serial,
            "critical": [str(x) for x in (_val(nv.get("SmartCriticalWarning", [])) or [])],
            "power_on_hours": int(_val(nv.get("SmartPowerOnHours", 0)) or 0),
            "updated": int(_val(nv.get("SmartUpdated", 0)) or 0),
        }
        attrs = _busctl("call", UDISKS, path, NVME_IF, "SmartGetAttributes", "a{sv}", "0")
        try:
            a = _val(attrs["data"][0]) if attrs else {}
        except (KeyError, IndexError, TypeError):
            a = {}
        for key in ("percent_used", "avail_spare", "spare_thresh", "media_errors",
                    "unsafe_shutdowns", "power_cycles", "total_data_written", "total_data_read"):
            v = _val(a.get(key)) if isinstance(a, dict) else None
            if isinstance(v, (int, float)):
                info[key] = int(v)
        info["level"], info["short"], info["notes"] = assess(info)
        out[name] = info
    return out


def sata_health() -> dict:
    """{'sda': {...}, …}: a SATA- és USB-lemezek állapota: hiba előrejelzése, hőmérséklet, üzemóra. Csak azt adja
    vissza, amit a UDisks2 már tud (alvó lemezt nem ébreszt); amelyikről nincs adat, az kimarad."""
    data = _busctl("call", UDISKS, "/org/freedesktop/UDisks2",
                   "org.freedesktop.DBus.ObjectManager", "GetManagedObjects")
    try:
        objects = _val(data["data"][0]) if data else {}
    except (KeyError, IndexError, TypeError):
        objects = {}
    out = {}
    for path, ifaces in (objects or {}).items():
        block = ifaces.get(BLOCK_IF)
        if not block or PARTITION_IF in ifaces:
            continue
        holder = objects.get(str(_val(block.get("Drive", "")) or ""), {})
        ata, drive = holder.get(ATA_IF), holder.get(DRIVE_IF, {})
        if not ata or not int(_val(ata.get("SmartUpdated", 0)) or 0):
            continue
        failing = bool(_val(ata.get("SmartFailing", False)))
        info = {"model": str(_val(drive.get("Model", "")) or ""), "serial": str(_val(drive.get("Serial", "")) or "").strip(),
                "power_on_hours": int(_val(ata.get("SmartPowerOnSeconds", 0)) or 0) // 3600,
                "level": BAD if failing else GOOD,
                "short": "cseréld hamarosan: a lemez hibát jelez" if failing else "nincs hibajelzés",
                "notes": ["a lemez saját vizsgálata közeli meghibásodást jelez"] if failing else []}
        kelvin = float(_val(ata.get("SmartTemperature", 0)) or 0)
        if kelvin > 273:
            info["temperature"] = round(kelvin - 273.15)
        out[os.path.basename(path)] = info
    return out


def detail_text(info: dict) -> str:
    """Többsoros részletezés a kártya buboréksúgójához."""
    rows = [f"{info.get('model') or 'NVMe'}  ({info.get('serial', '')})"]
    if "percent_used" in info:
        rows.append(f"Hátralévő élettartam: {life_left(info['percent_used'])}% (a gyártó becslése)")
    if "avail_spare" in info:
        rows.append(f"Tartalék terület: {info['avail_spare']}% (határ: {info.get('spare_thresh', '?')}%)")
    if info.get("power_on_hours"):
        rows.append(f"Üzemidő: {info['power_on_hours']:,} óra".replace(",", " "))
    if "total_data_written" in info:
        tb = info["total_data_written"] / 1e12
        rows.append(f"Eddig írva: {tb:.1f} TB".replace(".", ","))
    if "media_errors" in info:
        rows.append(f"Médiahibák: {info['media_errors']}")
    if "unsafe_shutdowns" in info:
        rows.append(f"Váratlan leállások: {info['unsafe_shutdowns']}")
    for n in info.get("notes", []):
        rows.append("⚠ " + n)
    return "\n".join(rows)


if __name__ == "__main__":
    h = nvme_health()
    if not h:
        print("Nem sikerült NVMe-állapotot olvasni (kell: udisks2 2.10+ és busctl).")
    for name, info in sorted(h.items()):
        print(f"{name}: {info['short']}")
        print("   " + detail_text(info).replace("\n", "\n   "))
