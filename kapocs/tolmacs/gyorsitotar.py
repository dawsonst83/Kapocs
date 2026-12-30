"""Helyi videók teljes, időzített szövege. A hangot mindig az aktuális hanggal állítjuk elő."""
import hashlib
import json
import math
import os
import tempfile
from pathlib import Path

LIMIT = 16 * 1024 * 1024


def folder():
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "kapocs" / "tolmacs"


def _stamp(name):
    path = Path(name).resolve(strict=True)
    s = path.stat()
    return str(path), s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_ino


def key(options):
    if not options.get("gyorsitotar") or not options.get("video"):
        return None
    try:
        data = {k: options.get(k) for k in ("hangsav", "felirat", "nyelv", "szotar", "zajszures", "eszkoz")}
        data["video"] = _stamp(options["video"])
        if data["felirat"]:
            data["sub"] = _stamp(data["felirat"]["fajl"])
        models = dict(options.get("forditok", {}))
        for k in ("whisper", "kontextus"):
            if options.get(k):
                models[k] = options[k]
        data["models"] = {k: _stamp(p) for k, p in models.items()}
        return hashlib.sha256(json.dumps([1, data], sort_keys=True, default=str).encode()).hexdigest()
    except (OSError, ValueError, RuntimeError):
        return None


def load(token):
    if not token:
        return None
    path = folder() / (token + ".json")
    try:
        if path.is_symlink() or path.stat().st_size > LIMIT:
            return None
        rows = json.loads(path.read_bytes())
        if not isinstance(rows, list) or not rows:
            return None
        for row in rows:
            if not isinstance(row, list) or len(row) != 6:
                return None
            a, b, *texts = row
            if not (math.isfinite(a) and math.isfinite(b) and 0 <= a <= b and all(isinstance(t, str) for t in texts)):
                return None
        return rows
    except (OSError, ValueError, TypeError, RecursionError, OverflowError):
        return None


def save(token, rows):
    if not token or not rows:
        return
    root = folder()
    temp = None
    try:
        raw = json.dumps(rows, ensure_ascii=False, allow_nan=False).encode()
        if len(raw) > LIMIT:
            return
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=root, delete=False) as out:
            temp = Path(out.name)
            out.write(raw)
        temp.replace(root / (token + ".json"))
        files = sorted(root.glob("?" * 64 + ".json"), key=lambda f: f.stat().st_mtime_ns, reverse=True)
        total = 0
        for f in files:
            total += f.stat().st_size
            if total > 64 * 1024 * 1024:
                f.unlink(missing_ok=True)
    except (OSError, ValueError):
        pass
    finally:
        if temp:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass


def clear():
    for path in folder().glob("?" * 64 + ".json"):
        path.unlink(missing_ok=True)
