"""KDE Connect SFTP → helyi gyűjtőmappa. Csak új fájlokat ad hozzá."""
import os
from pathlib import Path
import stat
import tempfile
import threading
from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtWidgets import QFileDialog, QMessageBox

from .nyelv import tr


def paths(root, relative, destination):
    base = Path(root).resolve(strict=True)
    src = (base / relative).resolve(strict=True)
    dst = Path(destination).resolve(strict=True)
    if (not root or not destination or not relative or not src.is_relative_to(base) or base == Path("/") or not src.is_dir() or not dst.is_dir()
            or dst.is_relative_to(base) or base.is_relative_to(dst) or dst != Path(destination)):
        raise ValueError("Érvénytelen mappapár.")
    return src, dst


def collect(root, relative, destination, stop):
    src, dst = paths(root, relative, destination)
    count = errors = 0
    def failed(error):
        nonlocal errors
        errors += 1
    for folder, dirs, names in os.walk(src, onerror=failed):
        if stop.is_set():
            break
        dirs[:] = [d for d in dirs if not d.startswith(".") and not (Path(folder)/d).is_symlink()]
        for name in names:
            if stop.is_set():
                return count, errors
            if name.startswith(".") or name.lower().endswith((".desktop", ".part", ".tmp")):
                continue
            origin = Path(folder)/name
            try:
                meta = origin.lstat()
                if not stat.S_ISREG(meta.st_mode) or not origin.resolve(strict=True).is_relative_to(src):
                    continue
                target = dst
                for part in origin.relative_to(src).parts[:-1]:
                    target = target / part
                    target.mkdir(mode=0o700, exist_ok=True)
                    if target.is_symlink() or not target.is_dir():
                        raise ValueError()
                out = target/name
                if out.is_symlink():
                    raise ValueError()
                if out.exists():
                    local = out.stat()
                    if not out.is_file():
                        raise ValueError()
                    if local.st_size == meta.st_size and int(local.st_mtime) == int(meta.st_mtime):
                        continue
                    out = target / f"{origin.stem}-{meta.st_mtime_ns}-{meta.st_size}{origin.suffix}"
                    if os.path.lexists(out):
                        continue
                with tempfile.NamedTemporaryFile(dir=target, prefix=".kapocs-") as tmp:
                    with os.fdopen(os.open(origin, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as source:
                        while block := source.read(1024*1024):
                            if stop.is_set():
                                return count, errors
                            tmp.write(block)
                    tmp.flush()
                    if tmp.tell() != meta.st_size or origin.stat().st_mtime_ns != meta.st_mtime_ns:
                        errors += 1
                        continue
                    os.utime(tmp.name, ns=(meta.st_atime_ns, meta.st_mtime_ns))
                    if not stop.is_set():
                        os.link(tmp.name, out)
                        count += 1
            except (OSError, ValueError):
                errors += 1
    return count, errors


class Sync(QObject):
    done = pyqtSignal(str)

    def __init__(self, ctrl):
        super().__init__(ctrl.window)
        self.ctrl = ctrl
        self.stop = threading.Event()
        self.running = False
        self.message = ""
        self.done.connect(self.finish)
        self.timer = QTimer(self, interval=300000)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.first = QTimer(self, singleShot=True, interval=15000)
        self.first.timeout.connect(self.tick)
        self.first.start()

    def finish(self, text):
        self.running = False
        self.message = text

    def tick(self):
        c = self.ctrl
        spec = c.settings.value("phone_sync/pair", {}, type=dict)
        if c.closing or c.locked or not spec or self.running:
            return
        did = spec.get("device")
        if not did or did not in dict(c.kdc.sftp_devices()):
            self.message = "A telefon nem érhető el."
            return
        state = c.kdc.sftp_status(did)
        if not state["mounted"] or not state["point"]:
            self.message = "A telefon tárhelye nincs csatolva."
            return
        self.running = True
        self.message = "Másolás folyamatban…"
        self.stop = stop = threading.Event()
        def work():
            try:
                added, errors = collect(state["point"], spec["source"], spec["destination"], stop)
                text = f"Új fájlok: {added} · hibák: {errors}"
            except (KeyError, OSError, ValueError, TypeError):
                text = "A mappapár nem érhető el."
            if not c.closing:
                self.done.emit(text if not stop.is_set() else "Megállítva.")
        threading.Thread(target=work, daemon=True, name="kapocs-import").start()


def setup(page):
    c = page.ctrl
    st = c.settings
    current = st.value("phone_sync/pair", {}, type=dict)
    if current:
        info = c.phone_sync.message or "A következő ellenőrzésre vár."
        if QMessageBox.question(page, "Telefonos szinkron",
                f"{info}\nCél: {current.get('destination', '')}\nKikapcsolod az automatikus másolást?") == QMessageBox.StandardButton.Yes:
            c.phone_sync.stop.set()
            st.remove("phone_sync/pair")
        return
    from PyQt6.QtWidgets import QInputDialog
    devices = list(c.kdc.sftp_devices())
    if not devices:
        QMessageBox.information(page, "Szinkron", "Előbb csatlakoztass egy KDE Connect telefont fájlmegosztással.")
        return
    labels = [f"{i+1}. {name}" for i, (_, name) in enumerate(devices)]
    label, ok = QInputDialog.getItem(page, "Szinkron", "Párosított telefon", labels, 0, False)
    if not ok:
        return
    did = devices[labels.index(label)][0]
    state = c.kdc.sftp_status(did)
    if not state["mounted"] or not state["point"]:
        c.kdc.sftp_mount(did)
        QMessageBox.information(page, "Szinkron", "Csatolás elindítva. Nyisd meg újra a szinkront a csatolás után.")
        return
    root = state["point"]
    source = QFileDialog.getExistingDirectory(page, tr("Telefon mappája"), root)
    if not source:
        return
    destination = QFileDialog.getExistingDirectory(page, tr("Helyi gyűjtőmappa"))
    if not destination:
        return
    try:
        relative = str(Path(source).resolve().relative_to(Path(root).resolve()))
        paths(root, relative, destination)
    except (OSError, ValueError):
        QMessageBox.warning(page, "Szinkron", "Válassz telefonos forrást és külön helyi célmappát.")
        return
    if QMessageBox.question(page, "Automatikus másolás",
            f"{source}\n→ {destination}\nÖtpercenként, csatolt telefonnál. Nincs felülírás vagy törlés. Indulhat?",
            defaultButton=QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
        st.setValue("phone_sync/pair", dict(device=did, source=relative, destination=destination))
        c.phone_sync.tick()
