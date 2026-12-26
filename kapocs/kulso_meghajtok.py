"""Külső lemezek felismerése és csatolása az oldalsávhoz."""
import json
import os
import shutil
import socket
import subprocess
import threading
import time

from PyQt6.QtCore import QObject, QProcess, QSocketNotifier, QTimer, pyqtSignal

from .meghajtok import Drive


SYSTEM_ROOTS = ("/", "/home", "/usr", "/var", "/opt", "[SWAP]")
GONE_S = 10                                # ennyit vár, hogy a leállított lemez eltűnjön a rendszerből


def _run(*cmd):
    """(siker, kimenet vagy hiba). Időkorlát nincs: a hátralévő adatok kiírása percekig is tarthat."""
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode == 0, (r.stdout if r.returncode == 0 else r.stderr or r.stdout).strip()


def _contains(node, dev):
    return node.get("path") == dev or any(_contains(child, dev) for child in node.get("children") or [])


def stop_disk(dev) -> tuple:
    """A dev lemezének összes partícióját leválasztja, majd leállítja a lemezt (háttérszálból hívandó).

    ("off", ""): eltűnt a rendszerből, kihúzható. ("unmounted", ok): leválasztva, de áram alatt maradt.
    ("failed", ok): valamelyik partíció még használatban van."""
    if not shutil.which("udisksctl") or not shutil.which("lsblk"):
        return "failed", "Hiányzik az udisksctl (udisks2 csomag) vagy az lsblk."
    ok, raw = _run("lsblk", "--json", "--tree", "--output", "NAME,PATH,TYPE,TRAN,RM,MOUNTPOINTS")
    try:
        disks = json.loads(raw)["blockdevices"] if ok else []
    except (ValueError, KeyError, TypeError):
        disks = []
    disk = next((d for d in disks if _contains(d, dev)), None)
    if disk is None:
        return "failed", "A meghajtó már nem található."
    steps = []

    def visit(node, parent=None):              # a belső réteg (pl. titkosított kötet) előbb
        for child in node.get("children") or []:
            visit(child, node)
        roots = [r for r in node.get("mountpoints") or [] if r]
        if any(r in SYSTEM_ROOTS or r.startswith("/boot") for r in roots):
            raise ValueError("Ezen a lemezen a futó rendszer is használ egy partíciót.")
        steps.extend([("unmount", node["path"])] * len(roots))
        if node.get("type") == "crypt" and parent is not None:
            steps.append(("lock", parent["path"]))
    try:
        visit(disk)
    except ValueError as e:
        return "failed", str(e)
    for action, path in steps:
        ok, text = _run("udisksctl", action, "-b", path)
        if not ok:
            return "failed", f"{path}: {text[-300:]}"
    if disk.get("tran") != "usb" and disk.get("rm") not in (True, "1"):
        return "unmounted", "Belső lemez, ezért nem állítom le."
    ok, text = _run("udisksctl", "power-off", "-b", disk["path"])
    if not ok:
        return "unmounted", text[-300:]
    end = time.monotonic() + GONE_S
    while os.path.exists(disk["path"]):
        if time.monotonic() > end:
            return "unmounted", "A lemez a leállítás után is látszik a rendszerben."
        time.sleep(0.2)
    return "off", ""


def external_volumes(data):
    """Az USB-s merevlemezen a removable jelző gyakran hamis."""
    result = {}

    def visit(node, external=False):
        external = external or node.get("tran") == "usb" or node.get("rm") in (True, "1")
        children = node.get("children") or []
        for child in children:
            visit(child, external)
        dev = node.get("path") or ""
        fs = node.get("fstype") or ""
        if (not external or children or not dev.startswith("/dev/") or
                node.get("type") not in ("disk", "part", "crypt") or
                not fs or fs in ("swap", "crypto_LUKS", "LVM2_member", "linux_raid_member")):
            return
        roots = [r for r in node.get("mountpoints") or [] if r]
        if any(r in ("/", "/home", "/usr", "/var", "/opt") or r.startswith("/boot") for r in roots):
            return
        result[dev] = (node.get("label") or os.path.basename(dev), tuple(roots), node.get("uuid"))

    for disk in data.get("blockdevices", []):
        visit(disk)
    return result


def sidebar_drives(mounted, wanted, volumes):
    drives = []
    for drive in mounted:
        # A csatolási pont már megjelenhet a /proc/mounts-ban a következő lsblk előtt.
        drive.external = (drive.device in volumes and drive.path != "/" and not drive.network
                          and not drive.cloud)
        if drive.external or drive.key in wanted:
            drives.append(drive)
    for dev, (label, roots, _) in volumes.items():
        if not roots and not any(d.device == dev for d in mounted):
            drive = Drive("usb:" + dev, dev, label, mounted=False)
            drive.device, drive.external = dev, True
            drives.append(drive)
    return drives


class DiskEvents(QObject):
    """A rendszer jelzése, ha meghajtót dugtak be, húztak ki, csatoltak vagy leválasztottak (changed). Így nem kell
    pár másodpercenként külön programmal lekérdezni. works: mindkét jelzés él; ha nem, marad a sűrű lekérdezés."""
    changed = pyqtSignal()
    UDEV = 15, 2                                 # NETLINK_KOBJECT_UEVENT, az udev már feldolgozott eseményei

    def __init__(self, parent=None):
        super().__init__(parent)
        self.soon = QTimer(self, singleShot=True, interval=250)      # egy bedugás több jelzés: együtt elég egyszer
        self.soon.timeout.connect(self.changed)
        self.sock = self.mounts = None
        self.notifiers = []
        try:
            self.sock = socket.socket(socket.AF_NETLINK, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK | socket.SOCK_CLOEXEC,
                                      self.UDEV[0])
            self.sock.bind((0, self.UDEV[1]))
            self.mounts = open("/proc/self/mounts", "rb")            # változáskor a rendszer kivételt jelez rajta
        except (OSError, AttributeError):
            self.stop()
            return
        for fd, kind, slot in ((self.sock.fileno(), QSocketNotifier.Type.Read, self._device),
                               (self.mounts.fileno(), QSocketNotifier.Type.Exception, self._mounted)):
            notifier = QSocketNotifier(fd, kind, self)
            notifier.activated.connect(slot)
            self.notifiers.append(notifier)

    @property
    def works(self) -> bool:
        return self.sock is not None

    def _device(self, *_):
        block = False
        while self.sock is not None:
            try:
                block |= b"SUBSYSTEM=block\0" in self.sock.recv(65536)
            except BlockingIOError:
                break
            except OSError:                                          # megtelt a sor: valami biztosan változott
                block = True
                break
        if block:
            self._mounted()

    def _mounted(self, *_):
        if not self.soon.isActive():
            self.soon.start()

    def stop(self):
        for notifier in self.notifiers:
            notifier.setEnabled(False)
        self.notifiers.clear()
        self.soon.stop()
        for source in (self.sock, self.mounts):
            if source is not None:
                source.close()
        self.sock = self.mounts = None


class ExternalVolumes(QObject):
    changed = pyqtSignal()
    completed = pyqtSignal(str, str, str)
    appeared = pyqtSignal(list)                      # most bedugott meghajtók nevei (induláskor nem szól)
    ready = pyqtSignal(str)                          # most bedugott meghajtó csatolási pontja, bedugásonként egyszer
    stopped = pyqtSignal(str, str, str)              # (név, stop_disk állapota, ok)
    stopping = pyqtSignal(str)                       # lassú leállítás: még tart
    _stop_done = pyqtSignal(str, str, str, str)      # a háttérszálból

    def __init__(self, parent):
        super().__init__(parent)
        self.volumes = {}
        self.jobs = {}
        self.known = None                            # az előző felderítéskor látott eszközök
        self.waiting = set()                         # bedugva, de még nincs csatolva
        self._stop_done.connect(self._stop_finished)
        self.scan = QProcess(self)
        self.scan.finished.connect(self._scanned)
        self.asked = 0.0                             # az utolsó felderítés kezdete
        self.missed = False                          # felderítés közben jött újabb jelzés: a végén még egyszer

    def refresh(self):
        if self.scan.state() != QProcess.ProcessState.NotRunning:
            self.missed = True
        elif shutil.which("lsblk"):
            self.asked, self.missed = time.monotonic(), False
            self.scan.start("lsblk", ["--json", "--tree", "--output",
                                     "NAME,PATH,TYPE,TRAN,RM,FSTYPE,LABEL,MOUNTPOINTS,UUID"])

    def _scanned(self, code, status):
        raw = bytes(self.scan.readAllStandardOutput())
        self.scan.readAllStandardError()
        if self.missed:
            self.refresh()
        if code or status != QProcess.ExitStatus.NormalExit:
            return
        try:
            volumes = external_volumes(json.loads(raw))
        except (ValueError, TypeError, AttributeError):
            return
        self._update(volumes)

    def _update(self, volumes):
        new = [label for dev, (label, *_) in volumes.items() if self.known is not None and dev not in self.known]
        if self.known is not None:
            self.waiting = (self.waiting & set(volumes)) | (set(volumes) - self.known)
        self.known = set(volumes)
        if volumes != self.volumes:
            self.volumes = volumes
            self.changed.emit()
        if new:
            self.appeared.emit(new)
        for dev in sorted(self.waiting):
            roots = volumes[dev][1]
            if roots:
                self.waiting.discard(dev)
                self.ready.emit(roots[0])

    def stop(self, dev, label):
        """Leválasztás és leállítás a háttérben; a végén a stopped jelzés szól."""
        if dev in self.jobs:
            return
        self.jobs[dev] = label

        def work():
            try:
                state, reason = stop_disk(dev)
            except Exception as e:                   # noqa: BLE001 – a végeredményről mindig szóljon
                state, reason = "failed", str(e)
            try:
                self._stop_done.emit(dev, label, state, reason)
            except RuntimeError:                     # közben kiléptek
                pass
        threading.Thread(target=work, daemon=True).start()
        slow = QTimer(self, singleShot=True, interval=3000)
        slow.timeout.connect(lambda: self.stopping.emit(label) if self.jobs.get(dev) is label else None)
        slow.timeout.connect(slow.deleteLater)
        slow.start()

    def _stop_finished(self, dev, label, state, reason):
        self.jobs.pop(dev, None)
        self.refresh()
        self.stopped.emit(label, state, reason)

    def operate(self, drive):
        dev = drive.device
        if dev in self.jobs or dev not in self.volumes:
            return
        action = "unmount" if drive.mounted else "mount"
        process = QProcess(self)
        self.jobs[dev] = process

        def done(code, status):
            if self.jobs.pop(dev, None) is None:
                return
            error = ""
            if code or status != QProcess.ExitStatus.NormalExit:
                output = bytes(process.readAllStandardError()) or bytes(process.readAllStandardOutput())
                error = output.decode(errors="replace").strip() or process.errorString()
            process.deleteLater()
            self.completed.emit(dev, action, error)
            self.refresh()

        def failed(error):
            if error == QProcess.ProcessError.FailedToStart:
                done(-1, QProcess.ExitStatus.CrashExit)

        process.finished.connect(done)
        process.errorOccurred.connect(failed)
        process.start("udisksctl", [action, "-b", dev])
