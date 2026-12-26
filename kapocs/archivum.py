"""Archívumok: tömörítés, kibontás (jelszavas és darabolt is), veszélyes útvonalak kiszűrése."""
from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from .messenger import *  # noqa: F401,F403
from .localsend import *  # noqa: F401,F403
from .tavoli import *  # noqa: F401,F403
from .kozeli import *  # noqa: F401,F403





ARCHIVE_EXT = (".zip", ".tar", ".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tbz2",
               ".tar.zst", ".7z", ".rar", ".7z.001", ".zip.001")
_PART_RE = re.compile(r"^(.*?)\.part0*(\d+)\.rar$", re.I)          # név.part1.rar, név.part01.rar
_VOL_RE = re.compile(r"^(.*\.(?:7z|zip))\.0*(\d+)$", re.I)          # név.7z.001


class PasswordNeeded(Exception):
    """Az archívum jelszavas (vagy hibás volt a megadott jelszó)."""


def first_volume(path: str) -> str:
    """Darabolt archívumnál az első rész (a többit a kibontó magától megtalálja)."""
    d, name = os.path.split(path)
    m = _PART_RE.match(name)
    if m:
        for cand in sorted(os.listdir(d or ".")):
            mm = _PART_RE.match(cand)
            if mm and mm.group(1) == m.group(1) and int(mm.group(2)) == 1:
                return os.path.join(d, cand)
    m = _VOL_RE.match(name)
    if m:
        for cand in sorted(os.listdir(d or ".")):
            mm = _VOL_RE.match(cand)
            if mm and mm.group(1) == m.group(1) and int(mm.group(2)) == 1:
                return os.path.join(d, cand)
    return path


def is_archive(path: str) -> bool:
    name = os.path.basename(path)
    return os.path.isfile(path) and (name.lower().endswith(ARCHIVE_EXT) or bool(_VOL_RE.match(name)))


def archive_stem(path: str) -> str:
    name = os.path.basename(path)
    m = _PART_RE.match(name) or _VOL_RE.match(name)
    if m:
        name = m.group(1)
    for ext in sorted(ARCHIVE_EXT, key=len, reverse=True):
        if name.lower().endswith(ext):
            return name[: -len(ext)] or "kibontva"
    return name


def _free_top(name, taken) -> str:
    """„kép.jpg” → „kép (1).jpg”, ha a kép.jpg már benne van az archívumban."""
    base, ext = os.path.splitext(name)
    number, free = 1, name
    while free in taken:
        free = f"{base} ({number}){ext}"
        number += 1
    return free


def make_archive(paths, target, fmt, progress=None):
    """ZIP vagy TAR.GZ készítése; a mappák a nevükkel együtt kerülnek bele."""
    import zipfile
    import tarfile
    files, tops = [], set()
    for p in dict.fromkeys(map(os.path.normpath, paths)):
        top = _free_top(os.path.basename(p), tops)       # két mappából jött azonos nevek közül egyik se vesszen el
        tops.add(top)
        if os.path.isdir(p) and not os.path.islink(p):
            for root, dirs, names in os.walk(p):
                dirs.sort()
                rel_root = os.path.join(top, os.path.relpath(root, p)) if root != p else top
                files.append((root, rel_root, True))
                for n in sorted(names):
                    full = os.path.join(root, n)
                    files.append((full, os.path.join(rel_root, n), False))
        else:
            files.append((p, top, False))
    tmp = target + ".resz"
    try:
        if fmt == "zip":
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                for i, (full, arc, is_dir) in enumerate(files, 1):
                    if is_dir:
                        z.write(full, arc + "/")
                    elif os.path.islink(full):
                        continue                         # a ZIP nem tud linket: kimarad
                    else:
                        z.write(full, arc)
                    if progress and i * 100 // len(files) != (i - 1) * 100 // len(files):
                        progress(i, len(files))
        else:
            with tarfile.open(tmp, "w:gz", compresslevel=6) as t:
                for i, (full, arc, is_dir) in enumerate(files, 1):
                    t.add(full, arc, recursive=False)
                    if progress and i * 100 // len(files) != (i - 1) * 100 // len(files):
                        progress(i, len(files))
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def extract_archive(path, dest, password=None, progress=None):
    """Kibontás a dest mappába. ZIP/TAR: Pythonnal, biztonságosan (semmi sem kerülhet a mappán
    kívülre); 7z/RAR és a többi: bsdtar-ral (a libarchive része, Archon mindig ott van)."""
    import zipfile
    import tarfile
    low = path.lower()
    os.makedirs(dest, exist_ok=True)
    real_dest = os.path.realpath(dest)
    if low.endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            for info in infos:
                target = os.path.realpath(os.path.join(dest, info.filename))
                if not (target == real_dest or target.startswith(real_dest + os.sep)):
                    raise ValueError(f"veszélyes útvonal az archívumban: {info.filename}")
            # jelszavas (a titkosítás jelzőbitje), vagy AES / más tömörítés, amit a zipfile nem tud:
            # a külső kibontó (7z) – az jelszót is kér, ha kell
            if password or any(i.flag_bits & 0x1 for i in infos):
                _extract_external(path, dest, password, progress)
                return
            total = sum(i.file_size for i in infos) or 1
            done = 0
            for info in infos:
                try:
                    z.extract(info, dest)
                except (RuntimeError, NotImplementedError):
                    _extract_external(path, dest, password, progress)
                    return
                done += info.file_size
                if progress:
                    progress(done * 100 // total)
        return
    if low.endswith((".tar", ".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tbz2")):
        with tarfile.open(path) as t:
            entries = t.getmembers()

            def members():
                for i, member in enumerate(entries, 1):
                    yield member
                    if progress and i * 100 // len(entries) != (i - 1) * 100 // len(entries):
                        progress(i * 100 // len(entries))

            try:
                t.extractall(dest, members=members(), filter="data")
            except TypeError:                                   # régebbi Python: kézi ellenőrzés
                for m in t.getmembers():
                    target = os.path.realpath(os.path.join(dest, m.name))
                    if not target.startswith(real_dest + os.sep) or m.issym() or m.islnk():
                        raise ValueError(f"veszélyes elem az archívumban: {m.name}")
                t.extractall(dest, members=members())
        return
    _extract_external(path, dest, password, progress)


def english_messages_env(env=None) -> dict:
    """Angol hibaüzenetek (a „wrong password” stb. felismeréséhez), de a karakterkódolás marad.
    (LC_ALL=C nem jó: a 7z akkor az ékezetes fájlneveket elrontja.)"""
    env = dict(os.environ if env is None else env)
    ctype = env.pop("LC_ALL", "") or env.get("LC_CTYPE") or env.get("LANG") or "C.UTF-8"
    env.pop("LANGUAGE", None)                       # a gettext ezt az LC_MESSAGES elé veszi
    env["LC_CTYPE"] = ctype if "utf" in ctype.lower().replace("-", "") else "C.UTF-8"
    env["LC_MESSAGES"] = "C"
    return env


def _run_with_progress(cmd, progress):
    """Lefuttatja a parancsot, és a kimenetéből kiolvasott „45%”-okat továbbadja.
    (A 7z és az unrar a százalékot visszatörlő karakterekkel frissíti egy sorban.)"""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, env=english_messages_env())
    chunks, tail, last = [], b"", -1
    while True:
        chunk = p.stdout.read1(4096)
        if not chunk:
            break
        chunks.append(chunk)
        if progress:
            found = re.findall(rb"(\d{1,3})%", tail + chunk)
            if found:
                pct = int(found[-1])
                if 0 <= pct <= 100 and pct != last:
                    last = pct
                    progress(pct)
        tail = chunk[-8:]
    p.wait()
    return p.returncode, b"".join(chunks).decode("utf-8", errors="replace")


def _extract_external(path, dest, password, progress=None):
    """7z/RAR (darabolt és jelszavas is): 7z → unrar → bsdtar, ami épp van.
    A jelszót csak ennek a futásnak adja át, sehová nem menti."""
    is_rar = ".rar" in path.lower()
    attempts = []
    if path.lower().endswith(".tar.zst") and shutil.which("bsdtar") and not password:
        # a 7z csak a zstd réteget bontaná le (egy .tar maradna): a bsdtar egy lépésben kibontja
        attempts.append(["bsdtar", "-xf", path, "-C", dest, "--no-same-owner"])
    sz = shutil.which("7z") or shutil.which("7za")
    if sz:
        # -p mindig megadva (üresen is), így a 7z nem áll meg jelszót kérni
        attempts.append([sz, "x", "-y", "-bsp1", f"-o{dest}", f"-p{password or ''}", path])
    if is_rar and shutil.which("unrar"):
        attempts.append(["unrar", "x", "-o+", f"-p{password}" if password else "-p-", path, dest + os.sep])
    if shutil.which("bsdtar") and not password:
        attempts.append(["bsdtar", "-xf", path, "-C", dest, "--no-same-owner"])
    attempts = [c for i, c in enumerate(attempts) if c not in attempts[:i]]   # a bsdtar csak egyszer
    if not attempts:
        raise ValueError("ehhez kell a 7zip csomag:  sudo pacman -S 7zip")
    last = ""
    for cmd in attempts:
        code, out = _run_with_progress(cmd, progress)
        if code == 0:
            return
        low = out.lower()
        if any(k in low for k in ("wrong password", "incorrect password", "enter password",
                                  "encrypted", "password is incorrect", "can not open encrypted",
                                  "checksum error in the encrypted")):
            raise PasswordNeeded(path)
        if "missing volume" in low or "unexpected end of archive" in low and ".part" in path.lower():
            raise ValueError("hiányzik az archívum valamelyik része (minden résznek egy mappában kell lennie)")
        last = out.strip()[-300:]
    raise ValueError(last or "a kibontás nem sikerült")


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
