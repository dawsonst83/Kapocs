"""A Kuka minden csatlakoztatott meghajtón: a saját mappáé és a meghajtók gyökerében lévő rejtett kukák.

A szabvány (freedesktop.org Trash) szerint egy másik meghajtón törölt fájl annak a gyökerébe kerül:
.Trash-<felhasználó> vagy .Trash/<felhasználó>. A hálózati és felhős csatolások kimaradnak, mert egy
elérhetetlen kiszolgáló megakasztaná a kérdezőt. A restore és az erase csak ezeknek a kukáknak a közvetlen
elemeihez nyúl; háttérszálból hívandók, mert nagy mappánál sokáig tarthatnak."""
import os
import shutil
import stat
from urllib.parse import unquote

MOUNTS = os.environ.get("KAPOCS_MOUNTS") or "/proc/mounts"      # a próbák üres listát adnak, a valódi kukákat nem láthatják
SKIP = {"squashfs", "iso9660", "udf", "erofs"}
HOME, SYSTEM = "Saját mappa", "Rendszer"
MOST = 1000                                    # legfeljebb ennyi elemet sorol fel


def mounts() -> list:
    """[(eszköz, csatolási pont)]: csak a helyi lemezek."""
    from .halozati import parse_mounts
    try:
        with open(MOUNTS, encoding="utf-8", errors="replace") as f:
            rows = parse_mounts(f.read())
    except OSError:
        return []
    return [(dev, root) for dev, root, fs, _opts in rows if (dev.startswith("/dev/") or fs == "zfs") and fs not in SKIP]


def home_trash() -> str:
    data = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(data, "Trash")


def _own(path) -> bool:
    """A felhasználó saját, valódi mappája; linken át sosem megyünk máshová."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid()


def trashes() -> list:
    """[(meghajtó neve, a kuka mappája)]; a saját mappáé az első, és mindig benne van."""
    home, uid = home_trash(), os.getuid()
    out, seen = [(HOME, home)], set()

    def new(path):
        try:
            st = os.stat(path)
        except OSError:
            return False
        key = (st.st_dev, st.st_ino)                         # ugyanaz a meghajtó két helyre is csatolható
        return key not in seen and not seen.add(key)
    new(home)
    for _dev, root in mounts():
        shared = os.path.join(root, ".Trash")
        try:
            st = os.lstat(shared)
            fine = stat.S_ISDIR(st.st_mode) and bool(st.st_mode & stat.S_ISVTX)
        except OSError:
            fine = False
        for path in ([os.path.join(shared, str(uid))] if fine else []) + [os.path.join(root, f".Trash-{uid}")]:
            if _own(path) and new(path):
                out.append((SYSTEM if root == "/" else os.path.basename(root) or root, path))
    return out


def contents(folder, most=MOST) -> list:
    """Egy kuka elemeinek útja."""
    out = []
    try:
        with os.scandir(os.path.join(folder, "files")) as entries:
            for entry in entries:
                if len(out) >= most:
                    break
                out.append(entry.path)
    except OSError:
        pass
    return out


def device(path) -> str:
    """Melyik eszközön van az út; a btrfs-alkötetek (pl. / és /home) egy eszköznek számítanak."""
    path = os.path.realpath(path)
    best = max((row for row in mounts() if path == row[1] or path.startswith(row[1].rstrip("/") + "/")),
               key=lambda row: len(row[1]), default=None)
    if best is not None:
        return best[0]
    try:
        return str(os.stat(path).st_dev)
    except OSError:
        return ""


def _note(item) -> str:
    """Az elem .trashinfo fájlja."""
    return os.path.join(os.path.dirname(os.path.dirname(item)), "info", os.path.basename(item) + ".trashinfo")


def _top(folder) -> str:
    """A meghajtó gyökere, amelyhez a kuka tartozik; a saját mappa kukájánál üres."""
    if folder == home_trash():
        return ""
    parent = os.path.dirname(folder)
    return os.path.dirname(parent) if os.path.basename(parent) == ".Trash" else parent


def origin(item) -> tuple:
    """(eredeti út, a törlés ideje „2026-12-24T10:05:00” alakban); ami nem ismert, az üres.
    Egy meghajtó kukája csak a saját meghajtójára mutathat: egy idegen pendrive adata ne írhasson máshová."""
    path = when = ""
    try:
        with open(_note(item), encoding="utf-8", errors="surrogateescape") as f:
            for line in f.read(65536).splitlines():
                if line.startswith("Path=") and not path:
                    path = unquote(line[5:], errors="surrogateescape")
                elif line.startswith("DeletionDate=") and not when:
                    when = line[13:].strip()
    except OSError:
        return "", ""
    top = _top(os.path.dirname(os.path.dirname(item)))
    if path and top:
        path = os.path.normpath(os.path.join(top, path))
        real, base = os.path.realpath(os.path.dirname(path)), os.path.realpath(top)
        if real != base and not real.startswith(base.rstrip("/") + "/"):
            path = ""
    elif path and not os.path.isabs(path):
        path = ""
    return (os.path.normpath(path) if path else ""), when


def _ours(item) -> bool:
    folder = os.path.dirname(item)
    return (os.path.basename(folder) == "files" and os.path.basename(item) not in ("", ".", "..")
            and os.path.dirname(folder) in {trash for _drive, trash in trashes()}
            and not os.path.islink(folder) and os.path.lexists(item))


def _check(item):
    if not os.path.lexists(item):
        raise OSError("Az elem már nincs a Kukában.")
    if not _ours(item):                                      # például hálózati meghajtó kukája
        raise OSError("Ez csak a rendszer Kukájából kezelhető.")


def _forget(item):
    try:
        os.remove(_note(item))
    except OSError:
        pass


def _free_name(path) -> str:
    """Ha a helyén már van valami, „név (2).txt”; meglévő fájlt sosem ír felül."""
    if not os.path.lexists(path):
        return path
    folder, name = os.path.split(path)
    stem, ext = (name, "") if os.path.isdir(path) else os.path.splitext(name)
    n = 2
    while os.path.lexists(os.path.join(folder, f"{stem} ({n}){ext}")):
        n += 1
    return os.path.join(folder, f"{stem} ({n}){ext}")


def restore(item) -> str:
    """Az elem vissza az eredeti helyére; visszaadja, hová került. Hibánál OSError, és az elem a kukában marad."""
    _check(item)
    path, _when = origin(item)
    if not path:
        raise OSError("Nem ismert, honnan törölték.")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    target = _free_name(path)
    shutil.move(item, target)
    _forget(item)
    return target


def erase(item):
    """Végleges törlés. Linknél csak a linket törli, a célját nem."""
    _check(item)
    if os.path.isdir(item) and not os.path.islink(item):
        shutil.rmtree(item)
    else:
        os.remove(item)
    _forget(item)
