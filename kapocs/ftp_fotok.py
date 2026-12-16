"""Telefonos fotók mentése és képadatok az FTP / NAS oldalhoz. Qt nélküli modul.

A mentés csak másol: a telefonról semmit nem töröl, a célban meglévőt nem írja felül. A képek a
felvétel hónapja szerinti almappákba kerülnek (2026-11), és ami már megvan, az kimarad.
"""
import os
import struct
from datetime import datetime

from .elokep import IMAGE_EXT, VIDEO_EXT

PHOTO_EXT = (IMAGE_EXT - {".svg"}) | VIDEO_EXT | {".dng"}
PHOTO_DIRS = ("DCIM", "Pictures")
EXIF_READ = 256 * 1024                    # a JPEG eleje: ebben van az EXIF


def photo_roots(dirs) -> list:
    """A telefon tárhelyein (belső, SD-kártya) a fényképek mappái."""
    out = []
    for base in dirs:
        for name in PHOTO_DIRS:
            path = os.path.join(base, name)
            if os.path.isdir(path) and path not in out:
                out.append(path)
    return out


def scan_photos(roots, stopped=lambda: False) -> list:
    """[(út, méret, módosítás)] – a rejtett mappák (.thumbnails) és a kukába tett képek nélkül.
    Ha egy mappa nem olvasható (pl. megszakadt a kapcsolat), OSError: hiányos listát nem ad vissza."""
    def fail(err):
        raise err

    out = []
    for root in roots:
        for folder, dirs, files in os.walk(root, onerror=fail):
            if stopped():
                return out
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for name in sorted(files):
                if name.startswith(".") or os.path.splitext(name)[1].lower() not in PHOTO_EXT:
                    continue
                path = os.path.join(folder, name)
                try:
                    st = os.stat(path)
                except FileNotFoundError:         # közben letörölték a telefonon
                    continue
                if st.st_size:
                    out.append((path, st.st_size, st.st_mtime))
    return out


def plan_backup(photos, dest) -> tuple:
    """(másolandók: [(forrás, célmappa)], bájt, már megvan: db). Megvan: ugyanabban a hónapmappában
    azonos méretű, azonos nevű fájl – vagy ugyanennek a számozott párja („IMG_1 (2).jpg”)."""
    known, jobs, total, have = {}, [], 0, 0
    for path, size, mtime in photos:
        folder = os.path.join(dest, datetime.fromtimestamp(mtime).strftime("%Y-%m"))
        if folder not in known:
            known[folder] = _sizes(folder)
        stem, ext = os.path.splitext(os.path.basename(path))
        twin = next((n for n in known[folder].get(size, ())
                     if n == stem + ext or (n.startswith(stem + " (") and n.endswith(")" + ext))), None)
        if twin is not None:
            known[folder][size].remove(twin)      # egy mentett fájl csak egy képet igazol
            have += 1
            continue
        jobs.append((path, folder))
        total += size
    return jobs, total, have


def _sizes(folder) -> dict:
    """{méret: [nevek]} egy célmappában."""
    out = {}
    try:
        with os.scandir(folder) as entries:
            for e in entries:
                if e.is_file():
                    out.setdefault(e.stat().st_size, []).append(e.name)
    except FileNotFoundError:
        pass
    return out


# ---------------------------------------------------------------- EXIF (JPEG): mikor, hol készült
def exif_info(path: str) -> dict:
    """{"taken": datetime, "gps": (szélesség, hosszúság)} – csak ami a képben benne van."""
    try:
        with open(path, "rb") as f:
            data = f.read(EXIF_READ)
        return parse_exif(data)
    except (OSError, ValueError, struct.error, IndexError, ZeroDivisionError, UnicodeDecodeError):
        return {}


def parse_exif(data: bytes) -> dict:
    if data[:2] != b"\xff\xd8":
        return {}
    pos = 2
    while pos + 4 <= len(data) and data[pos] == 0xFF and data[pos + 1] != 0xDA:
        size = struct.unpack(">H", data[pos + 2:pos + 4])[0]
        if data[pos + 1] == 0xE1 and data[pos + 4:pos + 10] == b"Exif\0\0":
            return _tiff(data[pos + 10:pos + 2 + size])
        pos += 2 + size
    return {}


def _tiff(t: bytes) -> dict:
    end = {b"II": "<", b"MM": ">"}.get(t[:2])
    if end is None:
        return {}
    sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8}

    def ifd(at):
        tags = {}
        for i in range(struct.unpack_from(end + "H", t, at)[0]):
            tag, kind, count = struct.unpack_from(end + "HHI", t, at + 2 + i * 12)
            length = sizes.get(kind, 1) * count
            where = at + 10 + i * 12
            if length > 4:
                where = struct.unpack_from(end + "I", t, where)[0]
            raw = t[where:where + length]
            if len(raw) < length:
                continue
            if kind == 2:
                tags[tag] = raw.split(b"\0")[0].decode("ascii", "replace")
            elif kind == 3:
                tags[tag] = struct.unpack(f"{end}{count}H", raw)
            elif kind == 4:
                tags[tag] = struct.unpack(f"{end}{count}I", raw)
            elif kind == 5:
                n = struct.unpack(f"{end}{count * 2}I", raw)
                tags[tag] = [a / b if b else 0.0 for a, b in zip(n[::2], n[1::2])]
        return tags

    out = {}
    main = ifd(struct.unpack_from(end + "I", t, 4)[0])
    sub = ifd(main[0x8769][0]) if 0x8769 in main else {}
    stamp = sub.get(0x9003) or main.get(0x0132)
    if isinstance(stamp, str):
        try:
            out["taken"] = datetime.strptime(stamp.strip(), "%Y:%m:%d %H:%M:%S")
        except ValueError:
            pass
    if 0x8825 in main:
        gps = ifd(main[0x8825][0])
        lat, lon = gps.get(2), gps.get(4)
        if isinstance(lat, list) and isinstance(lon, list) and len(lat) == len(lon) == 3:
            la = (lat[0] + lat[1] / 60 + lat[2] / 3600) * (-1 if gps.get(1) == "S" else 1)
            lo = (lon[0] + lon[1] / 60 + lon[2] / 3600) * (-1 if gps.get(3) == "W" else 1)
            if abs(la) <= 90 and abs(lo) <= 180 and (la or lo):
                out["gps"] = (la, lo)
    return out


def gps_text(gps) -> str:
    la, lo = gps
    return (f"{abs(la):.4f}° {'É' if la >= 0 else 'D'}, {abs(lo):.4f}° {'K' if lo >= 0 else 'Ny'}").replace(".", ",")


def gps_url(gps) -> str:
    return "https://www.openstreetmap.org/?mlat={0:.5f}&mlon={1:.5f}#map=15/{0:.5f}/{1:.5f}".format(*gps)


# ---------------------------------------------------------------- hálózati cím megosztáshoz
def server_url(server: dict, relative: str) -> str:
    """Egy fájl címe a szerveren (smb://, sftp://, ftp://); jelszó és felhasználónév nincs benne."""
    from urllib.parse import quote
    from .ftp import FTP_PORTS
    proto = server["proto"]
    host = f"[{server['host']}]" if ":" in server["host"] else server["host"]
    port = "" if server["port"] == FTP_PORTS[proto] else f":{server['port']}"
    path = "/".join(p for p in (server["path"].strip("/"), relative.strip("/")) if p and p != ".")
    return f"{proto}://{host}{port}/{quote(path)}"
