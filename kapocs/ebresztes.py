"""Wake-on-LAN: egy kikapcsolt (alvó) NAS vagy gép felébresztése a hálózaton át.

A MAC-címet nem kell beírni: amikor a gép elérhető (a háttérben futó elérhetőség-figyelés vagy egy
sikeres csatlakozás után), a Kapocs kiolvassa a /proc/net/arp táblából, és megjegyzi
(~/.config/kapocs/ebresztes.json). Ha később nem válaszol, a „mágikus csomag” (6×FF, majd 16-szor
a MAC) UDP-szórással megy ki, és a Kapocs megvárja, amíg a szerver portja újra válaszol.
Csak ugyanazon a helyi hálózaton működik, és a gépen (BIOS / NAS beállítás) engedélyezni kell.
Qt nélküli modul.
"""
import ipaddress
import json
import os
import re
import socket
import threading
import time

_lock = threading.Lock()
_cache = None
WAIT = 120                          # mp: ennyit vár, hogy a felébresztett gép válaszoljon


def store_path() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "kapocs", "ebresztes.json")


def normalize_mac(s: str) -> str:
    """„AA-BB-CC-DD-EE-FF”, „aabb.ccdd.eeff” stb. → „aa:bb:cc:dd:ee:ff”; érvénytelen: ''."""
    h = re.sub(r"[^0-9a-fA-F]", "", s or "")
    if len(h) != 12 or h == "0" * 12 or h.lower() == "f" * 12:
        return ""
    return ":".join(h[i:i + 2] for i in range(0, 12, 2)).lower()


def parse_arp(text: str) -> dict:
    """/proc/net/arp → {IP: MAC}, csak a teljes (0x2 jelzésű) bejegyzések."""
    out = {}
    for line in (text or "").splitlines()[1:]:
        f = line.split()
        if len(f) >= 4 and int(f[2], 16) & 0x2:
            mac = normalize_mac(f[3])
            if mac:
                out[f[0]] = mac
    return out


def _arp() -> dict:
    try:
        with open("/proc/net/arp", encoding="ascii", errors="replace") as fh:
            return parse_arp(fh.read())
    except OSError:
        return {}


def _load() -> dict:
    global _cache
    if _cache is None:
        try:
            with open(store_path(), encoding="utf-8") as fh:
                data = json.load(fh)
            _cache = {str(k): normalize_mac(v) for k, v in data.items() if normalize_mac(v)}
        except (OSError, ValueError, AttributeError):
            _cache = {}
    return _cache


def mac_for(host: str) -> str:
    with _lock:
        return _load().get((host or "").lower(), "")


def remember(host: str, mac: str) -> bool:
    """Megjegyzi a gép MAC-címét. True, ha új vagy változott (csak akkor ír fájlt)."""
    mac, host = normalize_mac(mac), (host or "").lower()
    if not mac or not host:
        return False
    with _lock:
        data = _load()
        if data.get(host) == mac:
            return False
        data[host] = mac
        path = store_path()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=1, sort_keys=True)
            os.replace(tmp, path)
        except OSError:
            pass
        return True


def _ipv4(host: str) -> str:
    try:
        return socket.gethostbyname(host)
    except (OSError, UnicodeError):
        return ""


def learn(host: str, arp: dict = None) -> str:
    """Egy épp elérhető gép MAC-címének kiolvasása és megjegyzése. A routeren túli gép (amelyet
    nem az ARP-tábla, hanem az átjáró ér el) nem kerül be. Visszaad: a MAC, vagy ''."""
    ip = _ipv4(host) if host else ""
    if not ip:
        return ""
    mac = (_arp() if arp is None else arp).get(ip, "")
    if mac:
        remember(host, mac)
    return mac


def magic_packet(mac: str) -> bytes:
    m = normalize_mac(mac)
    if not m:
        raise ValueError(f"Érvénytelen MAC-cím: {mac!r}")
    return b"\xff" * 6 + bytes.fromhex(m.replace(":", "")) * 16


def _targets(host: str) -> list:
    """Szórási címek: az általános, és ha a gép IP-je ismert, a /24-es alhálózat szórási címe."""
    out = ["255.255.255.255"]
    ip = _ipv4(host) if host else ""
    try:
        a = ipaddress.IPv4Address(ip)
        if a.is_private:
            out.append(str(ipaddress.IPv4Network(f"{ip}/24", strict=False).broadcast_address))
    except ValueError:
        pass
    return out


def send_magic(mac: str, host: str = "", ports=(9, 7)) -> int:
    """Kiküldi a mágikus csomagot. Visszaad: hány címre sikerült elküldeni."""
    pkt, sent = magic_packet(mac), 0
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for addr in _targets(host):
            for port in ports:
                try:
                    s.sendto(pkt, (addr, port))
                    sent += 1
                except OSError:
                    pass
    return sent


def wake(host: str, port: int, mac: str = None, wait: float = WAIT, stop=None, check=None) -> str:
    """Felébreszti a gépet, és megvárja, amíg a port válaszol. Visszaad: hibaszöveg, vagy ''.
    check(host, port) → bool (alapból rövid TCP-kapcsolódás); stop() igaz: abbahagyja."""
    mac = normalize_mac(mac or mac_for(host))
    if not mac:
        return (f"A(z) {host} MAC-címét még nem ismerem – ehhez egyszer elérhetőnek kellett lennie, "
                "amíg a Kapocs futott.")
    if check is None:
        from .halozati import reachable
        check = reachable
    if not send_magic(mac, host):
        return "Nem sikerült elküldeni az ébresztő csomagot (nincs hálózat?)."
    end = time.monotonic() + wait
    last = time.monotonic()
    while time.monotonic() < end:
        if stop is not None and stop():
            return "Megszakítva."
        if check(host, port):
            return ""
        if time.monotonic() - last > 15:            # ha az első csomag elveszett
            send_magic(mac, host)
            last = time.monotonic()
        time.sleep(2)
    return (f"Az ébresztő csomag kiment ({mac}), de {int(wait)} mp alatt sem válaszolt. "
            "Nézd meg, engedélyezve van-e rajta a Wake-on-LAN.")


def _reset_cache():
    """Teszteknek: a következő hívás újraolvassa a fájlt."""
    global _cache
    with _lock:
        _cache = None


__all__ = ["normalize_mac", "parse_arp", "mac_for", "remember", "learn", "magic_packet",
           "send_magic", "wake", "store_path"]
