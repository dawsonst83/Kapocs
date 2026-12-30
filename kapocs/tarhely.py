"""Az Összetevők helyigénye, kizárólag helyi csomagadatok alapján."""
import os
import shutil
import subprocess
from pathlib import Path

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal
from . import fuggosegek as deps
from .tolmacs import modellek


def size(n):
    if n is None:
        return "nem ismert"
    if n >= 10**9:
        return f"{n / 1e9:.2f} GB"
    return f"{n / 1e6:.1f} MB" if n else "0 MB"


def used(root):
    total = 0
    for folder, _, files in os.walk(root):
        for name in files:
            try:
                total += (Path(folder) / name).lstat().st_size
            except FileNotFoundError:
                pass
    return total


def remaining(model):
    folder = modellek.base() / "letoltes" / model.key
    saved = 0
    for file in model.files:
        target = folder / file.name
        try:
            if target.is_file() and target.stat().st_size == file.size:
                saved += file.size
            elif (folder / (file.name + ".etag")).is_file():
                saved += min(file.size, (folder / (file.name + ".part")).stat().st_size)
        except OSError:
            pass
    return max(0, model.size - saved)


def packages(names):
    if not names:
        return 0
    try:
        result = subprocess.run([deps.PACMAN, "-Sp", "--needed", "--noconfirm", "--print-format", "%s",
                                 *deps.selected(names)], capture_output=True, text=True, timeout=8)
        lines = result.stdout.splitlines()
        if not result.returncode and lines and all(x.isdecimal() for x in lines):
            return sum(map(int, lines))
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def snapshot():
    root = modellek.base()
    while not root.exists() and root != root.parent:
        root = root.parent
    free = shutil.disk_usage(root).free
    system = shutil.disk_usage("/").free
    app = used(Path(__file__).parent)
    removable = sum(used(p) for p in modellek.removable())
    return dict(app=app, ai=removable, free=free, system=system,
                left={m.key: remaining(m) for m in modellek.MODELS})


def summary(data, models, package_size):
    ai = sum(data["left"][key] for key in models)
    room = sum(modellek.BY_KEY[key].room for key in models)
    total = size(ai + package_size) if package_size is not None else "nem ismert"
    text = (f"Kapocs: {size(data['app'])} · Tolmács és részletöltések: {size(data['ai'])}\n"
            f"Szabad hely: Tolmács {size(data['free'])} · rendszer {size(data['system'])}\n"
            f"Kijelölt letöltés ≈ {total} (AI: {size(ai)}, rendszercsomagok: {size(package_size)})")
    if models:
        text += f" · AI helyigény ≈ {size(room)}"
        if room + 300_000_000 > data["free"]:
            text += "\nFigyelem! A becsült AI-helyigény meghaladja a rendelkezésre álló keretet."
    return text


class Signals(QObject):
    done = pyqtSignal(int, object, str)


class Job(QRunnable):
    def __init__(self, number, function, *args):
        super().__init__()
        self.number, self.function, self.args = number, function, args
        self.signals = Signals()

    def run(self):
        try:
            result = self.function(*self.args)
        except Exception as error:
            self.signals.done.emit(self.number, None, str(error))
        else:
            self.signals.done.emit(self.number, result, "")
