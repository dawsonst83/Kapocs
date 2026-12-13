#!/usr/bin/env python3
"""A Kapocs és gyermekfolyamatai. Nem ír ki webcímet, üzenetet vagy fájlnevet."""
import argparse
import os
from pathlib import Path
import time

from kapocs.folyamatok import parse_stat, proportional_bytes, CLK, PAGE


def sample(root=None):
    rows, selected = {}, set()
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid != os.getuid():
                continue
            pid = int(proc.name)
            name, parent, ticks = parse_stat((proc / "stat").read_text(errors="replace"))
            if root is None and name.startswith(("python", "kapocs")):
                args = (proc / "cmdline").read_bytes().split(b"\0")
                if len(args) > 1 and (os.path.basename(args[1]) == b"kapocs" or
                                      args[1:3] == [b"-m", b"kapocs"] or
                                      (args[1].endswith(b"inditas.py") and
                                       (proc / "cwd" / os.fsdecode(args[1])).parent.joinpath("kapocs/main.py").exists())):
                    selected.add(pid)
            if pid == root:
                selected.add(pid)
            rows[pid] = parent, ticks, name
        except (OSError, ValueError, TypeError):
            continue
    while True:
        children = {pid for pid, row in rows.items() if row[0] in selected} - selected
        if not children:
            break
        selected.update(children)
    result = {}
    for pid in selected:
        try:
            rss = int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * PAGE
            result[pid] = (rows[pid][1], rss, proportional_bytes("/proc", pid), rows[pid][2])
        except (OSError, ValueError, IndexError):
            continue
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int)
    parser.add_argument("--mintak", type=int, default=31)
    parser.add_argument("--masodperc", type=float, default=10)
    args = parser.parse_args()
    prev, then = {}, 0
    print("idő  PID  folyamat  RSS_MiB  PSS_MiB  CPU_% (100% = egy mag)")
    for i in range(args.mintak):
        if i:
            time.sleep(args.masodperc)
        rows = sample(args.pid)
        if not rows:
            raise SystemExit("Nem látható futó Kapocs. Indítsd el, vagy add meg a --pid kapcsolóval.")
        now = time.monotonic()
        stamp = time.strftime("%H:%M:%S")
        for pid, (ticks, rss, pss, name) in sorted(rows.items()):
            cpu = (ticks - prev[pid][0]) * 100 / CLK / (now - then) if pid in prev else None
            print(stamp, pid, name, round(rss / 2**20, 1),
                  round(pss / 2**20, 1) if pss is not None else "-", round(cpu, 1) if cpu is not None else "-")
        total = sum(v[2] for v in rows.values()) if all(v[2] is not None for v in rows.values()) else None
        print(stamp, "Összesen", len(rows), round(sum(v[1] for v in rows.values()) / 2**20, 1),
              round(total / 2**20, 1) if total is not None else "-", flush=True)
        prev, then = rows, now


if __name__ == "__main__":
    main()
