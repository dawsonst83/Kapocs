"""A fájlműhely háttérben futtatható műveletei. A cél mindig új fájl."""
from . import rejtett
from datetime import datetime
import fnmatch
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import zipfile

COLORS = {"Képek": "#32b485", "Dokumentumok": "#428cde", "Videók": "#a476db",
          "Archívumok": "#ee933d", "Egyéb": "#89949f"}
TEXT = "txt md csv json log py html xml ini js css yaml yml rst".split()


def kind(name):
    ext = Path(name).suffix.lower()[1:]
    if ext in "jpg jpeg png gif webp bmp heic svg avif".split():
        return "Képek"
    if ext in TEXT + ["pdf", "doc", "docx", "odt", "xlsx", "ods"]:
        return "Dokumentumok"
    if ext in "mp4 avi mkv mov webm m4v".split():
        return "Videók"
    if ext in "zip gz tar xz rar 7z bz2 zst".split():
        return "Archívumok"
    return "Egyéb"


def scan(root, stop, recursive=True):
    root = Path(root)
    data = {}
    def failed(error):
        raise error
    for folder, dirs, names in os.walk(root, onerror=failed):
        hidden = rejtett.names(folder)
        dirs[:] = [d for d in dirs if recursive and d not in hidden and not d.startswith(".")
                   and not (Path(folder)/d).is_symlink() and not os.path.ismount(Path(folder)/d)]
        for name in names:
            if stop():
                raise InterruptedError("Megszakítva")
            if name in hidden or name.startswith("."):
                continue
            path = Path(folder)/name
            st = path.lstat()
            if stat.S_ISREG(st.st_mode):
                data[str(path.relative_to(root))] = [st.st_size, st.st_mtime_ns, st.st_dev, st.st_ino]
    return data


def changes(old, new):
    removed = {tuple(old[p][2:]): p for p in old.keys() - new.keys()}
    for p, info in new.items():
        if p not in old:
            prev = removed.pop(tuple(info[2:]), None)
            yield ("Új" if not prev else "Átnevezve innen: " + prev, p)
        elif old[p] != info:
            yield "Módosult", p
    for p in removed.values():
        yield "Eltűnt", p


def matches(path, query, info, tag):
    pattern, text, label, minimum = query
    if not fnmatch.fnmatch(path.name.casefold(), pattern.casefold()) or info[0] < minimum:
        return False
    if label and label.casefold() != tag.casefold():
        return False
    if not text:
        return True
    ext = path.suffix.lower()[1:]
    if ext == "pdf":
        result = subprocess.run(["pdftotext", "-f", "1", "-l", "100", str(path), "-"],
                                capture_output=True, timeout=15, check=True)
        content = result.stdout
    elif ext in TEXT:
        with path.open("rb") as stream:
            content = stream.read(8 * 1024**2)
    else:
        return False
    return text.casefold() in content.decode("utf8", "replace").casefold()


def compare(left, right, stop):
    a, b = scan(left, stop), scan(right, stop)
    rows = []
    for name in sorted(a.keys() | b.keys()):
        if name not in a:
            status = "Csak a célban"
        elif name not in b:
            status = "Csak a forrásban"
        else:
            same = a[name][0] == b[name][0]
            if same:
                with (left/name).open("rb") as x, (right/name).open("rb") as y:
                    while True:
                        if stop():
                            raise InterruptedError("Megszakítva")
                        block = x.read(1048576)
                        if block != y.read(1048576):
                            same = False
                            break
                        if not block:
                            break
            if same:
                continue
            diff = a[name][1] - b[name][1]
            status = "Forrás újabb" if diff > 0 else "Cél újabb" if diff < 0 else "Eltérő tartalom"
        rows.append((status, name))
    return rows


def group(mode, name, info, tag):
    if mode == "Dátum":
        return datetime.fromtimestamp(info[1]/1e9).strftime("%Y-%m")
    if mode == "Méret":
        return "1 MiB alatt" if info[0] < 2**20 else "100 MiB alatt" if info[0] < 100*2**20 else "Nagy"
    if mode == "Címke":
        return tag or "Címke nélkül"
    return kind(name)


def component(name):
    if not name.strip() or Path(name).name != name or name in (".", "..") or "/" in name:
        raise ValueError("Érvénytelen név")
    return name


def publish(root, relative, writer):
    root = Path(root).resolve(strict=True)
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError("Érvénytelen cél")
    dest = root/rel
    parent = root
    for part in rel.parts[:-1]:
        parent /= part
        if parent.is_symlink():
            raise ValueError("Hivatkozás a célban")
        parent.mkdir(exist_ok=True)
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(str(dest))
    with tempfile.NamedTemporaryFile(dir=parent, prefix=".kapocs-") as tmp:
        writer(Path(tmp.name))
        try:
            os.link(tmp.name, dest)
        except FileExistsError:
            raise
        except OSError:
            # FAT/exFAT: kizárólag új cél nyitható meg.
            with open(tmp.name, "rb") as src, dest.open("xb") as out:
                shutil.copyfileobj(src, out)
            shutil.copystat(tmp.name, dest)


def copy_new(root, dest, plan):
    done = 0
    for src, name in plan:
        path = root/src
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"{done} kész. Megváltozott forrás: {src}")
        try:
            publish(dest, name, lambda tmp: shutil.copy2(path, tmp))
        except OSError as error:
            raise OSError(f"{done} kész. {error}") from error
        done += 1
    return done


def recipe(paths, dest, prefix, width, archive):
    from PyQt6.QtGui import QImageReader
    def write(path, target):
        if not width:
            shutil.copy2(path, target)
            return
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        image = reader.read()
        if image.isNull():
            raise ValueError("Nem olvasható kép: " + path.name)
        if image.width() > width:
            from PyQt6.QtCore import Qt
            image = image.scaledToWidth(width, Qt.TransformationMode.SmoothTransformation)
        if not image.save(str(target), "PNG"):
            raise OSError("Sikertelen képmentés")
    with tempfile.TemporaryDirectory(dir=dest, prefix=".kapocs-") as folder:
        for i, path in enumerate(paths, 1):
            name = component(f"{prefix}{i:03d}" + (".png" if width else path.suffix))
            write(path, Path(folder)/name)
        if archive:
            def pack(tmp):
                with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
                    for p in sorted(Path(folder).iterdir()):
                        z.write(p, p.name)
            publish(dest, component(prefix + ".zip"), pack)
            return 1
        return copy_new(Path(folder), dest, [(p.name, p.name) for p in Path(folder).iterdir()])
