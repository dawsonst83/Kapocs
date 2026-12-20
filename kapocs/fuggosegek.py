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
         "scx-scheds", "python-twisted")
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


def repair():
    packages, database, timer = plan()
    if packages:
        print("Hiányzó csomagok:", ", ".join(packages), flush=True)
        # Egy hiányzó kiegészítő ne akadályozza a többi csomag telepítését.
        repo = subprocess.run([PACMAN, "-Sql"], check=True, capture_output=True, text=True, timeout=30)
        available = set(repo.stdout.splitlines())
        needed = [name for name in packages if name in available]
        if needed:
            subprocess.run(["sudo", PACMAN, "-S", "--needed", *needed], check=True)
        remaining = missing()
        if remaining:
            print("Nem települt:", ", ".join(remaining), file=sys.stderr)
            if set(remaining).intersection(CORE + DESKTOP):
                raise RuntimeError("Hiányzik egy alapcsomag. Ellenőrizd a pacman üzeneteit.")
    if database and not database_ready():
        if not service_state("is-active", SERVICE):
            subprocess.run(["sudo", "/usr/bin/freshclam"], check=True)
        if not database_ready():
            raise RuntimeError("A ClamAV adatbázisa még nem áll készen. Próbáld újra később.")
    if timer:
        subprocess.run(["sudo", SYSTEMCTL, "enable", "--now", TIMER], check=True)
    remaining, db_missing, timer_missing = plan()
    if db_missing or timer_missing:
        raise RuntimeError("A beállítás hiányos. Ismételd meg az ellenőrzést.")
    if remaining:
        print("Hiányzó kiegészítők: " + ", ".join(remaining), file=sys.stderr)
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
