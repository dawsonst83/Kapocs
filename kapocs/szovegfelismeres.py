"""Szöveg felismerése a képernyő kijelölt részéről, helyben, a tesseract programmal. Semmi nem kerül ki a gépről."""
import os
import shutil
import subprocess
import tempfile
import threading

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QImage

from . import nyelv
from .kepernyokep import capture

LANGUAGES = {"hu": "hun", "en": "eng", "de": "deu"}
PACKAGES = ("tesseract", "tesseract-data-hun", "tesseract-data-eng", "tesseract-data-deu")
ASKED_KEY = "ocr/asked"
EDGE = 3000                                          # ennél nagyobbra nem nagyít


def languages() -> list:
    """A Kapocs nyelvei közül azok, amelyekhez van telepített nyelvi adat; a felületé az első."""
    if not shutil.which("tesseract"):
        return []
    try:
        done = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return []
    have = set((done.stdout + done.stderr).split())
    order = sorted(LANGUAGES, key=lambda code: code != nyelv.language)
    return [LANGUAGES[code] for code in order if LANGUAGES[code] in have]


def ready() -> bool:
    """A felület nyelvén is tud olvasni."""
    return LANGUAGES[nyelv.language] in languages()


def prepare(path):
    """A képernyő betűi kicsik a felismeréshez: szürkében, nagyítva jóval pontosabb."""
    image = QImage(path)
    if image.isNull():
        return
    image = image.convertToFormat(QImage.Format.Format_Grayscale8)
    grow = max(1, min(3, EDGE // max(1, image.width(), image.height())))
    if grow > 1:
        image = image.scaled(image.size() * grow, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    image.save(path, "PNG")


def clean(text) -> str:
    lines, out = [line.rstrip() for line in text.replace("\f", "").splitlines()], []
    for line in lines:
        if line or (out and out[-1]):
            out.append(line)
    return "\n".join(out).strip()


def recognize(path, codes) -> str:
    """A képen lévő szöveg. Hibánál RuntimeError, a felhasználónak szóló szöveggel."""
    for mode in ("3", "6"):                          # teljes oldal, aztán egyetlen szövegtömb: egy-egy szónál ez kell
        try:
            done = subprocess.run(["tesseract", path, "stdout", "-l", "+".join(codes), "--psm", mode],
                                  capture_output=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as e:
            raise RuntimeError("A szövegfelismerés nem sikerült.") from e
        if done.returncode:
            raise RuntimeError("A szövegfelismerés nem sikerült.")
        text = clean(done.stdout.decode("utf-8", "replace"))
        if text:
            return text
    return ""


class ReadJob(QObject):
    """Háttérszálon: kijelölés, felismerés. A kép ideiglenes, a végén törlődik."""
    done = pyqtSignal(str, str)                      # (szöveg, hiba)

    def start(self, codes):
        def work():
            text = problem = ""
            try:
                with tempfile.TemporaryDirectory(prefix="kapocs-szoveg-") as folder:
                    path, problem = capture(True, os.path.join(folder, "kep.png"))
                    if path:
                        prepare(path)
                        text = recognize(path, codes)
            except (RuntimeError, OSError) as e:
                problem = str(e)
            try:
                self.done.emit(text, problem)
            except RuntimeError:                     # közben kilépett a Kapocs
                pass
        threading.Thread(target=work, name="kapocs-szovegfelismeres", daemon=True).start()
