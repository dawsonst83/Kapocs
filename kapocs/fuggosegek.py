"""CachyOS / KDE Plasma. A telepítő Qt nélkül is futtatja ezt a modult."""
from pathlib import Path
import json
import subprocess
import sys

PACMAN = "/usr/bin/pacman"
SYSTEMCTL = "/usr/bin/systemctl"
SERVICE = "clamav-freshclam.service"
TIMER = "clamav-freshclam-once.timer"
CORE = ("python", "python-pyqt6", "python-pyqt6-webengine", "qt6-svg", "openssl", "clamav")
TOOLS = ("magic-wormhole", "pacman-contrib", "7zip", "python-qrcode", "iw", "ffmpegthumbnailer",
         "libtorrent-rasterbar", "yt-dlp", "ffmpeg", "rclone", "fuse3", "python-pynacl",
         "udisks2", "konsole", "clamui", "kdeconnect", "scrcpy", "android-tools", "kio-gdrive",
         "kio-fuse", "kwallet", "kio", "polkit", "spectacle", "xdg-utils", "libnotify", "libarchive",
         "pciutils", "bubblewrap", "curl", "openssh", "unrar", "flatpak", "firefox", "tailscale",
         "wireproxy", "wireguard-tools", "restic", "borg", "solaar", "openrgb", "coolercontrol",
         "scx-scheds", "scx-tools", "python-twisted", "poppler")
DESKTOP = ("gcc", "pkgconf", "qt6-base", "qt6-wayland", "layer-shell-qt")


ALL = CORE + TOOLS + DESKTOP
NORMAL = CORE + DESKTOP + ("magic-wormhole", "pacman-contrib", "7zip", "python-qrcode",
    "ffmpegthumbnailer", "libtorrent-rasterbar", "yt-dlp", "ffmpeg", "rclone", "fuse3",
    "python-pynacl", "udisks2", "konsole", "kdeconnect", "kio", "kwallet", "spectacle",
    "xdg-utils", "libnotify", "libarchive", "curl", "openssh", "poppler")
PROFILES = {"minimal": CORE, "normal": NORMAL, "full": ALL}


def selected(names):
    if not names or not set(names).issubset(ALL):
        raise ValueError("Érvénytelen csomagválasztás.")
    return [name for name in ALL if name in names]


def missing():
    packages = CORE + TOOLS + DESKTOP
    result = subprocess.run([PACMAN, "-T", *packages], capture_output=True, text=True, timeout=10)
    names = set(result.stdout.splitlines())
    if result.returncode not in (0, 127) or bool(result.returncode) != bool(names) or not names.issubset(packages):
        raise RuntimeError("Nem sikerült lekérdezni a telepített csomagokat.")
    return [name for name in packages if name in names]


def database_ready(folder=Path("/var/lib/clamav")):
    return all(any(f.is_file() and f.stat().st_size for f in folder.glob(name + ".c?d"))
               for name in ("main", "daily"))


def service_state(action, unit):
    return subprocess.run([SYSTEMCTL, action, "--quiet", unit], capture_output=True, timeout=5).returncode == 0


def plan():
    packages = missing()
    database = not database_ready()
    timer = not any(service_state("is-enabled", unit) or service_state("is-active", unit)
                    for unit in (SERVICE, TIMER))
    return packages, database, timer


def repo_packages():
    """A tárolókban elérhető csomagok a gépen lévő csomaglista szerint (friss gépen üres is lehet)."""
    result = subprocess.run([PACMAN, "-Sql"], capture_output=True, text=True, timeout=30)
    return set(result.stdout.splitlines()) if result.returncode == 0 else set()


def confirm(question):
    try:
        return input(question + " [i/N] ").strip().lower() in ("i", "igen", "y", "yes")
    except EOFError:                      # nincs, aki válaszoljon: a rendszerhez nem nyúl
        return False


def install(packages):
    """Igaz, ha a pacman hiba nélkül végzett. Egy hiányzó kiegészítő nem akadályozza a többit."""
    packages = selected(packages)
    available = repo_packages()
    if not available or not available.issuperset(name for name in packages if name in CORE + DESKTOP):
        return False
    needed = [name for name in packages if name in available]
    return not needed or subprocess.run(["sudo", PACMAN, "-S", "--needed", *needed]).returncode == 0


def install_missing(packages):
    if not install(packages):
        # Csak -Sy után telepíteni részleges frissítés lenne, ezért a teljes rendszer frissül, de csak engedéllyel.
        print("A csomagok telepítése nem sikerült. Ennek gyakran a régi vagy hiányzó csomaglista az oka.\n"
              "A lista frissítése az egész rendszert is frissíti (sudo pacman -Syu).", file=sys.stderr, flush=True)
        if confirm("Frissüljön a rendszer, és utána újrapróbálja?"):
            if subprocess.run(["sudo", PACMAN, "-Syu"]).returncode == 0:
                retry = [name for name in missing() if name in packages]
                if retry:
                    install(retry)
    remaining = [name for name in missing() if name in packages]
    if remaining:
        print("Nem települt:", ", ".join(remaining), file=sys.stderr)
        if set(remaining).intersection(CORE + DESKTOP):
            raise RuntimeError("Hiányzik egy alapcsomag. Ellenőrizd a pacman üzeneteit.")


def update_database():
    """A vírusadatbázis letöltése. Hiba esetén csak figyelmeztet: a Kapocs nélküle is települ és fut."""
    if not service_state("is-active", SERVICE):
        subprocess.run(["sudo", "/usr/bin/freshclam"])
    if not database_ready():
        print("FIGYELEM: a ClamAV vírusadatbázisa most nem töltődött le, addig a víruskeresés nem működik. "
              "A napi frissítés később pótolhatja, vagy indítsd el kézzel: sudo freshclam", file=sys.stderr)


def repair(profile="full"):
    packages, database, timer = plan()
    packages = [name for name in packages if name in PROFILES[profile]]
    if packages:
        print("Hiányzó csomagok:", ", ".join(packages), flush=True)
        install_missing(packages)
    if database and not database_ready():
        update_database()
    if timer and subprocess.run(["sudo", SYSTEMCTL, "enable", "--now", TIMER]).returncode:
        print("FIGYELEM: a napi FreshClam-frissítés nem kapcsolódott be. Kézzel: "
              f"sudo systemctl enable --now {TIMER}", file=sys.stderr)
    remaining, db_missing, timer_missing = plan()
    remaining = [name for name in remaining if name in PROFILES[profile]]
    if remaining:
        print("Hiányzó kiegészítők: " + ", ".join(remaining), file=sys.stderr)
    if remaining or db_missing or timer_missing:
        print("A Kapocs használható. A pótlás megismételhető: Beállítások → Biztonság → "
              "Összetevők ellenőrzése és pótlása.", file=sys.stderr)
        return
    print("A csomagok és a ClamAV adatbázisfájljai rendelkezésre állnak.")


def install_selection(names, antivirus=False):
    """Csak a kiválasztott hiányzó csomagok. Nincs automatikus rendszerfrissítés."""
    wanted = selected(names)
    if antivirus and "clamav" not in wanted:
        raise ValueError("A vírusvédelem javításához jelöld ki a ClamAV csomagot.")
    absent = set(missing())
    pending = [name for name in wanted if name in absent]
    if pending and not install(pending):
        raise RuntimeError("A telepítés megszakadt. Ellenőrizd a tárolókat és a pacman üzenetét.")
    remaining = [name for name in missing() if name in wanted]
    if remaining:
        raise RuntimeError("Nem települt: " + ", ".join(remaining))
    if antivirus:
        _, database, timer = plan()
        if database:
            update_database()
        if timer:
            subprocess.run(["sudo", SYSTEMCTL, "enable", "--now", TIMER], check=True)
        if any(plan()[1:]):
            raise RuntimeError("A vírusvédelem még nem teljes. Ellenőrizd a FreshClam állapotát.")


def offer(parent, automatic=False):
    from .osszetevok import open_manager
    open_manager(parent, automatic)


def cli(args):
    import argparse
    parser = argparse.ArgumentParser()
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--repair", action="store_true")
    actions.add_argument("--status", action="store_true")
    actions.add_argument("--selected", nargs="+", choices=ALL)
    parser.add_argument("--profile", choices=PROFILES, default="full")
    parser.add_argument("--antivirus", action="store_true")
    options = parser.parse_args(args)
    if options.status:
        packages, database, timer = plan()
        available = repo_packages() if packages else set()
        print(json.dumps(dict(missing=packages, available=sorted(available.intersection(ALL)),
                              database=database, timer=timer)))
    elif options.repair:
        repair(options.profile)
    elif options.selected:
        install_selection(options.selected, options.antivirus)
    else:
        print(plan())


if __name__ == "__main__":
    try:
        cli(sys.argv[1:])
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"A pótlás nem sikerült: {exc}", file=sys.stderr)
        if "--selected" in sys.argv and sys.stdin.isatty():
            input("Enter a bezáráshoz…")
        sys.exit(1)
