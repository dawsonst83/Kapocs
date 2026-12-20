"""Privát HTTP-folytatási adatok. A kulcs csak a KDE tárcában marad meg."""
import json
import secrets

from PyQt6.QtCore import QSettings
from .common import APP_ID
from . import biztonsag


class ResumeStore:
    def __init__(self, enabled):
        self.enabled = enabled
        self.box = None
        self.attempted = False

    def cipher(self, create):
        if not self.enabled or self.attempted:
            return self.box
        try:
            from nacl.secret import SecretBox
        except ImportError:
            return None
        settings = QSettings(APP_ID, APP_ID)
        field = "downloads/wallet_id"
        uid = settings.value(field, "")
        if not uid and not create:
            return None
        self.attempted = True
        fresh = not uid
        if fresh:
            uid = secrets.token_hex(16)
        key = biztonsag.wallet_entry("Kapocs-resume-" + str(uid), secrets.token_hex(32) if fresh else None)
        if key:
            try:
                self.box = SecretBox(bytes.fromhex(key))
            except ValueError:
                return None
            if fresh:
                settings.setValue(field, uid)
                settings.sync()
        return self.box

    def save(self, item, entry):
        if item.state in ("done", "cancelled") or not entry.get("needs_link"):
            return
        if item.needs_link:
            if item.saved_resume:
                entry["resume_box"] = item.saved_resume
            return
        if item.state not in ("queued", "running", "waiting", "paused"):
            return
        box = self.cipher(True)
        if box is None:
            return
        data = dict(id=item.id, path=item.path, url=item.url, cookies=item.cookies,
                    referrer=item.referrer, paused=item.state == "paused")
        entry["resume_box"] = box.encrypt(json.dumps(data).encode()).hex()

    def restore(self, entry):
        encoded = entry.get("resume_box")
        if not isinstance(encoded, str) or not entry.get("needs_link") or entry.get("state") != "error":
            return
        box = self.cipher(False)
        if box is None:
            return
        from nacl.exceptions import CryptoError
        try:
            data = json.loads(box.decrypt(bytes.fromhex(encoded)))
        except (CryptoError, ValueError):
            return
        if data["id"] == entry.get("id") and data["path"] == entry.get("path"):
            entry.update(url=data["url"], cookies=data["cookies"], referrer=data["referrer"],
                         state="paused" if data["paused"] else "queued", needs_link=False, error="")
