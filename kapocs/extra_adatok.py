"""Helyi profilok és jelszavas dokumentumszéf."""
import json
import os
import uuid
from datetime import datetime
from pathlib import Path

from . import biztonsag as security
from .common import DATA_DIR
from .felulet import KEYS as UI_KEYS

THEME = UI_KEYS + ("glass/clear", "glass/shade", "glass/theme", "glass/page_text", "glass/page_icon",
         "glass/page_tint", "glass/page_strength", "glass/icon_style", "glass/folder_color", "glass/desktop_prism",
         "glass/text_color", "glass/icon_color", "glass/page_pane", "glass/pane_color",
         "glass/pane_strength", "glass/pane_clear", "glass/blur", "look/mode", "opt/glass", "extra/dynamic", "extra/rim", "extra/lift")
DESK = ("home/layout", "desktop/quick_width", "workspace/ratios") + tuple("home/" + mode + "_card_positions" + suffix
                                for mode in ("desktop", "window") for suffix in ("", "_pinned", "_moved"))
# Csak megjelenítés és kezelőfelület. A jogosultságok és a hitelesítés nem állíthatók vissza profillal.
HISTORY = THEME + DESK + ("opt/fancy_charts", "opt/side_expand", "opt/side_names", "opt/start_home",
                          "opt/show_downloads", "opt/files_tree", "opt/files_thumbs", "extra/eco")
KEYS = {"themes": THEME, "spaces": DESK, "history": HISTORY}
MAX_FILE = 15 * 1024 * 1024


def profiles(st, kind):
    try:
        values = json.loads(st.value("local_profiles/" + kind, "{}"))
        return {k: v for k, v in values.items() if isinstance(v, dict)} if isinstance(values, dict) else {}
    except (ValueError, TypeError):
        return {}


def remember(st, kind, name=None):
    records = profiles(st, kind)
    data = {k: st.value(k) for k in KEYS[kind] if st.contains(k)}
    if kind == "history":
        if records and list(records.values())[-1] == data:
            return
        name = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")
        while len(records) >= 20:
            del records[next(iter(records))]
    records[name] = data
    st.setValue("local_profiles/" + kind, json.dumps(records, ensure_ascii=False))


def restore(st, kind, name):
    data = profiles(st, kind)[name]
    for key in KEYS[kind]:
        if key in data:
            st.setValue(key, data[key])
        else:
            st.remove(key)
    st.sync()


def vault_dir():
    folder = Path(DATA_DIR) / "szef"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid != os.getuid():
        raise ValueError("A széf könyvtára nem biztonságos.")
    folder.chmod(0o700)
    return folder


MAGIC = b"KapocsVault1\0"


def vault_crypt(payload, password, decrypt=False):
    try:
        from nacl import exceptions, pwhash, secret, utils
    except ImportError:
        raise ValueError("A fájlszéfhez telepítsd a PyNaCl csomagot.") from None
    kdf = pwhash.argon2id
    if decrypt:
        if not payload.startswith(MAGIC) or len(payload) < len(MAGIC) + kdf.SALTBYTES:
            raise ValueError("Ismeretlen széfbejegyzés.")
        body = payload[len(MAGIC):]
        salt, payload = body[:kdf.SALTBYTES], body[kdf.SALTBYTES:]
    else:
        salt = utils.random(kdf.SALTBYTES)
    key = kdf.kdf(secret.SecretBox.KEY_SIZE, password.encode(), salt,
                  opslimit=3, memlimit=64 * 1024 * 1024)
    box = secret.SecretBox(key)
    if not decrypt:
        return MAGIC + salt + bytes(box.encrypt(payload))
    try:
        return box.decrypt(payload)
    except (exceptions.CryptoError, ValueError):
        raise ValueError("Hibás jelszó vagy sérült széfbejegyzés.") from None


def seal(source, password):
    if len(password) < 12:
        raise ValueError("Legalább 12 karakteres jelszó szükséges.")
    with source.open("rb") as file:
        data = file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise ValueError("A dokumentum legfeljebb 15 MiB lehet.")
    payload = source.name.encode() + b"\0" + data
    encrypted = vault_crypt(payload, password)
    if vault_crypt(encrypted, password, True) != payload:
        raise ValueError("Az ellenőrzés sikertelen.")
    dest = vault_dir() / (datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8] + ".ksz")
    security.atomic(dest, encrypted)
    return dest


def unseal(path, password):
    if path.is_symlink() or path.parent != vault_dir():
        raise ValueError("Érvénytelen széfbejegyzés.")
    with path.open("rb") as file:
        raw = file.read(16 * 1024 * 1024 + 1)
    name, sep, data = vault_crypt(raw, password, True).partition(b"\0")
    name = name.decode()
    if not sep or not name or Path(name).name != name or name in (".", ".."):
        raise ValueError("Hibás fájlnév.")
    return name, data


def write_new(path, data):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(data)
    except OSError:
        Path(path).unlink(missing_ok=True)
        raise
