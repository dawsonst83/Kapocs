"""Helyi gépleltár. Csak a megjelenítéshez szükséges mezőket gyűjti."""
import os
import platform
import re
import shlex
import subprocess
from pathlib import Path

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, Qt, pyqtSignal, pyqtSlot
from PyQt6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QHBoxLayout,
                             QLabel, QLineEdit, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)


def read(path):
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""


def command(*args):
    try:
        return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=4,
                              env={**os.environ, "LC_ALL": "C"}).stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        return []


def inventory(root=Path("/")):
    rows = []

    def add(group, key, value):
        if value:
            rows.append((group, key, str(value)))

    sys = root / "sys"
    dmi = sys / "class/dmi/id"
    for title, field in (("Gyártó", "sys_vendor"), ("Típus", "product_name"), ("Modell", "product_version"),
                         ("Alaplap gyártója", "board_vendor"), ("Alaplap", "board_name"),
                         ("BIOS gyártója", "bios_vendor"), ("BIOS-verzió", "bios_version"), ("BIOS dátuma", "bios_date")):
        add("Gép és firmware", title, read(dmi / field))
    for line in read(root / "etc/os-release").splitlines():
        if line.startswith("PRETTY_NAME="):
            add("Rendszer", "Disztribúció", line.split("=", 1)[1].strip('"'))
    add("Rendszer", "Kernel", platform.release())
    add("Rendszer", "Architektúra", platform.machine())
    add("Rendszer", "Asztali környezet", os.getenv("XDG_CURRENT_DESKTOP"))
    add("Rendszer", "Munkamenet", os.getenv("XDG_SESSION_TYPE"))
    add("Rendszer", "Python", platform.python_version())
    keys = {"Model name": "Típus", "CPU(s)": "Logikai processzorok", "Socket(s)": "Foglalatok",
            "Core(s) per socket": "Magok foglalatonként", "Thread(s) per core": "Szálak magonként",
            "CPU max MHz": "Maximális órajel (MHz)", "CPU min MHz": "Minimális órajel (MHz)",
            "Virtualization": "Virtualizáció", **{k: k for k in ("L1d cache", "L1i cache", "L2 cache", "L3 cache")}}
    for line in command("lscpu"):
        k, _, v = line.partition(":")
        if k in keys:
            add("Processzor", keys[k], v.strip())
    if not any(group == "Processzor" for group, _, _ in rows):
        add("Processzor", "Logikai processzorok", os.cpu_count())
    for line in read(root / "proc/meminfo").splitlines():
        k, _, v = line.partition(":")
        label = {"MemTotal": "Használható RAM", "MemAvailable": "Elérhető RAM", "SwapTotal": "Lapozóterület"}.get(k)
        if label and v.strip().split(" ")[0].isdigit():
            add("Memória", label, f"{int(v.split()[0]) / 2**20:.2f} GiB")
    fields = {"TYPE": "Típus", "SIZE": "Kapacitás", "CONFIGURED_SPEED_MTS": "Beállított sebesség",
              "MANUFACTURER": "Gyártó", "FORM_FACTOR": "Kivitel"}
    for line in command("udevadm", "info", "--query=property", "--path=/sys/class/dmi/id"):
        match = re.fullmatch(r"MEMORY_DEVICE_(\d+)_([A-Z_]+)=(.+)", line)
        if match and match[2] in fields and match[3] not in ("0", "Unknown"):
            slot, field, value = match.groups()
            if field == "SIZE" and value.isdigit():
                value = f"{int(value) / 2**30:g} GiB"
            if field == "CONFIGURED_SPEED_MTS":
                value += " MT/s"
            add("Memória", f"{int(slot)+1}. modul · {fields[field]}", value)
    if not any("modul ·" in k for _, k, _ in rows):
        add("Memória", "Moduladatok", "A rendszer nem közöl részletes moduladatokat.")
    for line in command("lspci", "-mm"):
        try:
            parts = shlex.split(line)
        except ValueError:
            continue
        if len(parts) < 4:
            continue
        slot, kind, vendor, model = parts[:4]
        group = next((title for word, title in (("VGA", "Grafika"), ("3D", "Grafika"), ("Display", "Grafika"),
                      ("Audio", "Hang"), ("Ethernet", "Hálózat"), ("Network", "Hálózat")) if word in kind), "PCI-eszközök")
        add(group, slot, f"{vendor} {model}")
    for card in sorted((sys / "class/drm").glob("card[0-9]*")):
        if not re.fullmatch("card[0-9]+", card.name):
            continue
        driver = card / "device/driver"
        if driver.is_symlink():
            add("Grafika", card.name + " · meghajtó", driver.resolve().name)
        size = read(card / "device/mem_info_vram_total")
        if size.isdigit():
            add("Grafika", card.name + " · VRAM", f"{int(size) / 2**20:.0f} MiB")
    for dev in sorted((sys / "block").glob("*")):
        if not (dev / "device").exists():
            continue
        size = read(dev / "size")
        if size.isdigit() and int(size):
            kind = {"1": "forgólemezes", "0": "nem forgólemezes"}.get(read(dev / "queue/rotational"), "")
            add("Háttértárak", dev.name, " · ".join(filter(None, (read(dev / "device/model"),
                f"{int(size)*512/1e9:.1f} GB", kind))))
    for dev in sorted((sys / "bus/usb/devices").glob("*")):
        add("USB-eszközök", dev.name, read(dev / "product"))
    for dev in sorted((sys / "class/power_supply").glob("*")):
        if read(dev / "type") != "Battery":
            continue
        for key, title, unit in (("model_name", "Modell", ""), ("capacity", "Töltöttség", "%"),
                                 ("cycle_count", "Ciklusok", ""), ("technology", "Technológia", ""),
                                 ("energy_full_design", "Névleges kapacitás", " Wh"), ("energy_full", "Teljes kapacitás", " Wh")):
            value = read(dev / key)
            if value and (unit != " Wh" or value.isdigit()):
                if unit == " Wh":
                    value = f"{int(value)/1e6:.1f}"
                add("Akkumulátor", f"{dev.name} · {title}", value + unit)
    return rows


class Result(QObject):
    ready = pyqtSignal(list)


class Scan(QRunnable):
    def __init__(self):
        super().__init__()
        self.result = Result()

    def run(self):
        try:
            rows = inventory()
        except Exception:
            rows = []
        self.result.ready.emit(rows)


class Configuration(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("A gép részletes konfigurációja")
        self.resize(790, 590)
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Keresés az adatokban…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        bar.addWidget(self.search)
        self.refresh = QPushButton("Frissítés")
        self.refresh.clicked.connect(self.scan)
        bar.addWidget(self.refresh)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Összetevő", "Adatok"])
        self.tree.setColumnWidth(0, 265)
        self.tree.setAlternatingRowColors(True)
        layout.addWidget(self.tree)
        self.status = QLabel()
        layout.addWidget(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        self.copy = buttons.addButton("Látható adatok másolása", QDialogButtonBox.ButtonRole.ActionRole)
        self.copy.clicked.connect(self.copy_rows)
        layout.addWidget(buttons)
        self.rows = []
        self.scan()

    def scan(self):
        self.refresh.setEnabled(False)
        self.copy.setEnabled(False)
        self.status.setText("Hardveradatok lekérése…")
        job = Scan()
        job.result.ready.connect(self.show_rows)
        QThreadPool.globalInstance().start(job)

    @pyqtSlot(list)
    def show_rows(self, rows):
        if rows:
            for i, screen in enumerate(QApplication.screens(), 1):
                size, scale = screen.size(), screen.devicePixelRatio()
                rows.append(("Kijelzők", f"{i}. kijelző", f"{screen.model()} · {round(size.width()*scale)} × "
                             f"{round(size.height()*scale)} · {screen.refreshRate():g} Hz · {scale:.0%}"))
        self.rows = rows
        self.refresh.setEnabled(True)
        self.filter()

    def filter(self):
        self.tree.clear()
        groups = {}
        term = self.search.text().casefold().strip()
        for group, key, value in self.rows:
            if term not in " ".join((group, key, value)).casefold():
                continue
            if group not in groups:
                groups[group] = QTreeWidgetItem(self.tree, [group])
            item = QTreeWidgetItem(groups[group], [key, value])
            item.setToolTip(1, value)
        self.tree.expandAll()
        self.copy.setEnabled(bool(groups) and self.refresh.isEnabled())
        if self.refresh.isEnabled():
            self.status.setText("Csak a rendszer által elérhetővé tett adatok jelennek meg." if groups else
                                "Nincs találat." if self.rows else "Sikertelen lekérdezés. Próbáld újra.")

    def copy_rows(self):
        lines = []
        for i in range(self.tree.topLevelItemCount()):
            group = self.tree.topLevelItem(i)
            if group.isExpanded():
                lines.append(group.text(0))
                for j in range(group.childCount()):
                    row = group.child(j)
                    lines.append(f"  {row.text(0)}: {row.text(1)}")
        if lines:
            QApplication.clipboard().setText("\n".join(lines))
            self.status.setText("A megjelenített adatok a vágólapra kerültek.")
        else:
            self.status.setText("Nyiss ki egy csoportot a másoláshoz.")


def open_configuration(parent):
    dialog = Configuration(parent)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.open()
