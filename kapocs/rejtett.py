"""Rejtett elemek átnevezés nélkül: a szülőmappa „.hidden” listája, amit a Dolphin is figyelembe vesz.

A lista soronként egy nevet tartalmaz. Így a rejtett mappa útvonala nem változik, a rá mutató hivatkozások élnek."""
import os
import stat
import tempfile

LIST = ".hidden"
MOST = 256 * 1024                                            # ennél nagyobb listát nem olvas be
_seen = {}                                                   # mappa → (a lista bélyege, nevek)


def names(folder) -> frozenset:
    """A mappában rejtettnek jelölt nevek."""
    folder = os.path.normpath(folder)
    path = os.path.join(folder, LIST)
    try:
        st = os.stat(path)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MOST:
            return frozenset()
        stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
        known = _seen.get(folder)
        if known is None or known[0] != stamp:
            with open(path, encoding="utf-8", errors="surrogateescape") as f:
                known = (stamp, frozenset(filter(None, f.read().split("\n"))))
            if len(_seen) > 500:
                _seen.clear()
            _seen[folder] = known
        return known[1]
    except OSError:
        _seen.pop(folder, None)
        return frozenset()


def hidden(path) -> bool:
    folder, name = os.path.split(os.path.normpath(path))
    return bool(name) and name in names(folder)


def mark(path, on):
    """Elrejti vagy újra láthatóvá teszi az elemet. A lista többi sora érintetlen; az üres lista törlődik. OSError-t dobhat."""
    folder, name = os.path.split(os.path.normpath(path))
    if not name or "\n" in name:
        raise OSError("ez a név nem rejthető el")
    if hidden(path) == on:
        return
    target = os.path.join(folder, LIST)
    if os.path.lexists(target) and (os.path.islink(target) or not os.path.isfile(target) or os.path.getsize(target) > MOST):
        raise OSError("a mappa .hidden listája nem módosítható")
    try:
        with open(target, encoding="utf-8", errors="surrogateescape") as f:
            lines, mode = f.read().split("\n"), stat.S_IMODE(os.fstat(f.fileno()).st_mode)
    except FileNotFoundError:
        lines, mode = [], 0o644
    lines = [line for line in lines if line and line != name] + ([name] if on else [])
    _seen.pop(folder, None)
    if not lines:
        os.remove(target)
        return
    fd, temp = tempfile.mkstemp(prefix=".hidden-", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape") as f:
            f.write("\n".join(lines) + "\n")
        os.chmod(temp, mode)
        os.replace(temp, target)
    except BaseException:
        os.unlink(temp)
        raise
