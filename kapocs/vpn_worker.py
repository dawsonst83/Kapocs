"""Külön hálózati névtér. Kifelé csak a WireGuard végpont UDP-socketje él."""
import base64
import configparser
import ipaddress
import json
import os
from pathlib import Path
import select
import shutil
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
PORT = 30981


def key(value):
    if len(base64.b64decode(value, validate=True)) != 32:
        raise ValueError
    return value


def profile(text):
    cfg = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    cfg.read_string(text)
    if set(cfg.sections()) != {"Interface", "Peer"}:
        raise ValueError
    iface, peer = cfg["Interface"], cfg["Peer"]
    endpoint = urlsplit("//" + peer["Endpoint"])
    if not endpoint.hostname or not endpoint.port or endpoint.username or endpoint.path:
        raise ValueError
    addresses = [ipaddress.ip_interface(a.strip()) for a in iface["Address"].split(",")]
    dns = [ipaddress.ip_address(a.strip()) for a in iface["DNS"].split(",")]
    address = next(a for a in addresses if a.version == 4)
    resolver = next(a for a in dns if a.version == 4)
    if not any(a.strip() == "0.0.0.0/0" for a in peer["AllowedIPs"].split(",")):
        raise ValueError
    # Engedélyezett adatokból új profil készül. Külső parancsot nem veszünk át.
    lines = ["[Interface]", f"Address = {address}", f"DNS = {resolver}",
             "PrivateKey = " + key(iface["PrivateKey"]), "MTU = 1280",
             "[Peer]", "PublicKey = " + key(peer["PublicKey"]),
             "AllowedIPs = 0.0.0.0/0", "PersistentKeepalive = 25"]
    if peer.get("PresharedKey"):
        lines.append("PresharedKey = " + key(peer["PresharedKey"]))
    return endpoint.hostname, endpoint.port, lines


def read_profile(path):
    with open(path, encoding="utf-8-sig") as file:
        data = file.read(65537)
    if len(data) > 65536:
        raise ValueError
    return profile(data)


def launch():
    path, url = json.loads(sys.stdin.readline())
    host, port, lines = read_profile(path)
    family, kind, proto, _, addr = socket.getaddrinfo(host, port, type=socket.SOCK_DGRAM)[0]
    udp = socket.socket(family, kind, proto)
    udp.connect(addr)
    fd = os.memfd_create("kapocs-vpn")
    os.write(fd, json.dumps([lines, url, os.readlink("/proc/self/ns/net")]).encode())
    os.set_inheritable(fd, True)
    os.dup2(udp.fileno(), 0)
    os.execvp("bwrap", ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid",
                        "--bind", "/", "/", "--dev-bind", "/dev", "/dev", "--proc", "/proc", "--", sys.executable,
                        str(Path(__file__).resolve()), "--inside", str(fd)])


def relay(outer, inner):
    client = None
    while True:
        ready, _, _ = select.select([outer, inner], [], [])
        for sock in ready:
            try:
                if sock is inner:
                    data, client = inner.recvfrom(65535)
                    outer.send(data)
                elif client:
                    inner.sendto(outer.recv(65535), client)
                else:
                    outer.recv(65535)
            except OSError:
                continue


def inside(fd):
    with open(f"/proc/self/fd/{fd}") as stream:
        lines, url, original = json.load(stream)
    os.close(fd)
    if original == os.readlink("/proc/self/ns/net"):
        raise RuntimeError
    if any(name != "lo" for _, name in socket.if_nameindex()):
        raise RuntimeError
    outer = socket.socket(fileno=os.dup(0))
    with open(os.devnull) as null:
        os.dup2(null.fileno(), 0)
    inner = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    inner.bind(("127.0.0.1", 0))
    threading.Thread(target=relay, args=(outer, inner), daemon=True).start()
    lines.extend([f"Endpoint = 127.0.0.1:{inner.getsockname()[1]}",
                  "[Socks5]", f"BindAddress = 127.0.0.1:{PORT}"])
    binary = shutil.which("wireproxy") or str(HERE / "vendor/wireproxy/wireproxy")
    config = os.memfd_create("wireguard")
    os.write(config, ("\n".join(lines)+"\n").encode())
    proxy = subprocess.Popen([binary, "-s", "-c", f"/proc/self/fd/{config}"], pass_fds=(config,),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.close(config)
    try:
        for _ in range(100):
            if proxy.poll() is not None:
                raise RuntimeError
            try:
                with socket.create_connection(("127.0.0.1", PORT), .1):
                    break
            except OSError:
                time.sleep(.05)
        else:
            raise RuntimeError
        sys.path.insert(0, str(HERE.parent))
        if url is None:
            from kapocs.vpn_probe import command, parse
            result = subprocess.run(command(PORT), capture_output=True, timeout=18)
            if result.returncode or proxy.poll() is not None:
                return 4
            parse(result.stdout)
            sys.stdout.buffer.write(result.stdout)
            sys.stdout.buffer.flush()
            return 0
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (
            f'--proxy-server=socks5://127.0.0.1:{PORT} --disable-quic '
            '--host-resolver-rules="MAP * ~NOTFOUND, EXCLUDE 127.0.0.1" '
            '--force-webrtc-ip-handling-policy=disable_non_proxied_udp')
        from kapocs.vpn import browser
        return browser(url, proxy)
    finally:
        proxy.terminate()
        try:
            proxy.wait(2)
        except subprocess.TimeoutExpired:
            proxy.kill()
            proxy.wait()


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--launch"]:
            launch()
        elif sys.argv[1] == "--inside":
            sys.exit(inside(int(sys.argv[2])))
    except Exception:
        sys.exit(2)
