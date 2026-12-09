"""Képernyőkép készítése (teljes képernyő vagy kijelölt terület) a rendszer saját eszközével.

Waylanden egy program nem fotózhatja le magától a képernyőt, ezért az asztali környezet
képernyőkép-készítőjét hívja: KDE – Spectacle, Cinnamon/GNOME – gnome-screenshot, wlroots – grim
(+ slurp), X11 – scrot vagy ImageMagick import. A kép a Képek/Képernyőképek mappába kerül.
"""
import os
import shutil
import subprocess
import threading
import time

from PyQt6.QtCore import QObject, QStandardPaths, pyqtSignal


def screenshot_dir() -> str:
    pics = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation) \
        or os.path.expanduser("~/Képek")
    d = os.path.join(pics, "Képernyőképek")
    os.makedirs(d, exist_ok=True)
    return d


def new_path() -> str:
    return os.path.join(screenshot_dir(), time.strftime("Kapocs-%Y-%m-%d-%H%M%S.png"))


def commands(out: str, region: bool, desktop: str = None, which=shutil.which) -> list:
    """A kipróbálandó parancsok sorrendben (az asztali környezethez illő előre kerül)."""
    desktop = (desktop if desktop is not None else os.environ.get("XDG_CURRENT_DESKTOP", "")).lower()
    cands = []
    spectacle = ["spectacle", "-b", "-n", "-o", out, "-r" if region else "-f"]
    gnome = ["gnome-screenshot", "-f", out] + (["-a"] if region else [])
    if "kde" in desktop:
        cands += [spectacle, gnome]
    else:
        cands += [gnome, spectacle]
    if which("grim"):
        cands.append(["sh", "-c", f'grim -g "$(slurp)" "{out}"'] if region and which("slurp") else ["grim", out])
    cands.append(["scrot"] + (["-s"] if region else []) + [out])
    cands.append(["import"] + ([] if region else ["-window", "root"]) + [out])
    return [c for c in cands if which(c[0])]


def capture(region=False, out=None, timeout=90) -> tuple:
    """(útvonal, hiba). Kijelölésnél (region) a felhasználó húzza ki a területet – ezért a hosszú idő."""
    out = out or new_path()
    cmds = commands(out, region)
    if not cmds:
        return "", ("Nem találok képernyőkép-készítőt. KDE: sudo pacman -S spectacle · "
                    "Mint: sudo apt install gnome-screenshot")
    last = ""
    for cmd in cmds:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.SubprocessError) as e:
            last = str(e)
            continue
        if os.path.isfile(out) and os.path.getsize(out) > 0:
            return out, ""
        last = (r.stderr or r.stdout or "").strip().splitlines()[-1:] or [""]
        last = last[0]
        if region and r.returncode == 0:
            return "", "Megszakítottad a kijelölést."
    return "", last or "Nem sikerült a képernyőkép."


class ShotJob(QObject):
    """Háttérszálon készíti (a kijelölés akár percekig is tarthat), az eredmény a fő szálon jön."""
    done = pyqtSignal(str, str)                    # (útvonal, hiba)

    def start(self, region=False):
        def work():
            path, err = capture(region)
            try:
                self.done.emit(path, err)
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True).start()
