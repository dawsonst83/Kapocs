"""CachyOS / KDE Plasma. A telepítő Qt nélkül is futtatja ezt a modult."""
from pathlib import Path
import shlex
import subprocess
import sys

PACMAN = "/usr/bin/pacman"
SYSTEMCTL = "/usr/bin/systemctl"
SERVICE = "clamav-freshclam.service"
TIMER = "clamav-freshclam-once.timer"
CORE = ("python-pyqt6", "python-pyqt6-webengine", "qt6-svg", "openssl", "clamav")
TOOLS = ("magic-wormhole", "pacman-contrib", "7zip", "python-qrcode", "iw", "ffmpegthumbnailer",
         "libtorrent-rasterbar", "yt-dlp", "ffmpeg", "rclone", "fuse3", "python-pynacl",
         "udisks2", "konsole", "clamui", "kdeconnect", "scrcpy", "android-tools", "kio-gdrive",
         "kio-fuse", "kwallet", "kio", "polkit", "spectacle", "xdg-utils", "libnotify", "libarchive",
         "pciutils", "bubblewrap", "curl", "openssh", "unrar", "flatpak", "firefox", "tailscale",
         "wireproxy", "wireguard-tools", "restic", "borg", "solaar", "openrgb", "coolercontrol",
         "scx-scheds", "scx-tools", "python-twisted", "poppler")
DESKTOP = ("gcc", "pkgconf", "qt6-base", "qt6-wayland", "layer-shell-qt")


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
    return set(result.stdout.splitlines())


def confirm(question):
    try:
        return input(question + " [i/N] ").strip().lower() in ("i", "igen", "y", "yes")
    except EOFError:                      # nincs, aki válaszoljon: a rendszerhez nem nyúl
        return False


def install(packages):
    """Igaz, ha a pacman hiba nélkül végzett. Egy hiányzó kiegészítő nem akadályozza a többit."""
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
                install(missing())
    remaining = missing()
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


def repair():
    packages, database, timer = plan()
    if packages:
        print("Hiányzó csomagok:", ", ".join(packages), flush=True)
        install_missing(packages)
    if database and not database_ready():
        update_database()
    if timer and subprocess.run(["sudo", SYSTEMCTL, "enable", "--now", TIMER]).returncode:
        print("FIGYELEM: a napi FreshClam-frissítés nem kapcsolódott be. Kézzel: "
              f"sudo systemctl enable --now {TIMER}", file=sys.stderr)
    remaining, db_missing, timer_missing = plan()
    if remaining:
        print("Hiányzó kiegészítők: " + ", ".join(remaining), file=sys.stderr)
    if remaining or db_missing or timer_missing:
        print("A Kapocs használható. A pótlás megismételhető: Beállítások → Biztonság → "
              "Összetevők ellenőrzése és pótlása.", file=sys.stderr)
        return
    print("A csomagok és a ClamAV adatbázisfájljai rendelkezésre állnak.")


def offer(parent, automatic=False):
    from PyQt6.QtWidgets import QMessageBox
    from .rendszer import open_terminal
    title = "Kapocs – szükséges összetevők"
    try:
        packages, database, timer = plan()
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        QMessageBox.warning(parent, title, str(exc))
        return
    lines = []
    if packages:
        lines.append("Hiányzó csomagok: " + ", ".join(packages))
    if database:
        lines.append("A ClamAV vírusadatbázisának letöltése szükséges.")
    if timer:
        lines.append("A napi FreshClam-frissítés bekapcsolása szükséges.")
    if not lines:
        if not automatic:
            QMessageBox.information(parent, title, "Minden szükséges összetevő rendelkezésre áll.")
        return
    message = "\n\n".join(lines) + "\n\nIndulhat a pótlás a terminálban? A rendszer jelszót kérhet."
    if QMessageBox.question(parent, title, message, QMessageBox.StandardButton.Yes |
                            QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
        return
    cmd = shlex.join(["/usr/bin/python3", "-I", str(Path(__file__).resolve()), "--repair"])
    if not open_terminal(cmd):
        QMessageBox.warning(parent, title, "Nem nyílt meg a terminál. Futtasd kézzel:\n" + cmd)


if __name__ == "__main__":
    try:
        if "--repair" in sys.argv:
            repair()
        else:
            print(plan())
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(f"A pótlás nem sikerült: {exc}")
