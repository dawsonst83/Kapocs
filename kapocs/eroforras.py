"""Csak a Kapocs folyamatfájának számlálói. Nem gyűjt argumentumokat, címeket vagy naplószöveget."""
import json
import os
import re
import shutil
import time
from pathlib import Path
from .common import DATA_DIR
from .folyamatok import CLK, parse_stat, proportional_bytes
from .nyelv import tr


def tree():
    pending = [os.getpid()]
    seen = set()
    rows = []
    while pending:
        pid = pending.pop()
        if pid in seen:
            continue
        seen.add(pid)
        proc = Path("/proc") / str(pid)
        try:
            name, _, ticks = parse_stat((proc / "stat").read_text())
            for children in (proc / "task").glob("*/children"):
                try:
                    pending.extend(map(int, children.read_text().split()))
                except OSError:
                    continue
            sockets = 0
            for fd in (proc / "fd").iterdir():
                try:
                    sockets += os.readlink(fd).startswith("socket:[")
                except OSError:
                    continue
            rows.append((pid, "WebEngine" if "WebEngine" in name else
                         "Főprogram" if pid == os.getpid() else "Egyéb", ticks, proportional_bytes("/proc", pid), sockets))
        except (ValueError, OSError, IndexError, TypeError):
            continue
    return rows


def plugins(folder):
    """Adatalapú diagnosztikai bővítmények. Csak program jelenlétét vizsgálhatják."""
    for file in sorted(Path(folder).glob("*.json"))[:32]:
        try:
            if file.is_symlink() or not file.is_file() or file.stat().st_size > 4096:
                continue
            obj = json.loads(file.read_text())
            if not isinstance(obj, dict) or obj.get("version") != 1:
                continue
            tool = obj.get("executable")
            if isinstance(tool, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9+_.-]{0,62}", tool):
                yield tool, bool(shutil.which(tool))
        except (OSError, ValueError, RecursionError):
            continue


class Monitor:
    def __init__(self):
        self.previous = {}
        self.last = time.monotonic()
        self.held = ""

    def sample(self):
        rows = tree()
        now = time.monotonic()
        groups = []
        current = {}
        for label in ("Főprogram", "WebEngine", "Egyéb"):
            part = [r for r in rows if r[1] == label]
            if not part:
                continue
            used = sum((r[3] or 0) for r in part) / 1048576
            ticks = sum(max(0, r[2] - self.previous.get(r[0], r[2])) for r in part)
            cpu = f"{100*ticks/CLK/max(.001,now-self.last):.1f}%" if self.previous else "…"
            groups.append(f"{label} ({len(part)})  {used:.1f} MiB · CPU {cpu}")
            current.update({r[0]:r[2] for r in part})
        self.previous, self.last = current, now
        total = sum(r[3] or 0 for r in rows) / 1048576
        partial = " (részleges)" if any(r[3] is None for r in rows) else ""
        log = Path(DATA_DIR) / "hibanaplo.txt"
        try:
            age = int(max(0, time.time()-log.stat().st_mtime)/3600)
            with log.open("rb") as stream:
                stream.seek(max(0, log.stat().st_size - 65536))
                tail = stream.read(65536)
            errors = tail.count(b"Traceback (most recent call last):")
            crashes = tail.count(b"Fatal Python error:")
            history = f"Napló ({age} órája) · utolsó 64 KiB: {errors} hibanyom, {crashes} végzetes hiba"
        except OSError:
            history = "Nincs elérhető hibanapló"
        self.held = (tr(f"Összes PSS {total:.1f} MiB{partial} · {sum(r[4] for r in rows)} nyitott socket · {history}\n")
                     + "    ".join(groups))
        return self.held


def attach(dialog, layout):
    from PyQt6.QtWidgets import QLabel
    from PyQt6.QtCore import QTimer, Qt
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    layout.addWidget(label)
    dialog.monitor = Monitor()
    extra = [f"{tool} {'✓' if ok else 'hiányzik'}" for tool, ok in plugins(Path(DATA_DIR)/"diagnosztika.d")]
    def update():
        label.setText(dialog.monitor.sample() + ("\n" + " · ".join(extra) if extra else ""))
    timer = QTimer(dialog, interval=3000)
    timer.timeout.connect(update)
    timer.start()
    update()
