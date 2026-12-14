"""Külső lemezek felismerése és csatolása az oldalsávhoz."""
import json
import os
import shutil

from PyQt6.QtCore import QObject, QProcess, pyqtSignal

from .meghajtok import Drive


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


class ExternalVolumes(QObject):
    changed = pyqtSignal()
    completed = pyqtSignal(str, str, str)

    def __init__(self, parent):
        super().__init__(parent)
        self.volumes = {}
        self.jobs = {}
        self.scan = QProcess(self)
        self.scan.finished.connect(self._scanned)

    def refresh(self):
        if self.scan.state() == QProcess.ProcessState.NotRunning and shutil.which("lsblk"):
            self.scan.start("lsblk", ["--json", "--tree", "--output",
                                     "NAME,PATH,TYPE,TRAN,RM,FSTYPE,LABEL,MOUNTPOINTS,UUID"])

    def _scanned(self, code, status):
        raw = bytes(self.scan.readAllStandardOutput())
        self.scan.readAllStandardError()
        if code or status != QProcess.ExitStatus.NormalExit:
            return
        try:
            volumes = external_volumes(json.loads(raw))
        except (ValueError, TypeError, AttributeError):
            return
        if volumes != self.volumes:
            self.volumes = volumes
            self.changed.emit()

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
