"""FTP / FTPS / SFTP / SMB szerverek (pl. NAS, a router USB-s meghajtója): mentett kapcsolatok és
csatolás helyi mappaként (rclone).

A szervert az rclone csatolja (FUSE) a DATA_DIR/ftp/<név> mappába, így a Kapocs fájlkezelője és a
kétpaneles FTP-nézet ugyanúgy kezeli, mint egy helyi mappát. Kell hozzá az rclone és a fuse3
(Arch: rclone, fuse3) – nélkülük minden más működik.

A jelszót a KWallet tárolja. A régi mentéseket csatlakozáskor költöztetjük át.
"""
import base64
import errno
import hashlib
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import uuid

from .common import DATA_DIR
from .nyelv import tr

SERVERS_FILE = os.path.join(DATA_DIR, "ftp-szerverek.json")
MOUNT_ROOT = os.path.join(DATA_DIR, "ftp")
KNOWN_HOSTS = os.path.join(DATA_DIR, "sftp-szerverek-kulcsai")       # a már látott SFTP-szerverek azonosítói
HOST_KEY_CHANGED = "A szerver azonosítója megváltozott."             # a felület erre külön kérdez
FTP_PROTOCOLS = (("sftp", "SFTP (SSH) – a legtöbb NAS, Raspberry Pi, VPS"),
             ("ftp", "FTP – titkosítás nélkül"),
             ("ftps", "FTPS – FTP titkosítással (TLS)"),
             ("smb", "SMB (Windows-megosztás) – a router USB-s meghajtója, NAS"))
FTP_PORTS = {"sftp": 22, "ftp": 21, "ftps": 21, "smb": 445}
FTP_TIMEOUT = 25                         # mp: kapcsolódás / csatolás várakozási ideje


# ---------------------------------------------------------------- eszközök
def rclone_path() -> str:
    return shutil.which("rclone") or ""


def fusermount_path() -> str:
    return shutil.which("fusermount3") or shutil.which("fusermount") or ""


def ftp_available() -> bool:
    return bool(rclone_path() and fusermount_path())


def ftp_install_hint() -> str:
    return "sudo pacman -S rclone fuse3"


# ---------------------------------------------------------------- mentett szerverek
def safe_label(name: str) -> str:
    s = re.sub(r"[/\\\x00-\x1f]", "_", str(name or "")).strip(" .")
    return s[:60] or "Szerver"


def clean_server(d) -> dict:
    """Egy mentett szerver ellenőrizve; None, ha használhatatlan."""
    if not isinstance(d, dict):
        return None
    proto = str(d.get("proto") or "sftp")
    host = str(d.get("host") or "").strip()
    if proto not in FTP_PORTS or not host or any(c.isspace() for c in host) or "/" in host:
        return None
    try:
        raw = d.get("port")
        port = FTP_PORTS[proto] if isinstance(raw, bool) else int(raw or FTP_PORTS[proto])
    except (TypeError, ValueError):
        port = FTP_PORTS[proto]
    path = "/" + str(d.get("path") or "").strip().strip("/")
    return dict(id=str(d.get("id") or uuid.uuid4().hex[:8]), name=safe_label(d.get("name") or host),
                proto=proto, host=host, port=port if 0 < port < 65536 else FTP_PORTS[proto],
                user=str(d.get("user") or "").strip(), path=path,
                insecure=bool(d.get("insecure")), secret=str(d.get("secret") or ""))


def load_servers(path: str = None) -> list:
    try:
        with open(path or SERVERS_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    out, ids, names = [], set(), set()
    for d in data if isinstance(data, list) else []:
        s = clean_server(d)
        if s and s["id"] not in ids and s["name"] not in names:
            ids.add(s["id"])
            names.add(s["name"])
            out.append(s)
    return out


def save_servers(servers: list, path: str = None):
    path = path or SERVERS_FILE
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)     # jelszó is lehet benne
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump([s for s in (clean_server(x) for x in servers) if s], f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def obscure(password: str) -> str:
    """Az rclone saját „elhomályosítása” (a jelszó a standard bemeneten megy, nem a parancssorban)."""
    if not password:
        return ""
    r = subprocess.run([rclone_path() or "rclone", "obscure", "-"], input=password, capture_output=True,
                       text=True, timeout=15)
    if r.returncode != 0 or not r.stdout.strip():
        raise OSError(r.stderr.strip() or "az rclone nem tudta elmenteni a jelszót")
    return r.stdout.strip()


# ---------------------------------------------------------------- csatolás
def mount_point(server: dict, root: str = None) -> str:
    return os.path.join(root or MOUNT_ROOT, safe_label(server["name"]))


def remote_name(server: dict) -> str:
    return "kapocs" + re.sub(r"[^a-z0-9]", "", server["id"].lower())


def wallet_id(server):
    fields = [server.get(k) for k in ("id", "proto", "host", "port", "user", "insecure")]
    return "Kapocs-FTP-" + hashlib.sha256(json.dumps(fields).encode()).hexdigest()


def store_secret(server, secret):
    from .biztonsag import wallet_entry
    if not wallet_entry(wallet_id(server), secret):
        raise OSError("A KWallet nem elérhető. Megjegyzés nélkül is csatlakozhatsz.")
    server["secret"] = "kwallet:" + wallet_id(server)


def rclone_env(server: dict, secret: str = None) -> dict:
    """A kapcsolat adatai környezeti változókban (így nem kell rclone.conf, és a ps sem mutatja)."""
    pre = "RCLONE_CONFIG_" + remote_name(server).upper() + "_"
    proto = server["proto"]
    env = {pre + "TYPE": {"sftp": "sftp", "smb": "smb"}.get(proto, "ftp"), pre + "HOST": server["host"],
           pre + "PORT": str(server["port"])}
    if server.get("user"):
        env[pre + "USER"] = server["user"]
    elif proto == "smb":
        env[pre + "USER"] = "guest"               # vendég (jelszó nélküli) megosztás – a routereknél gyakori
    pw = server.get("secret") if secret is None else secret
    if pw:
        env[pre + "PASS"] = pw
    if proto == "ftps":
        env[pre + "EXPLICIT_TLS"] = "true"
    if proto in ("ftp", "ftps") and server.get("insecure"):
        env[pre + "NO_CHECK_CERTIFICATE"] = "true"
    if proto == "sftp":
        env[pre + "SHELL_TYPE"] = "unix"          # ne próbálgasson (gyorsabb kapcsolódás)
        env[pre + "KNOWN_HOSTS_FILE"] = KNOWN_HOSTS      # csak a megjegyzett azonosítójú szervernek ad jelszót
    return env


# ---------------------------------------------------------------- az SFTP-szerver azonosítása
def host_pattern(server: dict) -> str:
    """A szerver neve a known_hosts formátumában."""
    host = server["host"].strip("[]").lower()
    return host if server["port"] == 22 else f"[{host}]:{server['port']}"


def known_keys(server: dict, path: str = None) -> set:
    """A megjegyzett kulcsok: {(típus, kulcs)}."""
    try:
        with open(path or KNOWN_HOSTS, encoding="utf-8", errors="replace") as f:
            rows = [ln.split() for ln in f]
    except OSError:
        return set()
    name = host_pattern(server)
    return {(r[1], r[2]) for r in rows if len(r) >= 3 and r[0] == name}


def scan_host_keys(server: dict) -> set:
    """A szerver által most felmutatott kulcsok (ssh-keyscan). OSError, ha nincs meg a program."""
    host = server["host"].strip("[]")
    if host.startswith("-"):
        return set()
    r = subprocess.run(["ssh-keyscan", "-T", "8", "-p", str(server["port"]), host], capture_output=True, text=True,
                       timeout=30)
    rows = [ln.split() for ln in r.stdout.splitlines() if ln and not ln.startswith("#")]
    return {(f[1], f[2]) for f in rows if len(f) >= 3 and re.fullmatch(r"[\w@.-]+", f[1])
            and re.fullmatch(r"[A-Za-z0-9+/=]+", f[2])}


def remember_host(server: dict, keys, path: str = None):
    """A szerver kulcsainak eltárolása; a korábbiakat lecseréli (üres keys: elfelejti)."""
    path, name = path or KNOWN_HOSTS, host_pattern(server)
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            rows = [ln.rstrip("\n") for ln in f if ln.strip() and ln.split()[0] != name]
    except OSError:
        rows = []
    rows += [f"{name} {kind} {key}" for kind, key in sorted(keys)]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(rows) + ("\n" if rows else ""))
    os.replace(tmp, path)


def key_fingerprint(key: str) -> str:
    """Az ssh által is kiírt SHA256 ujjlenyomat."""
    try:
        return "SHA256:" + base64.b64encode(hashlib.sha256(base64.b64decode(key)).digest()).decode().rstrip("=")
    except ValueError:
        return "?"


def check_host(server: dict, path: str = None) -> str:
    """Ugyanaz a szerver válaszol-e, mint legutóbb. Az első kapcsolódáskor megjegyzi. Üres szöveg = rendben."""
    if server["proto"] != "sftp":
        return ""
    try:
        seen = scan_host_keys(server)
    except FileNotFoundError:
        return "Az SFTP-szerver azonosításához telepíteni kell: sudo pacman -S openssh"
    except (OSError, subprocess.SubprocessError):
        seen = set()
    known = known_keys(server, path)
    if not seen:
        return "A szerver nem válaszol: ki van kapcsolva, vagy nem ugyanazon a hálózaton van a gép."
    if not known:
        try:
            remember_host(server, seen, path)
        except OSError as e:
            return f"A szerver azonosítóját nem sikerült elmenteni: {e}"
        return ""
    types = {kind for kind, _key in known}
    if any(kind in types and (kind, key) not in known for kind, key in seen) or not (seen & known):
        return HOST_KEY_CHANGED
    return ""


def remote_spec(server: dict) -> str:
    return remote_name(server) + ":" + server["path"]


def check_args(server: dict) -> list:
    """Gyors próba: kapcsolódik és kilistázza a kezdő mappát (érthető hibaüzenetért csatolás előtt)."""
    # SMB-nél a régebbi NAS-ok / routerek lassabban ébrednek (megosztások listája): több idő
    ct = "15s" if server.get("proto") == "smb" else "10s"
    return [rclone_path() or "rclone", "lsf", remote_spec(server), "--max-depth", "1", "--dirs-only",
            "--contimeout", ct, "--timeout", "20s", "--low-level-retries", "1", "--retries", "1"]


# ---------------------------------------------------------------- a feltöltés állása
def upload_socket(mp: str) -> str:
    """Ezen a helyi, csak a felhasználó által olvasható csatornán mondja meg a csatolás, mi vár még feltöltésre."""
    folder = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or DATA_DIR, "kapocs-rclone")
    return os.path.join(folder, hashlib.sha1(os.path.normpath(mp).encode()).hexdigest()[:16] + ".sock")


def _open_channel(mp: str) -> str:
    """Előkészíti a csatornát a csatoláshoz; üres, ha ez az rclone még nem tudja (akkor a csatolás nélküle megy)."""
    path = upload_socket(mp)
    if len(os.fsencode(path)) > 100:                          # a rendszer ennél hosszabbat nem enged
        return ""
    try:
        r = subprocess.run([rclone_path() or "rclone", "rc", "--loopback", "rc/list"], capture_output=True, text=True,
                           timeout=10)
        if r.returncode != 0 or '"vfs/queue"' not in (r.stdout or ""):
            return ""
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        os.chmod(os.path.dirname(path), 0o700)
        if os.path.lexists(path):                             # összeomlás után ott marad, és nem engedne csatolni
            os.remove(path)
    except (OSError, subprocess.SubprocessError):
        return ""
    return path


class _Channel(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=3)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


def _ask(path: str, what: str, params=None) -> dict:
    line = _Channel(path)
    try:
        line.request("POST", "/" + what, body=json.dumps(params or {}), headers={"Content-Type": "application/json"})
        answer = json.loads(line.getresponse().read())
        return answer if isinstance(answer, dict) else {}
    finally:
        line.close()


def verify_uploads(mp, server, expected):
    """Távoli fájlméret a helyi gyorsítótár megkerülésével."""
    if not expected:
        return "Nincs ellenőrizhető fájl."
    for name, size in expected.items():
        if not name or name.startswith("/") or ".." in name.split("/"):
            return "A célútvonal nem ellenőrizhető."
        try:
            item = _ask(upload_socket(mp), "operations/stat",
                        {"fs": remote_spec(server), "remote": name}).get("item")
        except (OSError, ValueError, TypeError, http.client.HTTPException):
            return "A méretellenőrzés sikertelen."
        if not isinstance(item, dict) or item.get("IsDir"):
            return "A célfájl nem található vagy nem ellenőrizhető."
        actual = item.get("Size")
        if type(actual) is not int or actual < 0:
            return "Ismeretlen célméret."
        if actual != size:
            return f"Eltérő méret. Várt {size} bájt, a szerveren {actual} bájt."
    return ""


def pending_uploads(mp: str):
    """([{id, name, size, done, uploading, tries}], utolsó hiba): a szerverre még fel nem ért fájlok; None, ha nem tudni."""
    path = upload_socket(mp)
    try:
        queue = _ask(path, "vfs/queue").get("queue")
        if queue is None:
            return None
        stats = _ask(path, "core/stats") if queue else {}
        # a szerverről épp olvasott fájl is itt van, de az nem az átmeneti tárból (helyi mappából) megy
        moved = {t.get("name"): int(t.get("bytes") or 0) for t in stats.get("transferring") or ()
                 if str(t.get("srcFs", ":local")).startswith(":local")}
        out = []
        for one in queue:
            size, on = max(0, int(one.get("size") or 0)), bool(one.get("uploading"))
            out.append(dict(id=one.get("id"), name=str(one.get("name", "")), size=size, uploading=on,
                            done=min(size, moved.get(one.get("name"), 0)) if on else 0, tries=int(one.get("tries") or 0)))
        return out, str(stats.get("lastError") or "")
    except (OSError, ValueError, TypeError, http.client.HTTPException):
        return None


def mount_args(server: dict, mp: str, channel: str = "") -> list:
    args = [rclone_path() or "rclone", "mount", remote_spec(server), mp, "--daemon",
            "--vfs-cache-mode", "writes", "--dir-cache-time", "20s", "--volname", server["name"],
            "--contimeout", "10s", "--timeout", "60s"]
    if server["proto"] in ("ftp", "ftps"):
        args.append("--no-modtime")               # az FTP-szerverek egy része nem tudja beállítani
    if channel:
        args += ["--rc", "--rc-no-auth", "--rc-addr", "unix://" + channel]
    return args


def parse_proc_mounts(text: str) -> dict:
    """{csatolási pont: fájlrendszer} a /proc/mounts szövegéből."""
    out = {}
    for ln in text.splitlines():
        f = ln.split()
        if len(f) >= 3:
            out[f[1].replace("\\040", " ").replace("\\134", "\\")] = f[2]
    return out


def is_mounted(server: dict, mounts_text: str = None, root: str = None, *, check_stale=True) -> bool:
    """A felület frissítésekor csak a csatolási táblát olvassuk, a stat hálózatra várhat."""
    if mounts_text is None:
        try:
            with open("/proc/mounts", encoding="utf-8", errors="replace") as f:
                mounts_text = f.read()
        except OSError:
            return False
    mp = mount_point(server, root)
    if not parse_proc_mounts(mounts_text).get(mp, "").startswith("fuse.rclone"):
        return False
    return not check_stale or not is_stale(mp)                       # leszakadt (alvás, hálózatvesztés): nincs csatolva


def is_stale(mp: str) -> bool:
    """A FUSE-csatolás bejegyzése megvan, de a mappa halott („Transport endpoint is not connected”)."""
    try:
        os.stat(mp)
    except OSError as e:
        return e.errno in (errno.ENOTCONN, errno.EIO)
    return False


def cleanup_stale(mp: str):
    """A halott csatolás lusta leválasztása, hogy újra lehessen csatolni."""
    fm = fusermount_path()
    if fm and is_stale(mp):
        try:
            subprocess.run([fm, "-uz", mp], capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            pass


def error_text(stderr: str) -> str:
    """Az rclone hibájából érthető magyar szöveg."""
    t = str(stderr or "")
    low = t.lower()
    if "knownhosts:" in low or "host key" in low:
        return HOST_KEY_CHANGED
    if "unknown backend" in low or "didn't find backend" in low or ("smb" in low and "not found" in low
                                                                    and "backend" in low):
        return ("Ehhez az rclone-od túl régi (az SMB az 1.60-as változattól megy). Frissítsd a rendszert, "
                "vagy a routeren / NAS-on kapcsold be inkább az FTP-t.")
    if "status_bad_network_name" in low:
        return "Nincs ilyen megosztás a szerveren. Hagyd üresen a kezdő mappát, és válaszd ki a listából."
    if "negotiate" in low or "smb1" in low or "protocol not supported" in low or "status_not_supported" in low:
        return ("A szerver csak a régi SMB1-et tudja, azt a Kapocs nem kezeli. Kapcsold be a routeren / NAS-on "
                "az SMB2-t (vagy újabbat), vagy használd inkább az FTP-t.")
    if "status_logon_failure" in low or "status_access_denied" in low or "status_account" in low:
        return "Hibás felhasználónév vagy jelszó (vagy ehhez a megosztáshoz nincs jogod)."
    if "unable to authenticate" in low or "530" in low or "login incorrect" in low \
            or "authentication failed" in low or "permission denied (password" in low:
        return "Hibás felhasználónév vagy jelszó."
    if "connection refused" in low:
        return "A szerver elutasította a kapcsolatot: nem fut rajta ez a szolgáltatás, vagy rossz a port."
    if "no such host" in low or "name or service not known" in low or "server misbehaving" in low:
        return "Nem található ilyen nevű szerver. Nézd meg a címet (pl. 192.168.1.10 vagy nas.local)."
    if "i/o timeout" in low or "timed out" in low or "no route to host" in low or "network is unreachable" in low:
        return "A szerver nem válaszol: ki van kapcsolva, vagy nem ugyanazon a hálózaton van a gép."
    if "x509" in low or "certificate" in low:
        return ("A szerver tanúsítványát nem lehet ellenőrizni (a NAS-ok gyakran saját, önaláírt "
                "tanúsítványt használnak). Ha megbízol benne, a szerver beállításainál kapcsold be az "
                "„Önaláírt tanúsítvány elfogadása” lehetőséget.")
    if "directory not found" in low or "no such file" in low:
        return "A megadott kezdő mappa nem létezik a szerveren."
    if "fusermount" in low or "/dev/fuse" in low or "fuse" in low and "not" in low:
        return "A csatoláshoz kell a fuse3 csomag: " + ftp_install_hint()
    lines = [ln.strip() for ln in t.splitlines() if ln.strip()]
    return "Nem sikerült kapcsolódni: " + (lines[-1][:300] if lines else tr("ismeretlen hiba"))


_typed = {}                                    # {(szerver, a jelszó lenyomata): a jelszó rclone-alakja}


def _same_secret(server, password):
    """A beírt jelszó rclone-alakja. Az obscure minden hívásnál mást ad, az rclone viszont ebből képzi az átmeneti tár
    mappájának nevét: más alakkal a félbeszakadt feltöltést újracsatlakozáskor nem találná meg."""
    key = server["id"], hashlib.sha256(password.encode()).hexdigest()
    if key not in _typed:
        _typed[key] = obscure(password)
    return _typed[key]


def _env(server, secret):
    env = dict(os.environ)
    env.update(rclone_env(server, secret))
    return env


def mount(server: dict, password: str = None, root: str = None) -> str:
    """Csatolás (a háttérben futtatandó: hálózatra vár). Üres szöveg = siker, különben a hiba.
    password: ha meg van adva, ezzel (különben a mentett jelszóval)."""
    if not ftp_available():
        return "Az FTP / SFTP-hez telepíteni kell: " + ftp_install_hint()
    cleanup_stale(mount_point(server, root))      # egy leszakadt csatolás ne akadályozza
    if is_mounted(server, root=root):
        return ""
    err = check_host(server)                      # a jelszó csak ezután megy ki
    if err:
        return err
    try:
        secret = _same_secret(server, password) if password else None
        if not secret and server.get("secret", "").startswith("kwallet:"):
            from .biztonsag import wallet_entry
            if server["secret"] != "kwallet:" + wallet_id(server):
                return "A szerver adatai megváltoztak, add meg újra a jelszót."
            secret = wallet_entry(wallet_id(server))
            if not secret:
                return "A szerver jelszava nem érhető el a KWalletből."
    except (OSError, subprocess.SubprocessError) as e:
        return f"A jelszót nem sikerült átadni az rclone-nak: {e}"
    env = _env(server, secret)
    try:
        r = subprocess.run(check_args(server), env=env, capture_output=True, text=True, timeout=FTP_TIMEOUT)
    except subprocess.TimeoutExpired:
        return "A szerver nem válaszol: ki van kapcsolva, vagy nem ugyanazon a hálózaton van a gép."
    except OSError as e:
        return f"Az rclone nem indult el: {e}"
    if r.returncode != 0:
        return error_text(r.stderr)
    mp = mount_point(server, root)
    try:
        os.makedirs(mp, exist_ok=True)
        if os.listdir(mp):
            return f"A csatolási mappa nem üres: {mp}"
    except OSError as e:
        return f"Nem tudom létrehozni a csatolási mappát: {e}"
    try:
        channel = _open_channel(mp)
        r = subprocess.run(mount_args(server, mp, channel), env=env, capture_output=True, text=True,
                           timeout=FTP_TIMEOUT + 40)
        if r.returncode != 0 and channel and channel in (r.stderr or ""):       # a csatorna miatt ne maradjon el
            r = subprocess.run(mount_args(server, mp), env=env, capture_output=True, text=True, timeout=FTP_TIMEOUT + 40)
    except subprocess.TimeoutExpired:
        return "A csatolás túl sokáig tartott. Próbáld újra."
    except OSError as e:
        return f"Az rclone nem indult el: {e}"
    if r.returncode != 0:
        return error_text(r.stderr)
    return ""


def unmount(server: dict, root: str = None) -> str:
    mp = mount_point(server, root)
    if not is_mounted(server, root=root, check_stale=False):
        return ""
    if is_stale(mp):
        cleanup_stale(mp)
        if is_mounted(server, root=root, check_stale=False):
            return "A megszakadt csatolást nem sikerült leválasztani."
        return ""
    fm = fusermount_path()
    if not fm:
        return "Hiányzik a fusermount (fuse3 csomag)."
    env = dict(os.environ, LC_MESSAGES="C")       # angol hibaüzenet („busy”) a felismeréshez
    env.pop("LANGUAGE", None)
    if "LC_ALL" in env:
        env["LC_CTYPE"] = env.pop("LC_ALL")
    r = subprocess.run([fm, "-u", mp], capture_output=True, text=True, timeout=20, env=env)
    if r.returncode != 0:
        if "busy" in (r.stderr or "").lower():
            return ("A szerver mappája még használatban van (pl. nyitva van benne egy fájl). "
                    "Zárd be, és próbáld újra.")
        return r.stderr.strip() or "Nem sikerült bontani a kapcsolatot."
    try:
        os.remove(upload_socket(mp))
    except OSError:
        pass
    try:
        os.rmdir(mp)                              # csak ha üres: ne maradjanak üres mappák
    except OSError:
        pass
    return ""


__all__ = [n for n in list(globals()) if not n.startswith("_") and n not in ("json", "os", "re", "shutil", "socket", "http", "subprocess", "uuid", "DATA_DIR")]
