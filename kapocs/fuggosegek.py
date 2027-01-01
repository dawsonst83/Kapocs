"""CachyOS / KDE Plasma. A telepítő Qt nélkül is futtatja ezt a modult."""
from pathlib import Path
import json
import os
import subprocess
import sys

PACMAN = "/usr/bin/pacman"
SYSTEMCTL = "/usr/bin/systemctl"
SERVICE = "clamav-freshclam.service"
TIMER = "clamav-freshclam-once.timer"
CORE = ("python", "python-pyqt6", "python-pyqt6-webengine", "qt6-svg", "openssl", "clamav")
TOOLS = ("magic-wormhole", "pacman-contrib", "7zip", "python-qrcode", "iw", "ffmpegthumbnailer",
         "libtorrent-rasterbar", "yt-dlp", "ffmpeg", "rclone", "fuse3", "avahi", "python-pynacl",
         "udisks2", "konsole", "clamui", "kdeconnect", "scrcpy", "android-tools", "kio-gdrive",
         "kio-fuse", "kwallet", "kio", "polkit", "spectacle", "xdg-utils", "libnotify", "libarchive",
         "pciutils", "bubblewrap", "curl", "openssh", "unrar", "flatpak", "firefox", "tailscale",
         "wireproxy", "wireguard-tools", "restic", "borg", "solaar", "openrgb", "coolercontrol",
         "scx-scheds", "scx-tools", "python-twisted", "poppler",
         "tesseract", "tesseract-data-hun", "tesseract-data-eng", "tesseract-data-deu",
         "pipewire-audio", "wireplumber", "mpv", "fd", "kde-cli-tools",
         "pipewire", "libpulse", "networkmanager", "grim", "slurp", "gtk3", "glib2",
         "systemsettings", "util-linux", "coreutils", "systemd")
DESKTOP = ("gcc", "pkgconf", "qt6-base", "qt6-wayland", "layer-shell-qt")


ALL = CORE + TOOLS + DESKTOP
NORMAL = CORE + DESKTOP + ("magic-wormhole", "pacman-contrib", "7zip", "python-qrcode",
    "ffmpegthumbnailer", "libtorrent-rasterbar", "yt-dlp", "ffmpeg", "rclone", "fuse3", "avahi",
    "python-pynacl", "udisks2", "konsole", "kdeconnect", "kio", "kwallet", "spectacle",
    "xdg-utils", "libnotify", "libarchive", "curl", "openssh", "poppler", "fd", "kde-cli-tools")
PROFILES = {"minimal": CORE, "normal": NORMAL, "full": ALL}


def _texts():
    """A felület nyelve, ha a Kapocs indította (KAPOCS_NYELV); a telepítő magyarul beszél."""
    language = os.environ.get("KAPOCS_NYELV", "")
    if language not in ("en", "de"):
        return {}
    try:
        return json.loads(Path(__file__).with_name(f"ui_{language}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


TEXTS = _texts() if __name__ == "__main__" else {}


def say(text):
    return TEXTS.get(text, text)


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
        return input(f"{question} {say('[i/N]')} ").strip().lower() in ("i", "igen", "y", "yes", "j", "ja")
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
        print(say("A csomagok telepítése nem sikerült. Ennek gyakran a régi vagy hiányzó csomaglista az oka.\n"
                  "A lista frissítése az egész rendszert is frissíti (sudo pacman -Syu)."), file=sys.stderr, flush=True)
        if confirm(say("Frissüljön a rendszer, és utána újrapróbálja?")):
            if subprocess.run(["sudo", PACMAN, "-Syu"]).returncode == 0:
                retry = [name for name in missing() if name in packages]
                if retry:
                    install(retry)
    remaining = [name for name in missing() if name in packages]
    if remaining:
        print(say("Nem települt:"), ", ".join(remaining), file=sys.stderr)
        if set(remaining).intersection(CORE + DESKTOP):
            raise RuntimeError(say("Hiányzik egy alapcsomag. Ellenőrizd a pacman üzeneteit."))


def update_database():
    """A vírusadatbázis letöltése. Hiba esetén csak figyelmeztet: a Kapocs nélküle is települ és fut."""
    if not service_state("is-active", SERVICE):
        subprocess.run(["sudo", "/usr/bin/freshclam"])
    if not database_ready():
        print(say("FIGYELEM: a ClamAV vírusadatbázisa most nem töltődött le, addig a víruskeresés nem működik. "
                  "A napi frissítés később pótolhatja, vagy indítsd el kézzel: sudo freshclam"), file=sys.stderr)


def repair(profile="full"):
    packages, database, timer = plan()
    packages = [name for name in packages if name in PROFILES[profile]]
    if packages:
        print(say("Hiányzó csomagok:"), ", ".join(packages), flush=True)
        install_missing(packages)
    if database and not database_ready():
        update_database()
    if timer and subprocess.run(["sudo", SYSTEMCTL, "enable", "--now", TIMER]).returncode:
        print(say("FIGYELEM: a napi FreshClam-frissítés nem kapcsolódott be. Kézzel:"),
              f"sudo systemctl enable --now {TIMER}", file=sys.stderr)
    remaining, db_missing, timer_missing = plan()
    remaining = [name for name in remaining if name in PROFILES[profile]]
    if remaining:
        print(say("Hiányzó kiegészítők:"), ", ".join(remaining), file=sys.stderr)
    if remaining or db_missing or timer_missing:
        print(say("A Kapocs használható. A pótlás megismételhető: Beállítások → Biztonság → "
                  "Összetevők ellenőrzése és pótlása."), file=sys.stderr)
        return
    print(say("A csomagok és a ClamAV adatbázisfájljai rendelkezésre állnak."))


def install_selection(names, antivirus=False):
    """Csak a kiválasztott hiányzó csomagok. Nincs automatikus rendszerfrissítés."""
    wanted = selected(names)
    if antivirus and "clamav" not in wanted:
        raise ValueError(say("A vírusvédelem javításához jelöld ki a ClamAV csomagot."))
    absent = set(missing())
    pending = [name for name in wanted if name in absent]
    if pending and not install(pending):
        raise RuntimeError(say("A telepítés megszakadt. Ellenőrizd a tárolókat és a pacman üzenetét."))
    remaining = [name for name in missing() if name in wanted]
    if remaining:
        raise RuntimeError(say("Nem települt:") + " " + ", ".join(remaining))
    if antivirus:
        _, database, timer = plan()
        if database:
            update_database()
        if timer:
            subprocess.run(["sudo", SYSTEMCTL, "enable", "--now", TIMER], check=True)
        if any(plan()[1:]):
            raise RuntimeError(say("A vírusvédelem még nem teljes. Ellenőrizd a FreshClam állapotát."))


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
    parser.add_argument("--models", nargs="+")
    options = parser.parse_args(args)
    if options.status:
        packages, database, timer = plan()
        available = repo_packages() if packages else set()
        print(json.dumps(dict(missing=packages, available=sorted(available.intersection(ALL)),
                              database=database, timer=timer)))
    elif options.repair:
        repair(options.profile)
    elif options.selected or options.models:
        if options.selected:
            install_selection(options.selected, options.antivirus)
        if options.models:
            # A modelltelepítő felhasználói jogosultsággal fut, a pacmantól elkülönítve.
            script = Path(__file__).resolve().parent / "tolmacs" / "modellek.py"
            if subprocess.run([sys.executable, "-I", str(script), "--telepit", *options.models]).returncode:
                raise RuntimeError("A tolmács telepítése nem fejeződött be.")
    else:
        print(plan())


if __name__ == "__main__":
    try:
        cli(sys.argv[1:])
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(say("A pótlás nem sikerült:"), exc, file=sys.stderr)
        if ("--selected" in sys.argv or "--models" in sys.argv) and sys.stdin.isatty():
            input(say("Enter a bezáráshoz…"))
        sys.exit(1)
