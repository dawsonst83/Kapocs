"""Helyi védelem. A naplóba csak előre rögzített eseménynevek kerülnek."""
import ipaddress
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
import unicodedata

from PyQt6.QtCore import QSettings, QUrl, QTimer, QObject, pyqtSignal, pyqtSlot
from .common import APP_ID, DATA_DIR, load_history, _save_history
from .nyelv import tr

LOG = Path(DATA_DIR) / "biztonsag.log"
QUARANTINE = Path(DATA_DIR) / "karanten"
ENGINE = Path.home() / ".local/lib/kapocs-app/clamav"
_log_lock = threading.Lock()


def event(label):
    if not QSettings(APP_ID, APP_ID).value("security/log", True, type=bool):
        return
    try:
        with _log_lock:
            LOG.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            existing = LOG.read_text(encoding="utf-8").splitlines()[-199:] if LOG.is_file() else []
            existing.append(time.strftime("%Y-%m-%d %H:%M:%S   ") + label)
            atomic(LOG, ("\n".join(existing) + "\n").encode())
    except (OSError, UnicodeError):
        pass


def atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=Path(path).parent, delete=False) as f:
        try:
            f.write(data)
            f.flush()
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


def backup_crypt(data, password, decrypt=False):
    if not password or any(c in password for c in "\r\n\0"):
        raise ValueError("Érvénytelen mentési jelszó.")
    if len(data) > 16 * 1024 * 1024:
        raise ValueError("Túl nagy beállításfájl.")
    # Külön GnuPG-környezet. A jelszó névtelen csövön jut el a GPG-hez.
    with tempfile.TemporaryDirectory() as home:
        cmd = ["gpg", "--no-options", "--homedir", home, "--batch", "--no-tty",
               "--pinentry-mode", "loopback", "--no-symkey-cache", "--output", "-"]
        read, write = os.pipe()
        try:
            if len(password.encode()) > 1024:
                raise ValueError("Túl hosszú jelszó.")
            os.write(write, password.encode() + b"\n")
            os.close(write)
            write = None
            cmd += ["--passphrase-fd", str(read)]
            cmd += (["--status-fd", "2", "--max-output", "16777216", "--decrypt"] if decrypt else
                    ["--symmetric", "--cipher-algo", "AES256", "--compress-algo", "none"])
            proc = subprocess.run(cmd, input=data, capture_output=True, pass_fds=(read,), timeout=45)
        except subprocess.TimeoutExpired:
            raise ValueError("A GnuPG nem válaszolt.") from None
        finally:
            os.close(read)
            if write is not None:
                os.close(write)
        if proc.returncode or not proc.stdout or (decrypt and b"[GNUPG:] DECRYPTION_OKAY" not in proc.stderr):
            raise ValueError("Hibás jelszó vagy sérült mentés." if decrypt else "Sikertelen GnuPG-titkosítás.")
        return proc.stdout


def wallet_entry(entry, store=None):
    try:
        def run(action, value=None):
            return subprocess.run(["kwallet-query", "-f", "Passwords", action, entry, "kdewallet"],
                                  input=value, capture_output=True, text=True, timeout=15, check=True).stdout.rstrip("\n")
        if store:
            run("-w", store + "\n")
        result = run("-r")
        if not result or (store and store != result):
            raise ValueError()
        return result
    except (OSError, subprocess.SubprocessError, ValueError):
        event("KWallet nem érhető el")
        return ""


def wallet(settings, password=None):
    """Régi értéket csak ellenőrzött mentés után törlünk."""
    key = "coolercontrol/password"
    old = settings.value(key, "")
    if password is None and not old and not settings.value("coolercontrol/wallet", False, type=bool):
        return ""
    store = password if password is not None else old
    result = wallet_entry("Kapocs-CoolerControl", store)
    if result and store:
        settings.setValue("coolercontrol/wallet", True)
        settings.remove(key)
        settings.sync()
        event("CoolerControl-jelszó mentve a KWalletbe")
    return result


def allowed_address(url, settings=None):
    if url.scheme() not in ("http", "https"):
        return True
    st = settings if settings is not None else QSettings(APP_ID, APP_ID)
    if not st.value("security/phishing", True, type=bool):
        return True
    host = url.host().lower().rstrip(".")
    decoded = []
    for label in host.split("."):
        try:
            decoded.append(label.encode("ascii").decode("idna"))
        except UnicodeError:
            decoded.append(label)
    mixed = any(len({unicodedata.name(c, "").split(" ")[0] for c in label
                     if unicodedata.name(c, "").startswith(("CYRILLIC ", "GREEK ", "LATIN "))}) > 1
                for label in decoded)
    fake = any(domain + "." in host and not (host == domain or host.endswith("." + domain))
               for domain in ("accounts.google.com", "login.microsoftonline.com", "id.apple.com",
                              "www.paypal.com", "github.com", "www.facebook.com"))
    if url.userInfo() or mixed or fake:
        event("Gyanús webcím blokkolva")
        return False
    return True


def _plain_latin(host) -> bool:
    """Csak olyan betűk, amelyeket nem lehet összetéveszteni: a-z és az ékezetes latin betűk (a pont nélküli ı nem)."""
    return all(c.isascii() or ("\u00df" <= c <= "\u017f" and c not in "÷ıĸſ") for c in host)


def display_host(url) -> str:
    """A webhely neve kiíráshoz. Az idegen betűs név (pl. csupa cirill „аррӏе.com”) xn--… alakban marad, mert
    ránézésre egy ismert webhelynek látszhat."""
    host = url.host()
    return host if _plain_latin(host) else url.host(QUrl.ComponentFormattingOption.FullyEncoded)


def display_address(url) -> str:
    host = display_host(url)
    if host == url.host():
        return url.toDisplayString()
    text = url.toDisplayString(QUrl.UrlFormattingOption.RemoveUserInfo)
    return text.replace("://" + url.host(), "://" + host, 1)


def unencrypted(url) -> bool:
    """Titkosítatlan (http) kapcsolat az interneten. A saját gép és az otthoni hálózat (pl. a router) nem számít."""
    host = url.host().lower().rstrip(".")
    if url.scheme() != "http" or not host or host == "localhost" or host.endswith(".localhost"):
        return False
    try:
        return not ipaddress.ip_address(host).is_private
    except ValueError:
        return True


def expire(settings, manager):
    days = settings.value("security/days", 30, type=int)
    if days <= 0:
        return
    cutoff = time.time() - days * 86400
    history = load_history()
    kept = [v for v in history if isinstance(v, dict) and isinstance(v.get("t"), (int, float))
            and v["t"] >= cutoff]
    if kept != history:
        _save_history(kept)
    for item in list(manager.items):
        if item.state == "done" and 0 < getattr(item, "ended", 0) < cutoff:
            manager.remove(item)


def scanner():
    if (ENGINE / "bin/clamscan").is_file() and any((ENGINE / "db").glob("main.c?d")):
        return str(ENGINE / "bin/clamscan")
    return shutil.which("clamscan")


def engine_env():
    return dict(os.environ, LD_LIBRARY_PATH=str(ENGINE / "lib"), CVD_CERTS_DIR=str(ENGINE / "certs"))


def update_database():
    if not (ENGINE / "fresh.conf").is_file():
        return
    try:
        last = ENGINE / "checked"
        if last.exists() and time.time() - last.stat().st_mtime < 86400:
            return
        proc = subprocess.run([str(ENGINE / "bin/freshclam"), "--config-file=" + str(ENGINE / "fresh.conf")],
                              env=engine_env(), capture_output=True, timeout=300)
        if proc.returncode == 0:
            last.touch()
            event("Vírusadatbázis ellenőrizve")
            return
    except (OSError, subprocess.TimeoutExpired):
        pass
    event("Vírusadatbázis frissítése sikertelen")


MAX_FILE_MIB = 2047
SCAN_LIMITS = [f"--max-filesize={MAX_FILE_MIB}M", "--max-scansize=4095M"]


def oversized(path):
    try:
        return os.path.isfile(path) and os.path.getsize(path) > MAX_FILE_MIB * 1024**2
    except OSError:
        return False


def scan_file(path, isolate):
    file = Path(path)
    exe = scanner()
    if not exe or not file.is_absolute() or file.is_symlink() or not (file.is_file() or file.is_dir()):
        return "error"
    if oversized(file):
        return "limit"
    cmd = [exe, "--stdout", "--infected", "--recursive", "--follow-dir-symlinks=0",
           "--follow-file-symlinks=0", "--cross-fs=no", *SCAN_LIMITS]
    env = None
    if exe == str(ENGINE / "bin/clamscan"):
        env = engine_env()
        cmd += ["--database=" + str(ENGINE / "db")]
    quarantine = None
    try:
        probe = subprocess.run(cmd + ["--alert-exceeds-max=yes", str(file)], env=env,
                               capture_output=True, timeout=1800)
        # A ClamAV méretkorlátnál 2-es kódot is adhat. A valódi találat elsőbbséget élvez.
        hits = [line.rsplit(b": ", 1)[-1] for line in probe.stdout.splitlines() if line.endswith(b" FOUND")]
        if not any(not hit.startswith(b"Heuristics.Limits.Exceeded") for hit in hits):
            if hits:
                return "limit"
            if probe.returncode == 0 and re.search(rb"(?m)^Scanned files:\s*[1-9]", probe.stdout):
                return "clean"
            return "error"
        if not isolate:
            return "infected"
        # Második vizsgálat, már a méretkorlát-jelzés nélkül. Nagy fájl önmagában nem kerül karanténba.
        QUARANTINE.mkdir(mode=0o700, parents=True, exist_ok=True)
        quarantine = Path(tempfile.mkdtemp(dir=QUARANTINE))
        result = subprocess.run(cmd + ["--move=" + str(quarantine), str(file)], env=env,
                                capture_output=True, timeout=1800)
        if quarantine and any(quarantine.iterdir()):
            for f in quarantine.iterdir():
                if f.is_file() and not f.is_symlink():
                    f.chmod(0o600)
                    f.rename(f.with_name(f.name + ".karanten"))
            return "isolated"
        return "infected" if result.returncode == 1 else "error"
    except (OSError, subprocess.TimeoutExpired):
        return "error"
    finally:
        if quarantine:
            try:
                quarantine.rmdir()
            except OSError:
                pass


def device_policy(settings):
    import json
    try:
        values = json.loads(settings.value("security/devices", "{}"))
        return {k: v for k, v in values.items() if isinstance(v, str) and v in ("ask", "auto", "deny")}
    except (AttributeError, ValueError, TypeError):
        return {}


def security_tab(dialog, layout):
    from PyQt6.QtWidgets import (QCheckBox, QGroupBox, QLabel, QPushButton, QSpinBox,
                                 QVBoxLayout, QHBoxLayout, QPlainTextEdit)
    from PyQt6.QtGui import QDesktopServices
    st = dialog.ctrl.settings
    layout.addWidget(dialog.lock_box)
    group = QGroupBox("Védelem és adatmegőrzés")
    layout.addWidget(group)
    v = QVBoxLayout(group)
    dialog.security_checks = {}
    for key, text, default in (
        ("scan", "Letöltések és fogadott fájlok vizsgálata ClamAV-val", True),
        ("isolate", "Találat esetén a fájl áthelyezése karanténba", True),
        ("scan_usb", "Víruskeresés felajánlása pendrive és külső lemez csatolásakor", True),
        ("phishing", "Gyanús webcímek blokkolása a webkártyán és az üzenetküldőben", True),
        ("phishing_lists", "Ismert adathalász webhelyek tiltása a webkártyán, nyilvános listák alapján", True),
        ("unknown", "Ismeretlen LocalSend-eszközök elutasítása kérdés nélkül", False),
        ("log", "Helyi biztonsági napló (legfeljebb 200 esemény, fájlnevek és üzenetek nélkül)", True)):
        check = QCheckBox(text)
        check.setChecked(st.value("security/" + key, default, type=bool))
        dialog.security_checks[key] = check
        v.addWidget(check)
    checks = dialog.security_checks
    checks["isolate"].setEnabled(checks["scan"].isChecked())
    checks["scan"].toggled.connect(checks["isolate"].setEnabled)
    row = QHBoxLayout()
    row.addWidget(QLabel("Átviteli és kész letöltési előzmények törlése"))
    dialog.retention = QSpinBox()
    dialog.retention.setRange(0, 3650)
    dialog.retention.setSpecialValueText("Soha")
    dialog.retention.setSuffix(" nap után")
    dialog.retention.setValue(st.value("security/days", 30, type=int))
    row.addWidget(dialog.retention)
    row.addStretch()
    v.addLayout(row)
    status = "elérhető" if scanner() else "hiányzik, a fájlok vizsgálata nem működik"
    wallet_status = "elérhető" if shutil.which("kwallet-query") else "hiányzik"
    if st.value("coolercontrol/password", ""):
        wallet_status = "a régi jelszó áthelyezése még szükséges"
    info = QLabel(f"ClamAV – {status}. KWallet – {wallet_status}.\n"
                  "A frissítések aláírásának és a helyi kapcsolatnak az ellenőrzése mindig aktív. "
                  "A Firefox privát ablakából nincs letöltésátadás. A webcímszűrő a megtévesztő "
                  "címeket vizsgálja, külső szolgáltatásnak nem küld adatot.")
    info.setWordWrap(True)
    v.addWidget(info)
    from . import adathalasz
    phishing = QLabel(adathalasz.status())
    phishing.setProperty("muted", True)
    phishing.setToolTip("A listákat a Kapocs a háttérben tölti le, és a saját gépeden keres bennük. "
                        "A megnyitott oldalakról senkinek nem küld adatot.")
    v.addWidget(phishing)
    row = QHBoxLayout()
    for title, action in (("Eszközengedélyek", lambda: dialog.show_tab("send")),
                          ("Karantén mappája", lambda: open_quarantine())):
        btn = QPushButton(title)
        btn.clicked.connect(action)
        row.addWidget(btn)
    def scan_report():
        from .virusvizsgalat import show_last
        show_last(dialog.ctrl, dialog)
    report = QPushButton("Utolsó vizsgálat")
    report.clicked.connect(scan_report)
    row.addWidget(report)

    def open_quarantine():
        QUARANTINE.mkdir(parents=True, mode=0o700, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(QUARANTINE)))
    v.addLayout(row)
    if os.path.isfile("/usr/bin/pacman"):
        dependencies = QPushButton("Összetevők ellenőrzése és pótlása…")
        dependencies.clicked.connect(lambda: dialog.show_tab("components"))
        v.addWidget(dependencies)
    layout.addWidget(dialog.backup_box)
    group = QGroupBox("Biztonsági események")
    layout.addWidget(group)
    v = QVBoxLayout(group)
    log = QPlainTextEdit()
    log.setReadOnly(True)
    log.setMinimumHeight(155)
    def refresh():
        try:
            log.setPlainText("\n".join(reversed(LOG.read_text(encoding="utf-8").splitlines())))
        except (OSError, UnicodeError):
            log.setPlainText(tr("Nincs megjeleníthető esemény."))
    refresh()
    v.addWidget(log)
    btn = QPushButton("Napló frissítése")
    btn.clicked.connect(refresh)
    v.addWidget(btn)
    layout.addStretch()


def save_security(dialog):
    st = dialog.ctrl.settings
    for key, check in dialog.security_checks.items():
        st.setValue("security/" + key, check.isChecked())
    st.setValue("security/days", dialog.retention.value())
    import json
    st.setValue("security/devices", json.dumps({fp: widget.currentData()
        for fp, widget in dialog.device_modes.items() if fp in dialog.trusted}))
    event("Biztonsági beállítások mentve")
    if hasattr(dialog.ctrl, "downloads"):
        expire(st, dialog.ctrl.downloads)


def blocked(item):
    return getattr(item, "scan_state", "") in ("pending", "infected", "isolated", "error", "limit")


class Scanner(QObject):
    finished = pyqtSignal(object, str)

    def __init__(self, ctrl):
        super().__init__()
        self.ctrl = ctrl
        self.results = []
        self.queue = []
        self.busy = False
        self.finished.connect(self._result)
        if self.enabled() and scanner():
            self.refresh_database()
        self.refresh_timer = QTimer(self, interval=3600000)
        self.refresh_timer.timeout.connect(self.refresh_database)
        self.refresh_timer.start()

    def refresh_database(self):
        if self.enabled() and scanner():
            threading.Thread(target=update_database, daemon=True).start()

    def enabled(self):
        return self.ctrl.settings.value("security/scan", True, type=bool)

    def submit(self, path, item=None, callback=None, force_isolation=False, manual=False):
        if not manual and not force_isolation and not self.enabled():
            if callback:
                callback(True)
            return
        if item is not None:
            item.scan_state = "pending"
            item.changed.emit(item)
        self.queue.append((path, item, callback, force_isolation or self.ctrl.settings.value("security/isolate", True, type=bool)))
        self._next()

    def _next(self):
        if self.busy or not self.queue:
            return
        job = self.queue.pop(0)
        self.busy = True
        def run():
            try:
                status = scan_file(job[0], job[3])
            except Exception:
                status = "error"
            try:
                self.finished.emit(job, status)
            except RuntimeError:
                pass
        threading.Thread(target=run, daemon=True).start()

    @pyqtSlot(object, str)
    def _result(self, job, status):
        from PyQt6 import sip
        path, item, callback, _ = job
        try:
            if item is not None and not sip.isdeleted(item):
                item.scan_state = status
                if status != "clean" and getattr(item, "state", "") == "seeding":
                    self.ctrl.downloads.torrents.finish(item)
                item.changed.emit(item)
                self.ctrl.downloads.save_soon()
            event(SCAN_TEXT[status])
            self.results.append(status)
            if not self.queue:
                total = len(self.results)
                body = (SCAN_TEXT[status] if total == 1 else
                        f"{total} elem • Találat: {self.results.count('infected') + self.results.count('isolated')} • "
                        f"Karantén: {self.results.count('isolated')} • Hiányos: {self.results.count('error') + self.results.count('limit')}")
                self.results.clear()
                self.ctrl._notify("Vírusvizsgálat • ClamAV", body, self.ctrl.downloads_icon, 9000)
            if callback:
                callback(status == "clean")
        finally:
            self.busy = False
            self._next()


SCAN_TEXT = {"limit": "A vizsgálat hiányos – méret- vagy feldolgozási korlát (legfeljebb 2047 MiB fájlonként)",
             "pending": "Vírusvizsgálat folyamatban", "clean": "A vizsgálat nem talált fenyegetést",
             "error": "A vírusvizsgálat sikertelen, a fájl ellenőrizetlen",
             "infected": "Fenyegetés észlelve, megnyitás letiltva",
             "isolated": "Fenyegetés észlelve, fájl karanténba helyezve"}
