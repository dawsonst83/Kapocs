"""HTTPS-próba csak a külön hálózati névtérben futó WireGuard SOCKS5 végponton."""
import gettext
import ipaddress
import json
from pathlib import Path
import re
import shutil


def command(port):
    return [shutil.which("curl") or "curl", "--disable", "--silent", "--fail",
            "--max-time", "15", "--max-filesize", "8192", "--noproxy", "",
            "--proxy", f"socks5h://127.0.0.1:{port}", "--proto", "=https",
            "--write-out", "\nkapocs_tls=%{time_appconnect}\n",
            "https://www.cloudflare.com/cdn-cgi/trace"]


def parse(data):
    fields = dict(line.split("=", 1) for line in data.decode("utf-8").splitlines() if "=" in line)
    ip = ipaddress.ip_address(fields.get("ip", ""))
    if not ip.is_global or ip.is_multicast:
        raise ValueError
    code = fields.get("loc", "")
    if not re.fullmatch("[A-Z]{2}", code) or code == "XX":
        code = ""
    seconds = float(fields.get("kapocs_tls", ""))
    if not 0 < seconds <= 16:
        raise ValueError
    return str(ip), code, seconds


def country(code):
    if not code:
        return "ismeretlen"
    try:
        table = json.loads(Path("/usr/share/iso-codes/json/iso_3166-1.json").read_text())
        name = next(row["name"] for row in table["3166-1"] if row["alpha_2"] == code)
        tr = gettext.translation("iso_3166-1", languages=["hu"], fallback=True)
        return f"{tr.gettext(name)} ({code})"
    except (OSError, KeyError, ValueError, StopIteration):
        return code
