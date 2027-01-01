"""Hálózati meghajtók (NAS: SMB/CIFS, NFS, SSHFS): elérhetőség és újracsatolás.

A gond, amit megold: ha a NAS ki van kapcsolva vagy elment a háló, a csatolt mappa lekérdezése
(statvfs) sokáig is elakadhat – ilyenkor a Kapocs ezt a meghajtót nem kérdezi, hanem „nem elérhető”
állapotban mutatja. Az elérhetőséget a szerver portjára (SMB 445, NFS 2049, SSH 22) tett rövid
kapcsolódással nézi, a háttérben, 20 mp-enként. Qt nélküli modul.
"""
import errno
import os
import re
import shlex
import shutil
import socket
import subprocess
import threading
import time

from .ebresztes import learn as learn_mac

NET_FS = {"cifs": 445, "smb3": 445, "nfs": 2049, "nfs4": 2049, "fuse.sshfs": 22}
CHECK_EVERY = 20                    # mp
TIMEOUT = 0.8                       # egy kapcsolódási próba ideje


def unescape(s: str) -> str:
    """A /proc/mounts és az fstab \\040 (szóköz) stb. jelölése."""
    return s.replace("\\040", " ").replace("\\011", "\t").replace("\\012", "\n").replace("\\134", "\\")


def parse_mounts(text: str) -> list:
    """[(eszköz, csatolási pont, fájlrendszer, opciók)] a /proc/mounts vagy az fstab tartalmából."""
    out = []
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        f = ln.split()
        if len(f) < 3:
            continue
        out.append((unescape(f[0]), unescape(f[1]), f[2], f[3] if len(f) > 3 else ""))
    return out


def server_of(dev: str, fs: str) -> str:
    """//192.168.50.8/video → 192.168.50.8;  nas:/export → nas;  user@host:/x → host"""
    if fs in ("cifs", "smb3") and dev.startswith("//"):
        return dev[2:].split("/", 1)[0].strip("[]")       # //[fd00::1]/share is
    if dev.startswith("sshfs#"):                           # régi fstab-forma: sshfs#user@host:/út
        dev = dev[len("sshfs#"):]
    if fs == "fuse.sshfs" and "@[" in dev:
        dev = dev.split("@[", 1)[1]
        return dev.split("]", 1)[0]
    if dev.startswith("["):                                # [fd00::1]:/export
        return dev[1:].split("]", 1)[0]
    if ":" in dev:
        host = dev.split(":", 1)[0]
        return host.rsplit("@", 1)[-1].strip("[]")
    return ""


def port_of(fs: str, opts: str) -> int:
    """Az fstab / mounts opcióiban megadott port (pl. port=2222), különben a szokásos."""
    m = re.search(r"(?:^|,)port=(\d+)(?:,|$)", opts or "")
    if m and 0 < int(m.group(1)) < 65536:
        return int(m.group(1))
    return NET_FS[fs]


def fuse_dead(path: str) -> bool:
    """Leszakadt FUSE-csatolás (sshfs): a bejegyzés megvan, a mappa ENOTCONN-t ad. Csak FUSE-ra
    szabad hívni – egy leszakadt SMB/NFS-en maga az os.stat is percekig elakadhat."""
    try:
        os.stat(path)
    except OSError as e:
        return e.errno in (errno.ENOTCONN, errno.EIO)
    return False


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def network_fstab(fstab="/etc/fstab") -> list:
    """Az fstab hálózati sorai: [(eszköz, csatolási pont, fájlrendszer)] (noauto is)."""
    return [(d, m, fs) for d, m, fs, _o in parse_mounts(_read(fstab)) if fs in NET_FS]


def reachable(host: str, port: int, timeout=TIMEOUT) -> bool:
    if not host:
        return False
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


class NetStatus:
    """Szerverenként: elérhető-e. A hívó (pl. a 3 mp-es meghajtófrissítés) sosem vár: egy még
    ismeretlen szervert a háttérszál azonnal megnéz (egy .local név feloldása vagy egy lassú DNS
    akár 5–10 mp is lehet), addig „nem elérhető”; utána 20 mp-enként frissít."""

    def __init__(self):
        self.state = {}                 # (host, port) → (elérhető?, idő)
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.thread = None
        self.pending = set()
        self.learned = {}               # host → mikor olvastuk ki utoljára a MAC-címét (Wake-on-LAN)

    def is_up(self, host: str, port: int) -> bool:
        if not host:
            return False
        key = (host, port)
        with self.lock:
            st = self.state.get(key)
            if st is None:
                self.state[key] = (False, 0.0)
        if st is None:
            self._ensure_thread()
            self.wake.set()
            return False
        return st[0]

    def forget(self, host=None):
        with self.lock:
            for k in [k for k in self.state if host is None or k[0] == host]:
                self.state.pop(k, None)
        self.wake.set()

    def _ensure_thread(self):
        if self.thread is None or not self.thread.is_alive():
            self.thread = threading.Thread(target=self._loop, name="kapocs-nas", daemon=True)
            self.thread.start()

    def _loop(self):
        while True:
            with self.lock:
                due = [stamp + CHECK_EVERY for k, (_, stamp) in self.state.items() if k not in self.pending]
                delay = max(.05, min(due) - time.monotonic()) if due and len(self.pending) < 6 else CHECK_EVERY
            self.wake.wait(delay)
            self.wake.clear()
            with self.lock:
                keys = sorted(self.state, key=lambda k: self.state[k][1])
            for key in keys:
                with self.lock:
                    if key not in self.state:
                        continue
                    stamp = self.state[key][1]
                    if stamp and time.monotonic() - stamp < CHECK_EVERY - 0.1:
                        continue
                    if key in self.pending or len(self.pending) >= 6:
                        continue
                    self.pending.add(key)
                threading.Thread(target=self._check, args=(key,), daemon=True).start()

    def _check(self, key):
        try:
            try:
                ok = reachable(*key)
            except (ValueError, OverflowError):
                ok = False
            with self.lock:
                if key in self.state:
                    self.state[key] = (ok, time.monotonic())
            if ok:
                self._learn(key[0])
        finally:
            with self.lock:
                self.pending.discard(key)
                self.wake.set()

    def _learn(self, host):
        """Az elérhető NAS MAC-címe a későbbi felébresztéshez (10 percenként újranézi)."""
        if time.monotonic() - self.learned.get(host, -1e9) < 600:
            return
        self.learned[host] = time.monotonic()
        try:
            learn_mac(host)
        except Exception:                                   # noqa: BLE001 – csak kényelmi funkció
            pass


STATUS = NetStatus()


def network_mounts(mounts_text: str = None, fstab_text: str = None) -> list:
    """Minden ismert hálózati meghajtó: dict(dev, path, fs, host, port, mounted, online).
    A csatoltakat a /proc/mounts, a beállított, de épp nem csatoltakat az fstab adja."""
    mounted = {m: (d, fs, o) for d, m, fs, o in parse_mounts(_read("/proc/mounts") if mounts_text is None
                                                              else mounts_text) if fs in NET_FS}
    fst = parse_mounts(_read("/etc/fstab") if fstab_text is None else fstab_text)
    fst_opts = {m: o for _d, m, fs, o in fst if fs in NET_FS}
    out, seen = [], set()
    for m, (d, fs, o) in mounted.items():
        host = server_of(d, fs)
        port = port_of(fs, fst_opts.get(m) or o)       # az fstab-ban megadott port (a mounts nem mindig írja)
        dead = fs.startswith("fuse.") and (fuse_dead(m) if mounts_text is not None else SPACE.read(m)[2])  # leszakadt sshfs: újracsatolást kínálunk
        out.append(dict(dev=d, path=m, fs=fs, host=host, port=port, mounted=not dead,
                        online=STATUS.is_up(host, port)))
        seen.add(m)
    for d, m, fs, o in fst:
        if fs in NET_FS and m not in seen:
            host, port = server_of(d, fs), port_of(fs, o)
            out.append(dict(dev=d, path=m, fs=fs, host=host, port=port, mounted=False,
                            online=STATUS.is_up(host, port)))
            seen.add(m)
    return out


def port_for(path: str) -> tuple:
    """A meghajtó szervere és portja: (host, port), vagy ('', 0)."""
    path = os.path.normpath(path)
    for n in network_mounts():
        if os.path.normpath(n["path"]) == path:
            return n["host"], n["port"]
    return "", 0


def reconnect(path: str, mounted: bool) -> str:
    """Újracsatolás grafikus jelszókéréssel (pkexec). Ha be volt csatolva (de beragadt), előbb
    lecsatolja. Visszaad: hibaszöveg, vagy ''."""
    q = shlex.quote(path)
    script = (f"umount -l {q} 2>/dev/null; " if mounted else "") + f"mount {q}"
    # előbb a felhasználó nevében: az sshfs a saját ~/.ssh kulcsaival, a user/users opciós
    # fstab-sorok pedig jelszó nélkül csatolódnak; csak ha ez nem megy, kérünk jelszót
    try:
        r = subprocess.run(["sh", "-c", script], capture_output=True, text=True, timeout=30)
        if r.returncode == 0:
            STATUS.forget()
            return ""
    except (OSError, subprocess.SubprocessError):
        pass
    if not shutil.which("pkexec"):
        return "Nincs pkexec – terminálban:  sudo mount " + path
    try:
        r = subprocess.run(["pkexec", "sh", "-c", script], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        return str(e)
    if r.returncode in (126, 127):
        return "A jelszókérést megszakítottad."
    if r.returncode != 0:
        msg = (r.stderr or r.stdout or "").strip().splitlines()
        return msg[-1] if msg else f"hibakód: {r.returncode}"
    STATUS.forget()
    return ""


class Capacity:
    """A felület csak a legutóbbi eredményt kapja, lassú csatolásra nem vár."""
    def __init__(self):
        self.lock = threading.Lock()
        self.pending = set()
        self.cache = {}

    def read(self, path):
        with self.lock:
            stamp, total, free, dead = self.cache.get(path, (-1e9, 0, 0, False))
            if time.monotonic() - stamp > 15 and path not in self.pending and len(self.pending) < 6:
                self.pending.add(path)
                threading.Thread(target=self._probe, args=(path,), daemon=True).start()
            return total, free, dead

    def _probe(self, path):
        total = free = 0
        dead = False
        try:
            st = os.statvfs(path)
            total, free = st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize
            if total == 2 ** 50 or not 0 <= free <= total < 2 ** 63:
                total = free = 0
        except OSError as err:
            dead = err.errno in (errno.ENOTCONN, errno.EIO, errno.ESTALE)
        finally:
            with self.lock:
                self.cache[path] = time.monotonic(), total, free, dead
                self.pending.discard(path)


SPACE = Capacity()


def advertised(text):
    """Csak a helyi mDNS-ben meghirdetett szolgáltatásokat fogadjuk el."""
    import ipaddress
    protocols = {"_smb._tcp": "smb", "_ftp._tcp": "ftp", "_sftp-ssh._tcp": "sftp"}
    found = set()
    for line in text.splitlines():
        fields = line.split(";")
        if len(fields) < 9 or fields[0] != "=" or fields[4] not in protocols:
            continue
        try:
            addr = ipaddress.ip_address(fields[7])
            port = int(fields[8])
        except ValueError:
            continue
        if addr.is_private and not addr.is_loopback and not addr.is_unspecified and 0 < port < 65536:
            if addr.version == 6 and addr.is_link_local:
                continue
            found.add((str(addr), protocols[fields[4]], port))
    return sorted(found)


def discover():
    if not shutil.which("avahi-browse"):
        raise RuntimeError("A kereséshez avahi-browse szükséges. A cím kézzel is megadható.")
    result = subprocess.run(["avahi-browse", "-artp"], capture_output=True, timeout=12)
    if result.returncode:
        raise RuntimeError("A helyi szolgáltatáskeresés nem elérhető. Ellenőrizd az Avahi szolgáltatást.")
    return advertised(result.stdout.decode(errors="replace"))
